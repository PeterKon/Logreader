"""Logical result positions and search/bookmark markers."""
from array import array
from bisect import bisect_left, bisect_right
from PySide6.QtCore import QEvent, Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QGridLayout, QScrollBar, QStyle, QStyleOptionSlider, QAbstractSlider, QWidget
from .result_coordinates import TextPoint
from .results_style import _results_editor_style_sheet
from ..theme import THEME_COLORS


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
        self._wrap_revision = None
        self.bookmark_rows = array("I")
        self._marker_cache = {}

    def set_marker_rows(self, *, matches=None, bookmarks=None, hits=None):
        if matches is not None:
            self.match_rows = matches
            self._hits = hits
        if bookmarks is not None:
            self.bookmark_rows = array("I", sorted(set(bookmarks)))
        self._marker_cache.clear()
        self.update()

    def _marker_rows_for_groove(self, groove, *, bookmarks=False):
        extent = self._marker_extent()
        wrap = self._wrap
        key = (*groove.getRect(), self.minimum(), extent)
        cached = self._marker_cache.get(bookmarks)
        if cached is not None and cached[0] == key:
            return cached[1]
        blocks = self.bookmark_rows if bookmarks else self.match_rows
        if wrap and not bookmarks:
            wrap.estimated_hits.clear()
        span = max(1, extent - self.minimum())
        height = max(0, groove.height() - 1)
        rows = []
        index = 0
        # Skip all matches sharing a pixel so painting stays bounded by height.
        while index < len(blocks) and not groove.isEmpty():
            row = blocks[index]
            start = wrap.start(row) if wrap else row
            pixel = min(height, max(0, (start - self.minimum()) * height // span))
            if (wrap and not bookmarks and self._hits is not None
                    and (start + wrap.count(row) - 1) * height // span > pixel):
                for pixel in self._hit_pixels(row, start, height, span):
                    if not rows or rows[-1] != groove.top() + pixel:
                        rows.append(groove.top() + pixel)
            elif not rows or rows[-1] != groove.top() + pixel:
                rows.append(groove.top() + pixel)
            if pixel == height:
                break
            next_row = self.minimum() + ((pixel + 1) * span + height - 1) // height
            if wrap:
                next_row, offset = wrap.locate(next_row)
                if offset and bookmarks:
                    next_row += 1
            index = bisect_left(blocks, next_row, lo=index + 1)
            if (wrap and not bookmarks and offset and index + 1 < len(blocks)
                    and blocks[index] == next_row
                    and (wrap.start(blocks[index + 1] + 1) - 1) * height < (pixel + 2) * span):
                # This row straddles the pixel boundary, but the next hit
                # already covers that pixel regardless of either hit's column.
                index += 1
        result = tuple(rows)
        self._marker_cache[bookmarks] = (key, result)
        return result

    def _hit_pixels(self, row, start, height, span):
        # A long row can have hits several screens apart. Read the packed
        # search columns directly and skip to the next distinct groove pixel.
        logical = self.editor.presentation.entry(row)
        hits = self._hits
        i = bisect_left(hits.lines, logical)
        stop = bisect_right(hits.lines, logical, lo=i)
        count = self._wrap.count(row)
        block = self.editor._block(row)
        layout = block.layout() if block.isValid() else None
        measured = layout is not None and layout.lineCount() == count
        if not measured:
            self._wrap.estimated_hits.add(row)
        while i < stop:
            column = hits.starts[i]
            offset = (layout.lineForTextPosition(column).lineNumber() if measured
                      else min(count - 1, column // self._wrap.columns))
            pixel = (start + offset) * height // span
            yield pixel
            following = ((pixel + 1) * span + height - 1) // height - start
            if following >= count:
                break
            column = (layout.lineAt(following).textStart() if measured
                      else following * self._wrap.columns)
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
        for bookmarks, color in ((False, "ui_primary"), (True, "bookmark_marker")):
            for row in self._marker_rows_for_groove(groove, bookmarks=bookmarks):
                if not slider.top() <= row <= slider.bottom():
                    painter.fillRect(groove.left() + 2, row, max(1, groove.width() - 4),
                                     1, QColor(THEME_COLORS[color]))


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
    def __init__(self, editor, parent=None):
        self._painted_option = None
        self._estimate_timer = None
        super().__init__(editor, parent)
        self.setVisible(editor.presentation.row_count > 0)

    def _paint_bar(self, event):
        if (self.editor.end_top() is None and self.editor._end_screen is not None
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

    def _estimate(self):
        wrap = self._wrap
        if (wrap is None or wrap is not self.editor.wrapped_lines
                or not self.editor.isVisible() or self.isSliderDown()):
            return
        wrap.estimate()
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
        # Keep the measured thumb geometry while a resize is being measured.
        # Falling back to the full row count makes short results visibly jump.
        if editor._end_screen is not None and editor.end_top() is None:
            return
        wrap = None
        if editor.lineWrapMode() != editor.LineWrapMode.NoWrap and editor.presentation.row_count:
            wrap = editor.wrap_index(editor.layout_geometry())
            wrap.commit()
            if not wrap.complete and editor.isVisible():
                if self._estimate_timer is None:
                    self._estimate_timer = QTimer(self)
                    self._estimate_timer.setSingleShot(True)
                    self._estimate_timer.timeout.connect(self._estimate)
                if not self._estimate_timer.isActive():
                    self._estimate_timer.start(1)
        if wrap is not self._wrap or (wrap and self._wrap_revision != wrap.revision):
            self._wrap = wrap
            self._wrap_revision = wrap.revision if wrap else None
            self._marker_cache.clear()
            self.update()
        maximum = editor.end_scroll_maximum()
        with QSignalBlocker(self):
            self.setRange(0, maximum if maximum is not None else self._marker_extent())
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
            self.setVisible(maximum > 0)

    def _seek(self, value):
        if not self._wrap:
            return super()._seek(value)
        row, offset = self._wrap.locate(value)
        self._navigating = True
        try:
            if value == self.maximum() and self.editor.end_top() is None:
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
