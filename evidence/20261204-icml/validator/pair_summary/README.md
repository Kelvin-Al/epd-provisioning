# Paired deployment summary, version 1.0.0

This separate standard-library analysis consumes only frozen `audit_sse.py`
1.0.4 reports, `compare_sse.py` 1.0.0 reports, runner status files and an index
copied from the already-declared design. It does not modify or import the
frozen validator, read request journals, inspect responses, launch experiments
or apply a scientific success threshold.

```text
python summarize_pairs.py --index <INDEX_ROOT>/index.json --output summary.json --markdown summary.md
python -m unittest -v test_summarize_pairs
```

All input references must be relative to, and remain inside, the index's
directory. `index-template.json` copies the campaign's frozen plan metadata
without listing any actual result. Populate its `runs` and `pair_reports`
lists after independent audits exist:

```json
{
  "runs": [{
    "seed": 4120401,
    "arm": "1e3pd",
    "audit_report": "audits/seed-4120401-1e3pd.json",
    "runner_status": "results/p1-pair-1-seed-4120401-1e/runner-status.json"
  }],
  "pair_reports": [{
    "seed": 4120401,
    "report": "audits/seed-4120401-pair.json"
  }]
}
```

Keep the template's `design` object, source-plan digest and complete seed list.
Each run attempt has its own index row. Duplicate attempts are all displayed;
no first, last or best attempt is silently selected. Every planned seed remains
in the output, including missing arms.

The first design arm is the reference; every delta is comparison minus
reference, and every ratio is comparison/reference. Zero reference values have
an undefined ratio, explicitly counted rather than replaced by zero or infinity.
The summary reports each pair's effects, then the mean and median of seed-pair
effects. It never pools request observations across deployments for inference.

A pair enters inference only when it has one recorded attempt per arm, completed
runner status with cleanup, a hash-bound status file, all required client
consistency checks passing, a completely observed/dispatched primary cohort,
the frozen rate/window/reference, matched model/deployment settings, and a
source-bound pair report whose frozen-manifest/schedule/executed-payload identity
checks pass. Any consistency FAIL excludes the pair. These are evidence
completeness/identity conditions, not scientific victory thresholds.

Request-level failures and unknown usage do not themselves exclude an otherwise
complete pair. They stay in the planned primary SLO denominator, including a
fully observed arm where every request fails. Nonfailing INCONCLUSIVE cache,
counter or output-budget checks remain visible. Statistical results do not
upgrade those missing qualifications into cold-cache or quality evidence.

Two throughput quantities remain distinct: successful completions timestamped
inside the fixed primary window, and successful primary arrivals completed
by the end of drain divided by primary-window seconds. The compliant-arrival
rate is likewise an arrival-cohort quantity, including drain; it is not a
completion-window goodput. Outcomes are retained for both the whole wave and
the primary arrival cohort.

The frozen report schema preserves joint primary TTFT/TPOT violations and the
entire primary denominator. It does not preserve separate component violation
counts or primary unknown-usage counts; those fields are null with an explicit
reason. Timing percentiles are the existing all-wave successful measurements,
with observed sample counts, and are never presented as primary-only or as
percentiles over failed requests. A mean of wave percentiles is labelled a mean
of the wave-level metric, never a pooled request percentile. Text hashes are
absent, so this analysis makes no text-equality or semantic-quality claim.

Each exact two-sided sign test drops exact zero differences and reports its
nonzero pair count. It uses twice the smaller binomial tail, capped at one,
under independent pair signs with probability 1/2. Three nonzero pairs cannot
produce a two-sided p below 0.25; six cannot produce one below 0.03125.
Empty data return no p value; all observed differences zero return p=1 with
zero informative signs. No epsilon, significance cutoff, multiplicity filter
or winner is introduced. All per-metric p values are unadjusted descriptive
results. The execution order is deterministic and alternating, so this is not
randomized assignment or randomization inference; temporal confounding remains
a limitation.

Nineteen tests use fabricated report fixtures only. They cover small-n signs,
ties, zero denominators, ratio/mean/median arithmetic, missing and duplicate
attempts, source bindings, failed/incomplete runs, all-request failures,
unknown usage, malformed evidence and distinct throughput denominators.
`synthetic_reports/` retains an explicitly synthetic six-pair package and its
summary. `metadata.json` binds the source, tests and plan before any prospective
P1 outcome is opened by this analyst. The campaign verdict remains INCONCLUSIVE.
