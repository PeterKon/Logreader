"""Compare the bundled font with frozen Type CA2 and the matching weight of Courier New."""

import argparse
import csv
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
from PySide6.QtGui import QColor, QFontDatabase, QFontInfo, QImage, QPainter
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from logreader.ui.theme import THEME_COLORS, register_viewer_fonts, viewer_font

SAMPLE = (
    "NOTE: There were 12345 observations read from the data set WORK.TRANSACTIONS.",
    "NOTE: The data set WORK.TOTALS has 127 observations and 14 variables.",
    "WARNING: Apparent symbolic reference STATUS not resolved.",
    "ERROR: Variable NetPrices not found in table WORK.SALES.",
    '   238    if status = "Active" then output test_result;',
    "   239    format amount total_cost comma12.2 start_time datetime20.;",
    "2026-09-04 08:22:04.017  Batch=EU_O0I1l  RetryCount=1  rc=0",
    "      real time          0.12 seconds     cpu time     0.03 seconds",
)
SRGB = np.arange(256) / 255
LINEAR = np.where(SRGB <= 0.04045, SRGB / 12.92, ((SRGB + 0.055) / 1.055) ** 2.4)


def load_lines(path):
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    if not text.strip():
        raise ValueError("No text to measure")
    return [line.expandtabs(8) for line in text.replace("\f", " ").splitlines()]


def measure(family, bold, lines, scale, ppds):
    font = viewer_font(family, 9)
    font.setBold(bold)
    info = QFontInfo(font)
    if info.family() != family or info.bold() != bold:
        raise ValueError(f"Unexpected font substitution for {family}")

    # The reference log uses 32-row blocks with the last padded in the background color.
    if lines is None:
        lines = SAMPLE
        width, height = round(560 * scale), round(120 * scale)
        rows, baseline = len(SAMPLE), 14
    else:
        width = max(600, 100 * math.ceil((16 + 7 * max(map(len, lines))) / 100))
        if width > 16384:
            raise ValueError("Line too wide for the reference measurement")
        rows, baseline = 32, 10
        height = 14 * rows
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(scale)
    total = np.zeros((height, width // 2 + 1))
    weight = 0.0
    for start in range(0, len(lines), rows):
        image.fill(QColor(THEME_COLORS["background"]))
        with QPainter(image) as painter:
            painter.setFont(font)
            painter.setPen(QColor(THEME_COLORS["body"]))
            for row, line in enumerate(lines[start:start + rows]):
                painter.drawText(8, baseline + 14 * row, line)
        # Match the original RGB weight and linear-light Rec. 709 measurements.
        bgr = np.frombuffer(image.constBits(), np.uint8).reshape(height, width, 4)[:, :, :3]
        weight += bgr.sum(dtype=np.float64) - float(bgr[0, 0].sum()) * width * height
        luminance = LINEAR[bgr] @ [0.0722, 0.7152, 0.2126]
        total += abs(np.fft.rfft2(luminance)) ** 2

    total[0, 0] = 0
    total[:, 1:(width + 1) // 2] *= 2  # Mirror positive frequencies, excluding Nyquist.
    radius = np.hypot(np.fft.fftfreq(height)[:, None], np.fft.rfftfreq(width)[None, :])
    for ppd in ppds:
        f = ppd * radius
        power = total * ((0.2 + 0.45 * f) * np.exp(-0.18 * f)) ** 2
        energy = power.sum()
        contrast = math.sqrt(energy / math.ceil(len(lines) / rows)) / (width * height)
        sharpness = math.sqrt((power * f * f).sum() / energy)
        yield ppd, (weight, contrast, sharpness)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="Measure the full SAS reference log at 100% scaling.")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    screen = app.primaryScreen()
    scale = screen.devicePixelRatio()
    if abs(screen.logicalDotsPerInch() - 96) > 0.1 or (args.log and scale != 1):
        parser.error("Use 96 logical DPI and 100% scaling for the full log.")
    register_viewer_fonts()
    with zipfile.ZipFile(HERE / "Type-CA2.zip") as original:
        for style in ("Regular", "Bold"):
            index = QFontDatabase.addApplicationFontFromData(original.read(f"TypeCA2-{style}.ttf"))
            if "Type CA2" not in QFontDatabase.applicationFontFamilies(index):
                raise RuntimeError(f"Could not register Type CA2 {style}")
    lines = load_lines(args.log) if args.log else None
    ppds = (40, 30, 50, 60) if scale == 1 else (40, 40 * scale)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("Sample", "Qt scale", "Family", "Style", "Pixels per degree",
                     "Weight (Courier New = 100)", "Perceptual contrast (Courier New = 100)",
                     "Sharpness (Courier New = 100)"))
    for style in ("Regular", "Bold"):
        reference = {}
        for family in ("Courier New", "Type CA2", "Courier Logline"):
            for ppd, scores in measure(family, style == "Bold", lines, scale, ppds):
                base = reference.setdefault(ppd, scores)
                writer.writerow(("Full SAS log" if args.log else "Eight SAS lines", f"{scale:.0%}",
                                 family, style, f"{ppd:g}", *(f"{100 * x / y:.4f}" for x, y in zip(scores, base))))


if __name__ == "__main__":
    main()
