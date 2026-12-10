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
