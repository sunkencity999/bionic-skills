# bionic-skills

Skills for Bionic, the desktop agent app from the makers of LM Studio. They give a local model long-term memory, task checkpoints that survive context compaction, guarded control of Mac apps, local vision, document and PDF tooling, research workflows, and a set of Mac administration routines.

The skills are written for small local models: short instructions, concrete commands, and anything that must be exact lives in a helper script. The helpers use only the Python 3.9+ standard library (plus one Swift file), so there is nothing to `pip install`.

## Status

These were built and used on one Mac (Apple Silicon, macOS, Bionic 1.2.6). The helper scripts were tested from the shell. How well an agent follows a skill depends on the model you run, and several skills have had little time in live sessions yet. Expect rough edges, and please open an issue when you find one.

## Install

```
git clone https://github.com/sunkencity999/bionic-skills.git
cd bionic-skills
./install.sh              # every skill
./install.sh memory checkpoint pdf-tools   # or only the ones you name
./install.sh --list       # see what is here
```

The installer copies skill folders into `~/.lmstudio/skills/`. If a skill of the same name is already there and differs, the old copy is moved to `~/bionic-memory/backups/skills-<time>/` first. Start a new Bionic session afterwards.

To remove a skill, delete its folder from `~/.lmstudio/skills/`. Your data is kept elsewhere (see below) and is not touched.

## The skills

### Memory and long tasks

| Skill | What it does | Needs |
|---|---|---|
| `memory` | Long-term memory across sessions: a small always-loaded core, searchable notes, and a dated journal, all plain Markdown. Refuses to store secrets. | nothing |
| `checkpoint` | Keeps the exact state of a long task (goal, your rules, decisions, facts, done, next) on disk, and reloads it after Bionic compacts the context or in a new session. | nothing; works best with `memory` |
| `deep-research` | Multi-source investigation with a notebook on disk and a cited report at the end. | a web tool; `web-siphon` recommended |
| `research-digest` | A short evidence-first digest for "X or Y" questions. | a web tool |

### Seeing and operating the Mac

| Skill | What it does | Needs |
|---|---|---|
| `computer-use` | Reads an app window as text (accessibility tree, with OCR as a fallback), then clicks, types, and picks menus. | Xcode command line tools to build; Accessibility and Screen Recording permission for Bionic |
| `local-vision` | Shows an image to a vision model in LM Studio and returns its answer or the screen position of a thing. The image never leaves the machine. | a vision model in LM Studio |
| `mac-automator` | Notifications, reminders, calendar events, dark mode, volume through AppleScript. | nothing |
| `mac-scheduler` | Reminders and recurring jobs with Reminders.app and launchd. | nothing |
| `spotlight-finder` | Finds files through the Spotlight index. | nothing |
| `media-convert` | Converts and resizes images, audio, and video. | `ffmpeg` for video |

### Web

