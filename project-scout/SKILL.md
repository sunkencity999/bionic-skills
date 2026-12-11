---
name: project-scout
display-name: Project Scout
description: "Find one of the user's projects by name and learn how it is built, run, and tested: stack, virtual environment, Docker, scripts, git state. Read before working in a project folder you have not seen in this session."
---
# Project Scout

The user's home directory holds more than a hundred separate projects. Each has its own stack, dependencies, and way to run. Orient yourself with the steps below before you run or edit anything in one of them.

## 1. Check memory

```
python3 ~/.lmstudio/skills/memory/mem.py recall "<project name>"
```

If a note already says where the project is and how to run it, use that and go to step 3 to confirm it is still true.

## 2. Find the folder

```
python3 ~/.lmstudio/skills/project-scout/scout.py find <words from the name>
```

It lists matching folders one or two levels below the home directory, with the kind of project in each. The match ignores case, spaces, and dashes, so `find photo sorter` finds `photoSorter`. If several folders match, pick by the kind shown, or ask the user which one they mean.

## 3. Scout the folder

```
python3 ~/.lmstudio/skills/project-scout/scout.py <path>
```

The report covers git state, README summary, the Node, Python, .NET, Rust, or Go setup, Docker, Makefile targets, config files, and a HOW TO RUN section. It only reads.

Then read the project's own instructions, in this order when they exist: `AGENTS.md` or `CLAUDE.md`, then `README.md`. Those files outrank this skill.

## 4. Rules for working in a project

- Treat the project folder as the root. Run commands with that folder as the working directory.
- Python: activate the project's virtual environment with the `source` line from the report before any `python` or `pip` command. If there is none, create one inside the project. Never install packages into the system Python.
- Docker: when the report shows a compose file, check the README before starting services by hand. If compose is the documented way to run the project, use `docker compose up`.
- Node: use the package manager the report names. If it says dependencies are not installed, install them first.
- `.env` files hold secrets. Never print them, copy their values into chat, or save them to memory.
- Git: if the report shows uncommitted files, those are the user's work in progress. Do not revert, stash, or overwrite them.
- If a sub-project list appears, the folder is a container. Scout the sub-project you need.

## 5. Save what you learned

After the first scout of a project, save one note so the next session skips the search:

```
python3 ~/.lmstudio/skills/memory/mem.py remember "photoSorter is at ~/photoSorter: FastAPI + Docker photo organizer; run with docker compose up; tests with pytest in venv/" --tags photosorter,project
```

Put the location, what it is, how to run it, and how to test it in that one memory. If a later scout shows the note is out of date, fix it with `mem.py update ID "..."`.
