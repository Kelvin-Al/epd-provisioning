# InternVL2.5-8B readiness probe

This two-H800, 15-minute job is ordered after the E3 v2 allocation. Its admission
calculation reserves the full E3 walltime, even if the predecessor finishes early.
Actual costs come from Slurm accounting. The shared budget is 44 GPU-hours through
2026-12-16 10:00 UTC. No request is sent to any prior service.

The model revision, reviewed custom-code hashes, tokenizer and all four shard hashes
are pinned in plan/. Model weights remain on the cluster. The client tests T=1,6,13
with exactly 8 and 64 generated tokens. The actual tile and visual-token counts,
cache lineage, metadata-only PD handoff, absence of PD vision forwards and cleanup
must be audited. No throughput or capacity verdict follows from this probe.
The four-GPU transfer study waits for the runtime check. Scientific verdict **INCONCLUSIVE**.
