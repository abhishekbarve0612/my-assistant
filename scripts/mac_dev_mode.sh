#!/bin/bash
# Run the Mac app from this source checkout instead of the copy inside the app, so a
# `git pull` updates it with no 450 MB rebuild.
#
#   scripts/mac_dev_mode.sh on [CHECKOUT]   use CHECKOUT (default: this repository)
#   scripts/mac_dev_mode.sh off             use the copy inside the app again
#   scripts/mac_dev_mode.sh status
#
# The app's own Python packages stay the ones it was built with, so a new dependency in
# pyproject.toml still needs a rebuild. The interface is served from CHECKOUT/web/dist: run
# `npm --prefix web run build` after changing web code. Restart services from the menu bar
# (or reopen the app) after switching.
set -euo pipefail

SUPPORT="${ASSISTANT_DESKTOP_HOME:-$HOME/Library/Application Support/Personal Assistant}"
FILE="$SUPPORT/dev-source.txt"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

case "${1:-status}" in
  on)
    target="$(cd "${2:-$HERE}" && pwd)"
    if [ ! -f "$target/src/assistant/__init__.py" ]; then
      echo "$target has no src/assistant: not a checkout of the assistant." >&2
      exit 1
    fi
    if [ ! -f "$target/web/dist/index.html" ]; then
      echo "Note: $target/web/dist is missing; run: npm --prefix web run build" >&2
    fi
    mkdir -p "$SUPPORT"
    printf '%s\n' "$target" > "$FILE"
    echo "Development mode on: the app runs $target. Restart services from the menu bar."
    ;;
  off)
    rm -f "$FILE"
    echo "Development mode off: the app runs its bundled copy. Restart services from the menu bar."
    ;;
  status)
    if [ -f "$FILE" ]; then
      echo "Development mode on: $(cat "$FILE")"
    else
      echo "Development mode off (the bundled copy runs)."
    fi
    ;;
  *)
    echo "usage: $0 on [CHECKOUT] | off | status" >&2
    exit 2
    ;;
esac
