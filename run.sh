#!/usr/bin/env bash
# macOS / Linux: ./run.sh   (first time: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)
cd "$(dirname "$0")" && exec .venv/bin/python run.py "$@"
