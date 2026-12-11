#!/usr/bin/env python3
"""Find a project folder by name and report how it is built, run, and tested. Read-only.

  scout.py find WORDS...    list project folders under the home directory whose name matches
  scout.py PATH             report on one project folder

Standard library only, Python 3.9+.
"""
import difflib
import glob
import json
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~")
SKIP = {"Library", "Applications", "Music", "Movies", "Pictures", "Public", "Desktop", "Downloads", "node_modules",
        "venv", "__pycache__", "dist", "build", "target", "bin", "obj"}
MARKERS = (("package.json", "node"), ("pyproject.toml", "python"), ("requirements.txt", "python"),
           ("setup.py", "python"), ("Cargo.toml", "rust"), ("go.mod", "go"), ("docker-compose.yml", "docker"),
           ("compose.yaml", "docker"), ("Dockerfile", "docker"), ("Makefile", "make"))


def short(path):
    return "~" + path[len(HOME):] if path.startswith(HOME) else path


def git(path, *args):
    try:
        r = subprocess.run(["git", "-C", path] + list(args), capture_output=True, text=True, timeout=15)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def kinds(path):
    found = []
    for name, kind in MARKERS:
        if os.path.exists(os.path.join(path, name)) and kind not in found:
            found.append(kind)
    if glob.glob(os.path.join(path, "*.sln")) or glob.glob(os.path.join(path, "*.csproj")):
        found.append("dotnet")
    if os.path.isdir(os.path.join(path, ".git")):
        found.append("git")
    return found


def candidates():
    out = []
    try:
        top = sorted(os.listdir(HOME))
    except OSError:
        return out
    for name in top:
        p = os.path.join(HOME, name)
        if name.startswith(".") or name in SKIP or not os.path.isdir(p):
            continue
        out.append(p)
        try:
            for sub in sorted(os.listdir(p)):
                q = os.path.join(p, sub)
                if not sub.startswith(".") and sub not in SKIP and not sub.endswith(".egg-info") and os.path.isdir(q):
                    out.append(q)
        except OSError:
            pass
    return out


def cmd_find(words):
    words = [w.lower() for w in words]
    dirs = candidates()
    squash = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    hits = [d for d in dirs if all(squash(w) in squash(os.path.basename(d)) for w in words)]
    hits.sort(key=lambda d: (d.count(os.sep), len(d)))
    # a nested folder with no manifest is rarely the project itself; keep it only if nothing better matched
    strong = [d for d in hits if os.path.dirname(d) == HOME or kinds(d)]
    hits = strong or hits
    if not hits:
        names = {}
        for d in dirs:
            names.setdefault(squash(os.path.basename(d)), d)
        close = difflib.get_close_matches(squash(" ".join(words)), list(names), n=6, cutoff=0.6)
        hits = [names[c] for c in close]
        if hits:
            print("No exact match. Closest names:")
    if not hits:
        print("No project folder matches '%s' in the home directory (searched two levels deep)." % " ".join(words))
        print("Try a shorter word, or search file contents with: mdfind -onlyin ~ \"%s\"" % " ".join(words))
        return 1
    for d in hits[:15]:
        print("%-48s %s" % (short(d), " ".join(kinds(d)) or "(no manifest at top level)"))
    if len(hits) > 15:
        print("... %d more. Add another word to narrow it." % (len(hits) - 15))
    return 0


def read(path, limit=200000):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def section(title, lines):
    lines = [x for x in lines if x]
    if lines:
        print("\n%s" % title)
        for x in lines:
            print("  " + x)


