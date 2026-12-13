# Isolated InternVL placeholder-metadata proposal

State: **STATIC_ADAPTER_PROPOSAL_NOT_GPU_QUALIFIED**. No existing framework,
overlay, campaign source or running process is modified. There is no non-Qwen
GPU authorization, model import, weight download, remote-code execution or
installation in this proposal.

The exact inspected SIF contains vLLM0.33.0, version commit suffix `g4ba787ec9`.
Its original `model_executor/models/internvl.py` has SHA
`32aca0116ece9f898fbaec139872b5ea469e8099f7d6d215f6ac7d269ad63631`.
It implements ordinary InternVL multimodal inference, logical-image output
splitting, and explicit vision/language module marking. These interfaces do not
by themselves establish EPD metadata-only operation.

The native InternVL processing-info classes inherit a default
`MultiModalDataParser` whose `embedding_fields={}`. The actual connector resolves
placeholder metadata from this declaration, so an InternVL image produces an
empty metadata dictionary. The exact proxy then returns raw image content when
metadata is empty. A pure-source CPU test reproduces this path without importing
torch, vLLM, transformers or a model. Merely registering `InternVLChatModel` is
therefore insufficient for the desired E/PD frontend separation.

`generate_adapter.py` guards the whole original InternVL source SHA and five
unique source contexts. It creates an isolated copy under `generated/` only:

```text
python -B generate_adapter.py --source SELECTED_SIF_SOURCE/internvl.py \
  --output generated/internvl.py
```

The generated copy retains source copyright/license headers. Its changes are:

1. An image-only dictionary parser declares `image_num_patches` as placeholder
   metadata and `image_embeds` as embedding values. Embedding values are optional
   only when the existing EC-consumer flag allows missing embeddings.
2. It validates integer per-image tile counts and supplied embedding lengths /
   hidden widths. Unknown, missing, zero, float or unreachable counts fail;
   wrong supplied embeddings fail. It delegates real source images to the
   existing raw-image parser for the E side.
3. A source-bound parser factory permits only the inspected native policy:
   image448, patch14, downsample0.5, dynamic grid1..12 and thumbnail enabled.
   That gives256 projected image tokens/tile and feasible total T in
   `{1,3,4,...,13}`. Other processor policies reject this proposal.
4. The InternVL prompt replacement accepts dictionary metadata and uses the
   actual `image_num_patches` to size the same image-token selection as the E
   processor. The rest of the vision model, projector, forward, output splitting
   and weights loader remain AST-identical.

The field name is taken from the actual native processor and field config, not
borrowed from Qwen's `image_grid_thw`. No original image dimensions are needed to
size an already processed image's placeholder once T is source-bound. T13 means
3328 image-embedding tokens, not13 independent requests or13 logical images.
Wrapper/start/end tokens remain distinct from selected embedding positions.

`contracts.py` contains a separate proposed strict proxy boundary. It must be
explicitly integrated into a fresh source-bound proxy before any future
scientific use. It rejects absent/wrong metadata **before** invoking the old
proxy's raw-image fallback, cross-checks E's actual visual-token count, and then
requires exactly one metadata-only `image_embeds` item. This is not automatically
installed by the model patch generator. Running only the generated model file
does not enforce the strict proxy contract.

The opaque seed-binding example requires the original producer request/event
SHA, an actual retained embedding-file SHA/header shape and native V. It can
bind T13 to `[3328,4096]` for InternVL2.5-8B or `[3328,3584]` for InternVL3-8B.
The helper does not hash a real cache file or establish that a supplied SHA is
truthful. The existing seed exporter/clone audit must independently rehash the
closed producer run/events, unique metadata/token/cache-save events and retained
embedding before accepting such a record. No cache artifact is fabricated here.

The CPU tests use the exact inspected collector, parser field-role methods,
proxy rewrite and native prompt-replacement function, with explicitly synthetic
tensor/field/tokenizer interfaces. They establish the proposed schema and
control flow, including equal E/PD placeholder counts, not actual HF batching,
GPU outputs, embedding values or language quality. Symbolic tokenizer IDs are
not an actual tokenizer validation. Tests include both expected hidden widths,
all seven selected T values, wrong metadata/usage/header shapes and producer
versus consumer value requirements.

```text
python -B test_adapter.py
```

Twelve CPU tests pass. The first added prompt-boundary test initially lacked a
synthetic torch symbol and was corrected in the test namespace; no native source
was changed to fix the fixture. The generated source is syntax-checked only and
has not been imported as a framework model.

Remaining prospective integration requirements include a separately reviewed
Pool model/default-processor policy, pinned tokenizer/custom-module policy,
strict proxy wiring, native metadata/tile trace extension, fresh weight/runtime
qualification, source freeze and budget authorization. The old Qwen traffic
annotator and hardcoded five-anchor forecast contract must not be reused as if
they described InternVL. No actual forecast, fit or heldout observation is
created by this preparation.

For physical accounting, a single original image remains one `num_items` member
even if its pixel tensor has T rows. The current generic encoder grouping and
model output split preserve logical-image membership. A future hook should
record native `image_num_patches` per member and `pixel_values_flat.shape[0]`
per grouped call, requiring their sum to agree; output embedding lengths and
placeholder V must agree per image. Keep cross-request batch size N separate
from total tiles. Resource demand denominators remain milliseconds per original
encoded image/request, with GPU elapsed nested in worker ownership and media
thread capacity normalized as before. No timing/throughput gain is claimed.
