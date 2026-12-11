#!/usr/bin/env python3
"""Task checkpoints for the Bionic agent. Standard library only, Python 3.9+.

Bionic compacts a session's context on its own when it fills up: older messages
are replaced by a generated summary. This tool keeps the exact state of a long
task in a small Markdown file on disk, so the agent can reload it after a
compaction or in a new session instead of trusting the summary.

One file per task in ~/bionic-memory/tasks (override: BIONIC_MEMORY_DIR).
Closed tasks move to tasks/done. Files are plain Markdown and hand-editable.
"""
import argparse
import datetime as dt
import fcntl
import glob
import os
import re
import subprocess
import sys
import tempfile

MAX_ITEM = 300       # chars per saved line: a checkpoint is re-read often, so it stays small
MAX_GOAL = 240
MAX_ITEMS = {"rules": 25, "decisions": 30, "facts": 40, "next": 20}
SHOW_DONE = 12       # finished steps shown by default
STALE_DAYS = 14      # an open task untouched this long is no longer offered as the current one

HOME = os.path.expanduser("~")
MEM_DIR = os.path.expanduser(os.environ.get("BIONIC_MEMORY_DIR") or "~/bionic-memory")
TASK_DIR = os.path.join(MEM_DIR, "tasks")
DONE_DIR = os.path.join(TASK_DIR, "done")

SECTIONS = [("rules", "Rules from the user"), ("decisions", "Decisions"), ("facts", "Facts"),
            ("done", "Done"), ("next", "Next")]
TITLES = dict(SECTIONS)
BY_TITLE = dict((t.lower(), k) for k, t in SECTIONS)
NOTE = "<!-- Checkpoint kept by the checkpoint skill. One item per line. Safe to edit by hand. -->"

# Checksums and commit ids are exactly what a checkpoint is for, so long hex strings are allowed here.
SECRET_RES = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{20,}"), "an API key"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{20,}"), "a GitHub token"),
    (re.compile(r"\bhf_[A-Za-z0-9]{30,}"), "a Hugging Face token"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "a Slack token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}"), "a JWT"),
    (re.compile(r"(?i)\b(?:password|passwd|passphrase|pwd|secret|api[ _-]?key|token)\b\s*[=:]\s*['\"]?(?=[^\s'\"]*(?:\d|[^\w\s'\"]))[^\s'\"]{6,}"),
     "a password or token value"),
    (re.compile(r"(?i)\b(?:password|passwd|passphrase|pwd|secret|api[ _-]?key|token)\b\s+is\s+['\"]?(?=[^\s'\"]*\d)[^\s'\"]{6,}"),
     "a password or token value"),
]
STOP = set("a an and are as at be by for from in into is it its my of on or the this to with all "
           "that then them these those was were will".split())


