"""Prepare a disclosed post-planned stability replay; standard library only."""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def load_helpers(source):
    spec = importlib.util.spec_from_file_location("stability_p2_helpers", source)
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def prepare(source_manifest, protocol_path, p2_preparer, benchmark_source, output):
    helpers = load_helpers(p2_preparer)
    raw_manifest = source_manifest.read_bytes()
    source = json.loads(raw_manifest)
    if sha(raw_manifest) != source_manifest.with_name("manifest.sha256").read_text().strip():
        raise ValueError("Source manifest checksum mismatch")
    entities_bytes = (source_manifest.parent / source["entities_file"]).read_bytes()
    if sha(entities_bytes) != source["entities_sha256"]:
        raise ValueError("Source entity checksum mismatch")
    entities = helpers.rows(entities_bytes)
    if len(entities) != source["cohort_count"] or len(entities) != 720 or len({e["entity_id"] for e in entities}) != 720:
        raise ValueError("Expected the original 720 distinct frozen entities")
    if source["seed"] != 4120401 or source["image_encoding"] != "jpeg":
        raise ValueError("Unexpected original serving input identity")
    for entity in entities:
        if sha(entity["prompt"].encode()) != entity["prompt_sha256"]:
            raise ValueError("Prompt identity mismatch")
    generation = source["generation"]
    expected = {"max_tokens": 64, "ignore_eos": True, "temperature": 0, "seed": 0,
                "stream": True, "stream_options": {"include_usage": True}}
    if any(generation.get(key) != value for key, value in expected.items()):
        raise ValueError("Generation differs from the original frozen serving design")
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    if source["model_revision"] != protocol["model"]["snapshot_revision"]:
        raise ValueError("Original model identity differs across inputs")
    requests = helpers.schedule(entities, 8120401, 24.95, 1200, 60)
    schedule_bytes = b"".join(encoded(row) + b"\n" for row in requests)
    disclosure = ("Post-planned exploratory addition prepared after the campaign owner observed P0 results and the first 1E:3PD serving arm. "
                  "This preparer reads no scientific results. The 2E:2PD choice follows the previously published frozen-model recommendation, not selection of the best new measured arm.")
    provenance = {"schema_version": 1, "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
                  "classification": "exploratory_post_planned_addition", "post_planned": True, "disclosure": disclosure,
                  "source_manifest_sha256": sha(raw_manifest), "source_entities_sha256": sha(entities_bytes),
                  "source_protocol_sha256": sha(protocol_bytes), "source_p2_preparer_sha256": sha(p2_preparer.read_bytes()),
                  "reference_benchmark_sha256": sha(benchmark_source.read_bytes()), "generator_sha256": sha(Path(__file__).read_bytes()),
                  "schedule_generation_software": {"implementation": platform.python_implementation(), "python": platform.python_version()},
                  "inherited_entity_preparation_software": source["software"],
                  "image_activity": "No images decoded or re-encoded; original frozen entity bytes and JPEG/payload hashes reused exactly",
                  "runtime_requirement": "The frozen client must reconstruct actual JPEG/body bytes and match their hashes before measurement",
                  "scientific_results_read_by_preparer": False}
    output.mkdir(parents=True, exist_ok=False)
    (output / "entities.jsonl").write_bytes(entities_bytes)
    (output / "provenance.json").write_bytes(encoded(provenance) + b"\n")
    destination = output / "seed-8120401"
    destination.mkdir()
    (destination / "requests.jsonl").write_bytes(schedule_bytes)
    manifest = {**source, "seed": 8120401, "rate_rps": 24.95, "duration_s": 1200,
                "primary_start_s": 60, "primary_end_s": 1140, "request_count": len(requests),
                "entities_file": "../entities.jsonl", "requests_file": "requests.jsonl", "request_schedule_sha256": sha(schedule_bytes),
                "schedule_provenance_file": "../provenance.json", "preparation_classification": "exploratory_post_planned_addition", "post_planned": True,
                "software_scope": "Inherited original entity preparation only; local schedule-generation software is in provenance.json",
                "input_preparation": "Exact original entity bytes reused; no new JPEG encoding"}
    raw = encoded(manifest) + b"\n"
    (destination / "manifest.json").write_bytes(raw)
    (destination / "manifest.sha256").write_text(sha(raw) + "\n", encoding="utf-8")
    plan = {"schema_version": 1, "phase": "exploratory_long_window_stability", "classification": "exploratory_post_planned_addition", "post_planned": True,
            "disclosure": disclosure, "governing_issue": protocol["governing_issue"], "original_protocol_sha256": sha(protocol_bytes), "source_protocol_sha256": sha(protocol_bytes),
            "does_not_replace": "Original six P1 pairs or the four P2 sensitivity attempts",
            "allocation_policy": "Serial phase of the same followup allocation; no additional parallel GPU allocation",
            "selection_basis": "Previously published frozen model recommends 2E:2PD for Cold MMMU; not optimized using the newly observed outcomes",
            "seed": 8120401, "encoders": 2, "pd": 2, "allocated_gpus": 4,
            "encoder_max_seqs": 1, "pd_kv_cache_bytes": 1073741824, "pd_chunk_tokens": 512, "max_model_len": 8192,
            "rate_rps": 24.95, "duration_s": 1200, "primary_interval_offsets_seconds": [60, 1140], "primary_window_s": 1080,
            "generation": source["generation"], "reference_slo": source["reference_slo"],
            "model_revision": source["model_revision"], "runtime_revision": source["runtime_revision"],
            "entities_sha256": source["entities_sha256"], "cohort_source_sha256": source["cohort_source_sha256"], "image_encoding": source["image_encoding"], "request_schedule_sha256": sha(schedule_bytes),
            "scheduling_requirements": {"require_primary_campaign_terminal_marker": True,
                "require_P1_actual_attempt_count": 12, "require_all_actual_P1_attempts_terminal": True, "require_P2_actual_attempt_count": 4,
                "require_all_four_P2_attempts_terminal": True, "require_no_active_prior_phase_processes": True,
                "require_global_allocation_lock": True, "require_complete_arm_budget": True,
                "maximum_startup_seconds": 600, "arrival_seconds": 1200, "maximum_drain_seconds": 180,
                "cleanup_seconds": 60, "complete_arm_budget_seconds": 2040,
                "require_start_plus_2040_before_execution_deadline": True,
                "require_start_plus_1800_before_dispatch_cutoff": True,
                "execution_deadline_utc": protocol["execution_deadline_utc"],
                "latest_new_serving_dispatch_utc": protocol["latest_new_serving_dispatch_utc"],
                "scientific_outcome_gate": None},
            "analysis_design": {"report_full_interval_offsets_seconds": [0, 1200],
                "report_primary_interval_offsets_seconds": [60, 1140], "time_bin_seconds": 60,
                "throughput_denominator": "Successful completions by done timestamp in each fixed bin; no arrival-cohort drain substitution",
                "reference_violation_denominator": "All requests by planned arrival in each bin, retaining all terminal failures and missing usage",
                "queue_reporting": "Per-role/per-worker mean and peak queue observations separately; no inferred zero for missing scrapes"},
            "claim_scope": "Single-seed exploratory finite-window observation; no paired inference, answer-quality claim, or long-horizon stability/SLO guarantee",
            "failure_policy": "Retain the full planned request denominator and every failed/timeout/unfinished/not-dispatched record; preserve incomplete-window status",
            "calibration_boundary": "This is the original P1 configuration and old frozen-model recommendation, not an end-to-end deployment driven by the new P0 two-GPU fit"}
    (output / "plan.json").write_bytes(encoded(plan) + b"\n")
    return {"prepared": True, "seed": 8120401, "request_count": len(requests),
            "entities_sha256": source["entities_sha256"], "request_schedule_sha256": sha(schedule_bytes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-manifest", "protocol", "p2-preparer", "benchmark-source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source_manifest, args.protocol, args.p2_preparer, args.benchmark_source, args.output), indent=2))


if __name__ == "__main__":
    main()
