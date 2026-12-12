# E1 closed-capture identity checker

`qualify_capture.py` consumes a sealed E1 capture and an externally pinned,
complete E1 calendar3 source tree. It imports no campaign execution code.

```text
python -B qualify_capture.py --capture-root CLOSED_CAPTURE --code-root FROZEN_E1_CODE --freeze-sha256 EXPECTED_FREEZE_SHA --source-commit EXPECTED_PUBLIC_COMMIT --output FRESH_REPORT.json
```

`arms` always has the planned eight deployment/workload rows. Each row's
`native_only_identity` can be copied into the corresponding `analyze.py` index
entry. Missing or contradictory source/native-only evidence produces
`INCONCLUSIVE`; the arithmetic report remains separate and unchanged. A missing
workload-specific run does not turn into a zero observation. Shared global
source/closure failures conservatively leave all affected rows inconclusive.

The checker compares frozen files, patched regular sources and their reported
module origins; global runtime/model/SIF/CPU evidence; role configuration,
actual `runtime_ready` native flags, ABBA deployment order, fresh cache-store
identities, client/run input hashes and offered-tail conservation; original
240-second service plus 30-second drain clocks; and backend/cleanup records.
The warm, service and drain chain must fit its owned deployment interval, with
N4 completing its backend drain before Cold MMMU warmup. Native-on requires an
identified service worker event whose PID occurs in the actual encoder-ready
records and whose integer clocks fit that service's original observation/drain
interval and finish no later than the owned Pool's actual recorded close.
This corroborates source/epoch identity, not per-request coverage.
Native-off and all PD
roles must lack native-profile records. Selection remains on for the encoder
and off for PD in both native conditions.

This is consistency checking of captured evidence, not hardware attestation or
a new per-request actual-token/cache/forward audit. It does not recompute SSE
performance, estimate overhead, infer off-arm native-ready times, or certify
quality/SLO/gain. Failed application requests can retain valid source identity;
their failures remain in the separate arithmetic. The checker does not execute
or change the frozen client, input preparation, or analysis programs.

`test_qualify_capture.py` builds synthetic closed trees only. Its fake runtime,
GPU names and patched sources demonstrate schema/consistency behavior and are
not evidence of an actual GPU qualification. Source author participated in the
earlier harness/controller implementation; this checker is not an independent
certification of the entire execution stack.
