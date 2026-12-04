#!/usr/bin/env bash
set -eo pipefail
source /etc/profile >/dev/null 2>&1
module load slurm apptainer
set -u
exec 9>"$EPD_CAMPAIGN_ROOT/allocation.flock"
flock -n 9 || exit 3
deadline=$(date -u -d '2026-12-04 09:58:00 UTC' +%s)
seconds=$((deadline-$(date -u +%s)))
if (( seconds < 7800 )); then echo 'Insufficient calendar even for frozen nine-arm fallback'; exit 4; fi
remaining_minutes=$((seconds/60))
if (( remaining_minutes > 165 )); then remaining_minutes=165; fi
scontrol update "JobId=$SLURM_JOB_ID" "TimeLimit=$remaining_minutes"
run_seconds=$((seconds-30))
if (( run_seconds > 9600 )); then run_seconds=9600; fi
printf '%s\n' "$SLURM_JOB_ID" > "$EPD_CAMPAIGN_ROOT/active-job-id"
trap 'rm -f -- "$EPD_CAMPAIGN_ROOT/active-job-id"' EXIT
export HF_HOME="$EPD_HF_CACHE" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
export VLLM_ENABLE_CUDA_COMPATIBILITY=0 APPTAINERENV_VLLM_ENABLE_CUDA_COMPATIBILITY=0
mkdir -p "$EPD_CAMPAIGN_ROOT/container-tmp"
export APPTAINER_TMPDIR="$EPD_CAMPAIGN_ROOT/container-tmp"
sha256sum "$EPD_SIF" | awk '{print $1}' > "$EPD_CAMPAIGN_ROOT/container.sha256"
test "$(cat "$EPD_CAMPAIGN_ROOT/container.sha256")" = 9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0
timeout --signal=INT --kill-after=30 "$run_seconds" apptainer exec --nv \
  --bind "$EPD_SOURCE:$EPD_SOURCE:ro" --bind "$HF_HOME:$HF_HOME" \
  --bind "$EPD_PRIOR_ROOT:$EPD_PRIOR_ROOT:ro" --bind "$EPD_CAMPAIGN_ROOT:$EPD_CAMPAIGN_ROOT" \
  "$EPD_SIF" bash "$EPD_CAMPAIGN_ROOT/code/run_inside.sh"
