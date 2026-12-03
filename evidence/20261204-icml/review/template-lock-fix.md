# Future launch template lock correction

Only the local root `run_campaign.sh` was changed. Neither the running remote
code nor the frozen publication harness was changed by this correction.

The later `campaign.sbatch` template opens and locks `allocation.flock` on fd 9,
then starts `run_campaign.sh`. The old child opened the same inode on a new fd 8
and attempted a second lock. Linux `flock` treats the second open file
description as a competing owner, so the child exited before container entry.

The corrected child checks whether its inherited fd 9 refers to the campaign
lock inode. If so, `flock -n 9` reuses that description. Otherwise the direct
entry path opens and locks fd 8. An unrelated fd 9 is never accepted as the
campaign lock.

This is a future-template correction. The campaign owner confirmed that job
845063 used the earlier spooled batch script, with a directory allocation lock,
and entered the child successfully. Its actual measurement source remains
commit `3af3f4b`; the separately retained spooled script is the authoritative
batch provenance. The executed source must remain distinguishable from this
corrected template when published.

`verify_template_lock.sh` embeds the corrected child lock fragment and full
template for a real Linux check in a disposable temporary directory. It does
not launch a GPU process or access the campaign lock. Seven checks passed:
full Bash syntax, reproduction of the old collision, inherited fd 9 reuse,
direct fd 8 entry, unrelated fd 9 fallback, contention exclusion, and kernel
release after the owner scope exits. Exact observed JSONL and hashes are in
`template-lock-linux-results.jsonl` and `template-lock-fix.json`.
