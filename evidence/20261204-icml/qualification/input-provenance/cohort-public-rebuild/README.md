# Byte-exact public reconstruction of the 720-image cohort

The ordered cohort can now be reconstructed from the public
[MMMU validation release at this immutable revision](https://huggingface.co/datasets/MMMU/MMMU/tree/876ce5cb130f7f7e290ce4d9984357737d4db5cf).
Both local CPU reconstructions regenerated the original requests SHA-256
`91c1a17aaee82b32a5b06ee6d6afd025d0171a66261a7787f3fce4e2632817e6`
and persisted JPEG concatenation SHA-256
`f0ea553e03d8e533fda33187c7417b9b79436437ce8166fdaa8d58871a5b701a`.
Every persisted JPEG and every later re-encoded image matched the frozen
new benchmark's individual identities: **720/720 for each representation**.

This adds a deterministic reconstruction route. The historical upstream
sampling manifest `c5b35f2e...` and original preparation invocation remain
unrecovered. The old HTTP payload bytes were not preserved; these checks do
not establish historical HTTP payload equivalence.

## Fixed public row identities

`ordered-public-row-identities.json` identifies the public subset, validation
row ID, image column and original encoded-image hash for every ordered slot.
There are 720 slots and 717 unique prompt hashes. Two prompt hashes refer to
multiple different images: mechanical-engineering slots 159/216/410 and music
slots 275/580. These are retained as distinct slots.

The first prompt-only attempt stopped rather than selecting an ambiguous
image. Its source and failure report are preserved as `rebuild_public_v1.py`
and `v1-ambiguous-result.json`. Their private original names are recorded in
`v1-failure-preservation.json`; the public aliases have identical bytes.

The resolution attempt applied the same recovered transform to every
candidate and selected the unique candidate matching the already frozen
persisted-image identity. It then froze the ordered public row IDs. A
separate fresh-output replay used those **row IDs for selection**; hashes
were used only after generation for verification. Its 720 rows all record
`identity_resolution: published_ordered_public_row_identity`.

## Reproduce from the fixed row manifest

Run from this directory, with a new output directory. The `--row-identities`
argument is essential for this fixed-row replay. Omitting it invokes the
earlier discovery mode that resolves candidates against frozen image hashes.

```bash
python -B rebuild_public_v2.py \
  --catalog hf-catalog.json \
  --ordered-selection ordered-selection.json \
  --entities expected-image-identities.jsonl \
  --normalizer-source cluster_data.py \
  --row-identities ordered-public-row-identities.json \
  --output <NEW_PRIVATE_OUTPUT> --budget-seconds 900
```

The script downloads only the thirty validation parquet files, totaling
341,234,748 bytes. Canonical URLs use
`https://huggingface.co/datasets/MMMU/MMMU/resolve/<revision>/<path>`;
the immutable paths, lengths and LFS SHA-256 values are in `hf-catalog.json`.
Downloaded files are checked before decoding. No access token, datasets
library, SSH or GPU is required. For an existing verified local cache, add
`--download-cache <PARQUET_DIRECTORY>`; cached files use `<subset>.parquet`
names and are rehashed before reuse.

`expected-image-identities.jsonl` is a question-free projection of the
already frozen prepared entity manifest, whose original SHA-256 is
`3412534a66e342570271895fb6a65f9406489d990b7826e1d9a17b36a409c0ae`.
Its derivation and SHA-256 are in `identity-provenance.json`. In row-ID replay
mode, its image hashes are verification targets and do not choose rows.

Public rows supply question text and raw image bytes during execution. The
script normalizes their question text, converts image pixels to RGB, applies
the recovered aspect/grid resize only outside [1600,7744] merged visual
tokens, and encodes JPEG quality 93. It regenerates requests with relative
`cohort/images/NNNN.jpg` references and the original JSON formatting. It
then decodes each regenerated JPEG and re-encodes with default Pillow JPEG
settings to verify the new benchmark's image representation. Seven hundred
images are resized, matching the historical replay record.

The normalizer is byte-identical to
[the pinned Apache-2.0 dataset-preparation source](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/cluster_data.py).
The resize/encoding recipe comes from
[the pinned cohort postprocessor](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/experiments/four-gpu/mmmu.py).
The historical intermediate RGB PNG roundtrip preserves the pixel values;
the new route reads public embedded bytes directly and is verified against
all persisted JPEG hashes.

## Environment, reports and scope

Successful local execution used Windows, Python 3.14.6, Pillow 12.3.0,
PyArrow 23.0.1 and NumPy 2.4.6. Pillow reported JPEG API 8.0 and
libjpeg-turbo 3.1.3. `requirements.txt` records the package versions. No
dependency installation, model download, GPU execution, SSH connection or
remote image scan was performed in this check.

`resolved-rebuild-result.json` records the identity-resolution run.
`rowid-replay-result.json` records the fresh-output fixed-row replay.
Each includes expected/actual hashes for all 720 slots, immutable public
file identities and source hashes. The public bundle includes no image,
parquet, reconstructed request/question text, signed redirect URL or private
path. Downloaded and regenerated images remain local private outputs.

The immutable dataset
[card declares Apache-2.0](https://huggingface.co/datasets/MMMU/MMMU/blob/876ce5cb130f7f7e290ce4d9984357737d4db5cf/README.md)
and discusses underlying image sources and copyright handling. Source
attribution is retained; the included `LICENSE` is the pinned provisioning
source license. This bundle publishes recipes and identities, not images.
The check establishes byte reproducibility for the captured inputs. It does
not recover the old sampler history or add a quality, performance or service
claim. No frozen experimental input, result, gate or old PR was modified.
