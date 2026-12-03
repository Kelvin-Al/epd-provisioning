"""Freeze a local input inventory; no inference or remote operations."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from prepare_stability import encoded, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    args = parser.parse_args()
    destination = args.prepared / "prepared-manifest.json"
    sidecar = args.prepared / "prepared-manifest.sha256"
    if destination.exists() or sidecar.exists():
        raise ValueError("Refuse to replace a frozen inventory")
    source_root = Path(__file__).resolve().parent
    provenance = json.loads((args.prepared / "provenance.json").read_text())
    if sha((source_root / "prepare_stability.py").read_bytes()) != provenance["generator_sha256"]:
        raise ValueError("Preparer changed after input generation")
    files = [{"path": path.relative_to(args.prepared).as_posix(), "sha256": sha(path.read_bytes()), "bytes": path.stat().st_size}
             for path in sorted(args.prepared.rglob("*")) if path.is_file()]
    manifest = {"schema_version": 1, "phase": "exploratory_long_window_stability", "classification": "exploratory_post_planned_addition",
                "inventory_written_at_utc": datetime.now(timezone.utc).isoformat(), "no_new_inference_executed": True,
                "file_path_base": "directory containing this prepared-manifest.json", "files": files,
                "source_files_sha256": {name: sha((source_root / name).read_bytes()) for name in
                                         ("prepare_stability.py", "test_stability.py", "freeze_inventory.py", "README.md")},
                "source_manifest_sha256": provenance["source_manifest_sha256"],
                "source_protocol_sha256": provenance["source_protocol_sha256"],
                "source_entities_sha256": provenance["source_entities_sha256"],
                "source_p2_preparer_sha256": provenance["source_p2_preparer_sha256"]}
    raw = encoded(manifest) + b"\n"
    with destination.open("xb") as stream:
        stream.write(raw)
    sidecar.write_text(sha(raw) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(files), "prepared_manifest_sha256": sha(raw)}, indent=2))


if __name__ == "__main__":
    main()
