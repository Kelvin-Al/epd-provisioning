"""Frozen solid-colour JPEG inputs for the separate native sensitivity study."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random

from PIL import Image, __version__ as pillow_version


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(output):
    output = Path(output)
    if output.exists():
        raise ValueError("Refuse existing natural inputs")
    output.mkdir(parents=True)
    entries = []
    for index in range(8):
        seed = 10120400 + index
        colour = tuple(random.Random(seed).randbytes(3))
        image = Image.new("RGB", (5600, 5600), colour)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85, subsampling=2,
                   progressive=False, optimize=False)
        image.close()
        data = buffer.getvalue()
        with Image.open(io.BytesIO(data)) as decoded:
            rgb_digest = sha(decoded.convert("RGB").tobytes())
        name = f"image-2304-{index}.jpg"
        (output / name).write_bytes(data)
        entries.append({"visual_tokens": 2304, "index": index, "path": name,
                        "pixels": [5600, 5600], "source_pixels": [5600, 5600],
                        "seed": seed, "rgb": list(colour), "sha256": sha(data),
                        "bytes": len(data), "decoded_rgb_sha256": rgb_digest})
    if len({tuple(row["rgb"]) for row in entries}) != 8:
        raise ValueError("Frozen colour seeds unexpectedly collide")
    manifest = {"schema_version": 1, "study": "native_natural_sensitivity",
                "generator": "random.Random(10120400+index).randbytes(3) RGB solid; Pillow JPEG quality85 subsampling2 progressiveFalse optimizeFalse",
                "generator_source_sha256": sha(Path(__file__).read_bytes()),
                "pillow_version": pillow_version, "entries": entries,
                "generation": {"model": "Qwen/Qwen2.5-VL-3B-Instruct", "max_tokens": 8,
                               "ignore_eos": True, "temperature": 0, "seed": 91204,
                               "stream": True, "stream_options": {"include_usage": True}},
                "prompt": "Describe this image briefly.",
                "generator_order": "Random(seed xor 0x5EED) reshuffles four entities each cycle; admitted prefix only; heldout indices4..7, calibration0..3",
                "requested_visual_tokens_note": "2304 is a request label; actual worker tokens require independent trace verification.",
                "processor_kwargs": {"min_pixels": 1806336, "max_pixels": 1806336}}
    (output / "manifest.json").write_bytes((json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.output)
