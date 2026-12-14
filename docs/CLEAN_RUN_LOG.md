# Clean-Run Log — exact commands and observed output

Run on 10 December 2026 from a **truly fresh copy** of the project
(`/tmp/clean-sop-pipeline`, copied with `tar`, excluding `.venv`, `out/`,
`checkpoints/`, `__pycache__`). Fresh virtual environment, pinned
dependencies installed from `requirements.txt`. Python 3.12.3.
Every command below was run; nothing here is claimed without having
been run. (Form fields 2.6 / 2.7.)

## 1. Fresh copy and environment

```bash
rm -rf /tmp/clean-sop-pipeline && mkdir -p /tmp/clean-sop-pipeline
cd ~/workspace/johan-brown-assessment
tar --exclude='.venv' --exclude='out' --exclude='checkpoints' \
    --exclude='__pycache__' --exclude='.git' -cf - . \
  | tar -xf - -C /tmp/clean-sop-pipeline
cd /tmp/clean-sop-pipeline
python3 --version
python3 -m venv .venv
.venv/bin/pip install --quiet -r requirements.txt
.venv/bin/pip list | grep -i -E "reportlab|pypdf|flask|gunicorn"
```

Observed:

```
Python 3.12.3
Flask              3.1.3
gunicorn           27.0.1
pypdf              7.3.1
reportlab          5.1.3
```

## 2. Build the manual

```bash
export PYTHONPATH=src
.venv/bin/python scripts/build_manual.py
```

Observed:

```
built CH-01-scope-definitions-emergency-sequencing.pdf
built CH-02-identification-and-triage.pdf
built CH-03-immediate-response-and-escalation.pdf
built CH-04-roles-communication-documentation.pdf
built CH-05-aftercare-review-improvement.pdf
wrote /tmp/clean-sop-pipeline/manual/MANIFEST.json
manual version 1.0.0, 5 chapters + appendix
```

## 3. Test suite

```bash
.venv/bin/python -m unittest discover -s tests
```

Observed:

```
Ran 63 tests in 2.826s
OK
```

63 tests, all offline, stdlib `unittest` only — including all 13
fault-injection scenarios from the assessment spec section 2.1.

## 4. Full mock pipeline

```bash
.venv/bin/python -m sop_pipeline --mode both; echo "EXIT=$?"
```

Observed:

```
run e31cf0154e84  mode=both  provider=mock (mock-deterministic-v1)
  CH-01: PASSED  score=100.0
  CH-02: PASSED  score=100.0
  CH-03: PASSED  score=100.0
  CH-04: PASSED  score=100.0
  CH-05: PASSED  score=100.0
publication: ALLOWED (aggregate 100.0)
  - all chapters passed and aggregate 100.0 >= 70
report: out/run_report.json
EXIT=0
```

## 5. Generation-only, then audit-only

```bash
rm -rf out checkpoints
.venv/bin/python -m sop_pipeline --mode generate
.venv/bin/python -m sop_pipeline --mode audit; echo "EXIT=$?"
```

Observed (generation-only):

```
run dddd03b4ea33  mode=generate  provider=mock (mock-deterministic-v1)
  CH-01: GENERATED
  CH-02: GENERATED
  CH-03: GENERATED
  CH-04: GENERATED
  CH-05: GENERATED
publication: BLOCKED (aggregate 0.0)
  - no chapters scored
```

Observed (audit-only):

```
run bfa1143dceeb  mode=audit  provider=mock (mock-deterministic-v1)
  CH-01: PASSED  score=100.0
  CH-02: PASSED  score=100.0
  CH-03: PASSED  score=100.0
  CH-04: PASSED  score=100.0
  CH-05: PASSED  score=100.0
publication: ALLOWED (aggregate 100.0)
  - all chapters passed and aggregate 100.0 >= 70
EXIT=0
```

## 6. Resume

```bash
.venv/bin/python -m sop_pipeline --mode both --resume; echo "EXIT=$?"
```

Observed:

```
run 4f8151e21feb  mode=both  provider=mock (mock-deterministic-v1)
  CH-01: PASSED  score=100.0  (already PASSED with matching input hash)
  CH-02: PASSED  score=100.0  (already PASSED with matching input hash)
  CH-03: PASSED  score=100.0  (already PASSED with matching input hash)
  CH-04: PASSED  score=100.0  (already PASSED with matching input hash)
  CH-05: PASSED  score=100.0  (already PASSED with matching input hash)
publication: ALLOWED (aggregate 100.0)
EXIT=0
```

## 7. Targeted repair (one chapter only)

