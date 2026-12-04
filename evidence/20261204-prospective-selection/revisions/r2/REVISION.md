# r2: consumer allocation observation placement

The first allocation failed during warmup, before valid calibration. The r1 observation read `num_encoder_token` before the original method had assigned it. Compilation and the earlier25 CPU contracts did not exercise this producer branch. The old immutable source and failed run remain evidence; their cost is not reset.

The only changed executable base leaf is `harness/runtime_adapter.py`. The new insertion occurs after the existing `get_num_encoder_embeds` assignment, which is reached only for a consumer with a cache hit. Producers and consumer misses retain their original early returns. `cache_allocation` therefore describes a consumer allocation; native producer visual-token observations remain separate and unchanged.

`python -B revisions/r2/harness/test_runtime_adapter_r2.py` passes31 CPU tests: the existing25 contracts and six behavioral tests extracted from the actual generated connector method. One test reproduces the old frozen producer failure. The remaining tests verify producer skip, consumer miss, consumer hit and query/token failure behavior. No model, GPU or remote operation is used.

`revision-author-report.json` binds old/new adapter and generated connector hashes. The copied r1 manifest and identity record are historical base references, not a valid r2 execution freeze. Independent review, a fresh r2 manifest and actual runtime qualification are required before retry. The owner must include the first allocation's231seconds on4GPUs in the cumulative40GPU-hour ledger. Scientific results remain INCONCLUSIVE.
