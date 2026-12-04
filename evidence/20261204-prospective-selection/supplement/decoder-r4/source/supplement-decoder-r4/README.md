# Independent decoder supplement: logical block 4

This is a post-planned independent supplement after the observed original R3
decoder block-1 high-window dispatch-completeness issue. The original raw records
and INCONCLUSIVE verdicts remain permanent. If no further original gaps arise,
the original primary remains 44/48 complete windows. This supplement cannot
retroactively turn that primary into 48/48 or replace original block 1.

The plan was hashed before any supplemental arrival generation. Original seed
formula extends once to logical block 4: decoder workload index 1 gives low seed
12125040 and high seed 12125041. Both are fixed regardless of tail headroom or
performance. No sequence is resampled, truncated, shifted or selected. All offsets
and source hashes are frozen in `prepared/prepared-manifest.json`.

Exact original rates are 22.480000000000004 and 30.910000000000004 requests/s.
The same original 32 decoder heldout entities, image bytes, MIME, prompts,
generation/model identities and 64 output tokens are reused, without encoding or
fit changes. Each fresh deployment runs both complete 300-second windows with
primary [60,240), drain30, original reference SLO and max-inflight256. Native
block/IDs remain legal b1; logical block 4 and the independent supplement namespace
are explicit metadata. Never join these records to original R3 b1 by request ID.

Four timing-off configurations run in the original cycle's next order: e2m4,
e1m1, e1m4, e2m1. The selected e2m1 timing-on diagnostic follows its main arm.
Runtime inputs live at `ROOT/prepared-decoder-r4`; results live at
`ROOT/results-decoder-r4/{off,on}/b1/decoder_jpeg_o64/config/{low,high}`. Every
deployment/cache is fresh. Original candidate7f1cdc and all-methods freezeb414387
remain byte-identical. There is no refit and no change to C1 source or evaluators.

The separate allocation is optional and the owner alone may submit it. All three
prior jobs, including R3, must be terminal. Authoritative remaining current-grant
budget must be at least 7.05 GPUh; the request itself is exactly 6300 seconds at
4 H800 / 32 logical CPUs, at most 7 GPUh, retaining 0.05 GPUh unrequested. The
6300-second envelope is qualification600, five inclusive900-second deployments,
offline audit600 and teardown600. Actual allocation start must be no later than
2026-12-05T01:45:00Z and GPUs released by03:30Z. The original40 GPUh grant never
resets or extends. If admission fails, report NOT_RUN; after sampling starts,
retain any failure/partial evidence, with no outcome-driven retry.

Preparation: `python -B prepare.py --original ORIGINAL_FROZEN_PREPARED --plan
plan.json --output prepared`. Output must be fresh and disjoint from original
inputs; rerunning into an existing output is refused. Static and original
warm/profile inventories are preserved for the unchanged C1 client/profile
checks. Input generation records its source and locked-plan hashes. The runtime
prepared tree contains dataset images and prompts; publication should use the
separately reviewed identities, manifests and source, without automatically
copying raw payloads or private transport/configuration material.

CPU author checks: `python -B test_inputs.py`. They verify exact source bytes,
the original RNG/entity-cycle recipe, legal native IDs/logical metadata, original
rates/SLO/generation, actual unchanged-client payload reconstruction, once-only
generation and protected original trees. These are not independent review or
runtime/scientific PASS. No heldout goodput informed the supplemental design.

Report this one new deployment block separately. A four-config finite utility
oracle is meaningful only if all required supplemental captures qualify under
the original rules. It is not an original prespecified third complete block,
new image-distribution generalization, global saturation oracle, or a guarantee
of quality/production benefit.
