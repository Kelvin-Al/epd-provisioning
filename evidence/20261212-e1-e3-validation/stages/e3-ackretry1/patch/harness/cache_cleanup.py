"""Remove only the fresh deployment's own EC directory, after GPU processes stop."""
import argparse
from pathlib import Path
import shutil

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    deployment, cache = args.deployment.resolve(), args.cache.resolve()
    if args.cache.is_symlink() or cache != deployment / "ec-cache" or not cache.is_relative_to(deployment):
        raise ValueError("Refuse deletion outside this deployment's exact EC directory")
    if cache.exists():
        shutil.rmtree(cache)
