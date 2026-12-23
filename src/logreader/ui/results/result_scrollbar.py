"""Logical result positions and search/bookmark markers."""
from array import array
from bisect import bisect_left, bisect_right

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractSlider,
    QGridLayout,
    QScrollBar,
    QStyle,
    QStyleOptionSlider,
    QWidget,
)

from ..theme import THEME_COLORS
from .result_coordinates import TextPoint
from .results_style import _results_editor_style_sheet


class _MarkerScale:
    """Map centered text destinations to the available travel of the thumb."""

    def __init__(self, editor, groove, slider, minimum, maximum, wrap):
        self.first = groove.top() + (slider.height() - 1) // 2
        self.travel = max(0, groove.height() - slider.height())
        self.minimum = minimum
        self.span = max(1, maximum - minimum)
        # Qt truncates instead of rounding on very large ranges. Probe the
        # penultimate value on a one-pixel track once for both directions.
        rounds = QStyle.sliderPositionFromValue(0, self.span, self.span - 1, 1)
        self.bias = self.span // 2 if rounds else 0
        self.wrap = wrap
        self.height = editor.text_line_height or editor.fontMetrics().height()
        # Centering the target line rounds the top down to a line boundary.
        self.half = (editor.viewport().height() + self.height - 1) // 2
        self.above = self.half // self.height
        self.gap = max(0, self.height - (editor.gap_height or self.height))
        if self.gap:
            self.gaps_before = editor.presentation.gaps_before

    def _gaps(self, visual):
        row = self.wrap.locate(visual)[0] if self.wrap else visual
        return self.gaps_before(row)

    def _center(self, position, direction):
        # Match the navigation loader's shorter excerpt separators without
        # loading any intervening text or walking a screen per marker.
        other = position + direction * self.above
        origin = self._gaps(position)
        while other > 0 and (not self.wrap or other < self.wrap.total):
            missing = abs(self._gaps(other) - origin) * self.gap
            adjusted = position + direction * ((self.half + missing) // self.height)
            if adjusted == other:
                break
            other = adjusted
        return other

    def pixel(self, position):
        top = self._center(position, -1) if self.gap else position - self.above
        top = min(self.span, max(0, top - self.minimum))
        return self.first + (top * self.travel + self.bias) // self.span

    def following(self, pixel):
        # Invert the same rounding to skip all hits sharing this pixel.
        if pixel >= self.first + self.travel:
            return None
        top = ((pixel - self.first + 1) * self.span - self.bias + self.travel - 1) // self.travel
        top += self.minimum
        return self._center(top, 1) if self.gap else top + self.above


class ScrollSurface(QWidget):
    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.global_scroll = SparsePositionScrollBar(editor, self)
        self.corner = QWidget(self)
        self.corner.setObjectName("scrollbarCorner")
        self.corner.setStyleSheet(f"background-color: {THEME_COLORS['background']};")
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(editor, 0, 0, 2, 1)
        layout.addWidget(self.global_scroll, 0, 1)
        layout.addWidget(self.corner, 1, 1)
        layout.setRowStretch(0, 1)
        layout.setColumnStretch(0, 1)
        editor.horizontalScrollBar().installEventFilter(self)
        self.global_scroll.installEventFilter(self)
        self._sync_corner()

    def _sync_corner(self):
        horizontal = self.editor.horizontalScrollBar()
        self.corner.setFixedSize(self.global_scroll.sizeHint().width(), horizontal.sizeHint().height())
        self.corner.setVisible(horizontal.isVisibleTo(self) and not self.global_scroll.isHidden())

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Resize):
            self._sync_corner()
        return super().eventFilter(watched, event)


