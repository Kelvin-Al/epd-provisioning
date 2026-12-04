# Calibration probe scope audit

The four configurations use identical per-workload30-second low/high Poisson schedules,16 calibration entities, payload identities, strict output contracts and fixed[0,30) DONE-clock SLO-goodput denominators, with all heavy timing off; the rates are9.24/12.705rps for frontend and22.48/30.91rps for decoder. No configuration-dependent offered-rate or denominator difference was found.

The frontend e1m1 score5.333333rps is exactly(267+53)/60: its high probe has347 successful DONE completions within30s but only53 satisfy the reference SLO, so the low score is not a shortened window or lower offered load. The frozen e2m1 versus e1m4 frontend choice differs by just one compliant completion over the two windows(642 versus641), and every recorded output contract is preserved.

The e1m1 common-B source is reused byte-identically from the earlier R2 allocation(46 leaves per workload), whereas the other six deployments are new R3 observations; common B also has a20s/C32 backlog before its open probes, unlike those six new deployments. The same model/SIF/runtime overlay identity does not make these randomized, contemporaneous or replicated calibration trials.

The finite C32 backlog uses231/20=11.55 and562/20=28.1 successful SSE completions to define shared offered loads, not strict-SLO goodput or a physical capacity maximum, and8192 is merely a reserved schedule whose unoffered tails are excluded. The empirical baseline is therefore a four-configuration, two-common-load, short-open-loop strict-SLO search, not a best-possible per-configuration saturation oracle.

The declared shared caps are16min common plus three5min extra probes per workload(31min within the32min per-method ceiling), but the methods consume different observations and actual standalone equal/minimum cost was not measured; common physical capture is counted once, and the observed pool intervals exclude offline audit/freeze/review overhead. Original7f/b414 predictions, recommendations, inputs and all qualifications remain unchanged; this client/auditor author-side audit is not fully independent scientific certification.

| Workload | Configuration | low/high planned=offered=dispatched=terminal | low/high DONE inside30s | low/high strict-good inside30s | Original score(rps) |
| --- | --- | --- | --- | --- | --- |
| frontend_png_o8 | e1m1 | 268/379 | 267/347 | 267/53 | 5.333333333333334 |
| frontend_png_o8 | e1m4 | 268/379 | 267/374 | 267/374 | 10.683333333333334 |
| frontend_png_o8 | e2m1 | 268/379 | 267/375 | 267/375 | 10.7 |
| frontend_png_o8 | e2m4 | 268/379 | 267/375 | 267/366 | 10.55 |
| decoder_jpeg_o64 | e1m1 | 718/906 | 693/870 | 693/870 | 26.05 |
| decoder_jpeg_o64 | e1m4 | 718/906 | 691/865 | 691/865 | 25.933333333333334 |
| decoder_jpeg_o64 | e2m1 | 718/906 | 689/865 | 689/865 | 25.9 |
| decoder_jpeg_o64 | e2m4 | 718/906 | 674/859 | 674/850 | 25.4 |

All planned open-loop requests eventually have successful SSE terminals after drain; post-window completions are retained but do not enter the fixed-window score. The full JSON contains every window/event count, schedule/entity/manifest digest, original reducer/count equality, pool wall interval, budget/source fingerprint and labelled source SHA map. No active/new main, S2 or R4 outcome was read, no experiment or frozen program was rerun, and no source/input/output gate was changed.

JSON report SHA256: `6ac943a475c7f16c671c50e32c2a40228ec4fdfcb200e33e91d2b9deb69e0810`.
