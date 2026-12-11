---
name: media-convert
description: Convert, resize, or compress images/video/audio — HEIC to JPG, PNG to PDF, resize for web, video to mp3/gif, shrink a video. Uses built-in sips/afconvert; ffmpeg when present.
---
# Media Convert
1. Images (built-in `sips`, no install): HEIC→JPG `sips -s format jpeg in.heic --out out.jpg`; resize `sips -Z 1600 in.jpg --out out.jpg`; batch: loop over files, never overwrite originals — always write new files or a `converted/` subfolder.
2. Audio (built-in): `afconvert in.wav -o out.m4a -f m4af -d aac`.
3. Video/gif/mp3: check `which ffmpeg` first. Missing → offer `brew install ffmpeg`. Shrink: `ffmpeg -i in.mp4 -vcodec libx264 -crf 28 out.mp4`. To mp3: `ffmpeg -i in.mp4 -q:a 2 out.mp3`.
4. Always report before/after file sizes (`ls -lh`).
