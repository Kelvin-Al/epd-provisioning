#!/usr/bin/env bash
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32
#SBATCH --mem=96G
#SBATCH --gpus-per-node=4
#SBATCH --time=02:20:00
#SBATCH --dependency=afterany:845063
#SBATCH --signal=B:TERM@90
set -eo pipefail
source /etc/profile
module load slurm
module load apptainer
set -u
: "${EPD_CAMPAIGN_ROOT:?}" "${EPD_FOLLOWUP_DIR:?}" "${EPD_FOLLOWUP_PREPARED:?}"
: "${EPD_SOURCE:?}" "${EPD_HF_CACHE:?}" "${EPD_SIF:?}" "${EPD_COHORT_ROOT:?}"
: "${EPD_FOLLOWUP_TOKEN_SHA256:?}" "${EPD_FOLLOWUP_FREEZE_COMMIT:?}"
: "${EPD_STABILITY_DIR:?}" "${EPD_STABILITY_PREPARED:?}"
: "${EPD_STABILITY_TOKEN_SHA256:?}" "${EPD_STABILITY_FREEZE_COMMIT:?}"
[[ -f "$EPD_FOLLOWUP_DIR/EXECUTE" ]] || { printf 'No published followup authorization token.\n'; exit 3; }
[[ "$(sha256sum "$EPD_FOLLOWUP_DIR/EXECUTE" | awk '{print $1}')" == "$EPD_FOLLOWUP_TOKEN_SHA256" ]] || exit 4
[[ "$(sha256sum "$EPD_STABILITY_DIR/EXECUTE" | awk '{print $1}')" == "$EPD_STABILITY_TOKEN_SHA256" ]] || exit 4
# One description holds the allocation lock throughout this host process.
exec 9>"$EPD_CAMPAIGN_ROOT/allocation.flock"
flock -n 9 || { printf 'Another task allocation holds the campaign lock.\n'; exit 0; }
hard_stop=$(date -u -d '2026-12-04 03:58:00 UTC' +%s)
remaining_minutes=$(( (hard_stop - $(date -u +%s)) / 60 ))
if (( remaining_minutes < 2 )); then printf 'No authorized followup time remains.\n'; exit 0; fi
if (( remaining_minutes > 140 )); then remaining_minutes=140; fi
scontrol update "JobId=$SLURM_JOB_ID" "TimeLimit=$remaining_minutes" >/dev/null
printf '%s\n' "$SLURM_JOB_ID" > "$EPD_FOLLOWUP_DIR/active-job-id"
container_pid=''
on_term() {
    if [[ -n "$container_pid" ]]; then
        kill -TERM "$container_pid" 2>/dev/null || true
    else
        exit 143
    fi
}
trap on_term TERM INT
trap 'rm -f -- "$EPD_FOLLOWUP_DIR/active-job-id"' EXIT
export HF_HOME="$EPD_HF_CACHE" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
export VLLM_ENABLE_CUDA_COMPATIBILITY=0 APPTAINERENV_VLLM_ENABLE_CUDA_COMPATIBILITY=0
mkdir -p "$EPD_FOLLOWUP_DIR/container-tmp"
export APPTAINER_TMPDIR="$EPD_FOLLOWUP_DIR/container-tmp"
sha256sum "$EPD_SIF" | awk '{print $1}' > "$EPD_FOLLOWUP_DIR/container-observed.sha256"
code="$EPD_CAMPAIGN_ROOT/code/evidence/20261204-icml"
cmp "$EPD_FOLLOWUP_DIR/container-observed.sha256" "$code/qualification/container.sha256"
# The original execution code, prepared inputs and serving overlay stay read-only.
seconds_left=$(( hard_stop - $(date -u +%s) ))
if (( seconds_left <= 60 )); then exit 0; fi
# Initiate the outer watchdog early enough for its KILL to precede 03:58.
watchdog_seconds=$(( seconds_left - 25 ))
timeout --signal=TERM --kill-after=20s "${watchdog_seconds}s" \
    apptainer exec --nv --bind "$EPD_CAMPAIGN_ROOT:$EPD_CAMPAIGN_ROOT" \
    --bind "$EPD_SOURCE:$EPD_SOURCE:ro" --bind "$HF_HOME:$HF_HOME" \
    --bind "$code:$code:ro" \
    --bind "$EPD_CAMPAIGN_ROOT/prepared:$EPD_CAMPAIGN_ROOT/prepared:ro" \
    --bind "$EPD_CAMPAIGN_ROOT/runtime/serving:$EPD_CAMPAIGN_ROOT/runtime/serving:ro" \
    --bind "$EPD_FOLLOWUP_PREPARED:$EPD_FOLLOWUP_PREPARED:ro" \
    --bind "$EPD_STABILITY_PREPARED:$EPD_STABILITY_PREPARED:ro" \
    --bind "$EPD_COHORT_ROOT:$EPD_COHORT_ROOT:ro" \
    "$EPD_SIF" bash "$EPD_STABILITY_DIR/sequence_inside.sh" &
container_pid=$!
set +e
wait "$container_pid"
exit_code=$?
# A signal can interrupt Bash wait before the signalled container exits.
if kill -0 "$container_pid" 2>/dev/null; then wait "$container_pid"; exit_code=$?; fi
set -e
exit "$exit_code"
