The single-PD reference uses30 seconds of closed-loop requests at C64, with
the first10 seconds reserved for fill/warmup and successful DONE completions
in `[10,30)` counted over a20-second denominator. C32 uses exactly the same
clock as a separately retained sensitivity; it cannot replace the C64 primary.

All offers, dispatches, terminal outcomes, generation deviations, source
lineage and preemptions across the full30 seconds and its drain remain in the
capture. Warmup errors are retained. A warmup request completing during the
primary interval counts by its actual DONE timestamp; there is no reset at10s.
The combined client/backend drain ends at `start_mono_ns + 60e9`, including
the original30-second admission period. Callers must retain and use this
original deadline rather than restarting a drain allowance after the client.

Gate, run, per-level report and top-level report declare:

```json
{"duration_seconds":30,"primary_interval_seconds":[10,30],"primary_duration_seconds":20}
```

The run additionally retains `duration_s:30`, `primary_interval_s:[10,30]`,
`start_mono_ns`, `cutoff_mono_ns` and `drain_deadline_mono_ns`. The cutoff is
30 seconds after start; there is no `admission_cutoff_mono_ns` alias.
Old20-second captures cannot be relabelled as this version. The existing
export/prepare/measure/deactivate/summarize interfaces are unchanged.

This prospective warmup policy was changed before any E2/E3 GPU measurement.
It remains a finite empirical cached-embedding reference, including alias and
filesystem overhead. It is not peak capacity, Eq17 packing capacity, or an
SLO-safe rate. The source-author CPU tests do not qualify an actual9B runtime.
Version1.0.1 sources and their review remain preserved as historical evidence.
