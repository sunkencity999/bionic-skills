#!/usr/bin/env python3
"""Work with existing PDF files: inspect, extract text, merge, split, compress, and OCR.

  pdf.py info FILE
  pdf.py text FILE [--pages 1-3,7] [-o out.txt] [--ocr]
  pdf.py merge OUT.pdf IN1.pdf IN2.pdf ...
  pdf.py pages FILE 1-3,7 OUT.pdf          keep only these pages, in this order
  pdf.py split FILE OUTDIR                 one PDF per page
  pdf.py compress FILE OUT.pdf [--quality screen|ebook|printer]
  pdf.py ocr FILE OUT.pdf                  make a scanned PDF searchable
  pdf.py images FILE OUTDIR [--dpi 150] [--pages 1-3]

It never changes the input file and refuses to overwrite an existing output unless --overwrite is given.
Uses poppler (pdfinfo, pdftotext, pdfunite, pdfseparate, pdftoppm), ghostscript, and tesseract.
"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

EXTRA_PATH = ["/opt/homebrew/bin", "/usr/local/bin"]
INSTALL = {"pdfinfo": "poppler", "pdftotext": "poppler", "pdfunite": "poppler", "pdfseparate": "poppler",
           "pdftoppm": "poppler", "gs": "ghostscript", "tesseract": "tesseract"}


class Fail(Exception):
    pass


def tool(name):
    path = shutil.which(name) or next((os.path.join(d, name) for d in EXTRA_PATH if os.path.exists(os.path.join(d, name))), None)
    if not path:
        raise Fail("%s is not installed. Install it with: brew install %s" % (name, INSTALL.get(name, name)))
    return path


def run(cmd, ok=(0,)):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode not in ok:
        raise Fail("%s failed: %s" % (os.path.basename(cmd[0]), (r.stderr or r.stdout).strip()[-600:]))
    return r.stdout


def src(path):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise Fail("File not found: %s" % path)
    return path


def dest(path, overwrite, is_dir=False):
    path = os.path.abspath(os.path.expanduser(path))
    if is_dir:
        if os.path.isdir(path) and os.listdir(path) and not overwrite:
            raise Fail("Folder %s is not empty. Choose a new folder, or add --overwrite." % path)
        os.makedirs(path, exist_ok=True)
    else:
        if os.path.exists(path) and not overwrite:
            raise Fail("%s already exists. Choose another name, or add --overwrite." % path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def info(path):
    out = run([tool("pdfinfo"), path], ok=(0, 1))
    d = dict((k.strip(), v.strip()) for k, v in (line.split(":", 1) for line in out.splitlines() if ":" in line))
    if not d.get("Pages"):
        raise Fail("Cannot read %s. It may be damaged or password-protected, which this tool does not support." % path)
    return d


def page_list(spec, total):
    pages = []
    for part in spec.replace(" ", "").split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+|end))?", part)
        if not m:
            raise Fail("Cannot read the page range '%s'. Write it like 1-3,7 or 5-end." % spec)
        a = int(m.group(1))
        b = total if m.group(2) == "end" else int(m.group(2) or a)
        if a < 1 or b > total or a > b:
            raise Fail("Pages %s are outside this document, which has %d pages." % (part, total))
        pages += list(range(a, b + 1))
    return pages


def size(path):
    n = os.path.getsize(path)
    return "%.1f MB" % (n / 1048576.0) if n >= 1048576 else "%.0f KB" % (n / 1024.0)


def text_of(path, pages):
    chunks = []
    for a, b in runs(pages):
        chunks.append(run([tool("pdftotext"), "-layout", "-f", str(a), "-l", str(b), path, "-"]))
    return "".join(chunks)


def runs(pages):
    """Group a page list into consecutive ranges."""
    out = []
    for p in pages:
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def render(path, pages, dpi, folder):
    """Render pages to PNG files and return them in the order requested."""
    files = []
    for p in pages:
        base = os.path.join(folder, "page-%04d" % p)
        run([tool("pdftoppm"), "-r", str(dpi), "-png", "-f", str(p), "-l", str(p), "-singlefile", path, base])
        files.append(base + ".png")
    return files


def cmd_info(a):
    path = src(a.file)
    d = info(path)
    sample = text_of(path, list(range(1, min(int(d["Pages"]), 3) + 1)))
    has_text = len(sample.strip()) > 40
    print("%s" % path)
    print("pages: %s   size: %s   page size: %s" % (d["Pages"], size(path), d.get("Page size", "?")))
    for key in ("Title", "Author", "Creator", "Producer", "CreationDate"):
        if d.get(key):
            print("%s: %s" % (key.lower(), d[key]))
    print("encrypted: %s" % d.get("Encrypted", "no"))
    print("text layer: %s" % ("yes" if has_text else "no. This looks like a scan: use `text --ocr` to read it or `ocr` to make it searchable."))


def cmd_text(a):
    path = src(a.file)
    total = int(info(path)["Pages"])
    pages = page_list(a.pages, total) if a.pages else list(range(1, total + 1))
    body = text_of(path, pages)
    used_ocr = False
    if a.ocr or len(body.strip()) < 20 * len(pages):
        used_ocr = True
        with tempfile.TemporaryDirectory() as tmp:
            parts = []
            for p, png in zip(pages, render(path, pages, 300, tmp)):
                parts.append("--- page %d ---\n%s" % (p, run([tool("tesseract"), png, "stdout"])))
            body = "\n".join(parts)
    if a.output:
        out = dest(a.output, a.overwrite)
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        print("Wrote %s  (%d characters from %d page(s)%s)" % (out, len(body), len(pages), ", read by OCR" if used_ocr else ""))
    else:
        if used_ocr:
            print("[No usable text layer, so this text was read by OCR and may contain recognition errors.]")
        print(body)


def cmd_merge(a):
    out = dest(a.output, a.overwrite)
    inputs = [src(x) for x in a.inputs]
    if len(inputs) < 2:
        raise Fail("Give at least two input files to merge.")
    run([tool("pdfunite")] + inputs + [out])
    print("Merged %d files into %s  (%s pages, %s)" % (len(inputs), out, info(out)["Pages"], size(out)))


def cmd_pages(a):
    path, out = src(a.file), dest(a.output, a.overwrite)
    pages = page_list(a.range, int(info(path)["Pages"]))
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, p in enumerate(pages):
            part = os.path.join(tmp, "p%05d.pdf" % i)
            run([tool("pdfseparate"), "-f", str(p), "-l", str(p), path, part])
            parts.append(part)
        if len(parts) == 1:
            shutil.copyfile(parts[0], out)
        else:
            run([tool("pdfunite")] + parts + [out])
    print("Wrote %s with %d page(s): %s  (%s)" % (out, len(pages), a.range, size(out)))


def cmd_split(a):
    path, folder = src(a.file), dest(a.outdir, a.overwrite, is_dir=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    run([tool("pdfseparate"), path, os.path.join(folder, stem + "-page-%03d.pdf")])
    print("Wrote %d single-page files to %s" % (len(glob.glob(os.path.join(folder, stem + "-page-*.pdf"))), folder))


def cmd_compress(a):
    path, out = src(a.file), dest(a.output, a.overwrite)
    run([tool("gs"), "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5",
         "-dPDFSETTINGS=/" + a.quality, "-sOutputFile=" + out, path])
    before, after = os.path.getsize(path), os.path.getsize(out)
    print("Wrote %s: %s -> %s (%.0f%% of the original)" % (out, size(path), size(out), 100.0 * after / before))
    if after >= before:
        print("The result is not smaller. This file is already compact; keep the original.")


def cmd_ocr(a):
    path, out = src(a.file), dest(a.output, a.overwrite)
    total = int(info(path)["Pages"])
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for png in render(path, list(range(1, total + 1)), 300, tmp):
            base = png[:-4]
            run([tool("tesseract"), png, base, "pdf"])
            parts.append(base + ".pdf")
        if len(parts) == 1:
            shutil.copyfile(parts[0], out)
        else:
            run([tool("pdfunite")] + parts + [out])
    print("Wrote searchable PDF %s  (%d pages, %s). Pages are images at 300 dpi with a hidden text layer."
          % (out, total, size(out)))


def cmd_images(a):
    path, folder = src(a.file), dest(a.outdir, a.overwrite, is_dir=True)
    total = int(info(path)["Pages"])
    pages = page_list(a.pages, total) if a.pages else list(range(1, total + 1))
    files = render(path, pages, a.dpi, folder)
    print("Wrote %d PNG file(s) at %d dpi to %s" % (len(files), a.dpi, folder))
    for f in files[:10]:
        print("  " + f)


def main():
    p = argparse.ArgumentParser(prog="pdf.py", description="Inspect, extract, merge, split, compress, and OCR PDF files.")
    sub = p.add_subparsers(dest="command")

    def add(name, fn, help_text):
        c = sub.add_parser(name, help=help_text)
        c.add_argument("--overwrite", action="store_true", help="replace existing output")
        c.set_defaults(fn=fn)
        return c

    c = add("info", cmd_info, "page count, size, metadata, and whether it has a text layer")
    c.add_argument("file")
    c = add("text", cmd_text, "extract text; falls back to OCR for scans")
    c.add_argument("file")
    c.add_argument("--pages", help="for example 1-3,7 or 5-end")
    c.add_argument("-o", "--output", help="write to this file instead of printing")
    c.add_argument("--ocr", action="store_true", help="force OCR even if a text layer exists")
    c = add("merge", cmd_merge, "join several PDFs into one")
    c.add_argument("output")
    c.add_argument("inputs", nargs="+")
    c = add("pages", cmd_pages, "keep only some pages, in the order given")
    c.add_argument("file")
    c.add_argument("range")
    c.add_argument("output")
    c = add("split", cmd_split, "one PDF per page")
    c.add_argument("file")
    c.add_argument("outdir")
    c = add("compress", cmd_compress, "make the file smaller")
    c.add_argument("file")
    c.add_argument("output")
    c.add_argument("--quality", choices=("screen", "ebook", "printer"), default="ebook")
    c = add("ocr", cmd_ocr, "make a scanned PDF searchable")
    c.add_argument("file")
    c.add_argument("output")
    c = add("images", cmd_images, "render pages to PNG")
    c.add_argument("file")
    c.add_argument("outdir")
    c.add_argument("--dpi", type=int, default=150)
    c.add_argument("--pages")

    a = p.parse_args()
    if not getattr(a, "fn", None):
        p.print_help()
        return 1
    try:
        a.fn(a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
