#!/usr/bin/env bash
# macOS / Linux launcher: double-click (macOS) or run ./LyricViz.command
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up LyricViz. This takes a minute..."
  python3 -m venv .venv || { echo "Python 3.10+ is needed (python.org)"; read -r; exit 1; }
  .venv/bin/python -m pip install --upgrade pip
fi
# (re)install components whenever requirements.txt changes (first run, or after an update)
if ! cmp -s requirements.txt .venv/req.stamp; then
  echo "Installing LyricViz components..."
  .venv/bin/python -m pip install -r requirements.txt || { read -r; exit 1; }
  cp requirements.txt .venv/req.stamp
fi
exec .venv/bin/python -m lyricviz_app "$@"
