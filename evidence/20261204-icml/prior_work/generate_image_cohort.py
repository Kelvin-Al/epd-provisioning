"""Create a frozen IID RGB JPEG cohort with encoded-payload SHA-256 records.

The image distribution and Pillow JPEG save call match the historical vLLM
random-mm generator. A new independent SeedSequence protocol is explicit;
these images do not pretend to replay the historical sampler RNG state.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
from math import isqrt
from pathlib import Path
import platform

import numpy as np
from PIL import Image, JpegImagePlugin, features, __version__ as pillow_version


def generate(output: Path, visual_tokens: list[int], images_per_anchor: int,
             warmup_images: int, seed: int, exclude_manifests: list[Path]):
    if min(images_per_anchor, *visual_tokens) <= 0 or warmup_images < 0 or seed < 0:
        raise ValueError("Counts and visual token values must be positive; seed and warmup count must be nonnegative")
    if len(set(visual_tokens)) != len(visual_tokens):
        raise ValueError("Duplicate anchor")
    if any(isqrt(v) ** 2 != v for v in visual_tokens):
        raise ValueError("Square images require perfect-square merged token counts")
    excluded = set()
    exclusions = []
    for path in exclude_manifests:
        source = path.read_bytes()
        manifest = json.loads(source)
        rows = manifest["images"]
        for row in rows:
            value = row["sha256"]
            if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError("An excluded manifest has an invalid encoded-payload hash")
            excluded.add(value)
        exclusions.append({"name": path.name, "sha256": sha256(source).hexdigest(), "image_count": len(rows)})

    output.mkdir(parents=True, exist_ok=False)
    rows = []
    seen = set()
    for v in visual_tokens:
        side = 28 * isqrt(v)
        directory = output / "images" / f"v{v}"
        directory.mkdir(parents=True)
        for index in range(warmup_images + images_per_anchor):
            rng = np.random.default_rng(np.random.SeedSequence([seed, v, index]))
            pixels = rng.integers(0, 256, (side, side, 3), dtype=np.uint8)
            image = Image.fromarray(pixels)
            buffer = io.BytesIO()
            # Preserve the actual historical process_image(PIL) encoding call.
            image.save(buffer, format="JPEG")
            payload = buffer.getvalue()
            encoded_hash = sha256(payload).hexdigest()
            if encoded_hash in excluded or encoded_hash in seen:
                raise ValueError("Generated encoded image overlaps an excluded or earlier image")
            seen.add(encoded_hash)
            with Image.open(io.BytesIO(payload)) as decoded:
                sampling = JpegImagePlugin.get_sampling(decoded)
                quantization = decoded.quantization
                if decoded.size != (side, side) or decoded.format != "JPEG":
                    raise ValueError("Encoded image has an unexpected shape or format")
            role = "warmup" if index < warmup_images else "measurement"
            role_index = index if role == "warmup" else index - warmup_images
            destination = directory / f"{role}-{role_index:03d}.jpg"
            destination.write_bytes(payload)
            rows.append({
                "path": destination.relative_to(output).as_posix(),
                "role": role, "role_index": role_index, "generator_index": index,
                "visual_tokens": v, "height": side, "width": side,
                "raw_patch_tokens": 4 * v, "byte_count": len(payload),
                "sha256": encoded_hash, "raw_rgb_sha256": sha256(pixels.tobytes()).hexdigest(),
                "jpeg_subsampling": sampling,
                "jpeg_quantization_tables_sha256": sha256(json.dumps(quantization, sort_keys=True).encode()).hexdigest(),
            })
    manifest = {
        "status": "frozen_image_cohort",
        "purpose": "Prospective encoder extrapolation inputs; no GPU experiment has run",
        "distribution": "Independent discrete Uniform[0,255] RGB pixels, matching historical random-mm content distribution",
        "encoding": "Pillow Image.save(buffer, format='JPEG') with default JPEG options, matching historical process_image",
        "rng": {"generator": "numpy.default_rng", "bit_generator": "PCG64",
                "scheme": "SeedSequence([seed, visual_tokens, generator_index])", "seed": seed},
        "software": {"python": platform.python_version(), "numpy": np.__version__,
                     "pillow": pillow_version, "jpeg_codec": features.version_codec("jpg"),
                     "libjpeg_turbo": features.version_feature("libjpeg_turbo") if features.check_feature("libjpeg_turbo") else None},
        "visual_tokens": visual_tokens, "measurement_images_per_anchor": images_per_anchor,
        "warmup_images_per_anchor": warmup_images,
        "exclusion_inputs": exclusions,
        "training_payload_overlap_check": "zero_overlap_against_supplied_encoded_hashes" if exclusions else "not_checked_no_training_payload_hash_manifest",
        "images": rows,
    }
    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--visual-tokens", type=int, nargs="+", required=True)
    parser.add_argument("--images-per-anchor", type=int, required=True)
    parser.add_argument("--warmup-images", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--exclude-manifest", type=Path, action="append", default=[])
    args = parser.parse_args()
    result = generate(args.output, args.visual_tokens, args.images_per_anchor,
                      args.warmup_images, args.seed, args.exclude_manifest)
    print(json.dumps({"status": result["status"], "image_count": len(result["images"]),
                      "training_payload_overlap_check": result["training_payload_overlap_check"]}))


if __name__ == "__main__":
    main()
