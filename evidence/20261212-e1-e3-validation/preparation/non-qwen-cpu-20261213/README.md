# Non-Qwen EPD CPU preparation

Scientific verdict: **INCONCLUSIVE**. State: **NOT_GPU_READY**.
No GPU experiment, model-weight download, model execution or installation was performed for this preparation.
The existing E2/E3 grant and its cumulative 20 GPU-hour ceiling are unchanged.

The preferred model is **InternVL2.5-8B**: its pinned configuration uses InternViT and InternLM2.
InternVL3-8B uses a Qwen2 language backbone, so it would support a cross-vision-architecture claim with a narrower scope.

Prepared artifacts:

- [Synthetic anchors](anchors/README.md): five calibration totals `T={1,3,5,7,10}` and two heldout totals `T={6,13}`, seven reproducible JPEGs, expected `V=256T`, and pinned geometry provenance. With thumbnails and a 12-grid-tile ceiling, total `T=2` is unreachable. Actual native counts remain unknown.
- [MMMU features](anchors/mmmu-features/README.md): the existing 720-source subset remains partitioned into 16 PD-calibration and 704 heldout sources. Request occurrences and repeated image bytes retain their original weights. Of the 704 heldout sources, 317 lie above calibration `T=10`; they are explicitly marked extrapolation.
- [Compatibility audit](compatibility/README.md): selected sources from the actual vLLM 0.33.0 container, model metadata, and cache checks. The current InternVL embedding-metadata path does not complete the EPD handoff; raw-image fallback would invalidate an encoder-isolation experiment. The proposed adapter has CPU/source checks but is not installed or runtime-qualified.
- [Protocol proposal](protocol/PROTOCOL-PROPOSAL.md): primary OLS plus named NNLS sensitivity, two synthetic holdouts, auto-KV PD reference, and 12 counterbalanced service waves for Cold MMMU output64. Global offered rates are fixed before heldout execution; ties, abstentions, overload failures and missing work are retained.
- [Independent CPU review](independent-review/cpu-preparation-review.json): exact regeneration of eight anchor artifacts, inventory hashes, all 720 geometry records, source partition and protocol arithmetic. Thirty author CPU checks were rerun. This review does not qualify tokens, cache misses, KV, physical batching or service behavior.

The recommended future envelope is one separately bounded 2-GPU/10-minute readiness probe and a rounded 4-GPU/135-minute main reservation: **9.33 allocated GPU-hours total**, proposed as a **new 10 GPU-hour ceiling** including failure allowance. These are reservation caps, not measured runtime or a new execution grant. The original 1.5–2-hour runtime estimate is not established. Offline archival and CPU scoring can run after GPU release.

Before any GPU request, finish and review the native metadata/seed/proxy integration, verify model availability and exact tokenizer/source pins, and freeze an accepted campaign plan and validators. A large KV allocation alone does not establish a compute or bandwidth bottleneck; target fit errors, optimal-split selection and SLO results remain unmeasured.
