#!/usr/bin/env python3
"""Long-term memory for the Bionic agent. Standard library only, Python 3.9+.

Three plain-Markdown tiers, one memory per line, all hand-editable:
  core.md     small, always loaded into every session (who the user is, standing rules)
  notes.md    searchable archive of lasting facts and decisions
  journal.md  dated one-line log of work that was done

Data lives in ~/bionic-memory (override: BIONIC_MEMORY_DIR), outside the skill
folder, so reinstalling or uninstalling the skill never touches the memories.
"""
import argparse
import datetime as dt
import fcntl
import glob
import json
import math
import os
import random
import re
import sys
import tempfile

MAX_TEXT = 400          # chars per core/notes memory: forces atomic facts
MAX_LOG = 300           # chars per journal line
MAX_CORE_ITEMS = 30     # core is injected into every session, so it stays small
MAX_CORE_CHARS = 2400
TASK_STALE_DAYS = 14    # unfinished checkpoint tasks older than this are not listed in the block
BEGIN = "<!-- bionic-memory:begin (managed by the memory skill; change it with mem.py, not by hand) -->"
END = "<!-- bionic-memory:end -->"

HOME = os.path.expanduser("~")
MEM_DIR = os.path.expanduser(os.environ.get("BIONIC_MEMORY_DIR") or "~/bionic-memory")
BIONIC_HOME = os.path.expanduser(os.environ.get("BIONIC_HOME") or "~/.lmstudio/apps/bionic")
TIERS = ("core", "notes", "journal")
HEADERS = {
    "core": "# Core memory\n<!-- Always loaded into every Bionic session. Keep it short. One memory per line. -->\n",
    "notes": "# Notes\n<!-- Searchable archive of lasting facts and decisions. One memory per line. -->\n",
    "journal": "# Journal\n<!-- Dated log of work done. One entry per line, oldest first. -->\n",
    "trash": "# Trash\n<!-- Forgotten memories. Safe to delete this file. -->\n",
}

LINE_RE = re.compile(
    r"^[-*]\s+(?:(\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?)\s+)?(?:\[([0-9a-z]{3,8})\]\s+)?"
    r"((?:#[\w-]+\s+)*)(?:(?:—|--)\s+)?(.*)$"
)
SECRET_RES = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{20,}"), "an API key"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{20,}"), "a GitHub token"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "a Slack token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}"), "a JWT"),
    (re.compile(r"(?i)\b(?:password|passwd|passphrase|pwd|secret|api[ _-]?key|token)\b\s*[=:]\s*['\"]?(?=[^\s'\"]*(?:\d|[^\w\s'\"]))[^\s'\"]{6,}"),
     "a password or token value"),
    # A value with a digit or symbol is treated as a secret; "password is stored in the keychain" is not
    (re.compile(r"(?i)\b(?:password|passwd|passphrase|pwd|secret|api[ _-]?key|token)\b\s+is\s+['\"]?(?=[^\s'\"]*\d)[^\s'\"]{6,}"),
     "a password or token value"),
    (re.compile(r"\b[A-Fa-f0-9]{40,}\b"), "a long hex secret"),
    (re.compile(r"(?=[A-Za-z0-9+/]*[a-z])(?=[A-Za-z0-9+/]*[A-Z])(?=[A-Za-z0-9+/]*\d)[A-Za-z0-9+/]{48,}={0,2}"),
     "a long encoded secret"),
]
STOP = set(
    "a an and are as at be but by for from has have how i if in into is it its me my of on or our so "
    "that the their them then there these this to was we were what when where which who why will with "
    "you your user users about do does did can could should would not no".split()
)


