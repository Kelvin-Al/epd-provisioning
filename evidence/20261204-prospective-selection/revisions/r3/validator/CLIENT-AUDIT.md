# Selection client and offline audit

This is a new explicit source contract. Earlier campaigns and their frozen programs remain unchanged. The scientific campaign verdict is not determined by this consistency checker.

The standalone `harness/wire.py` builds canonical JSON with the entity's frozen generation fields and a user message containing text and a literal URL-only JPEG data URL. It never re-encodes a JPEG. Input preparation and the executing client share this small immutable recipe; the auditor reconstructs the body independently without importing either module. Each configured candidate receives the same prepared workload/block/load schedule, request IDs and body bytes. Each fresh deployment must have its own cache directory. The low/high window IDs differ, so request UUIDs do not repeat within a deployment.

```sh
python -B harness/client.py run \
  --inputs prepared --manifest prepared/windows/WORKLOAD/b1/low/manifest.json \
  --endpoint http://LOOPBACK:PORT/v1/chat/completions \
  --deployment-id CONFIG-b1 --output results/CONFIG-b1/low \
  --cpu-affinity CPU_A,CPU_B --drain 30 \
  --deadline-utc FROZEN_RESOURCE_STOP --last-dispatch-utc FROZEN_DISPATCH_STOP
```

The manifest fixes duration, primary interval, SLO, maximum inflight count, entity inventory and schedule hashes. There is no runtime rate override. `run` requires absolute open-loop arrivals. Each planned arrival is released against one absolute monotonic start clock. A full inflight set produces an explicit `rejected_overflow` result rather than a wait for capacity. No HTTP operation starts after the admission cutoff. Cancelled or unoffered suffix slots remain explicit, and all dispatched tasks are drained or cancelled within the task deadline. Source-qualified scheduled-arrival overhead is measured as dispatch lag, without a performance-based lag rejection threshold.

The client must already inherit exactly the two requested logical CPU IDs. It verifies and records inherited/effective affinity; the pool records the original allocation and the other 30 logical IDs. This does not establish exclusive physical cores. All candidate configurations use the same policy.

`run-profile` uses the same wire/SSE observer with a manifest that explicitly selects `serial` or `closed_loop`. Serial calibration reserves 24 requests; a backlog profile has a finite reserved entity queue. Its actual offered prefix and unused queue tail are separate. The unused profile tail is not an offered failure and never enters a success denominator. These profiles are not labelled open-loop validation.

## SSE observation and goodput

The incremental parser handles fragmented UTF-8 and SSE lines/events. A compact journal records first nonempty content arrival, finish reason, usage, DONE, and a sealed final-last-content milestone at DONE. That milestone contains the original last-content clock, content-chunk count, generated-text UTF-8 byte count and SHA; no generated text or raw packet stream is retained. The terminal references its exact journal sequence and SHA. Client-observed coalescing can yield a zero last-minus-first interval; content chunks are never counted as output tokens.

The offline auditor independently recomputes clocks and counts from those compact milestones. This is one source-qualified client stream, not a second network observer. The DONE clock, rather than HTTP EOF or the usage tail, assigns successful completions to full or primary windows. TTFT from planned arrival includes client dispatch lag; dispatch-to-first-content TTFT is retained separately. TPOT is `(last_nonempty-first_nonempty)/(reported_output_tokens-1)`, excluding DONE/usage tail. Reported counts below two or unknown produce undefined TPOT and no goodput.

The campaign's strict generation contract requires reported output tokens equal the entity's frozen maximum (8 or 64, with `ignore_eos=true`) as well as valid DONE, stop/length finish, usage and the frozen offer-TTFT/TPOT limits. Transport success is retained separately. A successful transport with unknown or nonconforming generation makes cross-configuration ranking INCONCLUSIVE; it is not erased or rewarded for generating fewer tokens. The two 300-second validation windows use independent frozen schedules. Full `[0,300)` and primary `[60,240)` completion counts/rates are separate from planned-arrival cohorts, dispatches, rejection, failure and drain counts.

## Audit invocation and source qualification

```sh
python -B validator/selection_audit.py \
  --run-dir results/CONFIG-b1/low --inputs prepared \
  --manifest prepared/windows/WORKLOAD/b1/low/manifest.json \
  --client-source harness/client.py \
  --source-qualification results/CONFIG-b1/source-qualification.json \
  --lightweight-trace results/CONFIG-b1/traces/selection-PID.jsonl \
  --artifact-root results/CONFIG-b1 --output results/CONFIG-b1/low-audit.json
```

Repeat `--lightweight-trace` for each role/process file and optionally `--cache-trace` for separate canonical cache files. All minimal events use `schema: epd-selection-v1`. Source qualification carries the client and lightweight-hook SHA, role/instance-specific config SHA and mode, runtime capabilities, assigned CPU sets and the declared role inventory. The runtime-ready hook SHA and each event's role config/mode are checked. Cache events need canonical HTTP `request_id`, encoder role, and explicit miss/hit/resident decisions. Successful requests require one actual positive visual-token observation, one completed physical forward of one image and the cold-cache decision. Missing capabilities or events produce INCONCLUSIVE; contradictions and guard failures produce FAIL. Detailed timing-off runs do not acquire fabricated encoder-ready timestamps or span qualifications.

With `--artifact-root`, `source_sha256` contains only actual relative files under that deployment; outside inputs/code are explicitly separated in `external_source_sha256` and `external_labels`. `qualified`, `capture_complete` and six `qualification_checks` support the common-profile reducer. Unqualified raw counts remain visible, while qualified rate fields are null. No throughput advantage, stationary capacity, answer quality or observer-free claim follows from audit PASS.

CPU tests: `python -B validator/test_selection.py`. They include parser/mutation fixtures, independent milestone arithmetic, strict generation and missing-counter cases, actual prepared input-interface checks performed separately, and a loopback-only open-arrival burst showing explicit overflow rather than covert queueing. No remote service or GPU is used.
