#!/bin/bash
# Double-click on a Mac: takes the report screenshots (Figures 10-13) with a real browser engine (WebGL).
# First run installs a private Python environment and Chromium (~200 MB) in ~/Library/Application Support/guayas-figs.
# Put capture_figs.py in the same folder as this file.  Optional: pass a cycle, e.g.  ./Figuras_informe.command --cycle 2026112900
set -e
cd "$(dirname "$0")"
APP="$HOME/Library/Application Support/guayas-figs"
if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 is missing. Install it with:  xcode-select --install   (or from python.org), then run this again."; read -r _; exit 1
fi
if [ ! -x "$APP/venv/bin/python" ]; then
  echo "First run: installing Playwright and Chromium (a few minutes)..."
  mkdir -p "$APP"
  python3 -m venv "$APP/venv"
  "$APP/venv/bin/pip" install --quiet --upgrade pip playwright==1.49.1
  "$APP/venv/bin/python" -m playwright install chromium
fi
"$APP/venv/bin/python" capture_figs.py "$@"
echo; echo "Press Return to close."; read -r _
