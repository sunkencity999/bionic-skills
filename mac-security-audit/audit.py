#!/usr/bin/env python3
"""Read-only security audit of this Mac, with a diff against the previous audit.

  audit.py            findings and changes since the last audit
  audit.py --full     also list every listener and launch item
  audit.py --sudo     include other users' and system listeners (needs passwordless sudo)
  audit.py --no-save  do not store this run as the new baseline

Snapshots go to ~/bionic-memory/audits (override: BIONIC_MEMORY_DIR). Standard library only, Python 3.9+.
"""
import argparse
import datetime as dt
import glob
import json
import os
import plistlib
import re
import socket
import subprocess
import sys

MEM_DIR = os.path.expanduser(os.environ.get("BIONIC_MEMORY_DIR") or "~/bionic-memory")
AUDIT_DIR = os.path.join(MEM_DIR, "audits")
KEEP = 30
APPLE_LISTENERS = ("rapportd", "ControlCenter", "sharingd", "mDNSResponder", "AirPlayXPCHelper", "remoted")
SHARING_PORTS = {22: "Remote Login (SSH)", 5900: "Screen Sharing (VNC)", 445: "File Sharing (SMB)",
                 3283: "Remote Management (ARD)", 548: "File Sharing (AFP)"}
LAUNCH_DIRS = (("user-agent", "~/Library/LaunchAgents"), ("system-agent", "/Library/LaunchAgents"),
               ("system-daemon", "/Library/LaunchDaemons"))