```bash
.venv/bin/python -m sop_pipeline --mode both --chapter CH-03 --force; echo "EXIT=$?"
```

Observed:

```
run ee242f99bd10  mode=both  provider=mock (mock-deterministic-v1)
  CH-03: PASSED  score=100.0
publication: ALLOWED (aggregate 100.0)
  - all chapters passed and aggregate 100.0 >= 70
EXIT=0
```

## 8. Real LLM provider without a key (code-verified only)

```bash
.venv/bin/python -m sop_pipeline --mode both --provider openai; echo "EXIT=$?"
```

Observed (stderr):

```
error: OpenAI provider requested but no API key is set (set SOP_LLM_API_KEY in .env)
```

Exit code: **1**. The provider path is genuinely wired (real
chat-completions client in `src/sop_pipeline/providers.py`) and fails
cleanly without a key. **No live LLM run was performed** — no API key
was available — so the real-provider path is code-verified only. All
runs above used the mock provider, as stated in the README.

## 9. Demo script (whole story, timed)

```bash
rm -rf out checkpoints
time bash scripts/demo.sh
```

Observed: `real 0m7.172s` — well under 3 minutes. The script ran the
manual build, the 63-test suite, the full mock pipeline, targeted
repair, resume, generation-only, audit-only, and the web UI smoke test
(real HTTP requests):

```
status: chapters = 5 | publication = True
CH-03: Immediate Response and Escalation | audit passed = True
CH-03 evidence: ['TELEMANAS-14416', 'VANDREVALA-18602662345', 'ICALL-9152987821', 'ERSS-112']
== Done. Publication: True ==
```

## 10. Web UI — live HTTP check

```bash
.venv/bin/python app.py &
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:5000/
curl -s http://127.0.0.1:5000/api/status
curl -s -X POST http://127.0.0.1:5000/api/run \
  -H 'Content-Type: application/json' -d '{"mode":"both","chapter":"CH-01"}'
```

Observed:

```
GET /            -> 200
GET /api/status  -> 200, chapters: 5, publication: True
POST /api/run    -> 200, exit: 0, CH-01: PASSED
```

The server was stopped afterwards; no process was left running.

## What was NOT run

- **No live LLM run.** The OpenAI provider was not exercised
  end-to-end because no API key was available. The code path exists and
  fails cleanly without a key (see §8); a real run is still needed
  before claiming it in the form.
- **No demo video was recorded.** `scripts/demo.sh` runs the whole
  story in ~7 seconds so the video can be recorded from it.
- **No form was filled and no GitHub repo was created.** Those steps
  belong to the candidate.

## 11. Upgrade verification — fresh copy, 10 Dec 2026 (afternoon)

After the upgrade (run history + Section 3D metrics, run compare,
manual validation, live fault-injection demo, upgraded web UI, CI,
submission-ZIP helper), the whole project was verified again from a
**fresh copy** — a clean checkout-equivalent folder at `/tmp/fresh-copy`
(tar copy excluding `.venv`, `out/`, `checkpoints/`, `runs/`, `.git`,
`__pycache__`), a brand-new venv, and pinned installs only.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Observed: Python 3.12.3; Flask 3.1.3, gunicorn 27.0.1, pypdf 7.3.1,
reportlab 5.1.3 — the pinned versions, nothing else.

```bash
.venv/bin/python scripts/build_manual.py
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode validate
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode both
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode both --chapter CH-03 --force
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode both --resume
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode metrics
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode faults
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode fault --fault-id 05
PYTHONPATH=src .venv/bin/python -m sop_pipeline --mode compare --run-a <id> --run-b <id>
bash scripts/make_submission_zip.sh
```

Observed (real output, 10 Dec 2026 ~15:34 IST):

- Manual build: `manual version 1.0.0, 5 chapters + appendix`.
- Validate: `manual validation: PASSED`, exit 0 (20/20 checks).
- Tests: `Ran 111 tests in 6.486s — OK` (63 original + 48 new;
  the 5 new CLI fault tests were added after the bug below was found).
- Full mock pipeline: all 5 chapters PASSED, score 100.0,
  `publication: ALLOWED (aggregate 100.0)`, exit 0.
- Targeted repair CH-03: PASSED, publication ALLOWED.
- Resume: 5 chapters `already PASSED with matching input hash`.
- Metrics (3 recorded runs): `Publication rate: 3/3 (100.0%)`;
  per chapter 0 failed, avg score 100.0; `CH-03: repairs: 1 attempted,
  1 fixed`; prompt version 1.0.0: 0 failures / 3 runs; provider
  mock/mock-deterministic-v1: 0 failures / 3 runs; source versions
  listed for all 13 corpus documents.
