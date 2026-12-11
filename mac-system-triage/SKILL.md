---
name: mac-system-triage
description: Mac feels slow, hot, loud, low battery, low disk, or network is flaky — run a full health snapshot and diagnose. Produces a prioritized findings report.
---
# Mac System Triage
1. Run, in one pass: `df -h /` (disk), `vm_stat | head -8` (memory pressure), `top -l 1 -n 8 -o cpu -stats pid,command,cpu,mem` (hot processes), `pmset -g batt` (battery), `uptime` (load).
2. Thermals/throttling: `pmset -g therm`. Network quality: `networkquality -s` (takes ~20s, only when network is the complaint).
3. Disk hogs when space is low: `du -xh -d 2 ~ 2>/dev/null | sort -rh | head -15`.
4. Report findings as a table: symptom → evidence (number from a command) → fix. Severity-order them. Never kill processes or delete files without asking; suggest the exact command instead.