def report(path):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(path):
        print("Not a folder: %s. Use `scout.py find WORDS` to locate a project by name." % path)
        return 1
    has = lambda *names: next((n for n in names if os.path.exists(os.path.join(path, n))), None)
    print("PROJECT %s" % short(path))
    how = []

    # git
    if os.path.isdir(os.path.join(path, ".git")) or git(path, "rev-parse", "--show-toplevel"):
        dirty = len([x for x in git(path, "status", "--porcelain").splitlines() if x])
        remote = re.sub(r"//[^/@]+@", "//", git(path, "remote", "get-url", "origin"))
        section("GIT", ["branch: %s" % (git(path, "rev-parse", "--abbrev-ref", "HEAD") or "?"),
                        "uncommitted files: %d" % dirty,
                        "last commit: %s" % git(path, "log", "-1", "--format=%h %ad %s", "--date=short")[:130],
                        "remote: %s" % remote if remote else "remote: none"])
    else:
        section("GIT", ["not a git repository"])

    # docs
    docs = [n for n in ("README.md", "README", "README.txt", "AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md") if has(n)]
    readme = has("README.md", "README", "README.txt", "readme.md")
    summary = ""
    if readme:
        body = [l.strip() for l in read(os.path.join(path, readme), 6000).splitlines()]
        title = next((l.lstrip("# ").strip() for l in body if l.startswith("#")), "")
        para = next((l for l in body if l and not l.startswith(("#", "!", "<", "[", "|", "`", "-", "="))), "")
        summary = (title + (": " if title and para else "") + para)[:320]
    section("DOCS", ["files: %s" % ", ".join(docs) if docs else "no README", summary and "readme: %s" % summary,
                     has("AGENTS.md", "CLAUDE.md") and "Read %s first: it holds instructions for agents." % has("AGENTS.md", "CLAUDE.md")])

    # node
    if has("package.json"):
        try:
            pkg = json.loads(read(os.path.join(path, "package.json")))
        except ValueError:
            pkg = {}
        pm = "pnpm" if has("pnpm-lock.yaml") else "yarn" if has("yarn.lock") else "bun" if has("bun.lockb", "bun.lock") else "npm"
        scripts = pkg.get("scripts") or {}
        lines = ["package: %s %s" % (pkg.get("name", "?"), pkg.get("version", "")),
                 "package manager: %s%s" % (pm, "" if has("node_modules") else "  (dependencies NOT installed: run `%s install`)" % pm),
                 has("tsconfig.json") and "TypeScript: yes",
                 (pkg.get("engines") or {}).get("node") and "node version wanted: %s" % pkg["engines"]["node"],
                 pkg.get("workspaces") and "monorepo workspaces: %s" % json.dumps(pkg["workspaces"])[:120]]
        main = [k for k in ("dev", "start", "build", "test", "lint", "check", "typecheck", "format") if k in scripts]
        shown = main + [k for k in scripts if k not in main][:max(0, 10 - len(main))]
        for k in shown:
            lines.append("script %-12s %s" % (k, str(scripts[k])[:90]))
        if len(scripts) > len(shown):
            lines.append("... %d more scripts in package.json" % (len(scripts) - len(shown)))
        section("NODE", lines)
        for k in ("dev", "start", "build", "test"):
            if k in scripts:
                how.append("%s: %s run %s" % (k, pm, k))

    # python
    py = has("pyproject.toml", "requirements.txt", "setup.py", "Pipfile")
    venvs = sorted(os.path.dirname(c) for c in glob.glob(os.path.join(path, "*", "pyvenv.cfg")) + glob.glob(os.path.join(path, ".*", "pyvenv.cfg")))
    if py or venvs:
        toml = read(os.path.join(path, "pyproject.toml"))
        tool = "uv" if has("uv.lock") else "poetry" if "[tool.poetry]" in toml else "pipenv" if has("Pipfile") else "pip"
        name = re.search(r'(?m)^name\s*=\s*["\']([^"\']+)', toml)
        reqs = sorted(os.path.basename(x) for x in glob.glob(os.path.join(path, "requirements*.txt")))
        entry = re.search(r"(?ms)^\[project\.scripts\]\s*\n(.*?)(?=^\[|\Z)", toml)
        cli = re.findall(r"(?m)^([A-Za-z0-9_.-]+)\s*=", entry.group(1)) if entry else []
        lines = [name and "package: %s" % name.group(1), "dependency tool: %s" % tool,
                 reqs and "requirements files: %s" % ", ".join(reqs),
                 cli and "command-line entry points (after install): %s" % ", ".join(cli[:8])]
        for v in venvs:
            ver = re.search(r"(?m)^version(?:_info)?\s*=\s*(\S+)", read(os.path.join(v, "pyvenv.cfg")))
            lines.append("virtual environment: %s (Python %s)  activate: source %s/bin/activate"
                         % (os.path.basename(v), ver.group(1) if ver else "?", short(v)))
        if not venvs:
            lines.append("virtual environment: none found. Create one inside the project; do not install into the system Python.")
        section("PYTHON", lines)
        if has("pytest.ini", "tests", "test") or "pytest" in toml:
            how.append("test: pytest  (inside the virtual environment)")

    # other stacks
    dotnet = [os.path.relpath(x, path) for x in glob.glob(os.path.join(path, "*.sln")) + glob.glob(os.path.join(path, "*.csproj")) + glob.glob(os.path.join(path, "*", "*.csproj"))]
    if dotnet:
        section(".NET", ["projects: %s" % ", ".join(dotnet[:8])])
        how += ["build: dotnet build", "test: dotnet test"]
    if has("Cargo.toml"):
        section("RUST", ["Cargo.toml present"])
        how += ["build: cargo build", "test: cargo test"]
    if has("go.mod"):
        section("GO", [read(os.path.join(path, "go.mod"), 300).splitlines()[0]])
        how += ["build: go build ./...", "test: go test ./..."]

    # docker
    compose = has("docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml")
    if compose or has("Dockerfile"):
        services = []
        if compose:
            block = re.search(r"(?ms)^services:\s*\n(.*?)(?=^\S|\Z)", read(os.path.join(path, compose)))
            services = re.findall(r"(?m)^  ([A-Za-z0-9_.-]+):", block.group(1)) if block else []
        section("DOCKER", [compose and "compose file: %s  services: %s" % (compose, ", ".join(services) or "?"),
                           has("Dockerfile") and "Dockerfile present"])
        if compose:
            how.insert(0, "compose: docker compose up  (check the README for whether this is the normal way to run it)")

    # make, env, cloud
    if has("Makefile"):
        targets = re.findall(r"(?m)^([A-Za-z0-9_.-]+):(?!=)", read(os.path.join(path, "Makefile")))
        section("MAKE", ["targets: %s" % ", ".join(dict.fromkeys(t for t in targets if not t.startswith(".")))[:300]])
    mcp = sorted(os.path.basename(x) for x in glob.glob(os.path.join(path, "*mcp*.json")) + glob.glob(os.path.join(path, ".mcp.json")))
    section("CONFIG", [has(".env") and ".env present (holds secrets: never print or copy its values)",
                       has(".env.example", ".env.sample", ".env.template") and "env template: %s" % has(".env.example", ".env.sample", ".env.template"),
                       has(".azure") and "Azure deployment config in .azure/",
                       mcp and "MCP config: %s" % ", ".join(mcp)])

    # sub-projects when the root has no manifest
    if not (has("package.json") or py or dotnet or has("Cargo.toml", "go.mod")):
        subs = []
        for name in sorted(os.listdir(path)):
            q = os.path.join(path, name)
            if os.path.isdir(q) and not name.startswith(".") and name not in SKIP:
                k = [x for x in kinds(q) if x != "git"]
                if k:
                    subs.append("%s/  %s" % (name, " ".join(k)))
        section("SUB-PROJECTS (no manifest at this level; scout the one you need)", subs[:20])

    if not how and has("index.html"):
        how.append("static site: open index.html, or serve the folder with: python3 -m http.server 8000")
    section("HOW TO RUN", how or ["No standard entry point detected. Read the README."])
    return 0


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if args else 1
    if args[0] == "find":
        if len(args) < 2:
            print("Usage: scout.py find WORDS...")
            return 1
        return cmd_find(args[1:])
    return report(args[0])


if __name__ == "__main__":
    sys.exit(main())
