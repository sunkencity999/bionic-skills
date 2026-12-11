#!/usr/bin/env python3
"""Regenerate reference.docx, the Word template that build.py applies to every DOCX.

  make_template.py [--font "Arial"] [--accent 1F4E79] [--mono "Courier New"]

Needs pandoc and the python-docx package: run it as  uv run --with python-docx python3 make_template.py
Only run this to change the house style.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    p = argparse.ArgumentParser(prog="make_template.py")
    p.add_argument("--font", default="Arial", help="body and heading font")
    p.add_argument("--mono", default="Courier New", help="code font")
    p.add_argument("--accent", default="1F4E79", help="heading color as six hex digits")
    a = p.parse_args()
    try:
        from docx import Document
        from docx.enum.text import WD_LINE_SPACING
        from docx.oxml.ns import qn
        from docx.shared import Inches, Pt, RGBColor
    except ImportError:
        print("The python-docx package is missing. Run this script through uv, which fetches it for one run:\n"
              "  uv run --with python-docx python3 %s" % os.path.abspath(__file__), file=sys.stderr)
        return 1

    out = os.path.join(HERE, "reference.docx")
    with open(out, "wb") as f:
        r = subprocess.run(["pandoc", "--print-default-data-file", "reference.docx"], stdout=f)
    if r.returncode != 0:
        print("pandoc could not write its default template.", file=sys.stderr)
        return 1

    doc = Document(out)
    accent = RGBColor.from_string(a.accent.upper())
    ink = RGBColor(0x1F, 0x29, 0x33)

    def font(style, name, size=None, bold=None, color=None, italic=None):
        f = style.font
        f.name = name
        rpr = style.element.get_or_add_rPr()
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(fonts)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(attr), name)
        for theme in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            if fonts.get(qn(theme)) is not None:
                del fonts.attrib[qn(theme)]
        if size:
            f.size = Pt(size)
        if bold is not None:
            f.bold = bold
        if italic is not None:
            f.italic = italic
        if color is not None:
            f.color.rgb = color

    styles = {s.name: s for s in doc.styles}
    for name in ("Normal", "Body Text", "First Paragraph", "Compact", "Table Paragraph"):
        if name in styles:
            font(styles[name], a.font, 11, color=ink)
    for name in ("Body Text", "First Paragraph"):
        if name in styles:
            pf = styles[name].paragraph_format
            pf.space_before, pf.space_after = Pt(0), Pt(8)
            pf.line_spacing_rule, pf.line_spacing = WD_LINE_SPACING.MULTIPLE, 1.15
    sizes = {"Title": 26, "Heading 1": 18, "Heading 2": 14, "Heading 3": 12, "Heading 4": 11, "Heading 5": 11}
    for name, size in sizes.items():
        if name in styles:
            font(styles[name], a.font, size, bold=True, color=accent, italic=False)
            pf = styles[name].paragraph_format
            pf.space_before, pf.space_after = Pt(6 if name == "Title" else 16), Pt(6)
            pf.keep_with_next = True
    for name, size, color in (("Subtitle", 14, RGBColor(0x5B, 0x67, 0x70)), ("Author", 11, RGBColor(0x5B, 0x67, 0x70)),
                              ("Date", 11, RGBColor(0x5B, 0x67, 0x70)), ("Block Text", 11, RGBColor(0x5B, 0x67, 0x70)),
                              ("TOC Heading", 14, accent), ("Table Caption", 10, ink), ("Image Caption", 10, ink)):
        if name in styles:
            font(styles[name], a.font, size, color=color)
    for name in ("Source Code", "Verbatim Char"):
        if name in styles:
            font(styles[name], a.mono, 9.5)
    # Tables: light rules between rows, a strong rule under a bold header row
    table = next((s for s in doc.styles if s.name == "Table"), None)
    if table is not None:
        el = table.element
        tbl_pr = el.find(qn("w:tblPr"))
        if tbl_pr is None:
            tbl_pr = el.makeelement(qn("w:tblPr"), {})
            el.append(tbl_pr)
        for old_borders in tbl_pr.findall(qn("w:tblBorders")):
            tbl_pr.remove(old_borders)
        borders = tbl_pr.makeelement(qn("w:tblBorders"), {})
        for edge, size, color in (("top", "8", a.accent.upper()), ("bottom", "8", a.accent.upper()), ("insideH", "4", "D5DBE1")):
            borders.append(borders.makeelement(qn("w:" + edge), {qn("w:val"): "single", qn("w:sz"): size,
                                                                  qn("w:space"): "0", qn("w:color"): color}))
        tbl_pr.append(borders)
        for cond in el.findall(qn("w:tblStylePr")):
            if cond.get(qn("w:type")) == "firstRow":
                rpr = cond.find(qn("w:rPr"))
                if rpr is None:
                    rpr = cond.makeelement(qn("w:rPr"), {})
                    cond.insert(0, rpr)
                if rpr.find(qn("w:b")) is None:
                    rpr.append(rpr.makeelement(qn("w:b"), {}))
    for section in doc.sections:
        section.left_margin = section.right_margin = Inches(1)
        section.top_margin = section.bottom_margin = Inches(1)
    doc.save(out)
    print("Wrote %s  (font %s, code font %s, accent #%s)" % (out, a.font, a.mono, a.accent.upper()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
