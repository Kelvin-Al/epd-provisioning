#!/bin/bash
# The central operator owns apptainer/Slurm/accounting. No submission here.
set -euo pipefail
: "${IV_STAGE0_ROOT:?fresh per-allocation parent required}"
: "${IV_STAGE0_CODE:?frozen package required}"
: "${IV_STAGE0_PACKAGE_SHA:?external source pin required}"
: "${IV_STAGE0_MODEL_DIR:?read-only exact snapshot required}"
: "${IV_STAGE0_MODEL_MANIFEST:?complete21-file model inventory required}"
: "${IV_STAGE0_MODEL_MANIFEST_SHA:?external model inventory pin required}"
: "${IV_STAGE0_MODEL_REVIEW:?source review required}"
: "${IV_STAGE0_MODEL_REVIEW_SHA:?external review pin required}"
: "${EPD_BASE_PACKAGE:?qualified merged5802-leaf native package required}"
: "${IV_STAGE0_DEADLINE_UTC:?timezone-aware absolute UTC deadline required}"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
remaining=$(python -B -c 'from datetime import datetime;import sys,time;d=datetime.fromisoformat(sys.argv[1].replace("Z","+00:00"));n=int(d.timestamp()-time.time())-30
if d.tzinfo is None or n<=0:raise SystemExit("Invalid or expired absolute deadline")
print(n)' "$IV_STAGE0_DEADLINE_UTC")
exec timeout --signal=TERM --kill-after=30 "$remaining" python -B "$IV_STAGE0_CODE/iv_probe.py" \
  --runtime-base "$EPD_BASE_PACKAGE" --model-dir "$IV_STAGE0_MODEL_DIR" \
  --model-manifest "$IV_STAGE0_MODEL_MANIFEST" --model-manifest-sha256 "$IV_STAGE0_MODEL_MANIFEST_SHA" \
  --model-review "$IV_STAGE0_MODEL_REVIEW" --model-review-sha256 "$IV_STAGE0_MODEL_REVIEW_SHA" \
  --allocation-record "$IV_STAGE0_ROOT/allocation.json" --container-sha256-record "$IV_STAGE0_ROOT/container.sha256" \
  --package-manifest-sha256 "$IV_STAGE0_PACKAGE_SHA" --deadline-utc "$IV_STAGE0_DEADLINE_UTC" \
  --output "$IV_STAGE0_ROOT/probe"
