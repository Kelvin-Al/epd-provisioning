#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
python3 -B "$EPD_CAMPAIGN_ROOT/code/harness/prepare.py" --root "$EPD_CAMPAIGN_ROOT"
export PYTHONPATH="$EPD_CAMPAIGN_ROOT/runtime/mechanism:$EPD_CAMPAIGN_ROOT/code/hook_implementation${PYTHONPATH:+:$PYTHONPATH}"
python3 -B "$EPD_CAMPAIGN_ROOT/code/harness/qualify_modules.py" --package "$EPD_CAMPAIGN_ROOT/runtime/mechanism/vllm" --manifest "$EPD_CAMPAIGN_ROOT/runtime/mechanism/mechanism-patch-manifest.json" --output "$EPD_CAMPAIGN_ROOT/qualification/module-resolution.json"
python3 -B "$EPD_CAMPAIGN_ROOT/code/harness/driver.py" --root "$EPD_CAMPAIGN_ROOT"
