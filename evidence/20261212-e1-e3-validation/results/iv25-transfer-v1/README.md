# iv25-transfer-v1 raw measurement records

[Issue 7](https://github.com/Kelvin-Al/epd-provisioning/issues/7) governs the experiment. This release contains structured measurement records from Slurm job 881295. Each file has an entry in [manifest.json](manifest.json). The manifest binds the original terminal archive, the capture inventory and all released bytes. The job's original [code and protocol](https://github.com/Kelvin-Al/epd-provisioning/tree/c2a8434f810d9f159cdd32d4740281ff972c361e/evidence/20261212-e1-e3-validation/stages/iv25-transfer-v1) are pinned separately.

* Use `python unpack_raw.py` in this folder to verify all files. Use `python unpack_raw.py --out ../restored-iv25-transfer-v1` for a new destination.
* Large streams consist of independently readable gzip parts in manifest order. Each JSONL part ends on a record boundary. The files retain the original order, failure records and timestamps.
* Exact files retain the original bytes. Identity or payload redactions replace sensitive fields with explicit placeholders. Original hashes always refer to the private capture. The public file hashes refer to released bytes. Each withheld file has a reason. Unstructured server diagnostics, original prompts, images and tensors remain private.
* Only the controller's original operational records, forecasts, qualification records and measurement streams are provided. No post-run performance analysis was requested for this delivery. Mechanical status is scoped to the original check. Scientific verdict **INCONCLUSIVE**.

The release is complete for the structured records listed in the manifest, including partial attempts if present. Do not infer an unobserved execution from a planned schedule.