| Skill | What it does | Needs |
|---|---|---|
| `web-siphon` | Routes web reading, extraction, crawling, browser scripting, and page watching through the Stealth Siphon toolkit. | [stealthsiphon](https://github.com/sunkencity999/stealthsiphon) cloned to `~/stealthsiphon`, Node.js |

### Documents

| Skill | What it does | Needs |
|---|---|---|
| `doc-builder` | The agent writes Markdown; one command turns it into a styled Word document, PDF, or web page. | `pandoc`; `xelatex` for PDF |
| `pdf-tools` | Reads, OCRs, merges, splits, reorders, compresses, and rasterizes existing PDFs. Never changes the input file. | `poppler`; `ghostscript` and `tesseract` for compress and OCR |
| `google-docs` | Which routes work for reading, changing, and creating Google Docs, Sheets, and Slides from Bionic. | Bionic's Google Drive connector |

### System administration

| Skill | What it does | Needs |
|---|---|---|
| `ops-change-control` | A routine for risky commands: check the target, snapshot, ask, verify, log. Includes a snapshot helper. | nothing |
| `mac-security-audit` | Listening ports, firewall, SIP, Gatekeeper, FileVault, launch agents, sudo, sharing services, with changes since the last audit. | nothing |
| `mac-system-triage` | A health snapshot when the Mac is slow, hot, or short on disk. | nothing |
| `brew-ops` | Install, update, and clean up with Homebrew. | Homebrew |
| `local-llm-ops` | Manage models in LM Studio: list, load, download, check memory fit, benchmark. | LM Studio's `lms` |
| `wrench-bridge` | Lets the agent ask the [wrench](https://github.com/sunkencity999/wrench) sysadmin agent instead of collecting the same facts by hand. | wrench |
| `project-scout` | Finds a project folder by name and reports how it is built, run, and tested. | nothing |
| `daily-briefing` | Calendar, email that needs action, recent work, and machine health in one briefing. | Bionic's Gmail and Calendar connectors |

### Building more

| Skill | What it does | Needs |
|---|---|---|
| `skill-builder` | How to design, write, test, and install a new Bionic skill, with `skillcheck.py` to scaffold and lint one. | nothing |

Homebrew installs for the optional tools: `brew install pandoc poppler ghostscript tesseract ffmpeg`. PDF output from `doc-builder` needs a TeX distribution that provides `xelatex`.

## Where your data lives

The skills keep their data outside the skill folders, in `~/bionic-memory/` (set `BIONIC_MEMORY_DIR` to move it):

| Path | Written by |
|---|---|
| `core.md`, `notes.md`, `journal.md`, `trash.md` | `memory` |
| `tasks/`, `tasks/done/` | `checkpoint` |
| `backups/` | `ops-change-control` snapshots and replaced skills |
| `computer-use/` | action log, a `STOP` switch, and your own list of blocked apps |
| `vision/config.json` | `local-vision` model choice |
| `stealthsiphon/` | crawl results and page watches |

Everything is plain text you can read and edit. Reinstalling or removing a skill never deletes it.

## Things to know before you use them

**memory** writes a managed block into the `AGENTS.md` of Bionic's own workspaces (under `~/.lmstudio/apps/bionic/`) so that core memory loads at the start of each session. It never edits project folders you open in Bionic; in those, the agent runs `mem.py wake` instead. `mem.py sync --remove` takes the block out.

**checkpoint** exists because Bionic compacts a full context into a generated summary, which keeps the outline and can lose exact values. The skill cannot trigger or prevent compaction. It gives the agent something exact to reload afterwards.

**computer-use** moves your pointer and types on your behalf, so read its `SKILL.md` before enabling it. Grant Bionic Accessibility and Screen Recording in System Settings, then restart Bionic. The helper refuses to operate Bionic itself, LM Studio, System Settings, Keychain Access, Passwords, terminals, common password managers, and macOS permission or password prompts. It never types into secure text fields, and it logs every action. Create the file `~/bionic-memory/computer-use/STOP` to halt it at once.

**web-siphon** tells the agent it may read any public web page without asking you first. Filling in forms, buying, posting, and using passwords still require your say-so, and Stealth Siphon respects `robots.txt` and refuses private and local addresses. If you want a stricter stance, edit the "Reading the public web needs no permission" section of its `SKILL.md`. Connect the toolkit to Bionic as an MCP server with the command `~/.lmstudio/skills/web-siphon/siphon` (written as a full path) and the argument `mcp`; the skill also explains this to the agent.

**local-vision** needs a model that LM Studio reports as vision-capable. For a GGUF model that means the matching `mmproj-*.gguf` file sits in the same folder as the model file. Without it LM Studio loads the model as text-only.

**ops-change-control** and **mac-security-audit** mention `sudo`. Neither runs it without the agent being told to ask you first, and the audit uses it for one read-only `lsof` call, only with `--sudo`.

## Writing your own

`skill-builder` is both a skill for the agent and a tool for you:

```
python3 skill-builder/skillcheck.py new my-skill .    # scaffold ./my-skill
python3 skill-builder/skillcheck.py check my-skill    # lint it
```

The conventions used here: the folder name is the skill name, the description says when to use the skill in under 300 characters, the body is written as plain instructions for a small model, anything deterministic goes into a standard-library helper, and data lives under `~/bionic-memory/`.

## License

MIT, © 2026 Christopher Bradford. See [LICENSE](LICENSE).
