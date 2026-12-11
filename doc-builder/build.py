#!/usr/bin/env python3
"""Turn a Markdown file into a finished Word document, PDF, or web page.

  build.py report.md                  -> report.docx, styled with the house template
  build.py report.md --to pdf         -> report.pdf
  build.py report.md --to html        -> report.html (one self-contained file)
  options: -o OUT  --toc  --numbered  --title T  --author A  --date D  --overwrite

Needs pandoc. PDF also needs xelatex. Standard library only, Python 3.9+.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRA_PATH = ["/opt/homebrew/bin", "/usr/local/bin", "/Library/TeX/texbin"]


def find(tool):
    return shutil.which(tool) or next((os.path.join(d, tool) for d in EXTRA_PATH if os.path.exists(os.path.join(d, tool))), None)


def free_name(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists("%s-%d%s" % (base, n, ext)):
        n += 1
    return "%s-%d%s" % (base, n, ext)


def main():
    p = argparse.ArgumentParser(prog="build.py", description="Markdown to DOCX, PDF, or HTML.")
    p.add_argument("source", help="the Markdown file")
    p.add_argument("--to", choices=("docx", "pdf", "html"), default="docx")
    p.add_argument("-o", "--output", help="output path (default: next to the source)")
    p.add_argument("--toc", action="store_true", help="add a table of contents")
    p.add_argument("--numbered", action="store_true", help="number the headings")
    p.add_argument("--title")
    p.add_argument("--author")
    p.add_argument("--date")
    p.add_argument("--overwrite", action="store_true", help="replace the output file if it exists")
    a = p.parse_args()

    src = os.path.abspath(os.path.expanduser(a.source))
    if not os.path.isfile(src):
        print("Source file not found: %s" % src, file=sys.stderr)
        return 1
    pandoc = find("pandoc")
    if not pandoc:
        print("pandoc is not installed. Install it with: brew install pandoc", file=sys.stderr)
        return 1
    out = os.path.abspath(os.path.expanduser(a.output)) if a.output else os.path.splitext(src)[0] + "." + a.to
    if not out.lower().endswith("." + a.to):
        out += "." + a.to
    if not a.overwrite:
        out = free_name(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)

    cmd = [pandoc, src, "-f", "markdown+smart", "-o", out, "--standalone",
           "--resource-path", os.path.dirname(src) + os.pathsep + os.getcwd()]
    if a.toc:
        cmd += ["--toc", "--toc-depth=3"]
    if a.numbered:
        cmd.append("--number-sections")
    for key in ("title", "author", "date"):
        if getattr(a, key):
            cmd += ["-M", "%s=%s" % (key, getattr(a, key))]
    env = dict(os.environ, PATH=os.pathsep.join(EXTRA_PATH + [os.environ.get("PATH", "")]))

    if a.to == "docx":
        cmd += ["--reference-doc", os.path.join(HERE, "reference.docx")]
    elif a.to == "pdf":
        if not find("xelatex"):
            print("PDF output needs xelatex, which is not installed. Build a DOCX with this script instead, then "
                  "convert it to PDF with the Bionic tool: office.convert --format pdf.", file=sys.stderr)
            return 1
        cmd += ["--pdf-engine=xelatex", "-V", "geometry:margin=1in", "-V", "fontsize=11pt", "-V", "colorlinks=true",
                "-V", "linkcolor=NavyBlue", "-V", "urlcolor=NavyBlue", "-V", "mainfont=Helvetica Neue",
                "-V", "monofont=Menlo", "-V", "monofontoptions=Scale=0.85", "-H", os.path.join(HERE, "pdf-header.tex")]
    else:
        cmd += ["--embed-resources", "-H", os.path.join(HERE, "style.html"), "--metadata", "lang=en"]
        if not (a.title or re.search(r"(?m)^(title:|% )", open(src, encoding="utf-8", errors="replace").read(2000))):
            cmd += ["-M", "pagetitle=%s" % os.path.splitext(os.path.basename(src))[0]]

    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    notes = (r.stderr or "").strip()
    if r.returncode != 0 or not os.path.exists(out):
        print("Build failed (pandoc exit %d).\n%s" % (r.returncode, notes[-1500:]), file=sys.stderr)
        return 1

    text = open(src, encoding="utf-8", errors="replace").read()
    words = len(re.findall(r"\b\w+\b", re.sub(r"(?s)```.*?```", "", text)))
    line = "Built %s  (%.0f KB, about %d words" % (out, os.path.getsize(out) / 1024.0, words)
    if a.to == "pdf" and find("pdfinfo"):
        info = subprocess.run([find("pdfinfo"), out], capture_output=True, text=True).stdout
        m = re.search(r"Pages:\s+(\d+)", info)
        if m:
            line += ", %s pages" % m.group(1)
    print(line + ")")
    if notes:
        print("Warnings from pandoc (fix these in the Markdown and rebuild):\n" + notes[-1200:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
