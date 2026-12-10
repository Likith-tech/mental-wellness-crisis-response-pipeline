#!/usr/bin/env bash
# Demo: the whole SOP pipeline story end-to-end in under 3 minutes.
# Run from the project root after setup (see README.md quickstart):
#   bash scripts/demo.sh
# What it shows: manual build -> tests -> full mock pipeline -> targeted
# repair -> resume -> web UI smoke test (real HTTP requests).
set -e
cd "$(dirname "$0")/.."

PY="${PYTHON:-.venv/bin/python}"
if ! [ -x "$PY" ]; then PY="python3"; fi
export PYTHONPATH=src

echo "== 1. Build the SOP manual (5 chapter PDFs + schema appendix) =="
"$PY" scripts/build_manual.py

echo
echo "== 2. Tests (63 tests incl. all 13 fault-injection scenarios) =="
"$PY" -m unittest discover -s tests 2>&1 | tail -3

echo
echo "== 3. Full pipeline, mock mode (generate + audit, all chapters) =="
"$PY" -m sop_pipeline --mode both

echo
echo "== 4. Targeted repair: regenerate + re-audit only CH-03 =="
"$PY" -m sop_pipeline --mode both --chapter CH-03 --force

echo
echo "== 5. Resume: second run skips finished chapters =="
"$PY" -m sop_pipeline --mode both --resume

echo
echo "== 6. Generation-only and audit-only modes =="
"$PY" -m sop_pipeline --mode generate --chapter CH-02 --force
"$PY" -m sop_pipeline --mode audit --chapter CH-02

echo
echo "== 7. Web UI smoke test (real HTTP requests) =="
"$PY" app.py &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true' EXIT
sleep 2
curl -s http://127.0.0.1:5000/api/status | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('status: chapters =', len(d['chapters']), '| publication =', (d['publication'] or {}).get('publishable'))"
curl -s http://127.0.0.1:5000/api/chapter/CH-03 | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('CH-03:', d['chapter']['title'], '| audit passed =', d['audit']['passed'])"
curl -s http://127.0.0.1:5000/api/evidence/CH-03 | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('CH-03 evidence:', [e['source_id'] for e in d['evidence']])"
kill $SERVER_PID
trap - EXIT

echo
echo "== Done. Publication: $( "$PY" -c "import json; print(json.load(open('out/publication.json'))['publishable'])" ) =="
echo "Outputs: out/*.json  checkpoints/*.json  (see README.md for the tour)"
