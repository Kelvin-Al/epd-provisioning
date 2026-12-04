#!/usr/bin/env bash
set -eo pipefail
source /etc/profile >/dev/null 2>&1
module load slurm apptainer
set -u
export EPD_MAIN_ROOT="$EPD_CAMPAIGN_ROOT"
export EPD_NATURAL_ROOT="$EPD_MAIN_ROOT/natural"
export EPD_NATURAL_BUNDLE="$EPD_MAIN_ROOT/natural-bundle"
export TZ=UTC
exec 9>"$EPD_NATURAL_ROOT/allocation.flock"
flock -n 9 || exit 3
python3 - <<'PY'
from datetime import datetime,timezone
import json,os,subprocess,time
from pathlib import Path
r=Path(os.environ['EPD_NATURAL_ROOT']);job=os.environ['SLURM_JOB_ID']
if not job.isdigit() or (r/'progress.json').exists() or not (r/'admission.json').is_file():
 raise ValueError('Missing admission or an existing natural attempt; do not overwrite')
text=subprocess.check_output(['scontrol','show','job',job,'-o'],text=True,env={**os.environ,'TZ':'UTC'})
fields=dict(x.split('=',1) for x in text.split() if '=' in x)
def epoch(value):
 d=datetime.fromisoformat(value.replace('Z','+00:00'))
 return d.replace(tzinfo=timezone.utc).timestamp() if d.tzinfo is None else d.timestamp()
start,end=map(epoch,(fields['StartTime'],fields['EndTime']))
if fields['JobState']!='RUNNING' or end-start!=2700:
 raise ValueError('Require an actual running forty-five-minute allocation')
if start>datetime(2026,12,4,9,5,tzinfo=timezone.utc).timestamp():
 raise ValueError('Optional allocation starts after the frozen cutoff')
if end>datetime(2026,12,4,9,58,tzinfo=timezone.utc).timestamp():
 raise ValueError('Optional allocation exceeds the hard stop')
record={'job_id':int(job),'allocation_started_utc':datetime.fromtimestamp(start,timezone.utc).isoformat(),'allocation_ends_utc':datetime.fromtimestamp(end,timezone.utc).isoformat()}
with (r/'allocation.json').open('x') as f:json.dump(record,f,indent=2);f.write('\n')
print(json.dumps({'allocation_identity_recorded':True,'job_id':int(job),'maximum_seconds':end-start}),flush=True)
PY
printf '%s\n' "$SLURM_JOB_ID" > "$EPD_MAIN_ROOT/natural-active-job-id"
clear_marker() {
  if [[ -f "$EPD_MAIN_ROOT/natural-active-job-id" ]] && [[ "$(cat "$EPD_MAIN_ROOT/natural-active-job-id")" == "$SLURM_JOB_ID" ]]; then
    rm -f -- "$EPD_MAIN_ROOT/natural-active-job-id"
  fi
}
trap clear_marker EXIT
export HF_HOME="$EPD_HF_CACHE" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 VLLM_NO_USAGE_STATS=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
export VLLM_ENABLE_CUDA_COMPATIBILITY=0 APPTAINERENV_VLLM_ENABLE_CUDA_COMPATIBILITY=0
mkdir -p "$EPD_NATURAL_ROOT/container-tmp"
export APPTAINER_TMPDIR="$EPD_NATURAL_ROOT/container-tmp"
sha256sum "$EPD_SIF" | awk '{print $1}' > "$EPD_NATURAL_ROOT/container.sha256"
test "$(cat "$EPD_NATURAL_ROOT/container.sha256")" = 9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0
remaining=$(python3 - <<'PY'
import json,os,time
from datetime import datetime
from pathlib import Path
d=json.loads((Path(os.environ['EPD_NATURAL_ROOT'])/'allocation.json').read_text())
print(max(0,int(datetime.fromisoformat(d['allocation_ends_utc']).timestamp()-time.time()-20)))
PY
)
if (( remaining < 1 )); then exit 4; fi
timeout --signal=INT --kill-after=20 "$remaining" apptainer exec --nv \
  --bind "$EPD_SOURCE:$EPD_SOURCE:ro" --bind "$HF_HOME:$HF_HOME" \
  --bind "$EPD_PRIOR_ROOT:$EPD_PRIOR_ROOT:ro" --bind "$EPD_MAIN_ROOT:$EPD_MAIN_ROOT" \
  "$EPD_SIF" bash "$EPD_NATURAL_BUNDLE/natural_experiment/run_inside.sh"
