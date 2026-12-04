# Separate bound tightness from point-forecast accuracy

This is a semantics revision prepared before validation outcomes were unsealed.
It changes no Freeze A/B value, model, calibration input, or original analysis file.
The exact original `compare_frozen.py` SHA256 remains
`12caaaec5aeb5c4ba6747c796c34af3158e4e8a29f6801686bf9f7ad828e2010`.
The new module checks this pinned dependency at runtime.

The original program retained `frozen_status` and warned that point/bound gaps were
descriptive (lines352–357), but its `error_summaries` still pooled numerical values
under `mean_absolute_relative_error` (lines402–405). That warning was insufficient
to prevent interpreting A's `incomplete_resource_bound` as a failed attainable
point forecast. The original source is retained for provenance and its independent
point replay. Use the new program for validation comparisons.

## Predeclared semantic categories

| Frozen row | Semantic category in v2 | Numerical summary |
| --- | --- | --- |
| Components and either trace-resource model, A or B | Modeled necessary constraint over the declared resource graph, conditional on demand transfer | Bound tightness; never attainable-point MAPE |
| Simple X, A or B | Partial worker-only modeled constraint; A explicitly says `incomplete_resource_bound` | Partial-bound tightness; no point-accuracy failure |
| Direct saturation, A | Scalar counterfactual not point-identified | Abstention; no fabricated value or error |
| Direct saturation, B | Condition-matched empirical finite-window SSE forecast | Forecast error against fixed-window SSE completion rate |
| Inverse isolated elapsed, A or B | Diagnostic capacity surrogate | Diagnostic reference deviation; no throughput point MAPE |

The word “necessary” refers to the modeled constraint, conditional on the declared
resource and invariance assumptions. Estimated demands do not make a certified
physical upper bound under arbitrary scheduler/CPU/GIL/workload changes. All frozen
statuses, assumptions and numbers remain visible. If attainable capacity has not
been established, a bound minus observed finite-window throughput is a descriptive
tightness observation. A loose but valid bound is not an incorrect attainable-point
prediction. A point observation above a modeled bound signals a discrepancy with
the estimate/assumptions; it is not automatically a proof of a physical capacity-law
violation.

For every bound, report the signed bound-minus-observed gap, absolute gap, relative
gap and bound/observation ratio. These are explicitly labeled tightness metrics,
not point errors or a cross-method winner ranking. All component/trace/simple-X
rows have zero declared point-forecast slots. Unknown/ineligible values and A's
direct-saturation abstention are not counted as point failures.

B direct saturation was calibrated from client SSE completions in fixed20-second
captures. Its forecast-error target is therefore validation **SSE** completions in
fixed [60,240), denominator180 seconds. Its deviation from aggregate encoder-ready
completion rate is reported separately as a cross-endpoint reference. This preserves
the original measurement target; it does not claim stationary capacity or SLOs.

The output has separate `point_accuracy_summary`, `bound_tightness_summary` and
`diagnostic_deviation_summary`. Every summary names its semantic category and
planned12 slots, numeric values, capture-qualified references, and defined relative
quantities. Zero observed rate retains absolute gaps/errors but has undefined
relative quantities. Missing/incomplete arms stay in the12-slot table.

## Response contrasts

Pool-response and placement-by-pool contrasts retain the fixed model numbers.
For bounds, the result is labeled a **modeled-bound difference**, with its gap
from observed encoder response reported descriptively. The difference of two
necessary upper bounds is not itself a valid bound on the difference of attainable
capacities. Calling it an intervention-effect prediction requires the additional
attainability/invariance assumptions; the comparison does not establish them.

B direct-saturation response is an empirical SSE forecast response and is compared
with SSE response. Isolated native-ready, API-return and SSE elapsed contrasts
remain separate. No p-value, request-level replication, new gate, fit or frozen
prediction adjustment is introduced.

If any constituent arm lacks capture/consistency qualification, contrast point
errors and bound-gap scores are null. Raw observed responses and explicitly labeled
unqualified differences remain available; they do not enter accuracy summaries.

## Require repaired readiness coverage

The v1 qualifier's completeness predicate could miss service native-ready events
while seeing isolated ready events from the same process. This new comparison
does not trust that older predicate. Actual inputs must be SHA-bound reports with
`schema_version:2` and these `capabilities`:

```json
{
  "service_readiness_conservation_checked": true,
  "service_readiness_conservation_complete": true,
  "current_capture_consistency_binding_checked": true,
  "current_capture_consistency_binding_complete": true
}
```

Unchecked/legacy reports cannot certify eligibility. Checked-but-incomplete v2
reports remain visible and become ineligible for numerical scoring; all raw and
unqualified counts in the observed-window record remain available. Conservation
is aggregate over the completed service-E cohort, not a fabricated concurrent
per-request native-ready association or an assertion that an E window count must
equal the SSE window count. The readiness coverage details and the composed
consistency verdict are retained. `attainment_verdict:INCONCLUSIVE` is preserved;
it is not used to filter otherwise complete descriptive observations or to relabel
resource bounds as attainable point forecasts.

## Commands

Only run comparison on actual data after root explicitly unseals outcomes:

```text
python compare_frozen_v2.py --freeze-a <A_JSON> --freeze-b <B_JSON> --arms <V2_AUDIT_INDEX> --artifact-root <AUDIT_ROOT> --validation-root <VALIDATION_ROOT> --output <NEW_V2_COMPARISON>
python -B -m unittest -v test_compare_frozen_v2
```

The SHA-bound index and deployment path mapping are the same as documented for
the original program. The actual-data index cannot use a synthetic flag to relabel
audit files. Synthetic canonical rows are allowed only for local CPU fixtures.
Original A/B arithmetic replay remains available through the unchanged program:

```text
python compare_frozen.py replay --freeze <A_OR_B_JSON> --inputs <EXACT_CALIBRATION_INPUTS> --source-root <CODE_ROOT> --raw-root <CALIBRATION_ROOT> --rule-freeze <RULE_JSON> --expected-freeze-sha <SHA256> --output <NEW_REPLAY_JSON>
```

The new tests verify semantic denominators, unchanged frozen values, B direct-
saturation SSE target, bounds versus response differences, missing/ineligible arms,
and v2 readiness-contract enforcement. They open only synthetic fixtures and
temporary files. No real validation outcomes were read while preparing this revision.
