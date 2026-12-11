---
name: mac-automator
description: Control Mac apps and settings — send a notification, create calendar events or reminders, read upcoming events, toggle dark mode, set volume, open apps/URLs. Uses osascript.
---
# Mac Automator (AppleScript bridge)
1. Notify: `osascript -e 'display notification "msg" with title "Bionic"'`.
2. Reminder: `osascript -e 'tell app "Reminders" to make new reminder with properties {name:"X", due date:date "12/25/2026 9:00 AM"}'`.
3. Calendar event: tell app "Calendar", `make new event at end of events of calendar "Home" with properties {summary:"X", start date:..., end date:...}`. Read today: ask Calendar for events whose start date is in today's range.
4. Dark mode: `osascript -e 'tell app "System Events" to tell appearance preferences to set dark mode to not dark mode'`. Volume: `osascript -e 'set volume output volume 40'`.
5. First use of Reminders/Calendar triggers a macOS permission prompt — tell the user to click Allow. Never read Messages/Mail content unless explicitly asked.
