# Historical 720-image MMMU cohort provenance

The public two-stage recipe has been recovered. Its postprocessor is byte
identical to the copy retained in the known historical campaign. The original
720-row cohort bytes and ordered prompt identities are verified. A full
public-dataset reconstruction was not run, and the exact upstream source
manifest `c5b35f2e...` was not found within the permitted search scope.

The implementation and documented commands are pinned to
[epd-provisioning at 3ed184e](https://github.com/Kelvin-Al/epd-provisioning/tree/3ed184e3a83229806a9fa1adb2bc75f1744c6518):
[dataset preparation](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/cluster_data.py),
[CLI defaults](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/cluster.py), and
[cohort recipe](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/experiments/four-gpu/README.md#mmmu-replay-and-ranking).
The corresponding Apache-2.0 source and license are included in `reference/`.

## Recovered recipe

1. Stream MMMU/MMMU validation at revision
   `876ce5cb130f7f7e290ce4d9984357737d4db5cf`. Use all subject configurations in
   sorted order. Shuffle each subject independently with seed 17 and buffer
   128, then interleave them round robin. The documented command requests 800
   eligible rows, allowing at most five images per row and 2,073,600 pixels per
   image. These are the published recipe/defaults; the missing upstream
   manifest prevents independently confirming that this exact invocation
   produced the recorded `c5b35...` bytes.
2. Normalize questions using the pinned code: image references retain first
   reference order and become `[Image k]`; options become `A.`, `B.`, etc.,
   followed by `Answer with the option letter.`. Materialize RGB PNG images.
3. Keep the first 720 single-image requests, without another shuffle. The
   postprocessor seed 9197 is recorded in replay metadata and does not control
   cohort selection. It is distinct from the upstream shuffle seed and later
   benchmark request/arrival seeds.
4. Compute natural merged visual tokens as
   `max(1,round(width/28))*max(1,round(height/28))`. Only images outside
   [1600,7744] are resized using the exact aspect/grid calculation in
   `reference/mmmu.py`, with LANCZOS resampling. All 720 images are saved as
   JPEG with quality 93 and other Pillow JPEG defaults. The recovered replay
   records 700 resized images.

The exact output argument must be **`cohort`**: image references include that
relative directory prefix, so changing it changes the request-file hash.
Names are `cohort/images/0000.jpg` through `cohort/images/0719.jpg`. JSON uses
UTF-8, `ensure_ascii=False`, default JSON spacing and a final LF.

## Reconstruction and checks

Run in a fresh Linux working directory with compatible dataset/Pillow
dependencies (the pinned repository documents `requirements-cluster.txt`).
Record the Python, datasets, huggingface_hub, Pillow and JPEG-library versions;
their original preparation versions were not recovered. The bundled model
JSON is the exact historical `91e223...` file; the postprocessor reads only its
encoder visual-token range. No GPU or model weights are required for this
image preparation.

```bash
git clone https://github.com/Kelvin-Al/epd-provisioning.git
cd epd-provisioning
git checkout 3ed184e3a83229806a9fa1adb2bc75f1744c6518
python -B cluster.py prepare --dataset mmmu \
  --revision 876ce5cb130f7f7e290ce4d9984357737d4db5cf \
  --split validation --samples 800 --seed 17 --shuffle-buffer 128 \
  --max-images 5 --max-pixels 2073600 --output mmmu-source
python -B experiments/four-gpu/mmmu.py --source mmmu-source \
  --calibration '<AUDIT_PACKAGE>/reference/frozen-model.json' \
  --output cohort --prompts 720 --seed 9197 --output-len 64
python -B '<AUDIT_PACKAGE>/audit_rebuild.py' \
  --source-workload mmmu-source/workload.json \
  --cohort cohort/requests.jsonl --image-root . --output rebuild-audit.json
```

The auditor never downloads, encodes or modifies data. It checks the upstream
manifest, the 720 ordered prompt/image references, exact cohort bytes and,
when requested, stored JPEG bytes concatenated in request order. It refuses
to overwrite its output. Target SHA-256 values are:

| Artifact | SHA-256 |
| --- | --- |
| Upstream workload manifest | `c5b35f2eac8164ad6f77e358c29035429be5221819354229b6e3e1cc4363814a` |
| Cohort requests, 286756 bytes | `91c1a17aaee82b32a5b06ee6d6afd025d0171a66261a7787f3fce4e2632817e6` |
| 720 persisted JPEGs concatenated in order | `f0ea553e03d8e533fda33187c7417b9b79436437ce8166fdaa8d58871a5b701a` |

`ordered-selection.json` records all 720 prompt hashes and relative filenames
without copying question text or image bytes. `local-identity-audit.json`
verifies the original supplied cohort bytes; source/image checks remain null
because they were not supplied to that local audit.

## Remaining limits

The known related 128-row preparation has a different manifest hash and
shuffle buffer 16. Its single-image rows are not a prefix of this cohort; it
must not be substituted for the missing upstream manifest. The recovered
public recipe is usable for reconstruction and verification, but this audit
does not claim a successful end-to-end byte reproduction.

These hashes identify the **persisted quality-93 cohort JPEGs**. The new
benchmark separately hashes its later Pillow re-encoding and HTTP bodies.
Historical wire payload hashes were not retained, so equivalence of old and
new HTTP payloads is unverified. No P1 scientific result, fit, gate, seed,
window, frozen source or historical PR was changed or selected by this audit.
