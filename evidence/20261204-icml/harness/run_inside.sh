#!/usr/bin/env bash
set -euo pipefail
code="$EPD_CAMPAIGN_ROOT/code/evidence/20261204-icml"
export PYTHONDONTWRITEBYTECODE=1
if ! python3 -c 'import sklearn, scipy, joblib, aiohttp, PIL' >/dev/null 2>&1; then
    mkdir -p "$EPD_CAMPAIGN_ROOT/python-deps"
    timeout 300 python3 -m pip install --no-deps --target "$EPD_CAMPAIGN_ROOT/python-deps" \
        scikit-learn==1.7.2 scipy==1.16.3 joblib==1.5.2 threadpoolctl==3.6.0
    export PYTHONPATH="$EPD_CAMPAIGN_ROOT/python-deps${PYTHONPATH:+:$PYTHONPATH}"
fi
python3 -c 'import sklearn, scipy, joblib, aiohttp, PIL'
if (( $(date -u +%s) >= $(date -u -d '2026-12-04 03:45:00 UTC' +%s) )); then
    printf 'Preparation cutoff reached; no new experiment will start.\n'
    exit 4
fi
python3 "$code/harness/qualify_environment.py" --output "$EPD_CAMPAIGN_ROOT/runtime-qualification.json" --source "$EPD_SOURCE"
python3 "$code/harness/prepare_runtime.py" --root "$EPD_CAMPAIGN_ROOT" --code "$code" --source "$EPD_SOURCE"
wait_until=$(( $(date -u +%s) + 1200 ))
while [[ ! -f "$EPD_CAMPAIGN_ROOT/EXECUTE" ]]; do
    if (( $(date -u +%s) >= wait_until )); then
        printf 'Prepared inputs were not pinned within 20 minutes; no measurements started.\n'
        exit 3
    fi
    sleep 3
done
python3 "$code/harness/campaign_driver.py" --root "$EPD_CAMPAIGN_ROOT" --code "$code" --source "$EPD_SOURCE"