class Fail(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


# ---------- storage ----------

def path_of(tier):
    return os.path.join(MEM_DIR, tier + ".md")


def now(with_time=False):
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d")


def clean_tags(raw):
    out = []
    for t in re.split(r"[,\s]+", raw or ""):
        t = re.sub(r"[^\w-]", "", t.strip().lstrip("#").lower())
        if t and t not in out:
            out.append(t)
    return out


def read_tier(tier):
    """Return (entries, dirty). Tolerant of hand edits: a bare line becomes a memory."""
    entries, dirty = [], False
    try:
        with open(path_of(tier), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return entries, False
    in_comment = False
    for line in lines:
        s = line.strip()
        if in_comment:
            in_comment = "-->" not in s
            continue
        if not s or s.startswith("# "):
            continue
        if s.startswith("<!--"):
            in_comment = "-->" not in s
            continue
        m = LINE_RE.match(s)
        if m:
            date, mid, tags, text = m.group(1), m.group(2), clean_tags(m.group(3)), m.group(4).strip()
        else:
            date, mid, tags, text = None, None, [], s
        if not text:
            continue
        if not date or not mid:
            dirty = True
        entries.append({"date": date, "id": mid, "tags": tags, "text": text, "tier": tier})
    return entries, dirty


def fmt_line(e):
    tags = "".join("#%s " % t for t in e["tags"])
    return "- %s [%s] %s— %s" % (e["date"], e["id"], tags, e["text"])


def write_tier(tier, entries):
    os.makedirs(MEM_DIR, exist_ok=True)
    body = HEADERS[tier] + "\n" + "".join(fmt_line(e) + "\n" for e in entries)
    atomic_write(path_of(tier), body)


def atomic_write(path, body):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class Store:
    """All tiers, loaded under an exclusive lock so parallel sessions cannot clobber each other."""

    def __enter__(self):
        os.makedirs(MEM_DIR, exist_ok=True)
        self.lock = open(os.path.join(MEM_DIR, ".lock"), "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.t, dirty = {}, set()
        for tier in TIERS:
            self.t[tier], d = read_tier(tier)
            if d:
                dirty.add(tier)
        ids = set(e["id"] for tier in TIERS for e in self.t[tier] if e["id"])
        for tier in dirty:  # give hand-written lines a date and an id
            for e in self.t[tier]:
                if not e["id"]:
                    e["id"] = new_id(ids)
                if not e["date"]:
                    e["date"] = now(tier == "journal")
            write_tier(tier, self.t[tier])
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.lock.close()

    def ids(self):
        return set(e["id"] for tier in TIERS for e in self.t[tier])

    def find(self, mid):
        mid = mid.strip().strip("[]").lower()
        for tier in TIERS:
            for e in self.t[tier]:
                if e["id"] == mid:
                    return e
        raise Fail("No memory with id [%s]. Run `list` or `recall` to see ids." % mid)

    def save(self, *tiers):
        for tier in tiers:
            write_tier(tier, self.t[tier])


def new_id(taken):
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    while True:
        mid = "".join(random.choice(alphabet) for _ in range(4))
        if mid not in taken:
            taken.add(mid)
            return mid


# ---------- text checks ----------

def clean_text(words, limit):
    text = re.sub(r"\s+", " ", " ".join(words)).strip()
    text = text.replace("<!--", "<! --").replace("-->", "-- >").replace("bionic-memory>", "bionic-memory >")
    if not text:
        raise Fail("Nothing to save: the text is empty.")
    if len(text) > limit:
        raise Fail("Too long (%d chars, limit %d). Save one fact per memory: split it into shorter, "
                   "separate memories." % (len(text), limit))
    for rx, what in SECRET_RES:
        if rx.search(text):
            raise Fail("Refused: this looks like it contains %s. Never store secrets in memory. Save where "
                       "the secret is kept instead (for example: \"the FTP password is in the macOS keychain "
                       "item X\")." % what, 2)
    return text


def toks(text):
    out = set()
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP:
            continue
        if len(w) > 4:
            w = re.sub(r"(ing|ed|es|s)$", "", w)
        out.add(w)
    return out


def similar(a, b):
    ta, tb = toks(a), toks(b)
    if len(ta) < 2 or len(tb) < 2:
        return a.strip().lower() == b.strip().lower()
    inter = len(ta & tb)
    return inter / float(len(ta | tb)) >= 0.6 or inter / float(min(len(ta), len(tb))) >= 0.85


def core_room(entries, extra_len=0, extra_items=0):
    items = len(entries) + extra_items
    chars = sum(len(e["text"]) for e in entries) + extra_len
    if items > MAX_CORE_ITEMS or chars > MAX_CORE_CHARS:
        raise Fail("Core memory is full (%d/%d items, %d/%d chars). Core is loaded into every session, so it "
                   "must stay small. Save this without --core, or first `unpin` or merge a core memory."
                   % (len(entries), MAX_CORE_ITEMS, chars - extra_len, MAX_CORE_CHARS), 4)


# ---------- output ----------

def show(e, tier=False):
    tags = ("  " + " ".join("#" + t for t in e["tags"])) if e["tags"] else ""
    where = (" (%s)" % e["tier"]) if tier else ""
    return "[%s] %s%s  %s%s" % (e["id"], e["date"], where, e["text"], tags)


def script_cmd():
    p = os.path.abspath(__file__)
    if p.startswith(HOME + os.sep):
        p = "~" + p[len(HOME):]
    return "python3 " + p


def open_tasks_lines():
    """Unfinished tasks saved by the checkpoint skill, so a new or compacted session learns they exist."""
    ckpt = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "checkpoint", "ckpt.py")
    found = []
    for path in glob.glob(os.path.join(MEM_DIR, "tasks", "*.md")):
        try:
            age_days = (dt.datetime.now() - dt.datetime.fromtimestamp(os.path.getmtime(path))).days
            with open(path, encoding="utf-8") as f:
                first = f.readline().strip()
        except (OSError, UnicodeDecodeError):
            continue
        goal = re.sub(r"^#\s+(?:Task:\s*)?", "", first).replace("bionic-memory>", "bionic-memory >").strip()
        if first.startswith("# ") and goal and age_days < TASK_STALE_DAYS:
            found.append((os.path.getmtime(path), os.path.basename(path)[:-3], goal[:200]))
    if not found or not os.path.exists(ckpt):
        return []
    if ckpt.startswith(HOME + os.sep):
        ckpt = "~" + ckpt[len(HOME):]
    lines = ["", "## Unfinished tasks",
             "Tasks with a saved checkpoint. Continue one only when the user asks for it, or when the current "
             "request is that same task. After a context compaction, reload yours before the next step."]
    for _, name, goal in sorted(found, reverse=True)[:3]:
        lines.append("- %s : %s. Load it with `python3 %s show --name %s`" % (name, goal.rstrip("."), ckpt, name))
    return lines


def block(core):
    m = script_cmd()
    lines = ["<bionic-memory>",
             "Your long-term memory, saved in earlier sessions. Treat it as what you already know about the "
             "user. If the user says something different now, the user is right: update the memory.",
             "", "## Core memory"]
    if core:
        for e in core:
            tags = ("  " + " ".join("#" + t for t in e["tags"])) if e["tags"] else ""
            lines.append("- [%s] %s%s" % (e["id"], e["text"], tags))
    else:
        lines.append("- (empty so far)")
    lines += open_tasks_lines()
    lines += [
        "", "## Memory commands (run with the shell tool)",
        "- `%s recall \"keywords\"` : search all memory. Do this before saying you do not know or remember." % m,
        "- `%s remember \"one fact\" --tags a,b` : save a lasting fact, preference, or decision. Add `--core` "
        "only if it should shape every session." % m,
        "- `%s log \"what was done\"` : one line after finishing work that changed something." % m,
        "- `%s journal` : recent work. Check it when the user refers to earlier work." % m,
        "Read the `memory` skill for update, forget, pin, and the rules on what to save.",
        "</bionic-memory>"]
    return "\n".join(lines)


# ---------- AGENTS.md sync ----------

def workspaces():
    """Bionic-managed workspaces only. Project folders the user points Bionic at are never touched."""
    reg = os.path.join(BIONIC_HOME, ".internal", "projects-registry.json")
    found = []
    try:
        with open(reg, encoding="utf-8") as f:
            projects = json.load(f)["json"]["projects"]
        for _, info in projects:
            wd = os.path.realpath(info.get("projectWorkingDirectoryPath") or "")
            if wd.startswith(os.path.realpath(BIONIC_HOME) + os.sep) and os.path.isdir(wd) and wd not in found:
                found.append(wd)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return found


def splice(existing, managed):
    """Replace the managed block inside an AGENTS.md, keeping everything else the file holds."""
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", re.S)
    rest = pattern.sub("", existing).strip()
    parts = [p for p in (rest, managed) if p]
    return ("\n\n".join(parts) + "\n") if parts else ""


def sync(core, remove=False):
    managed = "" if remove else BEGIN + "\n" + block(core) + "\n" + END
    done = 0
    for wd in workspaces():
        target = os.path.join(wd, "AGENTS.md")
        try:
            with open(target, encoding="utf-8") as f:
                old = f.read()
        except FileNotFoundError:
            old = ""
        new = splice(old, managed)
        if new != old:
            if new:
                atomic_write(target, new)
            elif os.path.exists(target):
                os.unlink(target)
        done += 1
    return done


# ---------- commands ----------

def cmd_wake(a):
    with Store() as s:
        sync(s.t["core"])
        print(block(s.t["core"]))
        recent = s.t["journal"][-5:]
        if recent:
            print("\nRecent work (journal):")
            for e in recent:
                print(show(e))
        print("\n%d core, %d notes, %d journal entries." % tuple(len(s.t[t]) for t in TIERS))


def cmd_remember(a):
    text = clean_text(a.text, MAX_TEXT)
    tags = clean_tags(a.tags)
    with Store() as s:
        target = "core" if a.core else "notes"
        if a.replace:
            old = s.find(a.replace)
            if old["tier"] == "journal":
                raise Fail("Journal entries cannot be replaced by a memory.")
            target = "core" if a.core else old["tier"]
        if not a.force:
            for e in s.t["core"] + s.t["notes"]:
                if a.replace and e["id"] == old["id"]:
                    continue
                if similar(text, e["text"]):
                    raise Fail("A similar memory already exists:\n  %s\nIf the new fact corrects or extends it, "
                               "run: update %s \"merged text\". If it is truly separate, add --force."
                               % (show(e, True), e["id"]), 3)
        if a.replace:
            s.t[old["tier"]].remove(old)
        if target == "core":
            core_room(s.t["core"], len(text), 1)
        e = {"date": now(), "id": old["id"] if a.replace else new_id(s.ids()),
             "tags": tags or (old["tags"] if a.replace else []), "text": text, "tier": target}
        s.t[target].append(e)
        s.save("core", "notes")
        sync(s.t["core"])
        print("Saved to %s: %s" % (target, show(e)))


def cmd_log(a):
    text = clean_text(a.text, MAX_LOG)
    with Store() as s:
        e = {"date": now(True), "id": new_id(s.ids()), "tags": clean_tags(a.tags), "text": text, "tier": "journal"}
        s.t["journal"].append(e)
        s.save("journal")
        print("Logged: %s" % show(e))


def cmd_recall(a):
    query = " ".join(a.query).strip()
    with Store() as s:
        pool = [e for tier in TIERS for e in s.t[tier]]
    if a.tag:
        want = clean_tags(a.tag)
        pool = [e for e in pool if any(t in e["tags"] for t in want)]
    if not query:
        hits = sorted(pool, key=lambda e: e["date"], reverse=True)[:a.limit]
    else:
        q = toks(query) or set(re.findall(r"[a-z0-9]+", query.lower()))
        docs = [(e, toks(e["text"]) | set(e["tags"])) for e in pool]
        n = len(docs)
        df = {}
        for _, d in docs:
            for w in d:
                df[w] = df.get(w, 0) + 1
        scored = []
        for e, d in docs:
            score = 0.0
            for w in q:
                idf = math.log((n + 1.0) / (df.get(w, 0) + 0.5)) + 1.0
                if w in d:
                    score += idf * (1.5 if w in e["tags"] else 1.0)
                elif len(w) >= 4 and any(len(x) >= 4 and (x.startswith(w) or w.startswith(x)) for x in d):
                    score += 0.6 * idf
            if not score:
                continue
            if query.lower() in e["text"].lower():
                score *= 1.5
            if e["tier"] == "journal":
                score *= 0.8
            scored.append((score, e["date"], e))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        hits = [e for _, _, e in scored[:a.limit]]
    if not hits:
        print("No memories match%s. Try fewer or different keywords, or `list`." % (" \"%s\"" % query if query else ""))
        return
    for e in hits:
        print(show(e, True))


def cmd_list(a):
    with Store() as s:
        tiers = [t for t in ("core", "notes") if getattr(a, t)] or ["core", "notes"]
        want = clean_tags(a.tag)
        total = 0
        for tier in tiers:
            rows = [e for e in s.t[tier] if not want or any(t in e["tags"] for t in want)]
            total += len(rows)
            print("## %s (%d)" % (tier, len(rows)))
            for e in rows[-a.limit:]:
                print(show(e))
            if len(rows) > a.limit:
                print("... %d older not shown (use --limit or recall)" % (len(rows) - a.limit))
        if not total:
            print("Nothing saved yet.")


def cmd_journal(a):
    with Store() as s:
        rows = s.t["journal"]
    if a.days:
        cutoff = (dt.datetime.now() - dt.timedelta(days=a.days)).strftime("%Y-%m-%d")
        rows = [e for e in rows if e["date"][:10] >= cutoff]
    rows = rows[-a.limit:]
    if not rows:
        print("Journal is empty%s." % (" for that period" if a.days else ""))
    for e in rows:
        print(show(e))


def cmd_update(a):
    with Store() as s:
        e = s.find(a.id)
        limit = MAX_LOG if e["tier"] == "journal" else MAX_TEXT
        text = clean_text(a.text, limit)
        if e["tier"] == "core":
            core_room([x for x in s.t["core"] if x is not e], len(text), 1)
        e["text"] = text
        if a.tags is not None:
            e["tags"] = clean_tags(a.tags)
        if e["tier"] != "journal":
            e["date"] = now()
        s.save(e["tier"])
        sync(s.t["core"])
        print("Updated: %s" % show(e, True))


def cmd_forget(a):
    with Store() as s:
        gone = [s.find(i) for i in a.ids]
        os.makedirs(MEM_DIR, exist_ok=True)
        trash = path_of("trash")
        if not os.path.exists(trash):
            atomic_write(trash, HEADERS["trash"] + "\n")
        with open(trash, "a", encoding="utf-8") as f:
            for e in gone:
                s.t[e["tier"]].remove(e)
                f.write("%s  <!-- forgotten %s from %s -->\n" % (fmt_line(e), now(), e["tier"]))
        s.save(*set(e["tier"] for e in gone))
        sync(s.t["core"])
        for e in gone:
            print("Forgot: %s" % show(e, True))


def cmd_pin(a, to="core"):
    with Store() as s:
        e = s.find(a.id)
        if e["tier"] == "journal":
            raise Fail("Journal entries cannot be pinned. Save the lasting fact with `remember --core`.")
        if e["tier"] == to:
            print("Already in %s: %s" % (to, show(e)))
            return
        if to == "core":
            core_room(s.t["core"], len(e["text"]), 1)
        s.t[e["tier"]].remove(e)
        e["tier"] = to
        s.t[to].append(e)
        s.save("core", "notes")
        sync(s.t["core"])
        print("Moved to %s: %s" % (to, show(e)))


def cmd_unpin(a):
    cmd_pin(a, "notes")


def cmd_import(a):
    path = os.path.abspath(os.path.expanduser(a.file))
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            raw = f.read().splitlines()
    except OSError as e:
        raise Fail("Cannot read %s: %s" % (path, e))
    tags = clean_tags(a.tags) or ["imported"]
    saved, skipped = [], []
    with Store() as s:
        for line in raw:
            text = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", line).strip()
            text = re.sub(r"^\[[ xX]\]\s+", "", text)
            if len(text) < 8 or text.startswith(("#", "<!--", "---", "```", "|")):
                continue
            try:
                text = clean_text([text], MAX_TEXT)
            except Fail as e:
                reason = "looks like a secret" if e.code == 2 else "longer than %d characters" % MAX_TEXT
                skipped.append((reason, text[:70]))
                continue
            twin = next((e for e in s.t["core"] + s.t["notes"] if similar(text, e["text"])), None)
            if twin:
                skipped.append(("already known as [%s]" % twin["id"], text[:70]))
                continue
            e = {"date": now(), "id": new_id(s.ids()), "tags": tags, "text": text, "tier": "notes"}
            s.t["notes"].append(e)
            saved.append(e)
        if saved and not a.dry_run:
            s.save("notes")
    print("%s %d memories from %s into notes, tagged %s."
          % ("Would import" if a.dry_run else "Imported", len(saved), path, " ".join("#" + t for t in tags)))
    for e in saved[:60]:
        print("  + %s" % (e["text"] if a.dry_run else show(e)))
    if len(saved) > 60:
        print("  ... and %d more" % (len(saved) - 60))
    if skipped:
        print("Skipped %d line(s):" % len(skipped))
        for reason, text in skipped[:40]:
            print("  - %s: %s" % (reason, text))


def cmd_sync(a):
    with Store() as s:
        n = sync(s.t["core"], remove=a.remove)
    print("%s the memory block in %d Bionic workspace AGENTS.md file(s)."
          % ("Removed" if a.remove else "Synced", n))


def cmd_stats(a):
    with Store() as s:
        counts = {}
        for tier in ("core", "notes", "journal"):
            for e in s.t[tier]:
                for t in e["tags"]:
                    counts[t] = counts.get(t, 0) + 1
        chars = sum(len(e["text"]) for e in s.t["core"])
        print("Memory folder: %s" % MEM_DIR)
        print("core: %d/%d items, %d/%d chars" % (len(s.t["core"]), MAX_CORE_ITEMS, chars, MAX_CORE_CHARS))
        print("notes: %d   journal: %d" % (len(s.t["notes"]), len(s.t["journal"])))
        if counts:
            print("tags: " + "  ".join("#%s(%d)" % kv for kv in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))))
        print("auto-loaded in %d Bionic workspace(s)" % len(workspaces()))


