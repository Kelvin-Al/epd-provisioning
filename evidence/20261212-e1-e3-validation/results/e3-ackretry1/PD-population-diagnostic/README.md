# Closed E3 PD population diagnostic

Scientific verdict: **INCONCLUSIVE**. This separate retrospective diagnostic does not modify the frozen forecast, primary14.0506% MAPE, score, actions or original prospective audit.

Calibration single-PD finite references:

| Output | C32 count /20s | C32 rps | C64 count /20s | C64 rps |
|---|---:|---:|---:|---:|
|64|204|10.2|297|14.85|
|192|96|4.8|147|7.35|

Service primary[20,100) PD gauge samples (unweighted means):

| Layout | Output/load | PD per-role mean running range | Sum of means* | Largest individual waiting sample |
|---|---|---:|---:|---:|
|1e3pd|64/low|12.833–14.641|42.051|0|
|1e3pd|64/high|17.987–22.872|62.410|0|
|1e3pd|192/low|29.859–31.628|92.705|0|
|1e3pd|192/high|35.769–46.282|121.667|1|
|2e2pd|64/low|24.551–24.782|49.333|1|
|2e2pd|64/high|51.500–55.705|107.205|4|
|2e2pd|192/low|45.769–55.051|100.821|1|
|2e2pd|192/high|60.474–61.269|121.744|1|
|3e1pd|64/low|106.532–106.532|106.532|17|
|3e1pd|64/high|116.154–116.154|116.154|18|
|3e1pd|192/low|117.192–117.192|117.192|6|
|3e1pd|192/high|118.658–118.658|118.658|19|

*The sum of means is not a simultaneous sample, occupancy peak or exactly conserved client count. Per-role scrapes are sequential; no interpolation is used.

All12windows have bracketed PD samples; per-PD counts are78 or79. One-PD sampled running means exceed100, whereas every three-PD instance mean is below64. The global128-client cap is shared across E and all PDs, so the service population is not nPD independent copies of the C64 calibration. Calibration C32→C64 response also changes. These are descriptive evidence consistent with a finite-population transfer limitation.

This does not establish cause, quantify a corrected forecast, demonstrate hardware saturation, infer memory peak, fit C128, or improve a primary score. Running/waiting are sampled scheduler gauges; averages miss transients and are not throughput or utilization. The underlying cache/role/protocol qualifications are upstream evidence, not re-certified here. Unknown values remain null.

Files: calibration-PD-reference.csv (4rows); service-per-PD-population.csv (24rows); service-window-population.csv (12rows); report.json (source hashes/method/limits); derive_pd_population.py (no campaign imports or service-result replay).
