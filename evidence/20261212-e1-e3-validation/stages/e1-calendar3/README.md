# E1 native encoder-profiler overhead audit

Frozen before GPU measurement for [Issue 7](https://github.com/Kelvin-Al/epd-provisioning/issues/7).
Four fresh deployments follow on/off/off/on. Every deployment contains N4 and Cold MMMU,
with separate warm12 and 240-second service clocks, primary [30,210) / 180 seconds.
Each workload gets two adjacent deployment pairs. Shared light and selection wall observers
remain enabled in both arms; only the encoder native wall/CUDA profiler changes. All PD timing
is off. The comparison is incremental native-profiler cost, not removal of every observer.

Qwen2.5-VL-3B, 1E:3PD, media4, encoder max-seqs1, PD 8GiB KV, chunk512, context8192,
MM processor min784/max4064256, C32; N4 output8, Cold MMMU output64.
This controlled finite-load audit does not establish production SLO/capacity gain or an
expected overhead below any selected percentage. Report both pair differences, failures,
missing observations and endpoint definitions; do not invent confidence intervals.

The [executable plan](plan/protocol.json), [input inventory](e1/prepared/prepared-manifest.json),
[source/input inventory](freeze.json) and [independent reviews](validator) bind the actual bytes.
724 frozen JPEGs comprise four N4 images and 720 MMMU wire images. MMMU source JPEGs and wire
JPEGs differ: the latter are reconstructed with the SHA-pinned historical adapter and match
all 720 old wire hashes and sizes. Original prompts and source IDs are preserved.
MMMU attribution: [MMMU benchmark and dataset card](https://huggingface.co/datasets/MMMU/MMMU),
whose card declares Apache-2.0; JPEG reconstruction is disclosed in [input provenance](e1/prepared/provenance.json).

One4080-second (68-minute) four-GPU reservation has a4.533333 reservedGPUh maximum. The full Issue7 ledger
includes all stages, failures and startup within20 GPUh and the2026-12-13 03:00 HongKong
hard stop. No GPU result exists at source freeze. Source/operator checks are distinct from
scientific/performance acceptance, which remains INCONCLUSIVE until actual evidence is scored.

Operator revision: [repair record](plan/operator-repair.json) preserves the original zero-allocation submission rejection. Only batch-script line endings and prospective reservation granularity/budget accounting changed; the executable plan supersedes inherited historical budget prose.

Calendar revision: the owner extended the hard stop to2026-12-13 06:00HongKong, with20GPUh/4H800 unchanged. The earlier queued reservation was cancelled at0GPUh; see [extension record](plan/calendar-extension.json). The executable plan supersedes earlier calendar prose.
