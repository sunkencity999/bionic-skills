---
name: wrench-bridge
display-name: Wrench Bridge
description: "wrench is a sysadmin agent for this Mac. When it is installed, read before checking machine health, drift, security posture, CVEs, backups, certificates, or compliance, and whenever the user mentions wrench."
---
# Wrench Bridge

`wrench` is a command-line sysadmin agent (https://github.com/sunkencity999/wrench) that runs on this Mac. It watches the machine on a schedule, keeps history, and stores its own findings. Ask it before you collect the same facts by hand: it already has the baseline and the trend, which a one-off command cannot give you.

Run it with the shell tool as `wrench <command>`. If the shell cannot find it, use `~/.local/bin/wrench`. If that is missing too, wrench is not installed and this skill does not apply: use the `mac-security-audit` and `mac-system-triage` skills instead.

## How to call it

- Add `--json` when the command supports it. You get structured output that is easy to read correctly.
- Add `--no-llm` when the command supports it. wrench then runs its deterministic checks and skips its own model call, which is faster and does not compete with you for the local model. You do the interpreting.
- Commands that call wrench's model (`ask`, `explain`, a patrol without `--no-llm`) can take minutes. Set the shell timeout to 300000 ms for them.
- For any command or option not listed here, run `wrench <command> --help` once and read it. Do not guess options.

## Commands you may run freely (read-only)

| Need | Command |
|---|---|
| Health right now | `wrench status --json` |
| One 0 to 100 health score with reasons | `wrench score --json` |
| Unread alerts | `wrench notifications --json` |
| Full check of everything | `wrench patrol --no-llm --json` |
| What changed on this machine since the last scan | `wrench drift --json` |
| Security posture: logins, privilege drift, listeners | `wrench security --no-llm --no-cve --no-notify --json` |
| Known vulnerabilities in installed packages | `wrench cve --no-llm` |
| What will run out, and when (disk, memory, certificates) | `wrench forecast --no-llm --json` |
| Did the backups run | `wrench backups --no-llm --no-notify --json` |
| Hardening baseline check | `wrench comply --json` |
| Certificate inventory | `wrench certs --json` |
| What is this service, port, pid, or path | `wrench explain <name>`, `wrench explain :8080`, `wrench explain 1234` |
| A question in plain words | `wrench ask "why is swap usage high?"` |
| What wrench remembers | `wrench memory --json`, `wrench memory search <words>` |
| Its scheduled jobs and their history | `wrench jobs --json`, `wrench jobs log` |
| Is its audit trail intact | `wrench audit verify` |

Prefer `wrench notifications` over `wrench report`: `report` marks the user's alerts as read. Do not add `--mark-read` unless the user asks.

## Ask the user first

These change the machine or change what wrench is allowed to do:

- `wrench fixxer` (applies fixes). `wrench fixxer --dry-run` is safe and shows what it would do.
- `wrench blueprint` (applies configuration).
- `wrench certs renew`.
- `wrench backups --restore-test`.
- `wrench jobs add`, `rm`, `pause`, `resume`, `run`.
- `wrench remember "..."` and `wrench memory forget|pin`. Use them when the user asks you to tell wrench something.

When the user approves one of these, read the `ops-change-control` skill and follow it.

## Never run

- `wrench approve`, `wrench approvals`, `wrench memory approve`, `wrench jobs approve`. Approval is the human's second channel. An agent approving its own requests defeats it.
- `wrench policy <tier>` with a tier name, `wrench fixxer --setup-auto`, or `--auto`. These widen what wrench may do alone. `wrench policy` with no argument only shows the current tier and is fine.
- `wrench security accept` and `wrench comply accept`. These declare the current state acceptable, which is the user's decision.
- `wrench password`, `wrench telemetry`, `wrench fleet`, `install-service`. These are setup the user does.
- `wrench chat`, `wrench watch`, `wrench web`, `wrench mcp`, `wrench heartbeat --loop`. They are interactive or run forever and will hang the shell tool.

## Using the answers

- Report wrench's findings as wrench's findings, and say when you checked one yourself.
- If wrench and your own check disagree, show both results. Do not pick one silently.
- wrench has its own memory. Yours is the `memory` skill. When wrench tells you a lasting fact about this machine, save it to your memory too, so you have it without asking again.
- After acting on a wrench finding, log it: `python3 ~/.lmstudio/skills/memory/mem.py log "..." --tags wrench`.
