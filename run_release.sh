#!/usr/bin/env bash
# Reproduce the full release drill and the gate unit tests.
set -euo pipefail
cd "$(dirname "$0")"

echo "== baseline scaffold commands (unchanged examples) =="
python3 -m changebook examples/catalog.json show practice
python3 -m changebook examples/catalog.json preview examples/proposal.json

echo "== run release drills (writes release/runs + release/OUTCOMES.json) =="
python3 run_release.py

echo "== unit tests =="
python3 -m unittest discover -s tests -v
