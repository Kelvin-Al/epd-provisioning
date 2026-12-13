# Source-bound ColdMMMU geometry features

This slice reads the existing immutable input bank only. It does not read
experimental outcomes, create a new model wire payload, tokenize a new chat
template, fit a model, make forecasts, or run a GPU. Old sources and the anchor
generator/images are unchanged.

`derived/` contains one row for **every1440 old entity occurrence**, tagged by
its original output64/192, plus a separate **720 source-ID** catalogue. The two
old output tags do not select outputs for a new InternVL experiment. Duplicate
image bytes never remove a source or change its weight. In particular,704
heldout source IDs contain691 distinct image SHA values, and all704 retain
equal catalogue weights. Repeated requests in future schedules must receive
their own occurrence weights; this catalogue is not a realized request trace.

## Bound source and confirmed partition

The consumed prepared inventory is
`6af6241d76cbb4b503600bb4383b682392c0c6659be845f9155690a39276ea4f`.
The old catalogue includes five synthetic rows outside this real bank; these
are explicitly recorded as excluded, not silently mixed into720. Every real
row's prompt SHA, wire JPEG SHA/bytes and JPEG header are checked against its
inventory-bound entity metadata. All726 consumed files are rehashed before
writing output:720 wire JPEGs, entities, frozen split, and the two PD seed
manifest/schedule pairs. Unconsumed synthetic schedules are not re-audited.

The frozen source-ID/image lists match exactly16 PD-calibration sources and704
heldout sources. Source IDs, JPEG hashes and prompt hashes have zero intersection
between these partitions. Both old output variants contain exactly one occurrence
of each source ID with identical visual/prompt identity. The two actual fixed PD
seed orders are retained in `source-PD-seed-order.json`. This is a source partition
proof, not runtime/native/source-execution qualification. Missing or inconsistent
partition evidence remains INCONCLUSIVE; source corruption rejects extraction.

The bank was exposed in earlier campaigns. It is neither a new blind dataset nor
the size of the complete public MMMU dataset. The optional source-public-commit
field is null unless a complete40-hex commit is supplied; the exact input
inventory remains the content binding regardless.

## Pure geometry only

The pinned offline oracle is `../prepare_anchors.py`, SHA
`270a954dee1ded51b671a814bd5987bcd4a5c783b3775c2031e14cbc73b3d61f`.
Its safe selected config snapshot is `../source-snapshot.json`, SHA
`2cd7f4d4731d8ce6eff6749898debc1e4f18f2303fa0a6d5ee0f6d01aadccc43`.
The provenance binds exact model revisions and full config/source hashes. No
Hugging Face model module or remote code executes. The helper applies the
already inspected min1/max12-grid/thumbnail policy to original wire JPEG W/H.
Expected T includes the thumbnail; expected embedding rows are V=256T.

The720 source-ID geometry summary is:

| T | Count |
| ---: | ---: |
| 5 | 41 |
| 6 | 11 |
| 7 | 141 |
| 8 | 7 |
| 9 | 110 |
| 10 | 89 |
| 11 | 55 |
| 12 | 2 |
| 13 | 264 |

Across720 sources, meanT=10.0763888889 and meanV=2579.55555556. The704 heldout
sources have meanT=10.0923295455 and meanV=2583.63636364. **317/704 heldout
sources have T>10** and therefore lie beyond the proposed five-anchor training
maximum. They remain explicitly extrapolative under the user-requested new
reachable support{1,3,...,13}; this does not change an old Qwen support rule.
The JSON summaries retain first/second moments, min/max, per-partition and
per-old-output histograms without deduplicating image SHA values.

Media/input provenance includes encoded JPEG bytes, pixel dimensions/area,
MIME, source prompt UTF-8 byte count and input identities. It is **not** a
measurement of media-lane M demand. Measured M, native actualT/V, new-family
chat template/text tokens/payload SHA and every execution field remain null.
`SOURCE_payload_sha256` identifies the old Qwen source body's bytes; it must
never be reused as proof of a new InternVL body's identity.

## Offline CLI

All source locations are explicit; no personal directory is built into code.
Use a fresh output outside the read-only source tree:

```text
python -B derive_features.py --source-prepared <READ_ONLY_PREPARED> --source-manifest-sha256 <PIN> --source-label E3_original_static_input_bank --oracle ../prepare_anchors.py --oracle-sha256 <ORACLE_PIN> --config-snapshot ../source-snapshot.json --config-sha256 <CONFIG_PIN> --output <FRESH_OUTPUT>
python -B test_derive_features.py
```

`--source-public-commit <FULL_SHA>` is optional. Output uses relative source
labels/paths only, omits raw prompts/images and personal input locations, and
includes its own byte/SHA inventory. Existing outputs are rejected. The source
must have regular, contained inventory leaves; aliases/traversal and changed
consumed bytes fail closed.

Eight synthetic CPU tests cover duplicate-weight moments, complete720/1440
partition structure, missing/unknown partition, incorrect source/oracle pins,
source mutation, unsafe paths, a small end-to-end real-JPEG/header interface,
old/new payload separation, and read-only source/fresh-output boundaries.
The actual source extraction independently reports a complete source partition;
all new native/runtime/scientific verdicts remain **INCONCLUSIVE**. Independent
source/CPU review is still required before freezing or publishing these files.
