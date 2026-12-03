#!/usr/bin/env bash
set -eo pipefail
source /etc/profile
module load slurm
set -u
deadline=$(date -u -d '2026-12-04 04:00:00 UTC' +%s)
remaining_minutes=$(( (deadline - $(date -u +%s)) / 60 - 5 ))
if (( remaining_minutes < 30 )); then
    printf 'Insufficient authorized time remains; no experiment started.\n'
    exit 0
fi
if (( remaining_minutes > 240 )); then remaining_minutes=240; fi
scontrol update "JobId=$SLURM_JOB_ID" "TimeLimit=$remaining_minutes"
exec 9>"$EPD_CAMPAIGN_ROOT/allocation.flock"
if ! flock -n 9; then
    printf 'Another task-owned allocation already claimed this campaign; exiting.\n'
    exit 0
fi
printf '%s\n' "$SLURM_JOB_ID" > "$EPD_CAMPAIGN_ROOT/active-job-id"
clear_active() {
    if [[ -f "$EPD_CAMPAIGN_ROOT/active-job-id" ]] && [[ "$(cat "$EPD_CAMPAIGN_ROOT/active-job-id")" == "$SLURM_JOB_ID" ]]; then
        rm -- "$EPD_CAMPAIGN_ROOT/active-job-id"
    fi
}
trap clear_active EXIT
printf 'Allocation claimed. Waiting for reviewed stage code.\n'
wait_deadline=$(( $(date -u +%s) + 1200 ))
while [[ ! -f "$EPD_CAMPAIGN_ROOT/STAGE_READY" ]]; do
    if (( $(date -u +%s) >= wait_deadline )); then
        printf 'Reviewed stage code did not arrive within 20 minutes.\n'
        exit 2
    fi
    sleep 3
done
bash "$EPD_CAMPAIGN_ROOT/run_campaign.sh"
