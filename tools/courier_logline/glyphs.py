"""Additional Courier Logline glyphs, drawn on Courier Prime's 2048-unit grid."""

import pathops
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path

ADVANCE = 1228
CENTER = ADVANCE // 2

# Centerlines use font coordinates, with y increasing above the baseline.
SYMBOLS = {
    "←": "M1080 580H225 M507 938L150 580 507 222",
    "→": "M148 580H1003 M721 938L1078 580 721 222",
    "↑": "M614 25V1060 M256 772L614 1135 972 772",
    "↓": "M614 1135V100 M256 388L614 25 972 388",
    "↔": "M212 580H1016 M431 885L138 580 431 275 M797 885L1090 580 797 275",
    "↕": "M614 1060V100 M289 806L614 1135 939 806 M289 354L614 25 939 354",
    "≡": "M194 969H1034 M194 580H1034 M194 191H1034",
    "∼": "M172 502Q356 905 614 580T1056 658",
    "∝": "M1053 870C746 868 636 269 370 269C83 269 83 891 370 891C636 891 746 292 1053 290",
    "∈": "M1014 1000H618C68 1000 68 160 618 160H1014 M208 580H938",
    "∉": "M1014 1000H618C68 1000 68 160 618 160H1014 M208 580H938 M864 1202L364 -42",
    "∩": "M206 88V605C206 1160 1022 1160 1022 605V88",
    "∪": "M206 1050V555C206 -70 1022 -70 1022 555V1050",
    "∧": "M192 155L614 1005 1036 155",
    "∨": "M192 1005L614 155 1036 1005",
    "∇": "M152 1109H1076L614 76Z",
    "∓": "M206 1080H1022 M614 808V50 M206 429H1022",
}

GREEK = {
    "Γ": "M190 70H646 M370 70V1117 M190 1117H1025V836",
    "Θ": "M614 1136C8 1136 8 51 614 51C1220 51 1220 1136 614 1136Z M410 594H818",
    "Λ": "M101 70H414 M814 70H1127 M211 70L558 1117H670L1017 70",
    "Ξ": "M189 916V1117H1039V916 M285 594H943 M189 271V70H1039V271",
    "Π": "M124 1117H1104 M272 1117V70 M956 1117V70 M124 70H416 M812 70H1104",
    "Φ": "M614 70V1117 M401 1117H827 M401 70H827 "
         "M614 951C-41 951 -41 236 614 236C1269 236 1269 951 614 951Z",
    "Ψ": "M614 70V1117 M440 1117H788 M400 70H828 "
         "M119 1117H193V759C193 264 1035 264 1035 759V1117H1109",
    "α": "M1042 861C907 561 824 50 491 50C58 50 58 874 491 874C828 874 854 64 1054 64",
    "β": "M254 -315V848C254 1430 961 1430 961 969Q961 721 617 691"
         "C1206 700 1121 48 645 48Q431 48 254 181",
    "γ": "M134 854H276Q467 855 625 100 M1040 854C945 491 682 265 625 100L506 -318",
    "δ": "M920 1203Q417 1413 340 1160Q302 1027 708 868"
         "C1167 707 1082 50 600 50C22 50 81 870 649 881",
    "ε": "M952 780C650 996 229 850 272 615Q299 459 604 474"
         "M702 474H561C47 474 175 48 605 48Q846 48 1010 178",
    "ζ": "M287 1280H929C499 928 198 577 241 287Q272 54 660 16Q1049 -28 857 -324",
    "η": "M128 856H288V67 M288 583C330 936 961 1021 961 586V-318",
    "θ": "M614 1270C92 1270 92 50 614 50C1136 50 1136 1270 614 1270Z M223 651H1005",
    "ι": "M294 854H551V282Q551 -47 948 106",
    "κ": "M138 854H302V70 M302 404L945 854 M719 854H1033 M585 598L952 70H1084",
    "λ": "M271 1262Q481 1312 573 1019L965 70H1090 M167 70L581 1004",
    "ν": "M132 854H298L578 70Q902 368 1008 854",
    "ξ": "M388 1280H926C104 1041 222 705 629 703H825"
         "M614 703C132 645 64 93 621 42Q1083 4 866 -312",
    "ρ": "M238 -318V440C238 1012 1007 996 1007 454C1007 -83 238 -83 238 439",
    "ς": "M1014 772C687 1012 198 813 241 384Q268 91 659 17Q1057 -49 844 -318",
    "σ": "M1081 853H582C47 853 31 47 577 47C1084 47 1090 710 670 853",
    "τ": "M159 854H1053 M549 854V286Q549 -31 936 96",
    "υ": "M143 854H276V354C276 -87 966 -35 966 466Q966 662 880 854",
    "φ": "M398 845C-73 690 136 44 612 44C1155 44 1217 860 839 860Q614 860 614 611V-318",
    "χ": "M162 854H299L924 -315H1066 M1037 854L191 -315",
    "ψ": "M117 854H190V474C190 -89 1038 -89 1038 474V854 M614 1235V-318",
    "ω": "M290 880C-118 32 616 -222 614 448V608 M614 508C614 -224 1346 32 938 880",
}