- Fault modes: `--mode faults` lists 13 scenarios (26 lines);
  `--mode fault --fault-id 05` → `result: PASS`, exit 0;
  `--mode fault --fault-id 99` → exit 1 (unknown fault).
- Compare: `Publication: True -> True`, `Aggregate: 100.0 -> 100.0
  (delta 0.0)`, per-chapter lines with status changes marked.
- Submission ZIP: 91 files, `sop-pipeline-submission.zip` (424,475
  bytes); prints the repo commits page (no local git checkout in the
  fresh copy) and the GitHub archive URL.

```bash
rm -f runs/*.json
time bash scripts/demo.sh
```

Observed: `real 0m12.550s`. All 11 steps pass: manual build,
validate, 111-test suite, full pipeline (all PASSED 100.0,
publication ALLOWED), CH-03 targeted repair, resume (5 × already
PASSED), metrics (3 runs, 100.0% publication, CH-03 repair 1/1),
live fault 05 via the CLI (PASS), compare of the first two recorded
runs, generation-only + audit-only modes, and the web smoke test
(real HTTP).

Web UI smoke test (fresh copy, real HTTP requests, server started
with `.venv/bin/python app.py` and stopped afterwards):

```bash
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/
curl -s http://127.0.0.1:5000/api/status
curl -s http://127.0.0.1:5000/api/runs
curl -s http://127.0.0.1:5000/api/metrics
curl -s http://127.0.0.1:5000/api/faults
curl -s -X POST http://127.0.0.1:5000/api/fault -H 'Content-Type: application/json' -d '{"fault_id":"13"}'
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/api/download/chapter/CH-03
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/api/download/report
curl -s "http://127.0.0.1:5000/api/compare?run_a=<id>&run_b=<id>"
```

Observed: home 200; status: 5 chapters, publication True; runs: 5
recorded; metrics: total_runs 5, publication_rate 0.8 (the history
includes generate-only runs, which are not publishable — honest
data); faults: 13 scenarios; fault 13 live: passed True
(`publication BLOCKED; exit=2; failed_chapters includes CH-02`);
download chapter 200; download report 200; compare: 2 chapters,
delta 100.0 (the two compared runs were the generate-only and
audit-only CH-02 runs). No server process was left running (port
5000 closed afterwards).

### Bug found by this verification — and fixed

The first fresh-copy run exposed a real gap: `--mode faults` and
`--mode fault` were documented in the README and manuals and wired
into the web UI, but **never added to the CLI's argparse choices** —
the command failed with `invalid choice: 'faults'`. The fault demo
module (`faults.py`) and its tests passed, but no CLI test exercised
the modes, so nothing had caught it. Fixed the same day:
`--mode faults` / `--mode fault --fault-id NN` are now real CLI
modes (`src/sop_pipeline/cli.py`, handlers `_mode_faults` /
`_mode_fault`, exit 0 on PASS, 2 on FAIL, 1 on unknown/missing id),
and 5 new tests in `tests/test_cli.py` cover them (list, live
scenario 05, live scenario 08, unknown id, missing id). The suite
went from 106 to 111 tests; the second fresh-copy run above is the
one that verified the fix.

### Constraints re-checked at the end of the upgrade

- Manual PDFs untouched: SHA-256 of all 6 files in
  `manual/MANIFEST.json` still matches — `PDFs checked: 6 | hash
  mismatches: NONE`.
- Form-answer word counts unchanged: 3A = 248 words (limit 250),
  3B = 245 (limit 250), 3C = 193 (limit 200) — answer paragraphs
  only, counted in the main project after the upgrade.
- Grading behaviour unchanged: a clean mock run in the main project
  still gives all 5 chapters PASSED at 100.0, publication ALLOWED,
  exit 0.
- Tests no longer pollute the project's `runs/` directory:
  `tests/test_web.py` now sets `SOP_RUNS_DIR` to its temp folder
  (one-line fix); after the full suite, `runs/` holds 0 files.

### What was NOT verified in this upgrade

- **CI was not executed.** `.github/workflows/ci.yml` is written to
  run on push (Python 3.12, pinned installs, rebuild manual, full
  test suite, full mock pipeline, `--mode validate`, fail unless
  publication is ALLOWED), but there is no GitHub Actions runner on
  this machine and no push was made — the workflow will first run
  when the code is pushed. Its YAML syntax was checked by eye
  (pyyaml is not installed locally); every step in it mirrors a
  command that was run and verified by hand in this log.
- **No live LLM run, no demo video, no form submission** — same as
  §"What was NOT run" above; unchanged by this upgrade.
