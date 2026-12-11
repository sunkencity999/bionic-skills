---
name: mac-security-audit
display-name: Mac Security Audit
description: "Audit this Mac's security posture: listening ports, firewall, SIP, Gatekeeper, FileVault, launch agents and daemons, sudo, and sharing services, with changes since the last audit. Use for 'is my Mac secure', 'what is listening', 'what changed'."
---
# Mac Security Audit

One read-only script collects the facts, flags what matters, and compares the result with the previous audit. It changes nothing on the system.

## Run it

```
python3 ~/.lmstudio/skills/mac-security-audit/audit.py --sudo
```

| Option | Effect |
|---|---|
| `--sudo` | Includes listeners owned by root and other users. It uses passwordless sudo for one read-only `lsof` call. Without it you see only this user's processes. |
| `--full` | Also lists every listener and every launch agent and daemon. |
| `--no-save` | Does not store this run as the new baseline. Use it when you only want a look. |

Each run without `--no-save` becomes the baseline that the next run is compared against. Keep using `--sudo` or keep leaving it out: listeners from the two kinds of run are not compared with each other.

## Read the output

- **FINDINGS** are sorted by level. `HIGH` means a core protection is off. `MEDIUM` means something is reachable or permissive and needs a reason to be that way. `INFO` is context.
- **CHANGES** lists what differs from the last audit: `+ new`, `- gone`, and `~` for a setting that flipped. A new listener or launch item that nobody installed on purpose is the most important thing this audit can find.
- A listener marked `(network)` accepts connections from other machines. One on `127.0.0.1` or `[::1]` does not.

## Investigate before you judge

For each `MEDIUM` finding and each `+ new` change, find out what it is before calling it a problem:

- A listener: `lsof -nP -iTCP:<port> -sTCP:LISTEN` for the process, then `ps -p <pid> -o pid,user,lstart,command`. If wrench is installed, `wrench explain :<port>` gives a second opinion.
- A launch item: read its plist, then check the program with `codesign -dv --verbose=2 <program path>` to see who signed it.
- Check memory with `python3 ~/.lmstudio/skills/memory/mem.py recall "<name>"`. The journal may show that an earlier session installed it on purpose.

## Report

Give the user a short table: finding, evidence, and your recommendation. Put anything new and unexplained first. Separate what you checked from what you assume. Passwordless sudo and developer services listening on the network are often deliberate on a developer's machine, so present them as things to confirm.

Do not fix anything from this skill. A fix such as binding a service to localhost or turning on the firewall is a system change: read the `ops-change-control` skill and follow it.

When the user confirms that a finding is intended, save that so it is not raised again:

```
python3 ~/.lmstudio/skills/memory/mem.py remember "Postgres listening on the network on port 5432 is intended, for the lab VLAN" --tags security,accepted
```

After the audit, log it: `python3 ~/.lmstudio/skills/memory/mem.py log "Security audit: 2 medium findings, no unexplained changes" --tags security`.
