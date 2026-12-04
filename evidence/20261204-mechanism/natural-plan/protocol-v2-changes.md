# Final implementation-review contract

`protocol-v2.json` supersedes the earlier design where they differ. It is a local
protocol artifact, not an experiment result. No main validation outcomes were read.

- Preflight is5 minutes, including SIF conversion and other source/input checks.
  The fixed ledger is42 minutes:5+5+5+24+3. Margin is3 minutes; one4-GPU allocation
  remains capped at45 minutes/3 reserved GPU-hours.
- Each calibration cell has an absolute150-second allowance. Startup, warmup,
  serial24, backlog20s and any drain must stop at offset120s, leaving30s for verified
  cleanup. Adding a120-second startup allowance before that cell budget is invalid.
- Once any scientific request was sampled, a timeout is a retained failed
  qualification/interruption with scientific verdict `INCONCLUSIVE`. It must not
  be relabeled as an entirely unrun experiment. Only subsequent unattempted work
  is `NOT_RUN`; all incurred reservation cost still counts.
- The locked cohort contains8 distinct solid-RGB5600×5600 JPEGs, quality85,
  subsampling2, nonprogressive, optimize=false. Image i uses exactly
  `tuple(random.Random(10120400+i).randbytes(3))`; all eight explicit colors are in
  the JSON. Indices0–3 are calibration/warmup;4–7 are isolated/service inputs.
  Global min/max pixels are both1,806,336 and actual visual tokens must be2304.
- Source, input-byte identities and the new explicit validator must be frozen
  before any natural GPU sampling. The fixed-point implementation/checker must
  explicitly support serial2304 and180-second service, rather than mislabel the
  main three-anchor/300-second checker as compatible.
- Both new condition-matched short profiles and baseline calculations must be
  frozen/replayed before the natural service arms. Old V-curves do not transfer.
  Same-information trace algebra may be equal, simple-X stays a partial bound,
  and empirical SSE predictions/necessary resource bounds remain distinct.
- Admission uses only main12 completion/source health/cleanup lifecycle, final
  actual accounting, calendar and reviewed code readiness. Remaining actual budget
  must cover3GPUh and allocation must start by09:10UTC. Main gains never enter the
  decision. Otherwise the optional group is not admitted.

Independent review is limited to source/README/CPU tests when the authors report
readiness. It does not modify their files or access remote/GPU resources or main
validation outcomes.
