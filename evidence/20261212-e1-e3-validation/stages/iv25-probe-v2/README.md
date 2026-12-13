# InternVL2.5-8B two-GPU handoff probe, tokenizer retry

The first probe, job 880705, closed before client execution. Both servers stopped in SentencePiece with the diagnostic `piece must not include null character`. See the [upstream report](https://github.com/google/sentencepiece/issues/1308) and the [closed attempt](../../results/iv25-probe-v1/manifest.json).

This attempt uses a read-only, job-local [SentencePiece 0.2.3 wheel](https://pypi.org/project/sentencepiece/0.2.3/) checked against its distribution and per-file digests. The resolution check verifies the actual Python and native modules. The shared environment, model, tokenizer.model and original six probe requests are unchanged. No measurement clock, audit rule or performance target changes.

The [ledger](plan/protocol.json) includes the failed probe and completed E3 allocation. Reserve at most 900 seconds on two H800s. No concurrent allocation. Require complete cleanup, exact outputs, observed native tile and cache witnesses, and absence of service-time PD vision before admission of the transfer study. Scientific status **INCONCLUSIVE**.
