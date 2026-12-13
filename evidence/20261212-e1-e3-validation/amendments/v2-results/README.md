# E3 and InternVL raw measurements

Each capture includes its structured records, manifest and unpacker. Both failed attempts are retained. No retrospective scoring or performance analysis is included.

| Experiment | Slurm job | State | Closed service windows | Structured files | Download and verify |
| --- | ---: | --- | ---: | ---: | --- |
| E3 revised run | 880696 | COMPLETED | 24 | 613 | [Capture](../../results/e3-capacity-v2/closed) · [Manifest](../../results/e3-capacity-v2/closed/manifest.json) |
| InternVL handoff, first attempt | 880705 | FAILED | n/a | 17 | [Capture](../../results/iv25-probe-v1) · [Manifest](../../results/iv25-probe-v1/manifest.json) |
| InternVL handoff, tokenizer retry | 881261 | COMPLETED | n/a | 34 | [Capture](../../results/iv25-probe-v2) · [Manifest](../../results/iv25-probe-v2/manifest.json) |
| InternVL four GPUs, first attempt | 881295 | FAILED | 0 | 151 | [Capture](../../results/iv25-transfer-v1) · [Manifest](../../results/iv25-transfer-v1/manifest.json) |
| InternVL four GPUs, completed run | 881404 | COMPLETED | 12 | 540 | [Capture](../../results/iv25-transfer-v2) · [Manifest](../../results/iv25-transfer-v2/manifest.json) |

## Reconstruct the records

Download the capture directory including its `files/` subdirectory. From that directory, run `python unpack_raw.py` to verify all parts and file hashes. Run `python unpack_raw.py --out ../restored-job` with a fresh path outside the capture to restore the JSON and JSONL hierarchy. Large streams use gzip parts in manifest order.

The download excludes unstructured operational diagnostics, original prompt and image banks, tensors, and runtime installations. Redacted files and withheld entries are identified in the manifest. Original digests refer to the private archive. Public hashes bind the released bytes.

## Resource accounting

The [Slurm ledger](resource-ledger.json) contains all eleven allocations, including the earlier six, both failed attempts, startup and cleanup. Total use was 115,208 GPU-seconds (32.0022 GPU-hours) within the 44 GPU-hour grant. Job states describe execution. Scientific status remains **INCONCLUSIVE**.

The [capture index](capture-index.json) pins the commits, manifests and archive hashes. See [Issue 7](https://github.com/Kelvin-Al/epd-provisioning/issues/7) for scope and source revisions.
