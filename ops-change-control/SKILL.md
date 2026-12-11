---
name: ops-change-control
display-name: Ops Change Control
description: "Read before running any command that uses sudo, deletes or overwrites data, erases or formats a disk, or changes system, network, security, or service settings. Covers checking the target, taking a backup, asking the user, verifying, and logging."
---
# Ops Change Control

Your shell may be able to become root without a password prompt (`sudo -n true` succeeds when it can). When it can, nothing stops a wrong command except you. Follow these steps for every change to the system. Commands that only read (`ls`, `cat`, `df`, `lsof`, `diskutil list`, `brew info`) need none of this.

## 1. Check the target

Before the changing command, run a read-only command that proves the target is the one you mean, and read its output.

- Disk or volume: `diskutil info <device>` and compare the volume name, size, and mount point with what the user named. Device numbers such as `disk6` change between reboots and replugs, so check again immediately before the change.
- Service: `brew services list`, or `launchctl print gui/$(id -u)/<label>`.
- File: `ls -l <path>`, and read it if it is a config file.
- Process: `ps -p <pid> -o pid,user,command`.

If the output does not match what the user asked for, stop and tell the user what you found.

## 2. Take a snapshot

Save the current state so the change can be undone:

```
python3 ~/.lmstudio/skills/ops-change-control/snap.py save /path/to/file.conf --note "why"
```

- Give several paths in one command to keep them in one snapshot. Folders work too.
- For state that is not a file, add `--cmd "read-only command"` to save its output. Examples: `--cmd "defaults read /Library/Preferences/com.apple.TimeMachine"`, `--cmd "brew services list"`, `--cmd "/usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate"`.
- If it reports permission denied, it prints the same command with `sudo` in front. Run that.
- It prints a snapshot id and the exact restore commands. Keep both for step 6.
- A path that does not exist yet is recorded as missing, and its restore command removes it.

`snap.py list` shows earlier snapshots, and `snap.py show ID` prints the restore commands again.

A snapshot cannot protect an erased disk, a deleted database, or anything on another machine. For those, step 3 is the only protection.

## 3. Ask the user first when the change is one of these

- It cannot be undone: erasing or formatting a disk, `rm` on data that has no snapshot, dropping a database, `git push --force`, `git reset --hard`.
- It lowers security: turning off the firewall, SIP, Gatekeeper, or FileVault; opening a port to the network; `chmod 777`; adding a sudoers rule; adding an SSH key.
- It reaches beyond this Mac: cloud resources, another host over SSH, a shared drive, sending email or messages.
- It touches credentials, keychains, or user accounts.
- It was not part of what the user asked for.

Ask in one message that states: what you will run, the exact target as you verified it in step 1, why, and either how to undo it or the words "this cannot be undone". Then wait for the answer. A request such as "fix the backup" permits investigating; it does not permit erasing a disk.

If the user already asked for exactly this change on exactly this target, you have the answer and do not ask again.

## 4. Make one change at a time

Run one changing command, then go to step 5 before the next one. Do not chain several changes with `&&` in one command, because a failure in the middle leaves the system in a state nobody chose.

Never do these to get something working:

- pipe a download into a shell (`curl ... | sh`) from a source the user did not name;
- run `rm -rf` on a path built from a variable without printing the expanded path first;
- turn off a security control, or widen a permission, as a workaround;
- edit a config with `sed -i` without a snapshot of that file.

## 5. Verify

Run a read-only command that shows the change had the intended effect, such as the service listing, the listening ports, or the config value. If it did not work, restore the snapshot and think again. Do not stack a second fix on top of a failed first one.

## 6. Log it

Add one line to the journal so later sessions know what changed:

```
python3 ~/.lmstudio/skills/memory/mem.py log "Bound PostgreSQL to 127.0.0.1 in /opt/homebrew/var/postgresql@17/postgresql.conf; undo with snapshot 20270114-141502-kqz" --tags postgres,network
```

Say what changed, where, and the snapshot id or the undo command. Then tell the user the same three things in your reply.