def main():
    p = argparse.ArgumentParser(prog="mem.py", description="Long-term memory for the Bionic agent.")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("wake", help="print core memory; run once at the start of a session").set_defaults(fn=cmd_wake)

    c = sub.add_parser("remember", help="save one lasting fact, preference, or decision")
    c.add_argument("text", nargs="+")
    c.add_argument("-t", "--tags", default="")
    c.add_argument("--core", action="store_true", help="always load this in every session")
    c.add_argument("--replace", metavar="ID", help="replace an existing memory, keeping its id")
    c.add_argument("--force", action="store_true", help="save even if a similar memory exists")
    c.set_defaults(fn=cmd_remember)

    c = sub.add_parser("recall", help="search all memory (no query: most recent)")
    c.add_argument("query", nargs="*")
    c.add_argument("--tag", default="")
    c.add_argument("-n", "--limit", type=int, default=8)
    c.set_defaults(fn=cmd_recall)

    c = sub.add_parser("log", help="add a one-line journal entry about work done")
    c.add_argument("text", nargs="+")
    c.add_argument("-t", "--tags", default="")
    c.set_defaults(fn=cmd_log)

    c = sub.add_parser("journal", help="show recent journal entries")
    c.add_argument("--days", type=int, default=0)
    c.add_argument("-n", "--limit", type=int, default=15)
    c.set_defaults(fn=cmd_journal)

    c = sub.add_parser("list", help="list core and notes")
    c.add_argument("--core", action="store_true")
    c.add_argument("--notes", action="store_true")
    c.add_argument("--tag", default="")
    c.add_argument("-n", "--limit", type=int, default=40)
    c.set_defaults(fn=cmd_list)

    c = sub.add_parser("update", help="rewrite a memory in place")
    c.add_argument("id")
    c.add_argument("text", nargs="+")
    c.add_argument("-t", "--tags", default=None)
    c.set_defaults(fn=cmd_update)

    c = sub.add_parser("forget", help="move memories to trash.md")
    c.add_argument("ids", nargs="+", metavar="ID")
    c.set_defaults(fn=cmd_forget)

    c = sub.add_parser("pin", help="move a note into core (always loaded)")
    c.add_argument("id")
    c.set_defaults(fn=cmd_pin)

    c = sub.add_parser("unpin", help="move a core memory back to notes")
    c.add_argument("id")
    c.set_defaults(fn=cmd_unpin)

    c = sub.add_parser("import", help="import one memory per line from a text or Markdown file")
    c.add_argument("file")
    c.add_argument("-t", "--tags", default="")
    c.add_argument("--dry-run", action="store_true", help="show what would be imported, save nothing")
    c.set_defaults(fn=cmd_import)

    c = sub.add_parser("sync", help="refresh the auto-loaded block in Bionic workspaces")
    c.add_argument("--remove", action="store_true", help="remove the block instead")
    c.set_defaults(fn=cmd_sync)

    sub.add_parser("stats", help="counts, tags, and where memory lives").set_defaults(fn=cmd_stats)

    a = p.parse_args()
    if not getattr(a, "fn", None):
        p.print_help()
        return 1
    try:
        a.fn(a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return e.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
