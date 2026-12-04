#!/usr/bin/env bash
# Owner submits one normal partition4-GPU32-CPU96GiB105-minute allocation.
# This launcher neither submits nor retries jobs.
set -eo pipefail
source /etc/profile >/dev/null 2>&1
module load slurm
module load apptainer
set -u
exec 9>"$EPD_CAMPAIGN_ROOT/allocation.flock"
flock -n 9 || exit 3
export TZ=UTC PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1
export VLLM_ENABLE_CUDA_COMPATIBILITY=0 APPTAINERENV_VLLM_ENABLE_CUDA_COMPATIBILITY=0
exec python3 -B "$EPD_CAMPAIGN_ROOT/code/supplement-decoder-r4/execution/host.py"