def stroke(path, width):
    outline = pathops.Path()
    parse_path(path, outline.getPen())
    outline.stroke(width, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    outline.convertConicsToQuads(1)
    outline.simplify(clockwise=True)
    pen = TTGlyphPen(None)
    outline.draw(Cu2QuPen(pen, max_err=1))
    # Integer rounding can collapse the small segments at rounded joins.
    rounded = pathops.Path()
    pen.glyph().draw(rounded.getPen(), None)
    rounded.simplify(clockwise=True)
    pen = TTGlyphPen(None)
    rounded.draw(pen)
    return pen.glyph()


def polygon(pen, points):
    pen.moveTo(points[0])
    for point in points[1:]:
        pen.lineTo(point)
    pen.closePath()


def replacement(bold):
    # Reversed question mark with extra clearance around the dot at 12 ppem.
    pen = TTGlyphPen(None)
    side = 14 if bold else 45
    polygon(pen, [(CENTER, 1490), (ADVANCE - side, 530), (CENTER, -425), (side, 530)])
    pen.moveTo((348, 664))
    pen.lineTo((514, 664))
    pen.qCurveTo((514, 779), (614, 779))
    pen.qCurveTo((710, 779), (710, 694))
    pen.qCurveTo((710, 637), (630, 568))
    pen.qCurveTo((532, 482), (532, 357))
    pen.lineTo((696, 357))
    pen.qCurveTo((696, 420), (778, 492))
    pen.qCurveTo((875, 580), (875, 697))
    pen.qCurveTo((875, 938), (614, 938))
    pen.qCurveTo((348, 938), (348, 664))
    pen.closePath()
    polygon(pen, [(528, 47), (700, 47), (700, 218), (528, 218)])
    return pen.glyph()


def box(arms, bold):
    # Trace a single contour so intersecting strokes never create a hole.
    half = 108 if bold else 68
    left, right = CENTER - half, CENTER + half
    top, bottom = 427 + half, 427 - half
    # Overlap adjacent cells to cover separate rounding of baselines and glyphs
    # at fractional display scales. Stay within the Windows ascent and descent.
    points = [(left, top)]
    if "U" in arms:
        points.extend([(left, 1860), (right, 1860)])
    points.append((right, top))
    if "R" in arms:
        points.extend([(1258, top), (1258, bottom)])
    points.append((right, bottom))
    if "D" in arms:
        points.extend([(right, -800), (left, -800)])
    points.append((left, bottom))
    if "L" in arms:
        points.extend([(-30, bottom), (-30, top)])
    pen = TTGlyphPen(None)
    polygon(pen, points)
    return pen.glyph()


def add_glyphs(font, bold):
    def add(char, glyph, *, mark=False):
        code = ord(char)
        name = f"uni{code:04X}"
        font["glyf"][name] = glyph
        font["hmtx"][name] = (0 if mark else ADVANCE, 0)
        if mark:
            font["GDEF"].table.GlyphClassDef.classDefs[name] = 3
        for table in font["cmap"].tables:
            if table.isUnicode():
                table.cmap[code] = name

    def component(name, x=0, y=0):
        pen = TTGlyphPen(font["glyf"])
        pen.addComponent(name, (1, 0, 0, 1, x, y))
        return pen.glyph()

    add("\u2007", TTGlyphPen(None).glyph())
    add("\uFFFD", replacement(bold))
    for char, arms in {
        "─": "LR", "│": "UD", "┌": "RD", "┐": "LD", "└": "UR", "┘": "UL",
        "├": "URD", "┤": "ULD", "┬": "LRD", "┴": "ULR", "┼": "ULRD",
    }.items():
        add(char, box(arms, bold))
    for char, path in SYMBOLS.items():
        add(char, stroke(path, 195 if bold else 128))
    for char, path in GREEK.items():
        add(char, stroke(path, 206 if bold else 132))
    for char, source in {
        "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K",
        "Μ": "M", "Ν": "N", "Ο": "O", "Ρ": "P", "Σ": "summation", "Τ": "T",
        "Υ": "Y", "Χ": "X", "ο": "o", "∆": "uni0394", "⋅": "periodcentered",
    }.items():
        add(char, component(source))
    add("⋯", component("ellipsis", y=440))
    for code, source in {
        0x0300: "grave", 0x0301: "acute", 0x0302: "circumflex", 0x0303: "tilde",
        0x0304: "macron", 0x0306: "breve", 0x0307: "dotaccent", 0x0308: "dieresis",
        0x030A: "ring", 0x030B: "hungarumlaut", 0x030C: "caron", 0x0327: "cedilla",
        0x0328: "ogonek",
    }.items():
        add(chr(code), component(source, -ADVANCE), mark=True)
