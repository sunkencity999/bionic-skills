#!/bin/bash
# Install Bionic skills from this repository into Bionic's skills folder.
#
#   ./install.sh                 install every skill
#   ./install.sh memory pdf-tools   install only the named skills
#   ./install.sh --list          list the skills in this repository
#
# A skill that is already installed and differs is moved to a backup folder first,
# so nothing is lost. Set BIONIC_SKILLS_DIR to install somewhere else.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${BIONIC_SKILLS_DIR:-$HOME/.lmstudio/skills}"
BACKUP="${BIONIC_MEMORY_DIR:-$HOME/bionic-memory}/backups/skills-$(date +%Y%m%d-%H%M%S)"

all_skills() {
  for d in "$SRC"/*/; do
    [ -f "$d/SKILL.md" ] && basename "$d"
  done
}

if [ "${1:-}" = "--list" ]; then
  for s in $(all_skills); do
    printf '%-22s %s\n' "$s" "$(sed -n 's/^description: *//p' "$SRC/$s/SKILL.md" | head -1 | tr -d '"' | cut -c1-90)"
  done
  exit 0
fi
if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

if [ "$#" -gt 0 ]; then
  SKILLS="$*"
else
  SKILLS="$(all_skills)"
fi

mkdir -p "$DEST"
installed=0
for s in $SKILLS; do
  case "$s" in
    */*|.*|"") echo "Skipping '$s': not a skill name." >&2; continue ;;
  esac
  if [ ! -f "$SRC/$s/SKILL.md" ]; then
    echo "No skill named '$s' in this repository. Run ./install.sh --list" >&2
    exit 1
  fi
  if [ -e "$DEST/$s" ]; then
    if diff -rq -x ui -x __pycache__ -x .DS_Store "$SRC/$s" "$DEST/$s" >/dev/null 2>&1; then
      echo "unchanged  $s"
      continue
    fi
    mkdir -p "$BACKUP"
    mv "$DEST/$s" "$BACKUP/$s"
    echo "updated    $s   (previous copy kept in $BACKUP/$s)"
  else
    echo "installed  $s"
  fi
  mkdir -p "$DEST/$s"
  cp -R "$SRC/$s/." "$DEST/$s/"
  rm -rf "$DEST/$s/__pycache__"
  installed=$((installed + 1))
done

# computer-use ships as Swift source. Build its helper where it is installed.
if [ -f "$DEST/computer-use/ui.swift" ] && [ ! -x "$DEST/computer-use/ui" -o "$DEST/computer-use/ui.swift" -nt "$DEST/computer-use/ui" ]; then
  if command -v swiftc >/dev/null 2>&1; then
    echo "Building the computer-use helper (takes about a minute)..."
    if (cd "$DEST/computer-use" && swiftc -O -o ui ui.swift); then
      echo "built      computer-use/ui"
    else
      echo "The computer-use helper did not build. Run $DEST/computer-use/build.sh to see why." >&2
    fi
  else
    echo "note: computer-use needs the Xcode command line tools. Run 'xcode-select --install', then $DEST/computer-use/build.sh"
  fi
fi

echo
echo "$installed skill(s) written to $DEST"
echo "Start a new Bionic session to pick them up. See README.md for what each skill needs."
