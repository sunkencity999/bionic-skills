---
name: doc-builder
display-name: Document Builder
description: "Write a new report, memo, proposal, or guide and deliver it as a styled Word document, PDF, or web page. Use when the user asks you to write or produce a document from scratch. You write Markdown and one command builds the file."
---
# Document Builder

To produce a new document, write the content as Markdown and let the build script turn it into the finished file. You never construct Word or PDF structure by hand, so the result is consistent every time.

To change a document that already exists (edit a DOCX, add comments or tracked changes, fill a template), read the `documents-presentations-spreadsheets-and-graphics` skill. This skill is for new documents.

## Steps

1. Agree on the document with the user when it is not obvious: who reads it, what they should decide or do after reading, and roughly how long it should be.
2. Write the Markdown file in the working directory or the scratchpad, for example `report.md`.
3. Build it:
   ```
   python3 ~/.lmstudio/skills/doc-builder/build.py report.md --to docx
   ```
4. Check the result (see "Check before you deliver").
5. Give the user the file: link it, and use `deliver_file_to_user` if it was built in the scratchpad.

## Build options

| Option | Effect |
|---|---|
| `--to docx` | Word document with the house style (default). |
| `--to pdf` | PDF, typeset directly. |
| `--to html` | One self-contained web page that works in light and dark mode. |
| `--toc` | Adds a table of contents. Use it for documents longer than about three pages. |
| `--numbered` | Numbers the headings (1, 1.1, 1.2). |
| `--title "..."`, `--author "..."`, `--date "..."` | Sets the title block. You can put these in the Markdown instead. |
| `-o path` | Output path. Without it, the file is written next to the Markdown. |
| `--overwrite` | Replaces an existing output file. Without it, the script writes `name-2`, `name-3`, and so on. |

The script prints the output path, size, word count, and for PDF the page count. If it prints warnings, fix the Markdown and build again.

## How to write the Markdown

Start the file with a title block:

```
---
title: Workstation Refresh Proposal
author: Alex Morgan
date: 2026-12-10
---
```

Put the user's own name in `author`. Leave the line out if you do not know it.

Then:

- `# Heading` for main sections, `## Heading` for subsections. Do not write the title as a heading: the title block already produces it.
- A blank line between paragraphs, and before and after every list, table, and code block. A missing blank line is the most common cause of a broken layout.
- Numbered steps as `1.`, `2.`, `3.`; bullets as `-`.
- Tables in pipe form. Put a colon in the separator row to align a column: `---:` for right-aligned numbers.
  ```
  | Option | Cost | Risk |
  |---|---:|---|
  | Keep current fleet | $0 | High |
  ```
- Code in fenced blocks with the language name after the opening fence.
- Images as `![Caption](path/to/image.png)`. The path is relative to the Markdown file.
- Footnotes as `[^1]` in the text and `[^1]: The note.` on its own line.
- A page break in Word or PDF: a line containing only `\newpage`.

## Write for the reader

- Put the conclusion or recommendation in the first section. A reader who stops after one page should know what you are asking of them.
- One idea per paragraph. Use a table when comparing options across the same criteria, and a numbered list for steps in order.
- Use only facts, numbers, and quotes that the user gave you or that you verified. Mark an estimate as an estimate.
- Leave out filler sections. If a heading would have one sentence under it, fold that sentence into another section.

## Check before you deliver

- PDF: read the page count from the build output. For a visual check, use the `pdf.render` tool described in the `documents-presentations-spreadsheets-and-graphics` skill.
- DOCX: use `office.render` from that same skill to see the pages. In Word, the table of contents fills in when the reader opens the file and accepts the prompt to update fields. Tell the user this when you used `--toc`.
- Read the output once for a title that appears twice, a table that ran off the page, or a list that turned into a paragraph. Each of these comes from the Markdown, so fix it there and rebuild.

## Changing the house style

The Word styling comes from `reference.docx` in this skill's folder. To change the font or the heading color for all future documents, run:

```
uv run --with python-docx python3 ~/.lmstudio/skills/doc-builder/make_template.py --font "Arial" --accent 1F4E79
```

Do this only when the user asks for a different house style. For a one-off look, the user can restyle the finished file in Word.
