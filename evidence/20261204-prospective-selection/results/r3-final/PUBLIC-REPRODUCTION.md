# Public report reproduction

The public reports are under `reviews/`, whereas the figure author's original local examples used its analysis-directory layout. From this `r3-final` directory, run:

```sh
python -B figures/generator.py --input-root reviews --output NEW_FIGURE_DIRECTORY
```

Use a fresh output directory and install Matplotlib in the local Python environment. The generator verifies its two report SHA256 pins, reads only those reports, and does not execute a live experiment or evaluator. Its CSVs retain source hashes and JSON pointers. Generated PNG/SVG byte identities can depend on library versions; the published artifact manifest records the original exact files.

The main artifact manifest distinguishes original raw paths/bytes/SHA256 from stored representations. For a `gzip exact original bytes` row, decompress its `stored_path` before verifying its raw `sha256` and `bytes`; verify `stored_sha256` against the compressed file. Compression changes storage only, never the original audit JSON, schedule, count, source hash or qualification. Files withheld for identity/input-body protection remain private and are explicitly listed, so this is a selective evidence release, not a complete standalone runtime bundle.

For source and scientific provenance, begin with [RESULTS.md](RESULTS.md), [the complete-slot replay](reviews/final-complete-replay-summary.json), and [Issue 4](https://github.com/Kelvin-Al/epd-provisioning/issues/4). Scientific campaign verdict remains **INCONCLUSIVE**.
