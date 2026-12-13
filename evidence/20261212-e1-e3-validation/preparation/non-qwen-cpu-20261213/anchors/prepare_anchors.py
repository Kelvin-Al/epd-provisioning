"""Offline PIL witnesses for the inspected InternVL dynamic-tile algorithm.

No torch/transformers/model import, remote-code execution, or network operation.
The CPU expectations are not measurements of an installed runtime.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import sys

from PIL import Image, __version__ as PILLOW_VERSION


POLICY = {"image_size": 448, "patch_size": 14, "downsample_ratio": 0.5,
          "min_dynamic_patch": 1, "max_dynamic_patch": 12,
          "dynamic_image_size": True, "use_thumbnail": True}
# One synthetic original image per anchor. T includes the optional thumbnail.
ANCHORS = [("cal-T01", "calibration", 1, (1, 1), 13120101),
           ("cal-T03", "calibration", 3, (2, 1), 13120103),
           ("cal-T05", "calibration", 5, (2, 2), 13120105),
           ("cal-T07", "calibration", 7, (3, 2), 13120107),
           ("cal-T10", "calibration", 10, (3, 3), 13120110),
           ("held-T06", "heldout_interpolation", 6, (5, 1), 13120206),
           ("held-T13", "heldout_support_extrapolation", 13, (4, 3), 13120213)]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_policy(policy):
    require(type(policy) is dict and policy == POLICY,
            "Only the explicitly inspected 448/14/.5/min1/max12/thumbnail policy is supported")


def target_ratios(minimum=1, maximum=12):
    # Preserve the inspected official set construction and area-only ordering.
    # Selected witnesses have exact aspect ratios, avoiding arbitrary midpoint ties.
    require(type(minimum) is int and type(maximum) is int and 1 <= minimum <= maximum <= 12,
            "Invalid grid bounds")
    ratios = {(i, j) for n in range(minimum, maximum + 1)
              for i in range(1, n + 1) for j in range(1, n + 1)
              if minimum <= i * j <= maximum}
    return sorted(ratios, key=lambda pair: pair[0] * pair[1])


def choose_grid(width, height, *, image_size=448, ratios=None):
    require(type(width) is int and type(height) is int and width > 0 and height > 0,
            "Image dimensions must be positive integers")
    require(type(image_size) is int and image_size > 0, "Invalid tile size")
    candidates = target_ratios() if ratios is None else ratios
    require(bool(candidates), "No candidate grids")
    aspect = width / height
    best_error, best = float("inf"), (1, 1)
    for columns, rows in candidates:
        require(type(columns) is int and type(rows) is int and columns > 0 and rows > 0,
                "Invalid grid")
        error = abs(aspect - columns / rows)
        if error < best_error:
            best_error, best = error, (columns, rows)
        elif error == best_error and width * height > 0.5 * image_size**2 * columns * rows:
            best = (columns, rows)
    return best


def describe(width, height, policy=None):
    policy = dict(POLICY) if policy is None else policy
    validate_policy(policy)
    columns, rows = choose_grid(width, height, image_size=policy["image_size"])
    grid_tiles = columns * rows
    thumbnail = policy["use_thumbnail"] and grid_tiles != 1
    total = grid_tiles + int(thumbnail)
    per_tile = int((policy["image_size"] // policy["patch_size"])**2 *
                   policy["downsample_ratio"]**2)
    return {"grid_columns": columns, "grid_rows": rows,
            "grid_tile_count": grid_tiles, "thumbnail_included": thumbnail,
            "cpu_expected_tile_count": total, "cpu_expected_tokens_per_tile": per_tile,
            "cpu_expected_visual_tokens": per_tile * total,
            "actual_tile_count": None, "actual_visual_tokens": None,
            "request_count": 1, "original_image_count": 1}


def preprocess_pil(image, policy=None):
    policy = dict(POLICY) if policy is None else policy
    validate_policy(policy)
    require(image.mode == "RGB", "Generator oracle requires explicit RGB input")
    d = describe(*image.size, policy)
    side = policy["image_size"]
    resized = image.resize((d["grid_columns"] * side, d["grid_rows"] * side))
    tiles = [resized.crop(((i % d["grid_columns"]) * side,
                          (i // d["grid_columns"]) * side,
                          (i % d["grid_columns"] + 1) * side,
                          (i // d["grid_columns"] + 1) * side))
             for i in range(d["grid_tile_count"])]
    if d["thumbnail_included"]:
        tiles.append(image.resize((side, side)))
    require(len(tiles) == d["cpu_expected_tile_count"], "Internal tile conservation failed")
    return tiles


def build(output, source_snapshot):
    output, source_snapshot = Path(output), Path(source_snapshot)
    require(not output.exists() and not output.is_symlink(), "Output must be fresh")
    source_raw = source_snapshot.read_bytes()
    source = json.loads(source_raw)
    require(source.get("schema_version") == 1 and source.get("kind") == "inspected_primary_source_snapshot",
            "Wrong source snapshot")
    require(source.get("policy") == POLICY, "Source policy differs")
    require({m["model_id"] for m in source.get("models", [])} ==
            {"OpenGVLab/InternVL2_5-8B", "OpenGVLab/InternVL3-8B"}, "Missing inspected model")
    output.mkdir(parents=True)
    (output / "images").mkdir()
    records = []
    for anchor, split, expected, grid, seed in ANCHORS:
        width, height = (x * POLICY["image_size"] for x in grid)
        d = describe(width, height)
        require((d["grid_columns"], d["grid_rows"]) == grid and
                d["cpu_expected_tile_count"] == expected, "Anchor is not reachable")
        raw_rgb = random.Random(seed).randbytes(width * height * 3)
        image = Image.frombytes("RGB", (width, height), raw_rgb)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=93, subsampling=2,
                   progressive=False, optimize=False)
        image_raw = buffer.getvalue()
        rel = "images/" + anchor + ".jpg"
        with (output / rel).open("xb") as stream:
            stream.write(image_raw)
        with Image.open(io.BytesIO(image_raw)) as decoded:
            require(decoded.size == (width, height), "Encoded dimensions changed")
            rgb = decoded.convert("RGB")
            tiles = preprocess_pil(rgb)
            record = {"anchor_id": anchor, "split": split, "seed": seed,
                      "image_path": rel, "image_mime_type": "image/jpeg",
                      "image_bytes": len(image_raw), "image_sha256": sha(image_raw),
                      "width": width, "height": height, "rgb_before_jpeg_sha256": sha(raw_rgb),
                      "decoded_rgb_sha256": sha(rgb.tobytes()),
                      "cpu_tile_rgb_sha256": [sha(tile.tobytes()) for tile in tiles], **d}
        records.append(record)
    require(len({r["image_sha256"] for r in records}) == len(records), "Repeated image bytes")
    manifest = {"schema_version": 1, "kind": "internvl_cpu_anchor_witnesses",
                "execution_status": "NOT_RUN", "runtime_qualification": "INCONCLUSIVE",
                "policy": POLICY, "source_snapshot_sha256": sha(source_raw),
                "generator_sha256": sha(Path(__file__).read_bytes()),
                "software": {"python": sys.version.split()[0], "pillow": PILLOW_VERSION},
                "jpeg_policy": {"quality": 93, "subsampling": 2, "progressive": False,
                                "optimize": False}, "anchors": records,
                "scope": "CPU geometry/tile witnesses only; no actual native tokens, model execution, throughput, quality, or SLO claim"}
    with (output / "manifest.json").open("xb") as stream:
        stream.write((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    return manifest


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-snapshot", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.output, args.source_snapshot)
    print(json.dumps({"anchor_count": len(result["anchors"]), "runtime_qualification": "INCONCLUSIVE"}))


if __name__ == "__main__":
    main()
