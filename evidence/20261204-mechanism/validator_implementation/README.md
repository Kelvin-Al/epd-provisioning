# Independent mechanism audit v0.1.0

Freeze before scientific outcomes. Standard-library validator; no scientific win
threshold. Use Python -B. It reads every admitted ID, validates contiguous indexes,
unique terminals, bounded concurrency, frozen body/image identity, actual output8,
separate completion/cohort denominators and independent worker evidence.

```
python -B validator_implementation/audit_mechanism.py \
  --run-dir <DEPLOYMENT/service> --input-manifest <INPUTS/manifest.json> \
  --client-source <CODE/harness/client.py> \
  --expected-hook <DEPLOYMENT/hook-config.json> \
  --trace <DEPLOYMENT/traces/mechanism-PID.jsonl> \
  --native-trace <DEPLOYMENT/epd-profile/epd-PID.jsonl> \
  --cache-trace <DEPLOYMENT/ec-audit.jsonl> --output <NEW_REPORT.json>
```

Repeat --trace/--native-trace for all encoder files. Common deployment trace files
may contain other explicit calibration phases; matching uses the exact current
run prefix and contiguous index with only the declared proxy/engine suffixes.
Actual V comes from native token records, never requested geometry. The X direct
CPU call legitimately has submitted_ns=null; P requires queue submission time.
The fixture config key is fixture_rgb_sha256; its observed work field is rgb_digest.
Missing traces, actual-token records, source or first-cache decisions cannot give
a complete audit PASS. All failed/timeout/unfinished/not-dispatched outcomes remain.

These are data/identity checks. Resource backlog, PD headroom, transfer of serial
demand to concurrent execution and systematic observer-off overhead require their
own evidence. The last remains unknown; all conditions share the observer and are
scoped to the instrumented synthetic system. No production or complete black-box
novelty claim follows. The campaign verdict is INCONCLUSIVE independently of a
consistent trace. Exact treatment labels are not blinded.

CPU synthetic mutation tests: python -B -m unittest discover -s validator_implementation -v
Loopback client tests: python -B -m unittest discover -s tests_client -v
The latter require aiohttp/Pillow from the existing local environment. They make
only loopback HTTP calls with synthetic image bytes, no remote/model/GPU operation.
