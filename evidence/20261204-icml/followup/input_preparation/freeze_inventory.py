"""Hash the prepared P2 files and local sources without changing existing inputs."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from prepare_followup import encoded, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    args = parser.parse_args()
    inventory_path = args.prepared / "prepared-manifest.json"
    checksum_path = args.prepared / "prepared-manifest.sha256"
    if inventory_path.exists() or checksum_path.exists():
        raise ValueError("Refuse to replace an existing prepared inventory")
    source_root = Path(__file__).resolve().parent
    provenance = json.loads((args.prepared / "provenance.json").read_text())
    if sha((source_root / "prepare_followup.py").read_bytes()) != provenance["generator_sha256"]:
        raise ValueError("Generator source changed since preparation")
    files = [{"path": path.relative_to(args.prepared).as_posix(), "sha256": sha(path.read_bytes()), "bytes": path.stat().st_size}
             for path in sorted(args.prepared.rglob("*")) if path.is_file()]
    manifest = {"schema_version": 1, "phase": "P2_optional_configuration_sensitivity",
                "status": "frozen_inputs_before_P2_execution", "no_new_inference_executed": True,
                "inventory_written_at_utc": datetime.now(timezone.utc).isoformat(),
                "file_path_base": "directory containing this prepared-manifest.json", "files": files,
                "source_files_sha256": {name: sha((source_root / name).read_bytes()) for name in
                                         ("prepare_followup.py", "test_followup.py", "freeze_inventory.py", "README.md")},
                "source_manifest_sha256": provenance["source_manifest_sha256"],
                "source_protocol_sha256": provenance["source_protocol_sha256"],
                "source_entities_sha256": provenance["source_entities_sha256"]}
    raw = encoded(manifest) + b"\n"
    with inventory_path.open("xb") as stream:
        stream.write(raw)
    checksum_path.write_text(sha(raw) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(files), "prepared_manifest_sha256": sha(raw)}, indent=2))


if __name__ == "__main__":
    main()
