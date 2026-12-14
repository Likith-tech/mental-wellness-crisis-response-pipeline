#!/usr/bin/env bash
# Build the submission ZIP for the Johan Brown assessment (form field 2.3).
#
# Usage:  bash scripts/make_submission_zip.sh [output.zip]
# Default output: sop-pipeline-submission.zip in the project root.
#
# The ZIP contains the complete source tree, except build/runtime artefacts:
#   .venv/, out/, checkpoints/, runs/, .git/, __pycache__/, *.pyc, .env
# and this ZIP itself. The manual PDFs ARE included (manual/*.pdf) — they
# are the submission's input artefacts, rebuilt by scripts/build_manual.py.
#
# The script prints:
#   - the ZIP path and its contents (file count)
#   - the full git commit SHA, if this checkout is a git repo (or if the
#     SUBMISSION_COMMIT_SHA env var is set) — form field 2.4
#   - the GitHub archive URL pattern for the repo — an alternative direct
#     link to the complete source ZIP (form field 2.3)
set -e
cd "$(dirname "$0")/.."

OUT="${1:-sop-pipeline-submission.zip}"
REPO="Likith-tech/mental-wellness-crisis-response-pipeline"

rm -f "$OUT"
zip -r -X "$OUT" . \
  -x ".venv/*" "venv/*" "out/*" "checkpoints/*" "runs/*" ".git/*" \
     "*/__pycache__/*" "*.pyc" ".env" "$OUT" \
  >/dev/null

echo "ZIP: $OUT"
echo "files: $(unzip -l "$OUT" | tail -1 | awk '{print $2}')"
echo "--- contents ---"
unzip -l "$OUT" | awk 'NR>3 && NF>3 {print $4}' | grep -v '^$' | sort
echo "--- commit ---"
if [ -n "$SUBMISSION_COMMIT_SHA" ]; then
  echo "commit SHA (from SUBMISSION_COMMIT_SHA): $SUBMISSION_COMMIT_SHA"
elif [ -d .git ] && command -v git >/dev/null 2>&1; then
  echo "commit SHA: $(git rev-parse HEAD)"
else
  echo "commit SHA: no local git checkout here (code was pushed via the GitHub App);"
  echo "  use the SHA shown on the repo page: https://github.com/$REPO/commits/main"
fi
echo "--- direct ZIP link ---"
echo "https://github.com/$REPO/archive/refs/heads/main.zip"
echo "(upload $OUT to a file host and paste that link as field 2.3, or paste the archive URL above)"
