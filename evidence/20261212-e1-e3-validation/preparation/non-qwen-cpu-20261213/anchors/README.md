# InternVL CPU anchor preparation

This is local CPU preparation. No new GPU test, weight download, package install,
model import, arbitrary `trust_remote_code`, Git operation, or publication ran.
CPU geometry checks do not qualify a model runtime or establish an accuracy,
throughput, quality, or SLO result. The current original E3 experiment is untouched.

## Verified model distinction

The pinned [InternVL2.5-8B config](https://huggingface.co/OpenGVLab/InternVL2_5-8B/blob/e9e4c0dc1db56bfab10458671519b7fa3dd29463/config.json)
uses `InternVisionModel` and `InternLM2ForCausalLM`. The pinned
[InternVL3-8B config](https://huggingface.co/OpenGVLab/InternVL3-8B/blob/853e3a797a661694b1b8ece0cb72dc2b23e3dac9/config.json)
uses `InternVisionModel` and `Qwen2ForCausalLM`. Thus 2.5-8B is the stronger
choice for a test whose vision **and text** architecture must be outside Qwen.
InternVL3-8B changes the vision/tile mechanism while retaining Qwen text ancestry.
This says nothing about whether one checkpoint will perform better.

Both pinned configurations have image side448, patch14, downsample ratio0.5,
dynamic grids with min1/max12, and thumbnails enabled. Their model code sets
image context length to `(448//14)^2 * .5^2 =256` per tile. Wrapper tags and
ordinary text add prompt tokens;256T describes visual embedding rows only.
The model cards identify the visual encoder as InternViT-300M; the legacy
`vision_config.model_type` string `intern_vit_6b` alone is not a parameter-count
measurement. Only selected safe config fields and complete source-byte hashes
are retained in `source-snapshot.json`.

## Reachable anchors

The [official model-card preprocessing example](https://huggingface.co/OpenGVLab/InternVL2_5-8B/blob/e9e4c0dc1db56bfab10458671519b7fa3dd29463/README.md)
chooses an aspect grid, resizes/crops it, and appends a thumbnail only if the grid
has more than one tile. Therefore default total tiles are **1 or3 through13**;
**T2 is unreachable**. The max12 setting limits grid tiles, not total tiles.
The inspected [official vLLM processor](https://github.com/vllm-project/vllm/blob/e1881041a3a65e75c8cb91dc41b02172564462cd/vllm/transformers_utils/processors/internvl.py)
has the same geometry. Independently captured actual SIF0.33.0 source also has
identical ASTs for the four geometry/PIL functions; constructor defaults and
the256 expression were read separately. This is static-source correspondence,
not successful model execution.

| Split | Total T | Grid columns×rows | Original JPEG W×H | CPU expected V |
| --- | ---: | --- | --- | ---: |
| Calibration | 1 | 1×1 | 448×448 | 256 |
| Calibration | 3 | 2×1 | 896×448 | 768 |
| Calibration | 5 | 2×2 | 896×896 | 1280 |
| Calibration | 7 | 3×2 | 1344×896 | 1792 |
| Calibration | 10 | 3×3 | 1344×1344 | 2560 |
| Heldout interpolation | 6 | 5×1 | 2240×448 | 1536 |
| Separate extrapolation | 13 | 4×3 | 1792×1344 | 3328 |

All choices use **one original image/request** and the same min1/max12/thumbnail
policy. Exact aspect witnesses and the inspected area tie rule select these
grids. Calibration and heldout use different fixed seeds/JPEG hashes. There is
only one synthetic content fixture per anchor; this is a geometry mechanism
test, not content-distribution generalization. `actual_tile_count` and
`actual_visual_tokens` remain null until native execution verifies them.

T13 lies beyond calibration maxT10 but inside runtime-supported max12+thumbnail.
The user explicitly requested this new non-Qwen extrapolation test: support is
all reachable totals {1,3,...,13}, with every T>10 labeled extrapolation. No
additional user permission is missing for T13. This prospective rule must be
frozen before calibration and does not change an old Qwen no-extrapolation gate.
OLS is the selected primary tile-linear estimator; constrained NNLS is a
predeclared sensitivity using the same complete calibration observations. Each
retains its own results and failures. No fallback or outcome-dependent method
swap, fit degree/support change, clipping, partial-anchor rescue, or threshold
claim is allowed. Solver/source/acceptance details still need pre-calibration
freeze and independent review. This protocol decision is not a GPU grant.

## Reproduce CPU files

```text
python -B test_prepare_anchors.py
python -B prepare_anchors.py --source-snapshot source-snapshot.json --output FRESH_DIRECTORY
```

The generator is offline, requires Pillow already available, and refuses an
existing output. JPEG policy is RGB/quality93/subsampling2/nonprogressive.
The manifest saves original JPEG SHA/bytes, decoded RGB SHA, deterministic seed,
grid/thumbnail counts, CPU tile RGB hashes, input-source SHA, generator SHA, and
Python/Pillow versions. It stores relative image paths only. Byte reproduction
requires the recorded image-library version; published JPEG bytes remain the
authoritative input when versions differ. No tile tensor normalization or GPU
work is performed.

The test executes only reviewed, separately recorded geometry/PIL function
excerpts under an AST/call/attribute allowlist. It never executes a model-card
module, arbitrary top-level source, network code, or a downloaded model class.
Tests compare all selected crops against both official cards and the actual
SIF-source functions, plus500 geometry cases against the official vLLM helper.

## Required measurement seam

Keep original request/image counts, T, embedding rows, and physical forward IDs
as different fields. `image_num_patches` and flat pixel tile dimensions must map
back to the original request. A physical tensor leading dimensionT>1 does not
show cross-request batching. Unique logical request IDs, tile ranges and actual
forward membership are needed to establish that claim. Worker spans are charged
once; tile copies must not multiply the same worker busy interval. GPU elapsed
is a separate diagnostic, not host busy union. Missing lineage/actual shape or
cache/source identity stays INCONCLUSIVE.

## Other families require different adapters

[LLaVA-NeXT source](https://github.com/vllm-project/vllm/blob/e1881041a3a65e75c8cb91dc41b02172564462cd/vllm/model_executor/models/llava_next.py)
uses anyres crops/base features and spatial merging with unpadding/newline
features, so decoder visual length is not a universal constant times tile count.
[Pixtral source](https://github.com/vllm-project/vllm/blob/e1881041a3a65e75c8cb91dc41b02172564462cd/vllm/model_executor/models/pixtral.py)
uses variable per-image patch grids; its [processor](https://huggingface.co/docs/transformers/model_doc/pixtral)
also represents row/end boundaries. A future test needs the appropriate patch,
merge, attention and token accounting, rather than swapping these InternVL
anchor sizes into a Qwen hook.

User-proposed R²/MAPE targets remain untested acceptance targets. All GPU,
runtime, quality and service verdicts are INCONCLUSIVE; source review and CPU
reachability do not certify the complete experiment stack.
