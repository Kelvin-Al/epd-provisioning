# Final known allocation accounting

All eight known top-level jobs are terminal. Shared P2/P3 allocation time is charged once.

| Allocation | State | Reserved GPUs | Wall seconds | Reserved allocated GPU-hours |
| --- | --- | ---: | ---: | ---: |
| 844853 | CANCELLED | 0 | 0.000000 | 0.000000000 |
| 844883 | COMPLETED | 4 | 63.000000 | 0.070000000 |
| 844921 | COMPLETED | 2 | 61.000000 | 0.033888889 |
| 845035 | CANCELLED | 0 | 0.000000 | 0.000000000 |
| 845036 | FAILED | 4 | 0.000000 | 0.000000000 |
| 845062 | CANCELLED | 0 | 0.000000 | 0.000000000 |
| 845063 | COMPLETED | 4 | 11743.000000 | 13.047777778 |
| 846049 | COMPLETED | 4 | 3239.000000 | 3.598888889 |
| Total, unique allocations | | | 15106.000000 | 16.750555556 |

| Recorded phase category | Wall seconds | Reserved allocated GPU-hours |
| --- | ---: | ---: |
| P0 | 3054.247272 | 3.393608080 |
| P1 | 7105.611818 | 7.895124242 |
| other_explicitly_recorded_attempts | 9.587574 | 0.010652860 |
| P2 | 1575.362360 | 1.750402622 |
| P3_exploratory | 1352.524413 | 1.502804903 |
| Unassigned allocation intervals | 2008.666563 | 2.197962848 |

These charges measure reserved allocation time, including idle or CPU work. P0 combines calibration and heldout evaluation. No estimator-specific cost or GPU utilization is inferred; unassigned intervals are not labelled by assumption.
