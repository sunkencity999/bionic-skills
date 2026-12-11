#!/usr/bin/env python3
"""A research notebook on disk: questions, sources, and findings that each cite a source.

  notebook.py new "the research question"      start a notebook and make it the current one
  notebook.py plan "sub-question" ...          add sub-questions (Q1, Q2, ...)
  notebook.py source URL --title "..." [--date YYYY-MM-DD] [--kind primary|secondary|vendor|forum]
  notebook.py note "one finding" --src S1,S2 [--q 2] [--conf high|medium|low]
  notebook.py status                           coverage per sub-question, and what is thin
  notebook.py dump                             everything, grouped by sub-question (write the report from this)
  notebook.py finalize report.md               check citations and write the Sources section
  notebook.py list | use SLUG

Notebooks live in ~/bionic-memory/research (override: BIONIC_MEMORY_DIR). Standard library only, Python 3.9+.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

MEM_DIR = os.path.expanduser(os.environ.get("BIONIC_MEMORY_DIR") or "~/bionic-memory")
ROOT = os.path.join(MEM_DIR, "research")
CURRENT = os.path.join(ROOT, ".current")
KINDS = ("primary", "secondary", "vendor", "forum")
OLD_DAYS = 365


class Fail(Exception):
    pass


def today():
    return dt.date.today().isoformat()


def folder(slug):
    return os.path.join(ROOT, slug)


def current_slug():
    try:
        with open(CURRENT, encoding="utf-8") as f:
            slug = f.read().strip()
    except FileNotFoundError:
        slug = ""
    if not slug or not os.path.isfile(os.path.join(folder(slug), "notebook.json")):
        raise Fail("No current notebook. Start one with: notebook.py new \"the research question\"")
    return slug


def load(slug=None):
    slug = slug or current_slug()
    with open(os.path.join(folder(slug), "notebook.json"), encoding="utf-8") as f:
        return json.load(f)


def save(nb):
    path = os.path.join(folder(nb["slug"]), "notebook.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(nb, f, indent=1)
    os.replace(tmp, path)


def one_line(words):
    text = re.sub(r"\s+", " ", " ".join(words) if isinstance(words, list) else words).strip()
    if not text:
        raise Fail("The text is empty.")
    return text


def norm_url(url):
    return re.sub(r"[#?].*$", "", url.strip()).rstrip("/").lower()


def cmd_new(a):
    question = one_line(a.question)
    slug_words = re.sub(r"[^a-z0-9]+", "-", question.lower()).strip("-").split("-")[:6]
    slug = "%s-%s" % (today(), "-".join(slug_words) or "research")
    n = 2
    base = slug
    while os.path.exists(folder(slug)):
        slug = "%s-%d" % (base, n)
        n += 1
    os.makedirs(folder(slug))
    save({"slug": slug, "question": question, "created": today(), "questions": [], "sources": [], "findings": []})
    with open(CURRENT, "w", encoding="utf-8") as f:
        f.write(slug)
    print("Notebook started: %s" % folder(slug))
    print("Write the report as: %s" % os.path.join(folder(slug), "report.md"))
    print("Next: add 3 to 6 sub-questions with `plan`.")


def cmd_plan(a):
    nb = load()
    for q in a.questions:
        nb["questions"].append(one_line(q))
    save(nb)
    for i, q in enumerate(nb["questions"], 1):
        print("Q%d  %s" % (i, q))


def cmd_source(a):
    nb = load()
    url = a.url.strip()
    if not re.match(r"^https?://", url):
        raise Fail("A source needs a full web address that starts with http:// or https://.")
    for s in nb["sources"]:
        if norm_url(s["url"]) == norm_url(url):
            print("Already recorded as %s: %s" % (s["id"], s["title"]))
            return
    if a.date and not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", a.date):
        raise Fail("Write the date as YYYY-MM-DD, YYYY-MM, or YYYY.")
    s = {"id": "S%d" % (len(nb["sources"]) + 1), "url": url, "title": one_line(a.title), "date": a.date or "",
         "kind": a.kind, "accessed": today()}
    nb["sources"].append(s)
    save(nb)
    print("%s recorded: %s%s" % (s["id"], s["title"], "" if s["date"] else "   (no publication date: add --date if the page shows one)"))


def cmd_note(a):
    nb = load()
    text = one_line(a.text)
    if len(text) > 500:
        raise Fail("Too long (%d characters, limit 500). One finding is one claim: split it." % len(text))
    known = {s["id"] for s in nb["sources"]}
    ids = [x.strip().upper() for x in a.src.split(",") if x.strip()]
    bad = [x for x in ids if x not in known]
    if not ids or bad:
        raise Fail("Every finding must cite a recorded source. Unknown: %s. Record the page with `source` first, "
                   "then use its id." % (", ".join(bad) or "none given"))
    if a.q and not 1 <= a.q <= len(nb["questions"]):
        raise Fail("There is no Q%d. Run `status` to see the sub-questions." % a.q)
    f = {"id": "F%d" % (len(nb["findings"]) + 1), "text": text, "src": ids, "q": a.q or 0, "conf": a.conf}
    nb["findings"].append(f)
    save(nb)
    print("%s saved under %s, citing %s." % (f["id"], ("Q%d" % f["q"]) if f["q"] else "general", ", ".join(ids)))


def old(s):
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", s.get("date") or "")
    if not m:
        return False
    d = dt.date(int(m.group(1)), int(m.group(2) or 12), int(m.group(3) or 28))
    return (dt.date.today() - d).days > OLD_DAYS


def cmd_status(a):
    nb = load()
    print("Research question: %s" % nb["question"])
    print("Sources: %d   Findings: %d" % (len(nb["sources"]), len(nb["findings"])))
    thin = []
    for i, q in enumerate(nb["questions"], 1):
        fs = [f for f in nb["findings"] if f["q"] == i]
        srcs = {x for f in fs for x in f["src"]}
        flag = ""
        if len(fs) < 2 or len(srcs) < 2:
            flag = "   <- THIN: needs at least 2 findings from 2 different sources"
            thin.append(i)
        print("Q%d  %s\n     %d finding(s) from %d source(s)%s" % (i, q, len(fs), len(srcs), flag))
    general = [f for f in nb["findings"] if not f["q"]]
    if general:
        print("General: %d finding(s) not tied to a sub-question" % len(general))
    cited = {x for f in nb["findings"] for x in f["src"]}
    unused = [s["id"] for s in nb["sources"] if s["id"] not in cited]
    if unused:
        print("Sources with no finding yet: %s" % ", ".join(unused))
    kinds = {}
    for s in nb["sources"]:
        kinds[s["kind"]] = kinds.get(s["kind"], 0) + 1
    if kinds:
        print("Source mix: " + ", ".join("%d %s" % (n, k) for k, n in sorted(kinds.items())))
    stale = [s["id"] for s in nb["sources"] if old(s)]
    if stale:
        print("Older than a year: %s. Check that these still hold." % ", ".join(stale))
    if not nb["questions"]:
        print("No sub-questions yet. Add them with `plan`.")
    elif thin:
        print("Next: research %s." % ", ".join("Q%d" % i for i in thin))
    else:
        print("Coverage is adequate. Next: `dump`, then write the report.")


def source_line(s):
    date = s["date"] or "undated"
    return "[%s] %s. %s. %s (accessed %s)" % (s["id"], s["title"], date, s["url"], s["accessed"])


def cmd_dump(a):
    nb = load()
    out = ["# Notes: %s" % nb["question"], ""]
    groups = [(i, q) for i, q in enumerate(nb["questions"], 1)] + [(0, "General findings")]
    for i, q in groups:
        fs = [f for f in nb["findings"] if f["q"] == i]
        if not fs and i == 0:
            continue
        out.append("## %s%s" % (("Q%d. " % i) if i else "", q))
        out += ["- %s [%s] (confidence: %s)" % (f["text"], "][".join(f["src"]), f["conf"]) for f in fs] or ["- (no findings)"]
        out.append("")
    out.append("## Sources")
    out += ["- %s%s%s" % (source_line(s), "  kind: " + s["kind"], "  OLD" if old(s) else "") for s in nb["sources"]]
    text = "\n".join(out) + "\n"
    path = os.path.join(folder(nb["slug"]), "notes.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print("(Also saved to %s)" % path)


def cmd_finalize(a):
    nb = load()
    path = os.path.abspath(os.path.expanduser(a.report))
    if not os.path.isfile(path):
        raise Fail("Report not found: %s" % path)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    body = re.split(r"(?m)^#{1,3}\s+Sources\s*$", text)[0].rstrip()
    cited = []
    for group in re.findall(r"\[(S\d+(?:\s*,\s*S\d+)*)\]", body):
        for sid in re.split(r"\s*,\s*", group):
            if sid not in cited:
                cited.append(sid)
    known = {s["id"]: s for s in nb["sources"]}
    unknown = [x for x in cited if x not in known]
    if unknown:
        raise Fail("The report cites sources that are not in the notebook: %s. Fix or remove those citations, "
                   "then run finalize again. Nothing was changed." % ", ".join(unknown))
    if not cited:
        raise Fail("The report has no citations. Mark each claim with the id of its source, like [S3].")
    bare = []
    for para in re.split(r"\n\s*\n", body):
        p = para.strip()
        if len(p) > 240 and not p.startswith(("#", "|", "```", ">", "---")) and not re.search(r"\[S\d+", p):
            bare.append(p[:70].replace("\n", " "))
    ordered = sorted(cited, key=lambda x: int(x[1:]))
    section = "\n\n## Sources\n\n" + "\n".join("- " + source_line(known[x]) for x in ordered) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(body + section)
    print("Finalized %s: %d source(s) cited, Sources section written." % (path, len(ordered)))
    unused = [s["id"] for s in nb["sources"] if s["id"] not in cited]
    if unused:
        print("Recorded but not cited (fine if they added nothing): %s" % ", ".join(unused))
    if bare:
        print("Paragraphs with no citation. Add one, or make clear it is your own analysis:")
        for b in bare[:8]:
            print("  \"%s...\"" % b)


def cmd_list(a):
    try:
        slugs = sorted(d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d, "notebook.json")))
    except FileNotFoundError:
        slugs = []
    if not slugs:
        print("No notebooks yet.")
        return
    try:
        cur = current_slug()
    except Fail:
        cur = ""
    for slug in slugs:
        nb = load(slug)
        print("%s %s  (%d sources, %d findings)  %s" % ("*" if slug == cur else " ", slug, len(nb["sources"]),
                                                       len(nb["findings"]), nb["question"][:70]))


def cmd_use(a):
    matches = [d for d in (os.listdir(ROOT) if os.path.isdir(ROOT) else []) if a.slug in d
               and os.path.isfile(os.path.join(ROOT, d, "notebook.json"))]
    if len(matches) != 1:
        raise Fail("No single notebook matches '%s'. Run `list` to see them." % a.slug)
    with open(CURRENT, "w", encoding="utf-8") as f:
        f.write(matches[0])
    print("Current notebook: %s" % folder(matches[0]))


def main():
    p = argparse.ArgumentParser(prog="notebook.py", description="Research notebook: questions, sources, cited findings.")
    sub = p.add_subparsers(dest="command")
    c = sub.add_parser("new", help="start a notebook")
    c.add_argument("question", nargs="+")
    c.set_defaults(fn=cmd_new)
    c = sub.add_parser("plan", help="add sub-questions")
    c.add_argument("questions", nargs="+")
    c.set_defaults(fn=cmd_plan)
    c = sub.add_parser("source", help="record a source")
    c.add_argument("url")
    c.add_argument("--title", required=True)
    c.add_argument("--date", default="")
    c.add_argument("--kind", choices=KINDS, default="secondary")
    c.set_defaults(fn=cmd_source)
    c = sub.add_parser("note", help="record one finding that cites a source")
    c.add_argument("text", nargs="+")
    c.add_argument("--src", required=True, help="source ids, for example S1,S3")
    c.add_argument("--q", type=int, default=0, help="sub-question number")
    c.add_argument("--conf", choices=("high", "medium", "low"), default="medium")
    c.set_defaults(fn=cmd_note)
    sub.add_parser("status", help="coverage per sub-question").set_defaults(fn=cmd_status)
    sub.add_parser("dump", help="print all findings and sources").set_defaults(fn=cmd_dump)
    c = sub.add_parser("finalize", help="check citations and write the Sources section")
    c.add_argument("report")
    c.set_defaults(fn=cmd_finalize)
    sub.add_parser("list", help="list notebooks").set_defaults(fn=cmd_list)
    c = sub.add_parser("use", help="switch the current notebook")
    c.add_argument("slug")
    c.set_defaults(fn=cmd_use)
    a = p.parse_args()
    if not getattr(a, "fn", None):
        p.print_help()
        return 1
    try:
        os.makedirs(ROOT, exist_ok=True)
        a.fn(a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
