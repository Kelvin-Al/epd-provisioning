# Prospective encoder extrapolation protocol

The declared extrapolation points are merged visual token counts 9216, 10816, and 12544, corresponding to square images of 2688, 2912, and 3136 pixels. They exceed the historical training maximum of 7744. Freeze these points, all comparator fits, image manifests, run order, and measurement rules before observing their GPU results. Keep the historical interpolation negative results in the same evidence package.

## Qwen visual attention and processor limits

The official Qwen2.5-VL-3B-Instruct snapshot [66285546](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct/blob/66285546d2b821cf421d4f5eb2576359d3770cd3/config.json) has 32 vision layers, patch size 14, spatial merge size two, window size 112, and full-attention layers 7, 15, 23, and 31. The remaining layers use window attention. Full-attention arithmetic therefore retains a quadratic term, although kernel selection, memory limits, CPU work, and attainable occupancy can change actual wall time outside calibration.

The [processor snapshot](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct/blob/66285546d2b821cf421d4f5eb2576359d3770cd3/preprocessor_config.json) permits at most 12,845,056 pixels. The proposed points contain 7,225,344, 8,479,744, and 9,834,496 pixels, all below that configured limit. Their raw patch-token counts are 36,864, 43,264, and 50,176. Their merged grids have side lengths 96, 104, and 112, divisible by the four-token merged-window side. This avoids introducing a new partial-window pattern at these three points.

The loaded checkpoint and processor must still be identified from the actual serving files; a public reference configuration does not verify the files loaded on the experiment host. Validate the emitted `image_grid_thw` and observed merged visual-token count before interpreting the experiment.

## Existing entry points and required isolated changes

The archived `run_epd_calibration.py --encoder-holdout-probe` path cannot accept these three token values. It uses the hardcoded small-image `HELD_OUT` mix and four 35-second rate waves, with profiling disabled in that branch. It also expects `frozen-model.json` and `blind-plan.json`, rather than the historical component-frozen file.

The lower-level `run_epd_superpod.py --waves <JSON>` accepts a list of wave dictionaries. A single-size bucket is `"{(2688, 2688, 1): 1.0}"`. Fields include `name`, `rate`, `seconds` or `prompts`, `serial`, `input_len`, `output_len`, `range_ratio`, and `seed`. Use `--profile`, `--encoder-max-seqs 1`, and enough PD capacity to keep PD from binding.

The archived runner hardcodes `--max-model-len 8192` for both E and PD workers. The proposed images alone exceed that limit. An independent campaign runner must explicitly set a context limit of 16384 and retain the exact change; do not modify old scripts or historical results. The encoder's existing 114688 maximum batched-token bound exceeds the proposed raw patch-token counts. The PD memory, chunking, queue behavior, and preemption counters still need qualification under the declared context limit.

The production `encoder_demands` helper deliberately rejects visual tokens outside its calibrated range. Evaluate frozen polynomial coefficients in the experimental analysis without weakening that production guard or representing the extrapolated predictions as already qualified planner outputs. RF-X predictions beyond the maximum training feature are expected to remain at a training-supported leaf value; report that behavior rather than changing the RF after seeing the new results.

## Match the historical image distribution

The archived random-mm generator samples independent uint8 RGB pixels with NumPy `default_rng`. Its `process_image(PIL)` path converts to RGB and saves JPEG bytes using Pillow defaults, then sends a JPEG data URL. Historical training contains one serial/saturation pair per anchor: 24 serial requests and a 14-second saturation wave. Each held-out anchor has two such pairs, with the second offered rate multiplied by 1.25. The base seed is 117 and the runner adds each wave index; token lengths and offsets consume RNG state before image generation.

Use IID RGB JPEG images for the main extrapolation comparison. PNG, blurred noise, and natural photos change compression and CPU decode work, and should be separate declared distribution tests. Merely choosing a different seed does not establish SHA-256 disjointness from historical payloads. The old captures do not retain an encoded-image hash manifest, so a direct new-versus-old payload-hash intersection remains unavailable unless the exact old sampler is replayed.

`generate_image_cohort.py` creates a new frozen cohort, preserving the IID RGB distribution and actual `Image.save(format="JPEG")` call. It records JPEG payload and raw-RGB hashes, dimensions, encoded byte count, subsampling, quantization-table digest, NumPy/Pillow/libjpeg versions, and an explicit independent SeedSequence scheme. With an excluded hash manifest, it rejects an overlap; without one, it labels the historical overlap check unavailable.

```bash
python generate_image_cohort.py \
  --output <NEW_IMAGE_COHORT> \
  --visual-tokens 9216 10816 12544 \
  --images-per-anchor 40 \
  --warmup-images 5 \
  --seed <FROZEN_NEW_SEED>
```

Generate the images on the experiment host using the declared image-library environment. The JPEG cohort can be large; publish the generator, software identities, seeds, and manifests as the key reproducibility records. If a fixed image pool is cycled during saturation, use request-scoped media identities and verify actual forward/cache counters. Otherwise repeated bytes can turn an intended cold-encode experiment into a cache-reuse benchmark.

For a complete extrapolation result, retain CPU-inclusive normalized worker demand, each resource-lane mean, encoder completion rate, PD headroom, failed or unfinished requests, and all attempted points. An out-of-range failure, image resizing, OOM, changed bottleneck, or inability to saturate the encoder is a result to preserve, not a reason to silently replace a frozen test point.
