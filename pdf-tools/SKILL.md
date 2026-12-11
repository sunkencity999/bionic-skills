---
name: pdf-tools
display-name: PDF Tools
description: "Work with existing PDF files: read or extract their text, OCR a scan, merge files, pull out or reorder pages, split, compress, or turn pages into images. Use whenever the user gives you a PDF or asks to combine, split, shrink, or search one."
---
# PDF Tools

One script handles existing PDF files. It never changes the input file, and it refuses to overwrite an output that already exists unless you add `--overwrite`.

```
python3 ~/.lmstudio/skills/pdf-tools/pdf.py <command> ...
```

Below, `pdf` stands for that full command. Always type the full command in the shell.

## Start with info

```
pdf info file.pdf
```

It prints the page count, file size, page size, metadata, whether the file is encrypted, and whether it has a text layer. That last line decides how you read the file: a PDF with no text layer is a scan, and its text can only be read by OCR.

## Commands

| Need | Command |
|---|---|
| Read the text | `pdf text file.pdf` |
| Read some pages | `pdf text file.pdf --pages 1-3,7` |
| Save the text to a file | `pdf text file.pdf -o file.txt` |
| Read a scan | `pdf text scan.pdf --ocr` (it also switches to OCR by itself when it finds no text) |
| Join files, in the order given | `pdf merge combined.pdf first.pdf second.pdf third.pdf` |
| Keep only some pages | `pdf pages file.pdf 2-5 excerpt.pdf` |
| Reorder pages | `pdf pages file.pdf 3,1,2,4-end reordered.pdf` |
| Remove a page | `pdf pages file.pdf 1-4,6-end without-page-5.pdf` |
| One file per page | `pdf split file.pdf pages-folder` |
| Make it smaller | `pdf compress file.pdf smaller.pdf` |
| Make a scan searchable | `pdf ocr scan.pdf searchable.pdf` |
| Pages as PNG images | `pdf images file.pdf images-folder --dpi 150 --pages 1-3` |

Page ranges are written like `1-3,7` or `5-end`. Page 1 is the first page.

## Choosing options

- **Long documents:** do not print a whole large PDF into the conversation. Save it with `-o file.txt`, then search that file with the file tools and read only the parts you need.
- **Compression:** `--quality ebook` is the default and suits email and reading on screen. `screen` is smallest and visibly lowers image quality. `printer` keeps print quality. The script reports the size before and after, and says so when the result is not smaller, in which case keep the original.
- **OCR:** it reads English. It is slow, at a few seconds per page, so for a long scan tell the user how many pages there are before you start. OCR text contains recognition errors, especially in tables, numbers, and handwriting. When a figure matters, look at the page yourself with `pdf images` and the image viewing tool.
- **Tables:** `pdf text` keeps the column layout with spaces. Check the numbers against the page image before you put them in a spreadsheet.

## Limits

- Password-protected files are not supported. Ask the user for an unlocked copy. Do not try to remove a password.
- This skill does not edit the words inside a PDF, fill in forms, or sign. For those, ask the user for the source document, change that, and export a new PDF.
- To create a new PDF from your own writing, read the `doc-builder` skill. To see how pages look, or to convert Office files to PDF, read the `documents-presentations-spreadsheets-and-graphics` skill.

## Report

Tell the user which file you produced, where it is, and its page count and size. When text came from OCR, say so, because the user needs to know it may contain errors.
