#!/usr/bin/env python3
"""Snapshot files and command output before changing a system, and print how to restore them.

  snap.py save PATH... [--cmd "command"]... [--note "why"]
  snap.py list
  snap.py show ID

Snapshots go to ~/bionic-memory/backups (override: BIONIC_MEMORY_DIR). Standard library only, Python 3.9+.
"""
import argparse
import datetime as dt
import json
import os
import random
import shlex
import shutil
import subprocess
import sys

MEM_DIR = os.path.expanduser(os.environ.get("BIONIC_MEMORY_DIR") or "~/bionic-memory")
ROOT = os.path.join(MEM_DIR, "backups")
MAX_BYTES = 500 * 1024 * 1024


def tree_size(path):
    if os.path.islink(path) or os.path.isfile(path):
        return os.lstat(path).st_size
    total = 0
    for base, _, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
    return total


def give_back(path):
    """When run under sudo, hand the snapshot back to the real user so it stays readable."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if os.geteuid() != 0 or not uid:
        return
    uid, gid = int(uid), int(gid or -1)
    for base, dirs, files in os.walk(path):
        for name in dirs + files:
            try:
                os.lchown(os.path.join(base, name), uid, gid)
            except OSError:
                pass
    os.lchown(path, uid, gid)


def restore_lines(snap_dir, manifest):
    lines = []
    for f in manifest["files"]:
        src = f["src"]
        parent = os.path.dirname(src) or "/"
        sudo = "" if os.access(parent, os.W_OK) else "sudo "
        if f["kind"] == "missing":
            lines.append("%srm -rf %s    # it did not exist before the change" % (sudo, shlex.quote(src)))
            continue
        saved = os.path.join(snap_dir, "files", src.lstrip("/"))
        if f["kind"] == "dir":
            lines.append("%srsync -a --delete %s/ %s/" % (sudo, shlex.quote(saved), shlex.quote(src)))
        else:
            lines.append("%scp -p %s %s" % (sudo, shlex.quote(saved), shlex.quote(src)))
    return lines


def cmd_save(a):
    if not a.paths and not a.cmd:
        print("Nothing to snapshot: give at least one PATH or --cmd.", file=sys.stderr)
        return 1
    paths = [os.path.abspath(os.path.expanduser(p)) for p in a.paths]
    total = 0
    for p in paths:
        if os.path.lexists(p):
            try:
                total += tree_size(p)
            except PermissionError:
                pass
    if total > MAX_BYTES:
        print("Refused: %.0f MB is over the %d MB snapshot limit. Back this up another way (for example "
              "Time Machine or a copy to an external disk) and tell the user."
              % (total / 1048576.0, MAX_BYTES // 1048576), file=sys.stderr)
        return 1
    sid = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + "".join(random.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(3))
    snap_dir = os.path.join(ROOT, sid)
    os.makedirs(os.path.join(snap_dir, "files"), exist_ok=True)
    manifest = {"id": sid, "created": dt.datetime.now().isoformat(timespec="seconds"), "note": a.note or "",
                "files": [], "cmds": []}
    try:
        for p in paths:
            if not os.path.lexists(p):
                manifest["files"].append({"src": p, "kind": "missing"})
                continue
            dest = os.path.join(snap_dir, "files", p.lstrip("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.copytree(p, dest, symlinks=True)
                kind = "dir"
            else:
                shutil.copy2(p, dest, follow_symlinks=False)
                kind = "file"
            st = os.lstat(p)
            manifest["files"].append({"src": p, "kind": kind, "mode": oct(st.st_mode & 0o7777), "uid": st.st_uid})
    except PermissionError as e:
        shutil.rmtree(snap_dir, ignore_errors=True)
        print("Permission denied reading %s. Run the same command again with sudo in front:\n  sudo %s %s"
              % (e.filename, "python3", " ".join(shlex.quote(x) for x in sys.argv)), file=sys.stderr)
        return 1
    for i, command in enumerate(a.cmd or [], 1):
        out_name = "cmd-%d.txt" % i
        try:
            r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=120)
            body, code = r.stdout + (("\n[stderr]\n" + r.stderr) if r.stderr.strip() else ""), r.returncode
        except subprocess.TimeoutExpired:
            body, code = "[timed out after 120 seconds]\n", -1
        with open(os.path.join(snap_dir, out_name), "w", encoding="utf-8") as f:
            f.write("$ %s\n%s" % (command, body))
        manifest["cmds"].append({"cmd": command, "file": out_name, "exit": code})
    with open(os.path.join(snap_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    give_back(snap_dir)
    give_back(ROOT)
    print("Snapshot %s saved to %s" % (sid, snap_dir))
    for f in manifest["files"]:
        print("  %-7s %s" % (f["kind"], f["src"]))
    for c in manifest["cmds"]:
        print("  output  %s  (exit %s)" % (c["cmd"], c["exit"]))
    lines = restore_lines(snap_dir, manifest)
    if lines:
        print("To undo the change, restore with:")
        for line in lines:
            print("  " + line)
    return 0


def load(sid):
    path = os.path.join(ROOT, sid, "manifest.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cmd_list(a):
    try:
        ids = sorted(d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d, "manifest.json")))
    except FileNotFoundError:
        ids = []
    if not ids:
        print("No snapshots yet.")
        return 0
    for sid in ids[-a.limit:]:
        m = load(sid)
        what = ", ".join(f["src"] for f in m["files"]) or "command output only"
        print("%s  %s%s" % (sid, what, ("  # " + m["note"]) if m["note"] else ""))
    return 0


def cmd_show(a):
    matches = [d for d in (os.listdir(ROOT) if os.path.isdir(ROOT) else []) if d.startswith(a.id)]
    if len(matches) != 1:
        print("No single snapshot matches '%s'. Run `list` to see the ids." % a.id, file=sys.stderr)
        return 1
    snap_dir = os.path.join(ROOT, matches[0])
    m = load(matches[0])
    print("Snapshot %s  created %s%s" % (m["id"], m["created"], ("  # " + m["note"]) if m["note"] else ""))
    print("Folder: %s" % snap_dir)
    for f in m["files"]:
        print("  %-7s %s" % (f["kind"], f["src"]))
    for c in m["cmds"]:
        print("  output  %s  -> %s" % (c["cmd"], os.path.join(snap_dir, c["file"])))
    lines = restore_lines(snap_dir, m)
    if lines:
        print("Restore with:")
        for line in lines:
            print("  " + line)
    return 0


def main():
    p = argparse.ArgumentParser(prog="snap.py", description="Snapshot files and command output before a change.")
    sub = p.add_subparsers(dest="command")
    c = sub.add_parser("save", help="copy files or folders, and optionally save command output")
    c.add_argument("paths", nargs="*", metavar="PATH")
    c.add_argument("--cmd", action="append", help="also save the output of this read-only command (repeatable)")
    c.add_argument("--note", default="", help="why the change is being made")
    c.set_defaults(fn=cmd_save)
    c = sub.add_parser("list", help="list snapshots, oldest first")
    c.add_argument("-n", "--limit", type=int, default=20)
    c.set_defaults(fn=cmd_list)
    c = sub.add_parser("show", help="show one snapshot and its restore commands")
    c.add_argument("id")
    c.set_defaults(fn=cmd_show)
    a = p.parse_args()
    if not getattr(a, "fn", None):
        p.print_help()
        return 1
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
