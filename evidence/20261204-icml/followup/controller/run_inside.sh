#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
if [[ -d "$EPD_CAMPAIGN_ROOT/python-deps" ]]; then
    export PYTHONPATH="$EPD_CAMPAIGN_ROOT/python-deps${PYTHONPATH:+:$PYTHONPATH}"
fi
# No installation, preparation or patching occurs in this continuation job.
python3 "$EPD_FOLLOWUP_DIR/controller.py" \
    --root "$EPD_CAMPAIGN_ROOT" \
    --code "$EPD_CAMPAIGN_ROOT/code/evidence/20261204-icml" \
    --source "$EPD_SOURCE" --bundle "$EPD_FOLLOWUP_DIR" \
    --prepared "$EPD_FOLLOWUP_PREPARED" \
    --runtime-manifest "$EPD_CAMPAIGN_ROOT/qualification/serving-overlay-manifest.json" \
    --output "$EPD_CAMPAIGN_ROOT/results-followup" \
    --expected-token-sha256 "$EPD_FOLLOWUP_TOKEN_SHA256" \
    --expected-freeze-commit "$EPD_FOLLOWUP_FREEZE_COMMIT"