class Fail(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


# ---------- helpers ----------

def now():
    return dt.datetime.now().replace(microsecond=0)


def stamp(t=None):
    return (t or now()).strftime("%Y-%m-%d %H:%M")


def parse_stamp(s):
    try:
        return dt.datetime.strptime(s.strip(), "%Y-%m-%d %H:%M")
    except (ValueError, AttributeError):
        return None


def script_cmd():
    p = os.path.abspath(__file__)
    if p.startswith(HOME + os.sep):
        p = "~" + p[len(HOME):]
    return "python3 " + p


def clean(words, limit=MAX_ITEM, what="item"):
    text = re.sub(r"\s+", " ", " ".join(words) if isinstance(words, (list, tuple)) else words).strip()
    text = text.replace("<!--", "<! --").replace("-->", "-- >")
    if not text:
        raise Fail("Nothing to save: the text is empty.")
    if len(text) > limit:
        raise Fail("Too long (%d characters, limit %d). Save one short %s per command. Put long material in "
                   "a file and save the file's path instead." % (len(text), limit, what))
    for rx, kind in SECRET_RES:
        if rx.search(text):
            raise Fail("Refused: this looks like it contains %s. Never store secrets in a checkpoint. Save "
                       "where the secret is kept instead." % kind, 2)
    return text


def toks(text):
    return set(w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1)


def similar(a, b):
    ta, tb = toks(a), toks(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(min(len(ta), len(tb)))


def slugify(goal, taken):
    words = [w for w in re.findall(r"[a-z0-9]+", goal.lower()) if w not in STOP][:5]
    base = "-".join(words)[:40].strip("-") or "task"
    name, n = base, 2
    while name in taken:
        name, n = "%s-%d" % (base, n), n + 1
    return name


def atomic_write(path, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class Lock:
    """Exclusive lock so two sessions cannot clobber the same checkpoint."""

    def __enter__(self):
        os.makedirs(TASK_DIR, exist_ok=True)
        self.f = open(os.path.join(TASK_DIR, ".lock"), "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


# ---------- task files ----------

def load(path):
    t = {"path": path, "name": os.path.basename(path)[:-3], "goal": "", "meta": {},
         "rules": [], "decisions": [], "facts": [], "done": [], "next": []}
    section = None
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\n")
            if line.startswith("# ") and not t["goal"]:
                t["goal"] = re.sub(r"^#\s+(?:Task:\s*)?", "", line).strip()
            elif line.startswith("## "):
                section = BY_TITLE.get(line[3:].strip().lower())
            elif re.match(r"^\s*[-*]\s+", line):
                item = re.sub(r"^\s*[-*]\s+", "", line).strip()
                if section:
                    if item:
                        t[section].append(item)
                else:
                    m = re.match(r"^(\w+):\s*(.*)$", item)
                    if m:
                        t["meta"][m.group(1).lower()] = m.group(2).strip()
    t["status"] = t["meta"].get("status", "open")
    t["updated"] = parse_stamp(t["meta"].get("updated", "")) or dt.datetime.fromtimestamp(os.path.getmtime(path))
    return t


def save(t):
    t["meta"]["updated"] = stamp()
    t["updated"] = now()
    out = ["# Task: " + t["goal"], NOTE, ""]
    for k in ("started", "updated", "folder", "status", "outcome"):
        if t["meta"].get(k):
            out.append("- %s: %s" % (k, t["meta"][k]))
    for key, title in SECTIONS:
        out += ["", "## " + title]
        out += ["- " + i for i in t[key]]
    atomic_write(t["path"], "\n".join(out) + "\n")


def all_tasks(folder=TASK_DIR):
    found = []
    for p in glob.glob(os.path.join(folder, "*.md")):
        try:
            found.append(load(p))
        except (OSError, UnicodeDecodeError):
            pass
    return sorted(found, key=lambda t: t["updated"], reverse=True)


def fresh(t):
    return (now() - t["updated"]).days < STALE_DAYS


def pick(name=None):
    """The task a command applies to: the named one, else the only open task for this folder (or anywhere)."""
    tasks = all_tasks()
    if name:
        name = name.strip().lower()
        if name.endswith(".md"):
            name = name[:-3]
        for t in tasks:
            if t["name"] == name:
                return t, tasks
        if os.path.exists(os.path.join(DONE_DIR, name + ".md")):
            raise Fail("Task '%s' is closed. To work on it again run: %s reopen %s" % (name, script_cmd(), name), 3)
        raise Fail("No open task named '%s'. Run `%s list` to see the names." % (name, script_cmd()), 3)
    live = [t for t in tasks if fresh(t)]
    here = os.path.realpath(os.getcwd())
    mine = [t for t in live if os.path.realpath(t["meta"].get("folder") or "/nonexistent") == here]
    candidates = mine or live
    if len(candidates) > 1:
        raise Fail("More than one task is open, so name the one you mean with --name NAME:\n%s"
                   % "\n".join("  %s : %s (last update %s)" % (t["name"], t["goal"][:90], age(t))
                               for t in candidates[:6]), 3)
    chosen = candidates[0] if candidates else None
    if chosen is None:
        if tasks:
            raise Fail("No task was worked on in the last %d days. Older open tasks: %s. Name one with --name, "
                       "or begin a new one with `%s start \"goal\"`."
                       % (STALE_DAYS, ", ".join(t["name"] for t in tasks[:5]), script_cmd()), 3)
        raise Fail("There is no open task. Begin one with: %s start \"the goal in one sentence\"" % script_cmd(), 3)
    return chosen, tasks


def others_line(t, tasks):
    rest = [o["name"] for o in tasks if o["name"] != t["name"] and fresh(o)]
    if not rest:
        return ""
    return "Other open tasks: %s." % ", ".join(rest[:5])


def age(t):
    d = now() - t["updated"]
    if d.days >= 1:
        return "%d day%s ago" % (d.days, "" if d.days == 1 else "s")
    mins = d.seconds // 60
    if mins >= 60:
        return "%d h ago" % (mins // 60)
    return "%d min ago" % mins if mins else "just now"


def refresh_memory_block():
    """Let the memory skill relist unfinished tasks in the block Bionic loads into each session."""
    mem = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "memory", "mem.py")
    if not os.path.exists(mem):
        return
    try:
        subprocess.run([sys.executable, mem, "sync"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def journal(text):
    mem = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "memory", "mem.py")
    if not os.path.exists(mem):
        return False
    try:
        r = subprocess.run([sys.executable, mem, "log", text[:290], "--tags", "task"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def render(t, show_all=False):
    m = t["meta"]
    out = ["CHECKPOINT %s  (%s, started %s, last update %s)" % (t["name"], t["status"], m.get("started", "?"), age(t)),
           "You wrote this earlier in the task. It is more exact than a compaction summary. If the user's own "
           "messages say something different, the user is right.",
           "", "GOAL: " + t["goal"]]
    if m.get("folder"):
        out.append("FOLDER: " + m["folder"])
    if m.get("outcome"):
        out.append("OUTCOME: " + m["outcome"])

    def numbered(key, title):
        out.append("")
        out.append(title + ":")
        if not t[key]:
            out.append("  (none saved)")
        for n, item in enumerate(t[key], 1):
            out.append("  %d. %s" % (n, item))

    numbered("rules", "RULES FROM THE USER")
    numbered("decisions", "DECISIONS")
    numbered("facts", "FACTS")
    out.append("")
    done = t["done"]
    out.append("DONE (%d step%s; do not repeat these):" % (len(done), "" if len(done) == 1 else "s"))
    if not done:
        out.append("  (nothing finished yet)")
    hidden = 0 if show_all else max(0, len(done) - SHOW_DONE)
    if hidden:
        out.append("  ... %d earlier step%s not shown; add --all to see them" % (hidden, "" if hidden == 1 else "s"))
    for item in done[hidden:]:
        out.append("  - " + item)
    numbered("next", "NEXT")
    return "\n".join(out)


def add_item(t, key, text):
    if key in MAX_ITEMS and len(t[key]) >= MAX_ITEMS[key]:
        raise Fail("The %s list is full (%d items). Remove one that no longer matters first: %s remove %s N"
                   % (TITLES[key], MAX_ITEMS[key], script_cmd(), key), 1)
    for old in t[key]:
        if old.lower() == text.lower() or re.sub(r"^\([^)]*\)\s*", "", old).lower() == text.lower():
            return False
    t[key].append(text)
    return True


# ---------- commands ----------

def cmd_start(a):
    goal = clean(a.goal, MAX_GOAL, "goal")
    with Lock():
        open_tasks = all_tasks()
        if not a.new:
            for t in open_tasks:
                if fresh(t) and similar(goal, t["goal"]) >= 0.6:
                    raise Fail("An open task already looks like this one: %s (\"%s\", last update %s).\n"
                               "To continue it: %s show --name %s\n"
                               "To begin a separate task anyway, run start again with --new."
                               % (t["name"], t["goal"], age(t), script_cmd(), t["name"]), 3)
        taken = set(t["name"] for t in open_tasks) | set(t["name"] for t in all_tasks(DONE_DIR))
        if a.name:
            name = re.sub(r"[^a-z0-9]+", "-", a.name.lower()).strip("-")[:40]
            if not name:
                raise Fail("The name needs letters or digits.")
            if name in taken:
                raise Fail("A task named '%s' already exists. Pick another name." % name)
        else:
            name = slugify(goal, taken)
        t = {"path": os.path.join(TASK_DIR, name + ".md"), "name": name, "goal": goal,
             "meta": {"started": stamp(), "folder": os.getcwd(), "status": "open"},
             "rules": [], "decisions": [], "facts": [], "done": [], "next": []}
        save(t)
    refresh_memory_block()
    c = script_cmd()
    print("Started checkpoint '%s'." % name)
    print("Now save what the user asked for, then your plan:")
    print("  %s rule \"a limit or preference the user stated\"" % c)
    print("  %s next \"first step\" \"second step\" \"third step\"" % c)


def simple_add(key, label):
    def run(a):
        text = clean(a.text)
        if key == "decisions":
            text = ("(user approved) " if a.approved else "(my choice) ") + text
        with Lock():
            t, tasks = pick(a.name)
            added = add_item(t, key, text)
            if added:
                save(t)
        print("%s '%s': %s" % ("Saved to" if added else "Already in", t["name"], label))
        line = others_line(t, tasks)
        if line:
            print(line)
    return run


def cmd_done(a):
    with Lock():
        t, tasks = pick(a.name)
        words = a.text
        moved = None
        if len(words) == 1 and words[0].isdigit():
            n = int(words[0])
            if not 1 <= n <= len(t["next"]):
                raise Fail("There is no NEXT item %d. The NEXT list has %d item(s). Run show to see it."
                           % (n, len(t["next"])))
            moved = t["next"].pop(n - 1)
            text = moved
        else:
            text = clean(words)
            for i, item in enumerate(t["next"]):
                if item.lower() == text.lower():
                    moved = t["next"].pop(i)
                    break
        t["done"].append("%s %s" % (now().strftime("%m-%d %H:%M"), text))
        save(t)
    print("Saved to '%s': done (%d finished)." % (t["name"], len(t["done"])))
    if t["next"]:
        print("Next: " + t["next"][0])
    else:
        print("The NEXT list is empty. Save the next steps, or close the task when the goal is met.")


def cmd_next(a):
    items = [clean(i) for i in a.steps]
    with Lock():
        t, tasks = pick(a.name)
        merged = (t["next"] + items) if a.add else items
        if len(merged) > MAX_ITEMS["next"]:
            raise Fail("Too many next steps (%d, limit %d). Save only the steps you can see from here."
                       % (len(merged), MAX_ITEMS["next"]))
        t["next"] = merged
        save(t)
    print("Saved to '%s': %d next step(s)." % (t["name"], len(t["next"])))


def cmd_goal(a):
    goal = clean(a.goal, MAX_GOAL, "goal")
    with Lock():
        t, tasks = pick(a.name)
        t["goal"] = goal
        save(t)
    refresh_memory_block()
    print("Goal of '%s' updated." % t["name"])


def cmd_remove(a):
    key = {"rule": "rules", "decision": "decisions", "fact": "facts", "step": "next"}.get(a.section, a.section)
    with Lock():
        t, tasks = pick(a.name)
        if not 1 <= a.number <= len(t[key]):
            raise Fail("There is no item %d in %s. It has %d item(s). Run show to see the numbers."
                       % (a.number, TITLES[key], len(t[key])))
        gone = t[key].pop(a.number - 1)
        save(t)
    print("Removed from '%s' (%s): %s" % (t["name"], TITLES[key], gone))


def cmd_show(a):
    t, tasks = pick(a.name)
    print(render(t, a.all))
    line = others_line(t, tasks)
    if line:
        print("\n" + line)


def cmd_list(a):
    tasks = all_tasks()
    if tasks:
        print("Open tasks:")
        for t in tasks:
            print("  %-28s %s  (%d done, %d next, last update %s%s)"
                  % (t["name"], t["goal"][:70], len(t["done"]), len(t["next"]), age(t),
                     "" if fresh(t) else ", stale"))
    else:
        print("No open tasks.")
    closed = all_tasks(DONE_DIR)[:a.limit]
    if closed:
        print("Recently closed:")
        for t in closed:
            print("  %-28s %s  -> %s" % (t["name"], t["goal"][:60], (t["meta"].get("outcome") or "closed")[:70]))


def cmd_close(a):
    outcome = clean(a.outcome, MAX_ITEM, "outcome")
    with Lock():
        t, tasks = pick(a.name)
        t["meta"]["status"] = "closed"
        t["meta"]["outcome"] = outcome
        save(t)
        os.makedirs(DONE_DIR, exist_ok=True)
        dest = os.path.join(DONE_DIR, t["name"] + ".md")
        os.replace(t["path"], dest)
    logged = journal("Task closed: %s. Outcome: %s" % (t["goal"], outcome))
    refresh_memory_block()
    print("Closed '%s'. The checkpoint is kept at %s" % (t["name"], dest))
    print("Added a line to the memory journal." if logged else
          "No journal line was added. If the memory skill is installed, log the outcome with its `log` command.")
    if t["next"]:
        print("Note: %d NEXT step(s) were still listed. Tell the user if any of them matter." % len(t["next"]))


def cmd_reopen(a):
    name = a.task.strip().lower()
    src = os.path.join(DONE_DIR, name + ".md")
    with Lock():
        if not os.path.exists(src):
            raise Fail("No closed task named '%s'. Run `%s list` to see the names." % (name, script_cmd()), 3)
        dest = os.path.join(TASK_DIR, name + ".md")
        if os.path.exists(dest):
            raise Fail("An open task named '%s' already exists." % name)
        os.replace(src, dest)
        t = load(dest)
        t["meta"]["status"] = "open"
        t["meta"].pop("outcome", None)
        save(t)
    refresh_memory_block()
    print("Reopened '%s'.\n" % name)
    print(render(load(dest)))


def main():
    p = argparse.ArgumentParser(prog="ckpt.py", description="Task checkpoints that survive context compaction.")
    sub = p.add_subparsers(dest="cmd")

    def cmd(name, fn, help_text):
        c = sub.add_parser(name, help=help_text)
        c.add_argument("--name", default=None, help="task name; needed when more than one task is open")
        c.set_defaults(fn=fn)
        return c

    c = sub.add_parser("start", help="begin a checkpoint for a task with many steps")
    c.add_argument("goal", nargs="+")
    c.add_argument("--name", default=None, help="short name for the task (default: made from the goal)")
    c.add_argument("--new", action="store_true", help="begin it even if a similar open task exists")
    c.set_defaults(fn=cmd_start)

    c = cmd("show", cmd_show, "print the checkpoint; run after a compaction and at the start of a session")
    c.add_argument("--all", action="store_true", help="show every finished step")

    c = cmd("rule", simple_add("rules", "rule from the user"), "save a limit or preference the user stated")
    c.add_argument("text", nargs="+")

    c = cmd("decide", simple_add("decisions", "decision"), "save a decision")
    c.add_argument("text", nargs="+")
    c.add_argument("--approved", action="store_true", help="the user explicitly approved this decision")

    c = cmd("fact", simple_add("facts", "fact"), "save an exact value: a path, id, command, number, or finding")
    c.add_argument("text", nargs="+")

    c = cmd("done", cmd_done, "save a finished step: its text, or the number of a NEXT item")
    c.add_argument("text", nargs="+")

    c = cmd("next", cmd_next, "replace the list of next steps")
    c.add_argument("steps", nargs="+")
    c.add_argument("--add", action="store_true", help="add to the list instead of replacing it")

    c = cmd("goal", cmd_goal, "rewrite the goal when the user changes it")
    c.add_argument("goal", nargs="+")

    c = cmd("remove", cmd_remove, "remove one item that is wrong or no longer matters")
    c.add_argument("section", choices=["rules", "decisions", "facts", "next", "rule", "decision", "fact", "step"])
    c.add_argument("number", type=int)

    c = sub.add_parser("list", help="list open and recently closed tasks")
    c.add_argument("-n", "--limit", type=int, default=5)
    c.set_defaults(fn=cmd_list)

    c = cmd("close", cmd_close, "finish the task: archive the checkpoint and log the outcome")
    c.add_argument("outcome", nargs="+")

    c = sub.add_parser("reopen", help="bring a closed task back")
    c.add_argument("task")
    c.set_defaults(fn=cmd_reopen)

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
