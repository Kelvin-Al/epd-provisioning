# Final reservation-time accounting

All eight known top-level campaign jobs in the supplied final Slurm ledger
are terminal. The total is **16.750555556 reserved GPU-hours**. Cancelled,
failed, qualification and zero-duration jobs remain in the ledger table.
Slurm's one-second accounting precision applies to zero-duration records.
No batch or extern child step is added to its parent allocation.

The main allocation contributes 13.047777778 GPU-hours. The shared P2/P3
followup allocation contributes 3.598888889 GPU-hours **once**, and the two
earlier qualification allocations contribute 0.103888889 GPU-hours. The
three controller status files describe 22 phase attempts; their intervals
are merged within their owning allocations before unassigned intervals are
calculated. Controller-window lengths are reference metadata and are never
added as extra allocation charges.

Every recorded phase lies inside its controller and allocation windows.
All phases are nonoverlapping, including the P2/P3 phases sharing one
allocation. Recorded phases plus unassigned intervals partition each
allocation exactly in integer microseconds. The final report lists every
attempt, the three source status hashes, and the final ledger hash.

The category table includes P0, P1, P2, exploratory P3, the explicitly
recorded followup qualification attempt, and 2.197962848 GPU-hours of
unassigned allocation intervals. Unknown time includes entire earlier
qualification allocations without controller phase records; it is not
subdivided into assumed setup, publication, idle or teardown activities.

```bash
python -B account_final.py \
  --slurm-ledger <FINAL_SLURM_LEDGER> \
  --status 845063 main <EVIDENCE>/results/serving-p1-complete/results/status.json \
  --status 846049 sensitivity <EVIDENCE>/results/serving-extensions-complete/results-followup/status.json \
  --status 846049 exploratory_stability <EVIDENCE>/results/serving-extensions-complete/results-stability/status.json \
  --output <NEW_OUTPUT>/final-allocation-accounting.json \
  --markdown <NEW_OUTPUT>/final-allocation-table.md
```

Keep `account_status.py` and `reconcile_allocation.py` beside this standard-
library-only script. Reports refuse overwrite. Earlier controller-only and
interim main-allocation reports are preserved as reporting stages.

These figures measure reserved allocation time, including CPU work and
idle reserved GPUs. P0 used two deployed roles within a four-GPU allocation;
its phase charges still use four reserved GPUs. P0 combines shared training
capture, estimator freeze, heldout evaluation and scoring. Neither P0's total
nor the campaign total is the cost of one calibration estimator. No GPU busy
time, monetary price, cost saving or estimator-specific cost advantage is
inferred. This final scope covers only the eight known jobs in the supplied
ledger, not historical campaigns.