def run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def listeners(use_sudo):
    cmd = ["lsof", "+c", "0", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pcn"]
    if use_sudo:
        cmd = ["sudo", "-n"] + cmd
    code, out = run(cmd, 40)
    found, name = set(), "?"
    for line in out.splitlines():
        if line.startswith("c"):
            name = line[1:].replace("\\x20", " ")
        elif line.startswith("n"):
            addr = line[1:]
            host = addr.rsplit(":", 1)[0]
            local = host in ("127.0.0.1", "[::1]", "localhost")
            found.add("%s %s%s" % (name, addr, "" if local else "  (network)"))
    return sorted(found)


def launch_items():
    items = []
    for scope, folder in LAUNCH_DIRS:
        for path in sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*.plist"))):
            label, prog = os.path.basename(path)[:-6], "?"
            try:
                with open(path, "rb") as f:
                    d = plistlib.load(f)
                label = d.get("Label", label)
                prog = d.get("Program") or (d.get("ProgramArguments") or ["?"])[0]
            except Exception:
                prog = "(unreadable plist)"
            items.append("%s %s -> %s" % (scope, label, prog))
    return items


def port_open(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def collect(use_sudo):
    d = {"time": dt.datetime.now().isoformat(timespec="seconds"), "sudo_view": bool(use_sudo)}
    d["macos"] = run(["sw_vers", "-productVersion"])[1]
    fw = run(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"])[1]
    d["firewall"] = "on" if re.search(r"enabled|State = [12]", fw) else ("off" if "disabled" in fw.lower() else "unknown")
    st = run(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getstealthmode"])[1].lower()
    d["stealth"] = "on" if ("enabled" in st or "is on" in st) else ("off" if ("disabled" in st or "is off" in st) else "unknown")
    sip = run(["csrutil", "status"])[1].lower()
    d["sip"] = "on" if "enabled" in sip else ("off" if "disabled" in sip else "unknown")
    gk = run(["spctl", "--status"])[1].lower()
    d["gatekeeper"] = "on" if "enabled" in gk else ("off" if "disabled" in gk else "unknown")
    fv = run(["fdesetup", "status"])[1].lower()
    d["filevault"] = "on" if "is on" in fv else ("off" if "is off" in fv else "unknown")
    d["passwordless_sudo"] = "yes" if run(["sudo", "-n", "true"], 10)[0] == 0 else "no"
    try:
        d["sudoers_d"] = sorted(os.listdir("/etc/sudoers.d"))
    except OSError:
        d["sudoers_d"] = []
    admins = run(["dscl", ".", "-read", "/Groups/admin", "GroupMembership"])[1]
    d["admins"] = sorted(admins.split()[1:]) if admins.startswith("GroupMembership") else []
    keys = os.path.expanduser("~/.ssh/authorized_keys")
    try:
        with open(keys, encoding="utf-8", errors="replace") as f:
            d["authorized_keys"] = sum(1 for line in f if line.strip() and not line.startswith("#"))
    except OSError:
        d["authorized_keys"] = 0
    d["sharing"] = sorted(name for port, name in SHARING_PORTS.items() if port_open(port))
    d["listeners"] = listeners(use_sudo)
    d["launch_items"] = launch_items()
    return d


def findings(d):
    out = []
    names = {"firewall": "Application firewall", "sip": "System Integrity Protection", "gatekeeper": "Gatekeeper",
             "filevault": "FileVault disk encryption"}
    for key, label in names.items():
        if d[key] == "off":
            out.append(("HIGH", "%s is OFF." % label))
        elif d[key] == "unknown":
            out.append(("INFO", "%s state could not be read." % label))
    if d["passwordless_sudo"] == "yes":
        out.append(("MEDIUM", "Passwordless sudo is active: any command run as this user can become root with no prompt."))
    for name in d["sharing"]:
        out.append(("MEDIUM", "%s is enabled and accepting connections." % name))
    exposed = [x for x in d["listeners"] if x.endswith("(network)")]
    third = [x for x in exposed if not x.startswith(APPLE_LISTENERS)]
    for x in third:
        out.append(("MEDIUM", "Listening on the network: %s" % x.replace("  (network)", "")))
    apple = len(exposed) - len(third)
    if apple:
        out.append(("INFO", "%d Apple service listener(s) on the network (AirPlay, Handoff and similar)." % apple))
    if d["authorized_keys"]:
        out.append(("INFO", "%d SSH key(s) in ~/.ssh/authorized_keys can log in as this user." % d["authorized_keys"]))
    if d["stealth"] == "off" and d["firewall"] == "on":
        out.append(("INFO", "Firewall stealth mode is off (the Mac answers pings and probes)."))
    daemons = [x for x in d["launch_items"] if x.startswith("system-daemon")]
    if daemons:
        out.append(("INFO", "%d third-party launch daemon(s) run as root. Use --full to list them." % len(daemons)))
    if not d["sudo_view"]:
        out.append(("INFO", "Listeners shown are this user's processes only. Add --sudo for the system-wide view."))
    order = {"HIGH": 0, "MEDIUM": 1, "INFO": 2}
    return sorted(out, key=lambda x: order[x[0]])


def previous():
    files = sorted(glob.glob(os.path.join(AUDIT_DIR, "audit-*.json")))
    if not files:
        return None
    try:
        with open(files[-1], encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def diff(old, new):
    out = []
    for key in ("macos", "firewall", "stealth", "sip", "gatekeeper", "filevault", "passwordless_sudo", "authorized_keys"):
        if old.get(key) != new.get(key):
            out.append("~ %s: %s -> %s" % (key, old.get(key), new.get(key)))
    comparable = old.get("sudo_view") == new.get("sudo_view")
    for key in ("listeners", "launch_items", "admins", "sudoers_d", "sharing"):
        if key == "listeners" and not comparable:
            out.append("  (listeners not compared: one audit used --sudo and the other did not)")
            continue
        a, b = set(old.get(key, [])), set(new.get(key, []))
        out += ["+ new %s: %s" % (key.rstrip("s").replace("_", " "), x) for x in sorted(b - a)]
        out += ["- gone %s: %s" % (key.rstrip("s").replace("_", " "), x) for x in sorted(a - b)]
    return out


def save(d):
    os.makedirs(AUDIT_DIR, exist_ok=True)
    path = os.path.join(AUDIT_DIR, "audit-%s.json" % dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    for old in sorted(glob.glob(os.path.join(AUDIT_DIR, "audit-*.json")))[:-KEEP]:
        os.unlink(old)
    return path


def main():
    p = argparse.ArgumentParser(prog="audit.py", description="Read-only security audit of this Mac.")
    p.add_argument("--full", action="store_true", help="list every listener and launch item")
    p.add_argument("--sudo", action="store_true", help="system-wide listeners via passwordless sudo")
    p.add_argument("--no-save", action="store_true", help="do not store this run as the new baseline")
    a = p.parse_args()

    use_sudo = a.sudo and run(["sudo", "-n", "true"], 10)[0] == 0
    if a.sudo and not use_sudo:
        print("Note: --sudo needs passwordless sudo, which is not available. Showing this user's listeners only.\n")
    old, new = previous(), collect(use_sudo)

    print("Security audit of this Mac  %s  macOS %s" % (new["time"].replace("T", " "), new["macos"]))
    print("firewall=%s  stealth=%s  SIP=%s  Gatekeeper=%s  FileVault=%s  passwordless-sudo=%s"
          % tuple(new[k] for k in ("firewall", "stealth", "sip", "gatekeeper", "filevault", "passwordless_sudo")))
    print("admins: %s" % (", ".join(new["admins"]) or "?"))
    print("\nFINDINGS")
    for level, text in findings(new):
        print("  [%s] %s" % (level, text))
    print("\nCHANGES" + (" since %s" % old["time"].replace("T", " ") if old else ""))
    if not old:
        print("  This is the first audit. It is now the baseline for the next run.")
    else:
        changes = diff(old, new)
        for line in changes or ["Nothing changed."]:
            print("  " + line.strip())
    net = sum(1 for x in new["listeners"] if x.endswith("(network)"))
    print("\nCOUNTS  listeners: %d (%d on the network)   launch items: %d"
          % (len(new["listeners"]), net, len(new["launch_items"])))
    if a.full:
        print("\nLISTENERS")
        for x in new["listeners"]:
            print("  " + x)
        print("\nLAUNCH ITEMS")
        for x in new["launch_items"]:
            print("  " + x)
    if not a.no_save:
        print("\nSaved as the new baseline: %s" % save(new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
