# Independent E3 closed-client replay

The raw replay was sealed before reading the parent evaluator output. The program imports only stdlib and never imports the campaign reducer, client or evaluator. The original client is still the source of the compact network milestones; this is a separate offline arithmetic observer, not a second network capture. The author also authored earlier shared-client/auditor slices, so this is not external-author scientific certification.

Verified source commit `98322414d20d0c886c0d67158fba77d0bfa1058f`, CODE freeze `adc276c6ddc27f2afb0001b8ce3884c4b31008e193ec0844285f68f136ac2fb7`, and all881 listed frozen CODE files plus the independently hashed freeze.json (882 CODE files total). All consumed captured sources and the complete generated input inventory match their recorded raw SHA/byte identities. Three deployment source certificates and cleanup/status role bindings have no bounded identity discrepancy. All three captured source records declare E native profiling on and PD native profiling off; this is not an all-observer-off experiment. Full physical/native per-request trace replay was not performed here; actual scientific status remains **INCONCLUSIVE**.

Across all12 service waves: 32955 planned/offered IDs, 26313 HTTP dispatches, 26313 exact-output64/192 application successes, 6642 explicit overflow rejections, 0 unoffered. All dispatched requests have valid HTTP200/DONE/finish/usage fixed-output success; no timeout, malformed-SSE, unfinished or generation-deviation outcome is observed. Main completion window `[20,100)` contains 17341 strict DONEs, of which 8684 satisfy both offered-TTFT<=2000ms and client TPOT<=50ms. Another 1223 strict completions occur in the `[120,150)` drain interval and remain separate.

| Output | Split | Load | Planned | Overflow | Primary DONE | SSE rps | SLO goodput rps | Primary-offer cohort SLO fraction |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 | 1:3 | low | 2413 | 0 | 1608 | 20.1000 | 20.1000 | 1.00000000 |
| 64 | 1:3 | high | 3801 | 444 | 2206 | 27.5750 | 2.2250 | 0.07103611 |
| 192 | 1:3 | low | 1834 | 0 | 1202 | 15.0250 | 15.0250 | 1.00000000 |
| 192 | 1:3 | high | 2937 | 895 | 1330 | 16.6250 | 15.7625 | 0.66481855 |
| 192 | 2:2 | low | 1834 | 40 | 1188 | 14.8500 | 14.8500 | 0.98368679 |
| 192 | 2:2 | high | 2937 | 870 | 1351 | 16.8875 | 16.8875 | 0.69002016 |
| 64 | 2:2 | low | 2413 | 0 | 1607 | 20.0875 | 19.9250 | 0.99009901 |
| 64 | 2:2 | high | 3801 | 402 | 2250 | 28.1250 | 3.3000 | 0.09890110 |
| 64 | 3:1 | low | 2413 | 314 | 1403 | 17.5375 | 0.0000 | 0.00000000 |
| 64 | 3:1 | high | 3801 | 1683 | 1401 | 17.5125 | 0.0000 | 0.00000000 |
| 192 | 3:1 | low | 1834 | 465 | 899 | 11.2375 | 0.4750 | 0.00489396 |
| 192 | 3:1 | high | 2937 | 1529 | 896 | 11.2000 | 0.0000 | 0.00000000 |

Primary completion counts use actual DONE time and denominator80s. The distinct primary offer cohort includes every frozen planned arrival in `[20,100)`, including rejected IDs; its SLO numerator may finish later within the recorded drain. Latency quantiles are type7 over explicitly available observations, with known/missing counts and the entire planned-ID denominator retained. Available-only quantiles are not imputed all-request latency percentiles. A zero TPOT from coalesced client content is preserved, not turned into missing or treated as native per-token timing.

Conditional client-response oracle results (not qualified stationary capacities):

- Output64/low: observed best `1:3` at20.1000rps. Full/classic/worker recommend `2:2`, relative regret0.00062189; GPU-inverse `1:3`, regret0.00000000; serial-inverse `2:2`, regret0.00062189.
- Output64/high: observed best `2:2` at28.1250rps. Full/classic/worker recommend `2:2`, relative regret0.00000000; GPU-inverse `1:3`, regret0.01955556; serial-inverse `2:2`, regret0.00000000.
- Output192/low: observed best `1:3` at15.0250rps. Full/classic/worker recommend `1:3`, relative regret0.00000000; GPU-inverse `1:3`, regret0.00000000; serial-inverse `2:2`, regret0.01164725.
- Output192/high: observed best `2:2` at16.8875rps. Full/classic/worker recommend `1:3`, relative regret0.01554404; GPU-inverse `1:3`, regret0.01554404; serial-inverse `2:2`, regret0.00000000.

Full lane and same-information classic remain numerically identical. Full lane also selects the same four actions as worker-only in these frozen workloads; no extra component advantage is established. Full/classic/worker hit2/4 raw best placements. The64-token low-load difference between1:3 and2:2 is exactly one primary DONE (20.1000vs20.0875rps), not statistical evidence. Direct response polynomial remains a1:3 same-layout diagnostic with no multi-split recommendation; its ABSTAIN is not filled with zero. No coefficients, gates, recommendations, inputs or original results were changed.

Raw report SHA256: `51fd1db13f6e9a7aca5a00a397fa716b16d4e436825845d94ca459dd7f386247`. Requests CSV SHA256: `d2d374e19fd393deb3a3e9aa3b46ffb395de7316f8d77e5d1bfa72a90134d0e9`. Replay source SHA256: `299abf1f36b6a76298928415a54680265fd1a12f989c94e7734f05564977c798`. Six synthetic arithmetic tests passed before the real replay. Parent analysis outputs have not been read at this seal/review stage.
