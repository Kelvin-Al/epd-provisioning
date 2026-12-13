# InternVL metadata integration proposal

State: **STATIC_ADAPTER_PROPOSAL_NOT_GPU_QUALIFIED**. This directory prepares three
source-guarded diffs and one inert stdlib dependency. It does not install them,
start a service, import a model, download weights, or authorize GPU work. The
earlier `../adapter-proposal/` is immutable and remains separately reviewed.

## Smallest proposed connection

1. Native InternVL processing declares `image_num_patches` as a metadata field.
   The actual inspected EC collector reads that declaration and converts each
   per-image scalar with `torch.atleast_1d(...).tolist()`, producing `[T]`.
   The parser/prompt replacement is the earlier proposal, with an additional
   runtime check of **literal patch size 14 and downsample ratio 0.5**. Checking
   only the derived value 256 would admit other, unreviewed configurations.
   The entire `InternVLChatModel` AST, including vision/projector/splitting and
   weight loading, stays unchanged.
2. The new proxy diff wraps the exact existing `rewrite_for_decode` executable
   body in a strict, one-original-image boundary. It requires one encoder
   feature, one nonempty hash, and exactly `image_num_patches:[T]`. Missing or
   unrecognized metadata raises before the native raw-image fallback. The
   existing `NO_REWRITE` path also raises before PD. The request-scoped UUID is
   preserved. No unsupported proxy flag is invented.
3. The metadata-only PD parser receives one logical image, whose selected
   placeholder size is **derived** as `T*256`. The source-qualified tensor/trace
   qualification must separately observe native placeholder V and embedding
   dimensions. The proxy does **not** receive independent native V in its current
   encoder response, so the live boundary deliberately does not label this
   arithmetic as measured V. T=13 declares 3328 positions; it is still one image.
4. The single-PD exporter diff adds an InternVL check immediately after the
   existing exporter verifies the retained file/header, source run/events and
   the unique producer metadata/token/cache-save records. It binds their exact
   fingerprints, cache hash, original item index 0, native V, embedding header,
   and the **selected model/revision from the source-qualified settings**,
   and the metadata-only body template. Existing generic PD request/clone
   functions preserve the opaque metadata without a Qwen field translation.
   Their real cache/source audits remain mandatory.

`internvl_epd_contract.normalize_observed_forward` is a contract for a **future
actual-tensor observer**, not an installed observer. For members T3/T13 it checks
16 packed tile rows, two per-image outputs with 768/3328 tokens, and **N=2** as
the demand denominator. It does not infer tile counts from scheduler membership.
The future observer must attach these fields to the exact physical forward and
source-qualified request/image/hash members; actual CUDA and thread ownership
are still unqualified. Media accounting remains per-thread interval union,
summed across physical threads, divided by capacity and original image count.

## Prepare review artifacts locally

The CLI reads regular, SHA-matched sources/config and writes a fresh, disjoint
output. It produces unified diffs, the dependency and a hash inventory; it never
applies a patch. Paths below are placeholders for the previously inspected local
snapshots, **not** an executable GPU launch command:

```text
python -B prepare_proposal.py \
  --native-source <native-internvl.py> \
  --proxy-source <disagg_epd_proxy.py> \
  --seed-source <single_pd_profile.py> \
  --model-config <immutable-HF-config.json> \
  --model-id OpenGVLab/InternVL2_5-8B \
  --revision e9e4c0dc1db56bfab10458671519b7fa3dd29463 \
  --output <fresh-review-output>
```

`generated-v2-2_5/` and `generated-v2-3/` are current local author preflight artifacts, with
target byte SHA values for future independent patch replay. They contain no
model weights or full model source copies. The exact source/config pins and
canonical primary URLs are in `source-bindings.json`.

`generated-2_5/`, `generated-3/` and `history/v1-before-model-binding/` retain the
first candidate. Independent review found that its seed diff used the observed
header width as the expected width, permitting a cross-model 4096/3584 mismatch.
The current diff instead passes source-qualified `settings.model/revision` and
checks against that model's pinned width; both cross-model directions, wrong
body model and wrong revision are negative fixtures. The old artifacts are
historical previews, **not** the current integration proposal.

## Future installation and launch requirements

This is a proposal for a **new isolated overlay** only. Future installation must
verify all parent source hashes, apply the three diffs, verify all target hashes,
and make `internvl_epd_contract.py` importable to the proxy and single-PD helper
via an owned source path. Both encoder and PD must use the same new native parser
bytes. The single-PD helper's AST-only proxy extractor still works: the wrapper
keeps its public function name and imports the dependency inside that function.

`launch-proposal.json` deliberately has `launch_argv:null` and remains blocked:

- No complete weights/tokenizer/custom-code source qualification. InternVL2.5
  uses InternLM2 tokenizer metadata with an `auto_map`; no custom module was
  executed. If needed later, its reviewed module source and an owned writable
  `HF_MODULES_CACHE` must be separate from immutable model weights. InternVL3's
  Qwen2 text backbone must remain explicit in cross-architecture claims.
- Existing Qwen Pool admission and settings are unchanged. A future separate
  Pool must explicitly admit the pinned InternVL model/native tile policy and
  record every role's effective processor/tokenizer/config/patch identity.
- Actual torch/HF metadata-to-tensor conversion, processor caching, prompt
  replacement/tokenizer IDs, physical tile/output packing, native V, retained
  tensor file headers, runtime cache hashes, no PD vision forward, source roles
  and full capture conservation remain **INCONCLUSIVE**.
- The reused single-PD helper currently permits fixed outputs 8/64/192 only.
  Optional 128/256/384-token designs are **unsupported by this proposal** until
  separately implemented/reviewed; no fallback or silent substitution occurs.
- Any future measurement needs a separate user GPU grant and source/input/gate
  freeze, including reviewed tile trace wiring and prospective forecast ACK.
  This CPU preparation cannot authorize or certify that run.

## CPU evidence and limits

Run `python -B -X utf8 test_integration.py` from this directory with the existing
local source snapshots available. Only inspected pure AST functions, stdlib and
symbolic tensors/processors are executed. No torch, transformers, vLLM, custom
model module, transport or CUDA import is performed.

The fixtures exercise the actual EC collector, generated strict proxy, metadata
parser, actual AST-only seed proxy extractor, actual generic `request_body` and
hook `pd_request_spec`, and actual `verified_seed`/`ensure_pd_clone` functions.
The clone uses a tiny **opaque sentinel file**, not a real tensor: verified bytes
and inode equality establish only the filesystem seam. It proves neither a valid
embedding nor cache loading. Both hidden sizes and all seven tile witnesses are
covered; malformed/missing metadata, the raw bypass, wrong V/shape/cache lineage,
wrong parent SHA, overwrite and read-only input overlap are negative cases.

Author relationship: the author also wrote the prior isolated adapter and related
Pool/hook/single-PD slices. This report is author-side source/CPU evidence; a new
independent review is required. Source/CPU success is not runtime or scientific
PASS, model quality evidence, or a non-Qwen EPD performance claim.