class GlobalMarkerScrollBar(QScrollBar):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self.match_rows = array("I")
        self._hits = None
        self._wrap = None
        self._resize_wrap = None
        self._wrap_revision = None
        self.bookmark_rows = array("I")
        self._marker_cache = {}

    def set_marker_rows(self, *, matches=None, bookmarks=None, hits=None):
        if matches is not None:
            self.match_rows = matches
            self._hits = hits
            self._marker_cache.pop(False, None)
            if self._wrap:
                self._wrap.estimated_hits.clear()
        if bookmarks is not None:
            self.bookmark_rows = array("I", sorted(set(bookmarks)))
            self._marker_cache.pop(True, None)
        self.update()

    def _marker_rows_for_groove(self, groove, *, bookmarks=False, slider=None):
        blocks = self.bookmark_rows if bookmarks else self.match_rows
        if not blocks or groove.isEmpty():
            return ()
        if slider is None:
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            slider = self.style().subControlRect(QStyle.ComplexControl.CC_ScrollBar, option,
                                                QStyle.SubControl.SC_ScrollBarSlider, self)
        wrap = self._wrap
        # Keep the first projection while estimates are being refined. Visits
        # can correct the live scroll range during the same batch.
        key = (*groove.getRect(), self.editor.viewport().height(), self.editor.text_line_height, self.minimum())
        if not wrap or wrap.settled:
            key += (slider.height(), self.maximum(), self.editor.gap_height)
        cached = self._marker_cache.get(bookmarks)
        if cached is not None and cached[0] == key:
            return cached[1]
        scale = _MarkerScale(self.editor, groove, slider, self.minimum(), self.maximum(), wrap)
        if cached is not None and self._resize_wrap is not None:
            # Scale the original pixels to the new thumb travel on diagonal
            # drags. Never round an already scaled projection a second time.
            _, rows, first, travel = cached
            if travel:
                return tuple(scale.first + round((row - first) * scale.travel / travel) for row in rows)
        if wrap and not bookmarks:
            wrap.estimated_hits.clear()
        rows = []
        index = 0
        # Skip all matches sharing a pixel so painting stays bounded by height.
        while index < len(blocks):
            row = blocks[index]
            start = wrap.start(row) if wrap else row
            pixel = scale.pixel(start)
            if (wrap and not bookmarks and self._hits is not None
                    and (count := wrap.count(row)) > 1 and scale.pixel(start + count - 1) > pixel):
                for pixel in self._hit_pixels(row, start, scale):
                    if not rows or rows[-1] != pixel:
                        rows.append(pixel)
            elif not rows or rows[-1] != pixel:
                rows.append(pixel)
            next_row = scale.following(pixel)
            if next_row is None or (wrap and next_row >= wrap.total):
                break
            if wrap:
                next_row, offset = wrap.locate(next_row)
                if offset and bookmarks:
                    next_row += 1
            index = bisect_left(blocks, next_row, lo=index + 1)
            if (wrap and not bookmarks and offset and index + 1 < len(blocks)
                    and blocks[index] == next_row
                    and scale.pixel(wrap.start(blocks[index + 1] + 1) - 1) <= pixel + 1):
                # This row straddles the pixel boundary, but the next hit
                # already covers that pixel regardless of either hit's column.
                index += 1
        result = tuple(rows)
        self._marker_cache[bookmarks] = (key, result, scale.first, scale.travel)
        return result

    def _hit_pixels(self, row, start, scale):
        # A long row can have hits several screens apart. Read the packed
        # search columns directly and skip to the next distinct groove pixel.
        logical = self.editor.presentation.entry(row)
        hits = self._hits
        i = bisect_left(hits.lines, logical)
        stop = bisect_right(hits.lines, logical, lo=i)
        count = self._wrap.count(row)
        breaks = self._wrap.breaks(row, self.editor)
        if breaks:
            starts, stride = breaks
        while i < stop:
            column = hits.starts[i]
            offset = (bisect_right(starts, column) * stride if breaks
                      else min(count - 1, column // self._wrap.columns))
            pixel = scale.pixel(start + offset)
            yield pixel
            following = scale.following(pixel)
            if following is None or following >= start + count:
                break
            if breaks:
                at = (following - start - 1) // stride
                if at >= len(starts):
                    break
                column = starts[at]
            else:
                column = (following - start) * self._wrap.columns
            i = bisect_left(hits.starts, column, lo=i + 1, hi=stop)

    def _marker_extent(self):
        return self.maximum()

    def _paint_bar(self, event):
        super().paintEvent(event)
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        return option

    def paintEvent(self, event):
        option = self._paint_bar(event)
        if not (self.match_rows or self.bookmark_rows):
            return
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar, option,
            QStyle.SubControl.SC_ScrollBarGroove, self)
        if groove.isEmpty():
            return
        slider = self.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar, option,
            QStyle.SubControl.SC_ScrollBarSlider, self)
        painter = QPainter(self)
        painter.setClipRect(groove)
        left, width = groove.left() + 2, max(1, groove.width() - 4)
        top, bottom = slider.top(), slider.bottom()
        for bookmarks, role in ((False, "ui_primary"), (True, "bookmark_marker")):
            color = QColor(THEME_COLORS[role])
            for row in self._marker_rows_for_groove(groove, bookmarks=bookmarks, slider=slider):
                if not top <= row <= bottom:
                    painter.fillRect(left, row, width, 1, color)


