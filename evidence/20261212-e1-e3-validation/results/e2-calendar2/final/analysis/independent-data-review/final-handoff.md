# Independent original E2 data replay

Scientific status: **INCONCLUSIVE**. This is descriptive CPU arithmetic, not a performance or SLO claim.

The original replay was sealed before reading the parent report. Its separate calculator imported no frozen reducer/evaluator. The author previously wrote a separate future model/interface, not the original predictor or evaluator.

All 12 primary strict `[DONE]` counts/rates, offered TTFT P50/P90 under linear type7, and compared offer/tail counts exactly match the parent report. All eight eligible split recommendations/regret calculations and 24 per-split signed prediction errors agree. Twelve capacity-method abstention groups remain unranked, including every B4 group.

For B1 ColdMMMU, full-lane/classic, worker-only and serial-inverse select 2:2, observed at 30.9 rps. GPU-inverse selects 1:3 at 23.15 rps: descriptive regret 7.75 rps (25.080906%). The other seven eligible group selections have zero descriptive regret. B1 mixed-resolution full-lane/classic remain ABSTAIN. This does not establish superiority of the same-information identical full/classic methods.

## Clock convention

Frozen closed-loop `planned_dispatch_mono_ns` is sampled **before** waiting for an inflight slot. `observed_offer_mono_ns` is sampled after that wait. The frozen reducer selects the primary cohort using the pre-wait timestamp, and offered TTFT is raw first content minus that timestamp. It includes inflight-slot waiting and dispatch lag.

The initial replay reports the unequal-clock diagnostic explicitly. In every window the planned and observed cohorts have the same size but exchange one request; the maximum recorded clock difference is 1481.834423 ms. Exact reproduction therefore applies to the original pre-wait convention, not latency from the observed-offer timestamp. No TTFT or SLO PASS is asserted. Both original quantile conventions and all sealed files are retained unchanged.

## Captured B4 batch evidence

Physical call IDs/members agree between hook traces and native GPU-forward records; every actual offer has one corresponding image member. Full-service and independently recomputed primary-contained histograms match the parent report. Primary-contained multi-member call counts are:

| Workload | 1:3 | 2:2 | 3:1 |
| --- | ---: | ---: | ---: |
| ColdMMMU o64 | 771 | 0 | 0 |
| Mixed resolution o8 | 211 | 231 | 1 |

The initial start-clock histogram and the supplementary fully contained histogram retain separate boundary definitions. Configured B4 is a cap; observed heldout calls have one, two or three items. These are captured physical-batch facts, not a complete observer/source requalification or a performance claim.

## Files and limits

[Final handoff JSON](final-handoff.json), [sealed initial replay](independent-replay.json), [initial table](independent-replay.md), [parent comparison](parent-comparison.json), [calculator](replay_e2.py), [comparison calculator](compare_parent.py), [synthetic tests](test_replay_e2.py). Exact digests are recorded in the handoff JSON.

The archive SHA was independently reproduced; 51 accessed raw files including the inventory were checked and rechecked. After sealing the replay, the two inspected source files matched the reconstructed 873-leaf freeze. This is not full raw/source/runtime revalidation. Three synthetic calculator checks and lint completed successfully. All offers in these windows were strict successes; unknown/failure and unoffered-tail accounting remains explicit.

No raw/frozen/source/model/report modification, GPU, remote, Git or publication action occurred. Only this review directory was written. Original abstentions, gates and forecasts remain intact.
