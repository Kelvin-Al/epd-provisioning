#!/usr/bin/env bash
set -eo pipefail
source /etc/profile >/dev/null 2>&1
module load slurm apptainer
set -u
export TZ=UTC PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export VLLM_ENABLE_CUDA_COMPATIBILITY=0 APPTAINERENV_VLLM_ENABLE_CUDA_COMPATIBILITY=0
unset PYTHONOPTIMIZE
exec 9>"$EPD_TASK_ROOT/allocation.flock"
flock -n 9 || exit 3
exec python3 -B "$EPD_TASK_ROOT/code/patch/execution/host.py"
