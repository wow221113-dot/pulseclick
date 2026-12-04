#!/usr/bin/env bash
# macOS / Linux launcher:  bash run.sh
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "Install Python 3 first: https://www.python.org/downloads/"; exit 1; }
[ -d .venv ] || python3 -m venv .venv || { echo "On Debian/Ubuntu run: sudo apt install python3-venv python3-tk"; exit 1; }
source .venv/bin/activate
pip install -q -r requirements.txt
python pulseclick.py
