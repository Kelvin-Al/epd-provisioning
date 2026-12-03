#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
# This is the unchanged published controller's original inside entry, not its
# host launcher: no second container, allocation, lock, installation or patch.
bash "$EPD_FOLLOWUP_DIR/run_inside.sh"
if [[ -d "$EPD_CAMPAIGN_ROOT/python-deps" ]]; then
    export PYTHONPATH="$EPD_CAMPAIGN_ROOT/python-deps${PYTHONPATH:+:$PYTHONPATH}"
fi
exec python3 "$EPD_STABILITY_DIR/stability_driver.py" \
    --root "$EPD_CAMPAIGN_ROOT" \
    --code "$EPD_CAMPAIGN_ROOT/code/evidence/20261204-icml" \
    --source "$EPD_SOURCE" --old-bundle "$EPD_FOLLOWUP_DIR" \
    --old-prepared "$EPD_FOLLOWUP_PREPARED" \
    --bundle "$EPD_STABILITY_DIR" --prepared "$EPD_STABILITY_PREPARED" \
    --runtime-manifest "$EPD_CAMPAIGN_ROOT/qualification/serving-overlay-manifest.json" \
    --output "$EPD_CAMPAIGN_ROOT/results-stability" \
    --old-expected-token-sha256 "$EPD_FOLLOWUP_TOKEN_SHA256" \
    --old-expected-freeze-commit "$EPD_FOLLOWUP_FREEZE_COMMIT" \
    --expected-token-sha256 "$EPD_STABILITY_TOKEN_SHA256" \
    --expected-freeze-commit "$EPD_STABILITY_FREEZE_COMMIT"
