# Auxiliary P0 capture audit

This audit reads identities, event counts, JPEG manifests and telemetry only.
It does not load predictor comparisons, fit a model, change a frozen gate, or
select observations. Write its output outside the original capture/prepared
trees. Missing or inconsistent evidence remains INCONCLUSIVE.

```bash
python audit_p0_capture_integrity.py \
  --prepared '<PREPARED_EXTRAPOLATION>' \
  --capture '<P0_TRAINING_CAPTURE>' --phase training \
  --benchmark-source '<ACTIVE_VLLM_PACKAGE>/benchmarks/serve.py' \
  --dataset-source '<ACTIVE_VLLM_PACKAGE>/benchmarks/datasets/datasets.py' \
  --output '<AUXILIARY_REPORT_DIRECTORY>/training-integrity.json'
```

The native benchmark first sends a readiness request using the first already
encoded payload. Therefore the image encoding count is the number of planned
main prompts, while native HTTP/forward counts normally include one additional
readiness request. A readiness retry can increase that extra count; the report
retains and flags it rather than changing the original reduction.

The main requests use a newly generated benchmark ID prefix. The readiness
request has no explicit benchmark request ID and obtains a fresh proxy ID.
The prepared proxy derives the same E/PD media UUID from that HTTP ID and image
index. Reusing the first JPEG payload therefore does not itself imply a cache
hit. Source hashes and source-pattern checks document this argument; aggregate
physical-forward counts provide the corresponding capture check.

Queue fields must be present in the retained metric snapshots. The report
lists each sampling gap, boundary offset and sample count for full and frozen
central windows. Sampling density is descriptive: this auxiliary script adds
no numeric threshold after freeze. It cannot certify continuous queue behavior
between snapshots.

Synthetic CPU fixtures verified a consistent capture and detected both a
truncated JPEG manifest and missing PD queue samples. Those fixtures are test
inputs, not experimental evidence. No held-out results were read to create or
test this script.
