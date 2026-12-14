---
name: mac-scheduler
description: Set reminders, alarms, or scheduled/recurring jobs — "remind me at 3pm", "every morning at 9 do X", "run this script nightly", list or cancel scheduled jobs. Uses Reminders.app and launchd.
---
# Mac Scheduler

## One-off reminders -> Reminders.app (preferred: syncs to iPhone/Watch)
1. `osascript -e 'tell app "Reminders" to make new reminder with properties {name:"Call dentist", remind me date:date "12/8/2026 3:00 PM"}'`
2. Confirm back the exact parsed date/time. Relative times ("in 20 min"): compute the absolute time first with `date -v +20M "+%m/%d/%Y %I:%M %p"`.
3. First use triggers a macOS permission prompt — tell the user to click Allow.

## Recurring or scripted jobs -> launchd (NOT cron; launchd handles sleep/reboot)
1. All jobs use label prefix `com.bionic.<jobname>`. Plist lives at `~/Library/LaunchAgents/com.bionic.<jobname>.plist`. NEVER write to /Library or /System.
2. Template — write the plist, then load it:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.bionic.JOBNAME</string>
  <key>ProgramArguments</key><array>
    <string>/bin/bash</string><string>-c</string>
    <string>YOUR_COMMAND_HERE</string>
  </array>
  <key>StartCalendarInterval</key><dict>
    <key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer>
  </dict>
  <key>StandardOutPath</key><string>/tmp/com.bionic.JOBNAME.log</string>
  <key>StandardErrorPath</key><string>/tmp/com.bionic.JOBNAME.log</string>
</dict></plist>
```

3. Load: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.bionic.JOBNAME.plist`
4. Schedule variants: weekly -> add `<key>Weekday</key><integer>1</integer>` (0=Sun) inside StartCalendarInterval; every N seconds -> replace StartCalendarInterval with `<key>StartInterval</key><integer>3600</integer>`; multiple times/day -> make StartCalendarInterval an array of dicts.
5. Visible alert from a job: make the command `osascript -e 'display notification "msg" with title "Bionic reminder"'` (add `sound name "Glass"` to be audible).
6. Test immediately after loading: `launchctl kickstart gui/$(id -u)/com.bionic.JOBNAME` then check the /tmp log.

## List / cancel
- List bionic jobs: `launchctl list | grep com.bionic` and `ls ~/Library/LaunchAgents/com.bionic.*`
- Cancel: `launchctl bootout gui/$(id -u)/com.bionic.JOBNAME && rm ~/Library/LaunchAgents/com.bionic.JOBNAME.plist`
- A job must NOT retire itself from inside its own script: `launchctl bootout` can kill the running instance before later lines (like `rm`) ever execute, leaving orphan files. If a one-shot job truly needs to remove itself, do all file cleanup FIRST and make bootout the very last command — or better, leave retirement to the user or agent.
- Pending reminders: `osascript -e 'tell app "Reminders" to get name of reminders whose completed is false'`

## Rules
- Always echo back: what runs, when, and the exact cancel command.
- Only manage `com.bionic.*` jobs — never modify or remove any other LaunchAgent.
- Jobs that need network/files should fail quietly to their log, not spam notifications.
