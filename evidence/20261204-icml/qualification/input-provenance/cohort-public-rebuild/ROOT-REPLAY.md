# Additional root replay

The root agent reran rebuild_public_v2.py with the published fixed row-ID
manifest in a fresh private output directory, using the same verified public
parquet cache and the recorded Anaconda environment. No original cohort JPEG
or request file was an input. The first invocation used a different bundled
Python without PyArrow and stopped before generating outputs; the successful
invocation used the recorded Python/Pillow/PyArrow environment, with no install.

verify_rebuilt_outputs.py then independently read all 720 generated JPEG files,
checked each against its frozen persisted hash, re-encoded every wire image,
and checked all 720 wire hashes. It also verified the actual generated request
file hash, the JPEG concatenation hash and all selected public row identities.
root-output-verification.json records those checks and explicitly binds the
row-ID manifest as an input. The builder report is deterministic and has the
same bytes as rowid-replay-result.json; its hash is bound by the root report.

The original bundle SHA manifest is retained unchanged. These root additions
carry their own input/script/report hashes; they do not redefine that original
inventory. Historical c5 sampling provenance and old HTTP payload equivalence
remain unknown. This is input-byte reproduction, not a performance or quality
victory criterion. Reconstructed images and question text are not published.
