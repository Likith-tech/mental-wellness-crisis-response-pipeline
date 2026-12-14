#!/usr/bin/env bash
# Demo: the whole SOP pipeline story end-to-end in under 3 minutes.
# Run from the project root after setup (see README.md quickstart):
#   bash scripts/demo.sh
# What it shows: manual build -> validate -> tests -> full mock pipeline ->
# targeted repair -> resume -> metrics -> compare -> web UI smoke test
# (real HTTP requests, incl. the fault-injection demo and run history).
set -e
cd "$(dirname "$0")/.."

PY="${PYTHON:-.venv/bin/python}"
if ! [ -x "$PY" ]; then PY="python3"; fi
export PYTHONPATH=src

echo "== 1. Build the SOP manual (5 chapter PDFs + schema appendix) =="
"$PY" scripts/build_manual.py

echo
echo "== 2. Validate the manual before generation =="
"$PY" -m sop_pipeline --mode validate | tail -2

echo
echo "== 3. Tests (incl. all 13 fault-injection scenarios) =="
"$PY" -m unittest discover -s tests 2>&1 | tail -3

echo
echo "== 4. Full pipeline, mock mode (generate + audit, all chapters) =="
"$PY" -m sop_pipeline --mode both

echo
echo "== 5. Targeted repair: regenerate + re-audit only CH-03 =="
"$PY" -m sop_pipeline --mode both --chapter CH-03 --force

echo
echo "== 6. Resume: second run skips finished chapters =="
"$PY" -m sop_pipeline --mode both --resume

echo
echo "== 7. Metrics across the recorded runs (Section 3D) =="
"$PY" -m sop_pipeline --mode metrics | head -12

echo
echo "== 8. Live fault-injection demo (CLI, scenario 05) =="
"$PY" -m sop_pipeline --mode fault --fault-id 05 | grep -E 'fault 05|result:'

echo
echo "== 9. Compare the first two recorded runs =="
"$PY" -c "
import json, subprocess, sys
from pathlib import Path
records = []
for p in Path('runs').glob('*.json'):
    records.append(json.loads(p.read_text()))
records.sort(key=lambda r: (r.get('timestamp', ''), r['run_id']))
ids = [r['run_id'] for r in records]
print('recorded runs:', len(ids))
if len(ids) >= 2:
    sys.exit(subprocess.call([sys.executable, '-m', 'sop_pipeline',
                              '--mode', 'compare', '--run-a', ids[0],
                              '--run-b', ids[1]]))
"

echo
echo "== 10. Generation-only and audit-only modes =="
"$PY" -m sop_pipeline --mode generate --chapter CH-02 --force
"$PY" -m sop_pipeline --mode audit --chapter CH-02

echo
echo "== 11. Web UI smoke test (real HTTP requests) =="
"$PY" app.py &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true' EXIT
sleep 2
curl -s http://127.0.0.1:5000/api/status | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('status: chapters =', len(d['chapters']), '| publication =', (d['publication'] or {}).get('publishable'))"
curl -s http://127.0.0.1:5000/api/chapter/CH-03 | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('CH-03:', d['chapter']['title'], '| audit passed =', d['audit']['passed'])"
curl -s http://127.0.0.1:5000/api/evidence/CH-03 | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('CH-03 evidence:', [e['source_id'] for e in d['evidence']])"
curl -s http://127.0.0.1:5000/api/runs | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('run history:', d['count'], 'run(s) recorded')"
curl -s http://127.0.0.1:5000/api/faults | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('fault scenarios:', len(d['faults']))"
curl -s -X POST http://127.0.0.1:5000/api/fault -H 'Content-Type: application/json' -d '{"fault_id":"13"}' | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('fault 13 live:', d['passed'], '|', d['actual'])"
curl -s -o /dev/null -w 'download chapter JSON: %{http_code}\n' http://127.0.0.1:5000/api/download/chapter/CH-01
kill $SERVER_PID
trap - EXIT

echo
echo "== Done. Publication: $( "$PY" -c "import json; print(json.load(open('out/publication.json'))['publishable'])" ) =="
echo "Outputs: out/*.json  checkpoints/*.json  runs/*.json  (see README.md for the tour)"
