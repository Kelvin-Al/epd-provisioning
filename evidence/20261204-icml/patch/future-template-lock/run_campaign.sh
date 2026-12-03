#!/usr/bin/env bash
set -eo pipefail
source /etc/profile.d/modules.sh
module load apptainer
set -u
# The sbatch template already holds fd 9. Reuse its open file description;
# reopening the same file would contend with that inherited lock.
if [[ /proc/self/fd/9 -ef "$EPD_CAMPAIGN_ROOT/allocation.flock" ]]; then
    if ! flock -n 9; then exit 0; fi
else
    exec 8>"$EPD_CAMPAIGN_ROOT/allocation.flock"
    if ! flock -n 8; then exit 0; fi
fi
printf '%s\n' "$SLURM_JOB_ID" > "$EPD_CAMPAIGN_ROOT/active-job-id"
cleanup_marker() {
    if [[ -f "$EPD_CAMPAIGN_ROOT/active-job-id" ]] && [[ "$(cat "$EPD_CAMPAIGN_ROOT/active-job-id")" == "$SLURM_JOB_ID" ]]; then
        rm -- "$EPD_CAMPAIGN_ROOT/active-job-id"
    fi
}
trap cleanup_marker EXIT
export HF_HOME="$EPD_HF_CACHE" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1 PYTHONUNBUFFERED=1
export VLLM_ENABLE_CUDA_COMPATIBILITY=0 APPTAINERENV_VLLM_ENABLE_CUDA_COMPATIBILITY=0
mkdir -p "$EPD_CAMPAIGN_ROOT/container-tmp"
export APPTAINER_TMPDIR="$EPD_CAMPAIGN_ROOT/container-tmp"
sha256sum "$EPD_SIF" | awk '{print $1}' > "$EPD_CAMPAIGN_ROOT/runtime-container.sha256"
cmp "$EPD_CAMPAIGN_ROOT/runtime-container.sha256" "$EPD_CAMPAIGN_ROOT/code/evidence/20261204-icml/qualification/container.sha256"
apptainer exec --nv --bind "$EPD_SOURCE:$EPD_SOURCE:ro" --bind "$HF_HOME:$HF_HOME" \
    --bind "$EPD_CAMPAIGN_ROOT:$EPD_CAMPAIGN_ROOT" \
    --bind "$(dirname "$EPD_CAMPAIGN_ROOT")/epd-mmmu-method-nxZcKS:$(dirname "$EPD_CAMPAIGN_ROOT")/epd-mmmu-method-nxZcKS:ro" \
    "$EPD_SIF" bash "$EPD_CAMPAIGN_ROOT/run_inside.sh"
