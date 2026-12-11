---
name: brew-ops
description: Install, update, or clean up software with Homebrew — "install X", "update everything", "free up space from brew", "what's outdated".
---
# Homebrew Ops
1. Verify brew exists (`which brew`); if missing, offer the official installer command from brew.sh and stop for approval.
2. Install: prefer `brew install <formula>`; GUI apps via `brew install --cask <app>`. Search first with `brew search <term>` if unsure of the name.
3. Update flow: `brew update && brew outdated` → show the list → on approval `brew upgrade`. Cleanup: `brew cleanup -s` and report space freed.
4. Health: `brew doctor` when anything misbehaves. Never run with sudo.
