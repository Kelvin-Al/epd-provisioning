# Non-Qwen architecture preparation

This is CPU/static-source preparation only. Existing E3 continues independently.
No new GPU job, allocation, weight download, package installation, Git operation
or publication was performed. GPU runtime, numerical outputs, language quality,
physical cache transfer and service performance remain `INCONCLUSIVE`.

| Candidate | Text backbone from pinned HF config | Native model entry in exact SIF | Exact current EPD metadata bridge | Cache availability in inspected task/standard roots |
| --- | --- | --- | --- | --- |
| InternVL2.5-8B | InternLM2, hidden4096 | InternVLChatModel | Missing native declaration; isolated proposal supplied | No repository found;4 required shards missing within checked roots |
| InternVL3-8B | Qwen2, hidden3584 | InternVLChatModel | Same missing declaration; same bounded proposal applies | No repository found;4 required shards missing within checked roots |
| LLaVA-NeXT Mistral7B | Mistral | LlavaNextForConditionalGeneration | Inherits the same empty generic metadata parser; no adapter proposed | No repository found;4 required shards missing within checked roots |
| Pixtral12B HF checkpoint | Mistral | Its HF config routes through LlavaForConditionalGeneration / PixtralHF processor, distinct from the separate PixtralForConditionalGeneration entry | Same metadata gap; do not apply InternVL schema | No repository found;6 required shards missing within checked roots |

InternVL2.5 is the primary candidate if both vision and text architectures must
differ from Qwen. InternVL3 changes the multimodal architecture while retaining
a Qwen text backbone. The inspected immutable configurations are
[InternVL2.5](https://huggingface.co/OpenGVLab/InternVL2_5-8B/blob/e9e4c0dc1db56bfab10458671519b7fa3dd29463/config.json)
and [InternVL3](https://huggingface.co/OpenGVLab/InternVL3-8B/blob/853e3a797a661694b1b8ece0cb72dc2b23e3dac9/config.json).
The [official vLLM model list](https://docs.vllm.ai/en/latest/models/supported_models/)
supports ordinary model availability in general; the exact SIF source hashes
are the evidence for this preparation's0.33.0 implementation, rather than a
claim that latest documentation qualifies the deployed EPD overlay.

The existing SIF SHA is
`9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0`.
Selected source was read directly from its already identified SquashFS partition
without container execution or framework import;14 selected SIF files and6
manifest-verified overlay files were captured. There was no whole9GB image
rehash in this step, no weight content read and no GPU call. An initial no-`nv`
CPU container-source probe timed out after35s; it was not repeated, and the
successful selected-file route took less than a second per request. The earlier
source/whole-SIF binding and present file hashes are recorded separately.

Three labelled declared/standard HF cache locations were checked for only the
four exact candidate repository names (12 checks). No other user's cache,
scratch tree, shell history, authentication data or weight contents was scanned.
Absence is bounded to these locations; it is not a claim that no copy exists
anywhere. Public HF shard indexes were metadata downloads, not weight downloads.

The crucial EPD gap is source-proven: `InternVLProcessingInfo` inherits the
default parser with no embedding metadata roles. The connector then emits
empty placeholder metadata and the existing proxy keeps the original image for
PD-side preprocessing. The main generic encoder grouping and one-image request
guard are usable in principle, but this raw-image fallback prevents treating
ordinary support as a metadata-only frontend split. See the isolated
[adapter proposal](adapter-proposal/README.md), which has not been installed.

Other preconditions remain:

- The current Pool only allows a Qwen pixel-area policy or one exact Qwen9B
  default override. InternVL needs a new explicitly pinned native-default/tile
  policy, rather than passing unsupported Qwen `min_pixels/max_pixels` values.
- InternVL2.5's pinned tokenizer metadata names `InternLM2Tokenizer` through
  `tokenization_internlm2`. The current Pool does not enable remote-code trust.
  Any future tokenizer-module execution needs source review/pins and an owned
  writable `HF_MODULES_CACHE` separate from read-only model weights. No remote
  code was executed or assumed safe here. InternVL3 uses the built-in Qwen2
  tokenizer, which does not make its text backbone non-Qwen.
- Logical image count, native tile count and cross-request batch size must be
  recorded separately. Native default T is1 or grid-count+thumbnail; T2 is not
  reachable. T13 yields3328 projected image tokens, not13 requests.
- The old Qwen resize annotator, anchor constants and previous fitted
  coefficients do not transfer automatically. New source-bound tile anchors,
  actual native V and all fresh calibration/PD/forecast validation remain
  necessary. Neither source support nor CPU geometry certifies model quality,
  physical forwards, no-PD-vision, SLO safety or a throughput increase.

`compatibility-matrix.json` records revisions, metadata/source SHA identities,
missing shard counts and remaining blockers. Raw metadata/source snapshots and
the task transport helper remain under `private/`; public-safe reports contain
labelled locations rather than real host/account/cache paths. The compatibility
author previously authored related Pool/hook/seed slices; these findings are not
independent external scientific certification.
