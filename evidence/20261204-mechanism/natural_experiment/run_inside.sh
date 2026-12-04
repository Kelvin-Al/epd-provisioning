#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
: "${EPD_MAIN_ROOT:?}" "${EPD_NATURAL_ROOT:?}" "${EPD_NATURAL_BUNDLE:?}"
natural_driver="$EPD_NATURAL_BUNDLE/natural_experiment/driver.py"
natural_args=(--root "$EPD_NATURAL_ROOT" --main-code "$EPD_MAIN_ROOT/code" --bundle "$EPD_NATURAL_BUNDLE" --admission "$EPD_NATURAL_ROOT/admission.json" --allocation "$EPD_NATURAL_ROOT/allocation.json")
trap 'rc=$?; if (( rc != 0 )); then python3 -B "$natural_driver" record-failure "${natural_args[@]}" || true; fi' EXIT
python3 -B "$natural_driver" preflight "${natural_args[@]}"
export PYTHONPATH="$EPD_NATURAL_ROOT/preflight/runtime/mechanism:$EPD_MAIN_ROOT/code/hook_implementation${PYTHONPATH:+:$PYTHONPATH}"
python3 -B "$EPD_MAIN_ROOT/code/harness/qualify_modules.py" \
  --package "$EPD_NATURAL_ROOT/preflight/runtime/mechanism/vllm" \
  --manifest "$EPD_NATURAL_ROOT/preflight/runtime/mechanism/mechanism-patch-manifest.json" \
  --output "$EPD_NATURAL_ROOT/preflight/qualification/module-resolution.json"
python3 -B "$natural_driver" run "${natural_args[@]}"
