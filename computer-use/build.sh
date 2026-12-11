#!/bin/sh
# Rebuild the `ui` helper from ui.swift. Needs the Xcode command line tools (xcode-select --install).
set -e
cd "$(dirname "$0")"
swiftc -O -o ui ui.swift
echo "Built $(pwd)/ui"
./ui check || true
