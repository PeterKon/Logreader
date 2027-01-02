"""Build the two OFL Courier Logline fonts from the bundled Courier Prime 3.018 files."""

import argparse
import hashlib
import io
import json
import math
from datetime import date
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from glyphs import ADVANCE, add_glyphs

HERE = Path(__file__).resolve().parent
FONTS = HERE.parents[1] / "src/logreader/assets/fonts"
PRIME_SHA256 = {
    "Regular": "72f793376f8e2841656bf21d77a5de010f2929bd6956a22ee848ad0c7eb978af",
    "Bold": "ff1f38786c849d1c41fa8e447960abdb2bd75fdfb0cfcdeb524fad65a5af3638",
}
FAMILY = "Courier Logline"
VERSION = "1.000"
VENDOR = "LgRd"


def normal(start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    return (dy / length, -dx / length) if length else (0, 0)


def offsets(glyph):
    # Intersect the parallel offsets of adjacent edges of the control polygon.
    # TrueType puts ink on the right. Limit miters at acute corners.
    start = 0
    for end in glyph.endPtsOfContours:
        points = glyph.coordinates[start:end + 1]
        start = end + 1
        for i, point in enumerate(points):
            ax, ay = normal(points[i - 1], point)
            bx, by = normal(point, points[(i + 1) % len(points)])
            x, y = ax + bx, ay + by
            dot = 1 + ax * bx + ay * by
            scale = min(1 / dot, 2.5 / math.hypot(x, y)) if dot > 1e-10 else 0
            yield x * scale, y * scale


def fit(name, glyph, parameters):
    width, height, shift, spread, taper, bend = parameters
    result = GlyphCoordinates()
    for (x, y), (dx, dy) in zip(glyph.coordinates, offsets(glyph), strict=True):
        # Reconstruct the integer Log Serif C intermediate before interpolating.
        inset = 12 if name == "threequarters" else 13
        cx, cy = round(x + inset * dx), round(y + inset * dy)
        pos = (x - ADVANCE / 2) / 500
        u = x + (cx - x) * (width / 13)
        u += spread * pos + shift + (cx - x) * (taper / 13) * pos + bend * (pos * pos - 0.40)
        v = y + (cy - y) * (height / 13)
        if name == "t":
            # Retain the original crossbar height and the entire outline of both tips.
            v = y
            if 600 < y < 920 and (x < 300 or x > 700):
                u = x
        result.append((round(u), round(v)))
    # These two Prime outlines extend into the next column, particularly in bold.
    if name in ("perthousand", "dcaron"):
        left, _, right, _ = result.calcBounds()
        scale = (ADVANCE - 100) / (right - left)
        return GlyphCoordinates((round(50 + (x - left) * scale), y) for x, y in result)
    return result


def bytecode(instructions):
    program = Program()
    program.fromAssembly(instructions)
    return program.getBytecode()


def tune_stems(font, bold):
    # Each range specifies ppem, the horizontal stem target for Prime's autohinter
    # and the inset per side of a vertical stem. Both distances are in 1/64 px.
    # Leave the 12 ppem reference untouched, including its native grid fitting.
    ranges = (
        [(14, 16, 90, 7), (21, 21, 0, 3), (23, 27, 155, 2)] if bold else
        [(16, 20, 0, 2), (21, 26, 90, 9), (27, 28, 90, 5)]
    )
    cvt = font["cvt "].values
    original, target, inset = range(len(cvt), len(cvt) + 3)
    cvt.extend([0, 0, 0])
    # Keep the original value of CVT 33 for other glyphs and composite accents.
    prepare = []
    for slot in (original, target):
        prepare += ["PUSHB[ ]", str(slot), "33", "RCVT[ ]", "WCVTP[ ]"]
    for low, high, width, amount in ranges:
        prepare += [
            "MPPEM[ ]", "PUSHB[ ]", str(low), "GTEQ[ ]",
            "MPPEM[ ]", "PUSHB[ ]", str(high), "LTEQ[ ]", "AND[ ]", "IF[ ]",
            "PUSHB[ ]", str(inset), str(amount), "WCVTP[ ]",
        ]
        if width:
            prepare += ["PUSHB[ ]", str(target), str(width), "WCVTP[ ]"]
        prepare.append("EIF[ ]")
    prep = font["prep"].program
    prep.fromBytecode(prep.getBytecode() + bytecode(prepare))

    before = bytecode(["PUSHB[ ]", "33", str(target), "RCVT[ ]", "WCVTP[ ]"])
    after = bytecode(["PUSHB[ ]", "33", str(original), "RCVT[ ]", "WCVTP[ ]"])
    for code, name in font.getBestCmap().items():
        ch, glyph = chr(code), font["glyf"][name]
        if glyph.numberOfContours <= 0 or ch in "tţŧ" or not (ch.isalpha() or ch.isdecimal()):
            continue
        # Move opposite sides equally. Leave flat edges, serifs and advances alone.
        edges = list(offsets(glyph))
        moves = ["PUSHB[ ]", str(inset), "RCVT[ ]", "IF[ ]", "SVTCA[1]"]
        for direction in (-1, 1):
            points = [str(i) for i, (x, _) in enumerate(edges) if x * direction >= 0.42]
            if points:
                moves += ["NPUSHB[ ]", *points, str(len(points)), "SLOOP[ ]",
                          "PUSHB[ ]", str(inset), "RCVT[ ]"]
                if direction < 0:
                    moves.append("NEG[ ]")
                moves.append("SHPIX[ ]")
        moves.append("EIF[ ]")
        program = glyph.program
        program.fromBytecode(before + program.getBytecode() + after + bytecode(moves))
        font["maxp"].maxSizeOfInstructions = max(font["maxp"].maxSizeOfInstructions, len(program.getBytecode()))


def identity(font, style):
    postscript = f"{FAMILY.replace(' ', '')}-{style}"
    font["head"].fontRevision = float(VERSION)
    font["head"].modified = (date(2027, 1, 2) - date(1904, 1, 1)).days * 86400
    font["OS/2"].achVendID = VENDOR
    names = {
        1: FAMILY,
        2: style,
        3: f"{VERSION};{VENDOR};{postscript}",
        4: f"{FAMILY} {style}",
        5: f"Version {VERSION}",
        6: postscript,
        8: "Logreader contributors",
        10: "Modified from Courier Prime 3.018 by Logreader contributors. "
            "Original design by Alan Dague-Greene, Quote-Unquote Apps.",
        11: "https://github.com/PeterKon/Logreader",
        13: "This Font Software is licensed under the SIL Open Font License, Version 1.1. "
            "The license and FAQ are available at https://openfontlicense.org/",
        14: "https://openfontlicense.org/",
        16: FAMILY,
        17: style,
    }
    for key, text in names.items():
        font["name"].setName(text, key, 3, 1, 0x409)
        font["name"].setName(text, key, 1, 0, 0)
    return postscript


def build(style, settings):
    source = (FONTS / f"CourierPrime-{style}.ttf").read_bytes()
    if hashlib.sha256(source).hexdigest() != PRIME_SHA256[style]:
        raise ValueError(f"Expected the original Courier Prime 3.018 {style}")
    font = TTFont(io.BytesIO(source), recalcTimestamp=False)
    del font["DSIG"]
    glyf = font["glyf"]
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours > 0:
            glyph.coordinates = fit(name, glyph, settings[name])

    # The inherited Hbar program accesses storage beyond Courier Prime's limit of 90.
    font["maxp"].maxStorage = 96
    font["hhea"].descent = font["OS/2"].sTypoDescender = -774
    tune_stems(font, style == "Bold")
    add_glyphs(font, style == "Bold")
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours:
            glyph.recalcBounds(glyf)
            font["hmtx"][name] = (font["hmtx"][name][0], glyph.xMin)
    font["OS/2"].recalcUnicodeRanges(font)
    postscript = identity(font, style)
    stream = io.BytesIO()
    font.save(stream)
    return postscript + ".ttf", stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=FONTS)
    parser.add_argument("--check", action="store_true", help="Compare with existing files without writing.")
    args = parser.parse_args()
    settings = json.loads((HERE / "fit.json").read_text(encoding="utf-8"))
    fonts = [build(style, settings[style]) for style in PRIME_SHA256]
    for name, data in fonts:
        path = args.output / name
        if args.check:
            if path.read_bytes() != data:
                raise SystemExit(f"{name} differs from the generated font")
        else:
            args.output.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    main()
