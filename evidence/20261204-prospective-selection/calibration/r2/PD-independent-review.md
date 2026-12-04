# Independent r2 PD finite-reference review

**Scoped verdict: PASS. Scientific heldout/service-selection verdict: INCONCLUSIVE.**

This offline review consumed only the two completed common-baseline calibration captures. It imported no author measurement/reduction helper, changed no raw data or frozen rule, made no remote calls and ran no GPU work. All 412,632 mechanical identity/arithmetic checks matched; this count is not an experimental sample size.

## Cache, input and route identity

Each workload used the same frozen 16 calibration entities and the deterministic first successful serial source occurrence. The 32 retained E-produced safetensors files were independently rehashed and their native shape/dtype headers checked against source metadata, native visual tokens and source serial usage. Templates retained the original prompt/generation contract and replaced raw media with actual native metadata only.

For every measured request, the reviewer independently rebuilt the deterministic entity cycle, request-scoped UUID and canonical metadata-only payload hash; checked the actual dispatch hash and source-qualified render binding; and linked the fresh actual hash to the matching source feature SHA, same-inode clone attestation, successful external cache query and one cache load. No resident-cache shortcut was found. Original runtime cache inodes and transient route JSONs were not independently recreated offline; actual inode equality/render routing is supported by pinned hook evidence, while retained feature bytes are independently verified.

## Fixed-window observations

All three replicas in each level shared exactly the same 20-second measurement interval. Counts below use successful SSE completion timestamps in that fixed interval. Requests completed during drain are retained separately and do not inflate the denominator.

| Workload | Closed-loop C per PD | Fixed 20s completion counts, PD1/2/3 | Per-PD rps, PD1/2/3 | All offered/success, including drain |
|---|---:|---|---|---:|
| frontend_png_o8 | 32 | 319/325/325 | 15.95/16.25/16.25 | 1065/1065 |
| frontend_png_o8 | 64 | 324/336/341 | 16.20/16.80/17.05 | 1193/1193 |
| decoder_jpeg_o64 | 32 | 463/471/478 | 23.15/23.55/23.90 | 1508/1508 |
| decoder_jpeg_o64 | 64 | 689/721/706 | 34.45/36.05/35.30 | 2308/2308 |

Every admitted request had one terminal record and replayable DONE/finish/usage milestones. Output lengths were8 or64 as frozen; input-token counts matched the corresponding source serial entity. No E API call/E vision or PD vision forward was observed from each fixed window start through its client drain. Both levels had two consecutive backend-empty observations, zero replayed API/worker balance and complete client terminal balance. Waiting/running/KV distributions, endpoint preemption deltas and actual inflight distributions were independently replayed and retained in the JSON.

## Candidate basis and limits

- `frontend_png_o8`: fixed C64 arithmetic mean **16.683333333333 SSE completions/s per PD**. Candidate source hash, qualification status and all three input rates match. C64 waiting range 59–61, running3–4, KV fraction0.015589–0.022456, endpoint preemption deltas[0.0, 0.0, 0.0]; fraction of the primary window at 64 inflight ranges0.994145–0.994897.
- `decoder_jpeg_o64`: fixed C64 arithmetic mean **35.266666666667 SSE completions/s per PD**. Candidate source hash, qualification status and all three input rates match. C64 waiting range 0–52, running12–64, KV fraction0.017923–0.112073, endpoint preemption deltas[0.0, 0.0, 0.0]; fraction of the primary window at 64 inflight ranges0.988024–0.989370.

C64 was fixed before these observations. C32 remains a sensitivity result; it is not substituted where a replica happens to be faster. Waiting, positive preemption, incomplete occupancy or zero reference values are not favorable-result exclusion gates under the frozen policy. These actual captures had complete required protocol/source/cache/usage/metrics evidence, so no PD-source abstention was required; this does not validate future attainment.

These are finite cached-embedding empirical references, including metadata rendering, fresh hardlink/cache-load cost and shared-CPU effects. They are neither physical maximum nor stationary PD capacities. The three simultaneously observed replicas are not independent deployment repetitions. E-on/PD-off common calibration to cold joint all-off deployment is a conditional transfer assumption; proxy/JSON H and shared-resource interference remain uncovered by a joint-capacity proof. No other-configuration empirical probe or heldout selection outcome existed in this capture.

## Sources

Allpaths below are relative to the existing capture root; no private connection identity or question text is included.

- `results/candidate-freeze.json`: SHA256 `7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a`.
- `results/profiles/frontend_png_o8/common/A/pd_isolation/pdprofile.json`: SHA256 `1290a7ced4830056ffe20c7071246bc2640a849d02fc94106304e89d14d480fb`.
- Corresponding `seed-manifest.json`: SHA256 `0254ee12db08b8327e61c8be888826160334b525fa88fcb6f4d6270501775a9c`.
- `results/profiles/decoder_jpeg_o64/common/A/pd_isolation/pdprofile.json`: SHA256 `8d5fc0a8674c4170f45b5a01e832705a5758f4c857955cb29756523a25155ccd`.
- Corresponding `seed-manifest.json`: SHA256 `96e1fa91d123d6ed3de43488f423edcbd15aa0d3632c191e3041462bc3b91abc`.

Independent program `analysis/review_r2_pd.py`: SHA256 `b5bb4c3c5b2b79e5cb5a021d563d63c62747255345731084401384d8d09c3a18`. JSON review: SHA256 `356e3f35d5d6209d4a4c1eba15930e1760abfef02803ff4cd9c8ab9c1f0890d6`. The JSON includes complete metric summaries, per-instance count/usage/route checks and all source-inventory replay categories.