class ProgressivePositionScrollBar(GlobalMarkerScrollBar):
    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self._navigating = False
        style = _results_editor_style_sheet()
        self.setStyleSheet(style[style.index("QPlainTextEdit QScrollBar"):].replace("QPlainTextEdit ", ""))
        self.setRange(0, max(0, editor.presentation.row_count - 1))
        self.valueChanged.connect(self._seek)
        self.actionTriggered.connect(self._action)
        self.sliderPressed.connect(editor._cancel_wheel)
        self.sliderPressed.connect(editor.navigation.cancel)
        self.sliderReleased.connect(self.sync_position)
        editor.window_changed.connect(self.sync_position)
        editor.navigation.changed.connect(self.sync_position)
        self.sync_position()

    def sync_position(self):
        # Qt owns the pointer-to-thumb mapping throughout a drag. In particular,
        # never feed a clamped loaded row back into an unloaded drag destination.
        if self.isSliderDown() or self._navigating:
            return
        with QSignalBlocker(self):
            request = self.editor.navigation.pending
            self.setValue(request.point.row if request else self.editor.top_point().row)
            self.setPageStep(max(1, self.editor.viewport().height() // self.editor.fontMetrics().height()))

    def _seek(self, row):
        self._navigating = True
        try:
            self.editor.navigate_to(TextPoint(row))
        finally:
            self._navigating = False
        self.sync_position()

    def _action(self, action):
        actions = QAbstractSlider.SliderAction
        steps = {actions.SliderSingleStepSub.value: -1, actions.SliderSingleStepAdd.value: 1,
                 actions.SliderPageStepSub.value: -max(1, self.editor._screen_rows() - 1),
                 actions.SliderPageStepAdd.value: max(1, self.editor._screen_rows() - 1)}
        if action in steps:
            self.editor.scroll_visual_lines(steps[action])
            self.sync_position()

    def mousePressEvent(self, event):  # noqa: N802
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        control = QStyle.ComplexControl.CC_ScrollBar
        hit = self.style().hitTestComplexControl(control, option, event.position().toPoint(), self)
        if event.button() == Qt.MouseButton.LeftButton and hit in (
                QStyle.SubControl.SC_ScrollBarAddPage, QStyle.SubControl.SC_ScrollBarSubPage):
            groove = self.style().subControlRect(control, option, QStyle.SubControl.SC_ScrollBarGroove, self)
            slider = self.style().subControlRect(control, option, QStyle.SubControl.SC_ScrollBarSlider, self)
            row = QStyle.sliderValueFromPosition(
                self.minimum(), self.maximum(),
                event.position().toPoint().y() - groove.top() - slider.height() // 2,
                max(0, groove.height() - slider.height()), option.upsideDown)
            # Put the thumb under the pointer before Qt handles this press, so
            # the same held click starts a native drag instead of a page action.
            with QSignalBlocker(self):
                self.setValue(row)
            super().mousePressEvent(event)
            # sliderPressed cancels obsolete navigation. Issue the new request
            # afterwards so the snap survives that cancellation.
            self._seek(row)
            return
        super().mousePressEvent(event)

    def wheelEvent(self, event):  # noqa: N802
        self.editor.wheelEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.sync_position()


class SparsePositionScrollBar(ProgressivePositionScrollBar):
    _resize_delay_ms = 100

    def __init__(self, editor, parent=None):
        self._painted_option = None
        self._estimate_timer = None
        self._hit_revision = None
        super().__init__(editor, parent)
        self.setVisible(editor.presentation.row_count > 0)

    def _paint_bar(self, event):
        if (self._resize_wrap is None and self.editor.end_top() is None
                and self.editor._end_screen is not None
                and self._painted_option is not None and not self.isSliderDown()
                and not self._navigating):
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            option.subControls = QStyle.SubControl.SC_All
            # Keep the last painted geometry until cooperative measurement
            # finishes, but still repaint the track, including newly exposed area.
            # Disabling updates lets the parent's background flash through.
            for field in ("rect", "minimum", "maximum", "pageStep",
                          "sliderPosition", "sliderValue"):
                setattr(option, field, getattr(self._painted_option, field))
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor(THEME_COLORS["scrollbar_track"]))
            self.style().drawComplexControl(QStyle.ComplexControl.CC_ScrollBar,
                                           option, painter, self)
            painter.end()
            return option
        option = super()._paint_bar(event)
        self._painted_option = QStyleOptionSlider(option)
        return option

    def _marker_extent(self):
        if self._wrap:
            return self._wrap.total - 1
        return max(0, self.editor.presentation.row_count - 1)

    def set_marker_rows(self, **markers):
        super().set_marker_rows(**markers)
        wrap = self._resize_wrap or self._wrap
        if wrap and self._needs_measurement(wrap):
            self._schedule_measurement()

    def _needs_measurement(self, wrap):
        return not wrap.complete or (wrap.refining and bool(self.match_rows or self.bookmark_rows))

    def _schedule_measurement(self, *, resized=False):
        if not self.editor.isVisible() or self.isSliderDown():
            return
        if self._estimate_timer is None:
            self._estimate_timer = QTimer(self)
            self._estimate_timer.setSingleShot(True)
            self._estimate_timer.setTimerType(Qt.TimerType.PreciseTimer)
            self._estimate_timer.timeout.connect(self._estimate)
        if resized:
            self._estimate_timer.start(self._resize_delay_ms)
        elif not self._estimate_timer.isActive():
            self._estimate_timer.start(1)

    def _estimate(self):
        wrap = self._resize_wrap or self._wrap
        if (wrap is None or wrap is not self.editor.wrapped_lines
                or not self.editor.isVisible() or self.isSliderDown()):
            return
        if not wrap.complete:
            wrap.estimate()
        elif wrap.refining and (self.match_rows or self.bookmark_rows):
            if self.editor.navigation.pending or self.editor._pending_wheel:
                self._estimate_timer.start(16)
                return
            wrap.refine(self.editor)
            if wrap.refining:
                self._schedule_measurement()
                return
        self.sync_position()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self.editor.requested_wrapping:
            self.sync_position()

    def sync_position(self):
        if self.isSliderDown() or self._navigating:
            return
        editor = self.editor
        request = editor.navigation.pending
        # A centered request names the match, not the viewport's top row.
        # Keep the settled thumb until navigation publishes the actual top.
        if request is not None and request.center:
            return
        wrap = None
        if editor.lineWrapMode() != editor.LineWrapMode.NoWrap and editor.presentation.row_count:
            wrap = editor.wrap_index(editor.layout_geometry())
            wrap.commit()
            # Keep using the published index for painting and seeking while
            # the editor lays out the new width. Only a new width resets the
            # delay, never a subsequent measurement or loader notification.
            if (wrap is not self._wrap and self._wrap and self._wrap.complete
                    and (self._resize_wrap is not None or wrap.geometry[0] != self._wrap.geometry[0])
                    and self._needs_measurement(wrap)):
                resized = wrap is not self._resize_wrap
                self._resize_wrap = wrap
                self._schedule_measurement(resized=resized)
                return
        elif self._resize_wrap is not None:
            self._estimate_timer.stop()
            self._resize_wrap = None
        # Keep the measured thumb geometry while a resize is being measured.
        # Falling back to the full row count makes short results visibly jump.
        if editor._end_screen is not None and editor.end_top() is None:
            return
        if wrap is not self._wrap:
            self._resize_wrap = None
            self._wrap = wrap
            self._wrap_revision = self._hit_revision = None
            self._marker_cache.clear()
            self.update()
        if wrap and self._needs_measurement(wrap):
            self._schedule_measurement()
        elif wrap:
            if self._wrap_revision != wrap.revision:
                self._wrap_revision = wrap.revision
                self._marker_cache.clear()
                self.update()
            if self._hit_revision != wrap.hit_revision:
                self._hit_revision = wrap.hit_revision
                self._marker_cache.pop(False, None)
                self.update()
        maximum = editor.end_scroll_maximum()
        minimum = editor.start_scroll_minimum()
        with QSignalBlocker(self):
            self.setRange(minimum, maximum if maximum is not None else self._marker_extent())
            point = request.point if request else editor.top_point()
            value = wrap.start(point.row) if wrap else point.row
            if wrap and point.column:
                block = editor._block(point.row)
                if block.isValid() and block.layout().lineCount():
                    value += block.layout().lineForTextPosition(point.column).lineNumber()
            if wrap and request and request.movement:
                value += request.movement.delta
            self.setValue(value)
            page = (wrap.total - maximum if wrap and maximum is not None
                    else editor.viewport().height() // editor.fontMetrics().height())
            self.setPageStep(max(1, page))
        if maximum is not None:
            self.setVisible(maximum > minimum)

    def _seek(self, value) -> None:
        if not self._wrap:
            super()._seek(value)
            return
        row, offset = self._wrap.locate(value)
        self._navigating = True
        try:
            if value == self.maximum() and (self._resize_wrap is not None or self.editor.end_top() is None):
                # The last screen can start on a different row at the new width.
                row = self._wrap.rows - 1
                self.editor.navigate_to(TextPoint(row, self.editor._units(row)))
            elif offset:
                # A warm drag can resolve straight to a column. Cold seeks
                # must stay on the loader's cooperative layout path.
                block = self.editor._block(row)
                count = self._wrap.count(row)
                if block.isValid() and block.layout().lineCount() == count:
                    self.editor.navigate_to(TextPoint(row, block.layout().lineAt(offset).textStart()))
                else:
                    self.editor.navigation.request_reading(TextPoint(row), offset, row_lines=count)
            else:
                self.editor.navigate_to(TextPoint(row))
        finally:
            self._navigating = False
        self.sync_position()
