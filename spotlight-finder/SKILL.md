---
name: spotlight-finder
description: Find files on the Mac — "where is that PDF/preso/screenshot/invoice", recently modified files, files by content keyword. Uses Spotlight index, so it is instant.
---
# Spotlight File Finder
1. By content: `mdfind "query terms" | head -20`. By name: `mdfind -name "partial-name" | head -20`.
2. Scope folders: `mdfind -onlyin ~/Documents "query"`. Recent: `mdfind 'kMDItemFSContentChangeDate >= $time.today(-7)' -onlyin ~ | head -20`.
3. By kind: add `kind:pdf`, `kind:presentation`, `kind:image` inside the query string. Screenshots live in `~/Desktop` or `~/Pictures` with names starting "Screenshot".
4. Return results as a short list with full paths; offer to open the winner with `open <path>` or reveal with `open -R <path>`.
