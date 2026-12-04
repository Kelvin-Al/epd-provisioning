"""Install guarded mechanism overrides into a new task-owned vLLM package."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from generate_overlay import generate


def install(source, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError("Require distinct readonly source and new output")
    if (output.parent/"mechanism-patch-manifest.json").exists():
        raise ValueError("Refuse existing installation manifest")
    output.parent.mkdir(parents=True, exist_ok=True)
    owner = Path(__file__).parent
    # Verify and compile every changed source before materializing output.
    with tempfile.TemporaryDirectory(prefix="mechanism-checked-", dir=output.parent) as temp:
        generated = Path(temp)/"patches"
        manifest = generate(source, source, owner/"source-overlay-manifest.json",
                            owner/"source-base-manifest.json", generated)
        output.mkdir()
        for path in source.rglob("*"):
            relative = path.relative_to(source)
            if "__pycache__" in relative.parts or path.suffix == ".pyc":
                continue
            target = output/relative
            if path.is_dir():
                if path.is_symlink():
                    raise ValueError("Source directory symlink requires explicit review")
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(path, target)
        for row in manifest["files"]:
            relative = Path(row["path"]).relative_to("vllm")
            target = output/relative
            if not target.parent.resolve().is_relative_to(output):
                raise ValueError("Output package escaped its owned root")
            if target.exists() or target.is_symlink():
                target.unlink()
            target.write_bytes((generated/row["path"]).read_bytes())
    (output.parent/"mechanism-patch-manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(install(args.source, args.output), indent=2))
