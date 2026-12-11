#!/usr/bin/env python3
"""Scaffold and check a Bionic skill folder before it is installed.

  skillcheck.py new NAME DIR [--script]     create DIR/NAME/ with a SKILL.md template (and a script stub)
  skillcheck.py check PATH                  check a skill folder; exit code 1 if it has errors

Standard library only, Python 3.9+.
"""
import argparse
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~")
INSTALLED = [os.path.join(HOME, ".lmstudio", "skills"),
             os.path.join(HOME, ".lmstudio", "apps", "bionic", ".internal", "skills")]
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SECRET_RES = [re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{20,}"),
              re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"), re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
              re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")]
RISKY = [(re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r"), "rm -rf"),
         (re.compile(r"curl[^\n|]*\|\s*(sudo\s+)?(ba|z)?sh"), "a download piped into a shell"),
         (re.compile(r"\bsudo\b"), "sudo"), (re.compile(r"diskutil\s+erase|mkfs|dd\s+if="), "a disk-erasing command"),
         (re.compile(r"chmod\s+(-R\s+)?777"), "chmod 777")]

TEMPLATE = """---
name: {name}
display-name: {display}
description: "<What it does, then when to use it, in words the user would say. Under 300 characters.>"
---
# {display}

<One or two sentences: what this skill is for and why it exists.>

## Steps

1. <First action. Give the exact command or tool call.>
2. <Next action.>
3. <How to check that it worked.>

## Rules

- <What must always happen.>
- <What needs the user's approval first.>
- <What must never happen.>

## Report

<What to tell the user at the end.>
"""

SCRIPT = '''#!/usr/bin/env python3
"""<One line: what this script does.>

  {script} <command> ...

Standard library only, Python 3.9+.
"""
import argparse
import sys


def main():
    p = argparse.ArgumentParser(prog="{script}", description="<what it does>")
    p.add_argument("target", help="<what to act on>")
    a = p.parse_args()
    # Print short, plain results. On a problem, print what went wrong and what to do next, then return 1.
    print("Not implemented yet: %s" % a.target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def front_matter(text):
    """Parse the simple YAML that SKILL.md uses: `key: value`, quoted values, and indented continuation lines."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        return None, text
    fields, key = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        km = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if km and not line.startswith((" ", "\t")):
            key, value = km.group(1), km.group(2).strip()
            fields[key] = value
        elif key:
            fields[key] = (fields[key] + " " + line.strip()).strip()
    for k, v in fields.items():
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
            if fields[k][0] == '"':
                v = v.replace('\\"', '"').replace("\\\\", "\\")
        fields[k] = v
    return fields, m.group(2)


def skill_exists(name):
    return any(os.path.isfile(os.path.join(root, name, "SKILL.md")) for root in INSTALLED)


def cmd_new(a):
    if not NAME_RE.match(a.name) or len(a.name) > 63:
        print("Invalid name '%s'. Use lowercase words joined by single dashes, for example disk-cleanup." % a.name, file=sys.stderr)
        return 1
    if skill_exists(a.name):
        print("Note: a skill named '%s' is already installed. Installing this one will replace it." % a.name)
    folder = os.path.join(os.path.abspath(os.path.expanduser(a.dir)), a.name)
    if os.path.exists(folder):
        print("%s already exists. Remove it or choose another name." % folder, file=sys.stderr)
        return 1
    os.makedirs(folder)
    display = " ".join(w.capitalize() for w in a.name.split("-"))
    with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as f:
        f.write(TEMPLATE.format(name=a.name, display=display))
    print("Created %s" % os.path.join(folder, "SKILL.md"))
    if a.script:
        script = a.name.replace("-", "_") + ".py"
        path = os.path.join(folder, script)
        with open(path, "w", encoding="utf-8") as f:
            f.write(SCRIPT.format(script=script))
        os.chmod(path, 0o755)
        print("Created %s" % path)
        print("In SKILL.md, call it as: python3 ~/.lmstudio/skills/%s/%s" % (a.name, script))
    print("Fill in every <placeholder>, then run: skillcheck.py check %s" % folder)
    return 0


def cmd_check(a):
    folder = os.path.abspath(os.path.expanduser(a.path))
    if os.path.isfile(folder):
        folder = os.path.dirname(folder)
    errors, warnings, notes = [], [], []
    skill_md = os.path.join(folder, "SKILL.md")
    if not os.path.isfile(skill_md):
        print("ERROR  No SKILL.md in %s. A skill is a folder that contains a file named SKILL.md." % folder)
        return 1
    with open(skill_md, encoding="utf-8", errors="replace") as f:
        text = f.read()
    fields, body = front_matter(text)
    if fields is None:
        print("ERROR  SKILL.md must start with front matter: a line of ---, then name and description, then ---.")
        return 1

    name = fields.get("name", "")
    if not name:
        errors.append("Front matter has no `name`.")
    else:
        if not NAME_RE.match(name) or len(name) > 63:
            errors.append("Name '%s' is invalid. Use lowercase letters and digits joined by single dashes, at most 63 characters." % name)
        if name != os.path.basename(folder):
            errors.append("Name '%s' does not match the folder name '%s'. They must be the same." % (name, os.path.basename(folder)))
    desc = fields.get("description", "")
    if not desc:
        errors.append("Front matter has no `description`. The description is how the agent decides to use the skill.")
    else:
        if len(desc) > 300:
            errors.append("Description is %d characters. The limit is 300." % len(desc))
        elif len(desc) > 150:
            notes.append("Description is %d characters. Shorter is better if it still says when to use the skill." % len(desc))
        if re.match(r"(?i)^(this skill|a skill|skill (that|for|to))\b", desc):
            warnings.append("Description starts by talking about the skill. Start with what it does: 'Convert...', 'Find...'.")
        if not re.search(r"(?i)\b(use|read|when|whenever|before|for)\b", desc) and not re.search(r"[\"'\u201c\u2018]", desc):
            warnings.append("Description does not say when to use the skill. Add the situations or the words a user would say.")
    if not fields.get("display-name"):
        warnings.append("No `display-name`. Add one: it is what the user sees in the skill list.")
    for k in fields:
        if k not in ("name", "display-name", "description", "disable-model-invocation", "user-invocable"):
            notes.append("Front matter field `%s` is ignored by Bionic." % k)

    lines = body.strip().splitlines()
    if len(lines) < 3:
        errors.append("The body is empty. Write the steps the agent should follow.")
    if len(lines) > 350:
        warnings.append("The body is %d lines. Move reference material to a second file in the folder and tell the agent when to read it." % len(lines))
    left = [ph for ph in re.findall(r"<[A-Z][^<>\n]{3,}>", TEMPLATE) if ph in body]
    if left:
        warnings.append("Template placeholders are still in the text: %s" % ", ".join(left[:3]))
    if desc.startswith("<"):
        errors.append("The description is still the template placeholder.")

    files = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "node_modules")]
        files += [os.path.join(base, n) for n in names]
    for path in files:
        rel = os.path.relpath(path, folder)
        try:
            with open(path, encoding="utf-8") as f:
                content = f.read()
        except (UnicodeDecodeError, OSError):
            continue
        if any(rx.search(content) for rx in SECRET_RES):
            errors.append("%s appears to contain a secret (key or token). Remove it: skills are plain files anyone can read." % rel)
        if rel.endswith(".py"):
            try:
                compile(content, path, "exec")
            except SyntaxError as e:
                errors.append("%s has a Python syntax error on line %s: %s" % (rel, e.lineno, e.msg))
        if rel.endswith((".sh", ".bash", ".zsh")):
            r = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
            if r.returncode != 0:
                errors.append("%s has a shell syntax error: %s" % (rel, r.stderr.strip()[:200]))
        scan = "\n".join(l for l in content.splitlines() if "re.compile(" not in l)
        for rx, label in RISKY:
            if rx.search(scan):
                warnings.append("%s uses %s. Make sure the skill says to ask the user first and explains why it is needed." % (rel, label))
        if re.search(r"/Users/[A-Za-z0-9._-]+/", content):
            notes.append("%s contains a path that starts with /Users/<name>/. Write ~ so it works for any account." % rel)

    for ref_name, ref_file in set(re.findall(r"~/\.lmstudio/skills/([a-z0-9-]+)/([A-Za-z0-9_./-]+)", text)):
        ref_file = ref_file.rstrip(".,)`")
        if ref_name == name:
            if not os.path.exists(os.path.join(folder, ref_file)):
                errors.append("SKILL.md refers to %s, which is not in the skill folder." % ref_file)
        elif not os.path.exists(os.path.join(INSTALLED[0], ref_name, ref_file)):
            warnings.append("SKILL.md refers to ~/.lmstudio/skills/%s/%s, which is not installed." % (ref_name, ref_file))
    for other in set(re.findall(r"the `([a-z0-9]+(?:-[a-z0-9]+)*)` skill", body)):
        if other != name and not skill_exists(other):
            warnings.append("SKILL.md mentions the `%s` skill, which is not installed." % other)

    print("Checked %s  (%d file(s), description %d characters, body %d lines)" % (folder, len(files), len(desc), len(lines)))
    for label, items in (("ERROR", errors), ("WARN ", warnings), ("NOTE ", notes)):
        for item in dict.fromkeys(items):
            print("%s  %s" % (label, item))
    if errors:
        print("Result: %d error(s). Fix them before installing." % len(errors))
        return 1
    print("Result: no errors%s. Ready to test, then install." % (", %d warning(s) to review" % len(set(warnings)) if warnings else ""))
    return 0


def main():
    p = argparse.ArgumentParser(prog="skillcheck.py", description="Scaffold and check a Bionic skill folder.")
    sub = p.add_subparsers(dest="command")
    c = sub.add_parser("new", help="create a skill folder from the template")
    c.add_argument("name")
    c.add_argument("dir", help="folder to create the skill in, normally your scratchpad")
    c.add_argument("--script", action="store_true", help="also create a Python script stub")
    c.set_defaults(fn=cmd_new)
    c = sub.add_parser("check", help="check a skill folder")
    c.add_argument("path")
    c.set_defaults(fn=cmd_check)
    a = p.parse_args()
    if not getattr(a, "fn", None):
        p.print_help()
        return 1
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
