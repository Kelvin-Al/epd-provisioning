"""Source-bound InternVL PD sweep reader, using the predictor API explicitly."""

import ast
import math
from pathlib import PurePosixPath
import types
import json
import struct


def read_PD(sources, index, entry, runtime_sha, prepared, plan, *, api):
    require = api.require
    calibration_label = api.calibration_label
    directory = api.directory
    external_code_paths = api.external_code_paths
    safe_label = api.safe_label
    static_code_label = api.static_code_label
    digest = api.digest
    json_object = api.json_object
    finite = api.finite
    report = sources.document(
        sources.root / calibration_label(entry["file"]), entry["sha256"]
    )
    require(
        report.get("kind") == "single_PD_sweep_reference_iv25_v1"
        and report.get("schema_version") == 2,
        "invalid_PD_reference_kind_or_level",
    )
    require(
        report.get("workload_id") == entry["workload_id"]
        and report.get("output_tokens") == entry["output_tokens"],
        "PD_workload_or_generation_mismatch",
    )
    require(
        report.get("runtime_qualification_sha256") == runtime_sha,
        "PD_runtime_descriptor_mismatch",
    )
    deployment = directory(
        sources.root, calibration_label(entry["deployment_dir"]).as_posix()
    )
    inventory = report.get("source_sha256")
    require(
        isinstance(inventory, dict)
        and {
            "status.json",
            "deployment-config.json",
            "source-qualification.json",
            "metrics.jsonl",
        }.issubset(inventory),
        "PD_source_inventory_incomplete",
    )
    for label, row in inventory.items():
        require(isinstance(row, dict), "PD_source_identity_record_required")
        sources.read(deployment / calibration_label(label), row["sha256"], row["bytes"])
    config = sources.document(deployment / "deployment-config.json")
    qualification = sources.document(deployment / "source-qualification.json")
    require(
        config.get("calibration_only") is True
        and report.get("PD_runtime_settings") == config.get("settings")
        and qualification.get("audit_verdict") == "PASS"
        and qualification.get("config_sha256")
        == sources.hashes[
            (deployment / "deployment-config.json").relative_to(sources.root).as_posix()
        ]
        and qualification.get("runtime_qualification_sha256") == runtime_sha,
        "PD_raw_config_qualification_binding",
    )
    settings = config.get("settings", {})
    require(
        settings.get("model") == api.MODEL
        and settings.get("revision") == api.REVISION
        and settings.get("max_model_len") == 8192
        and settings.get("mm_processor_kwargs") == {}
        and settings.get("kv_bytes") is None
        and settings.get("pd_gpu_memory_utilization") == 0.85
        and config.get("encoder_max_seqs") == 1
        and config.get("pd_max_num_seqs") == 128,
        "PD_exact_IV25_runtime_settings",
    )
    external = report.get("external_source_sha256", {})
    paths = external_code_paths(index)
    require(
        set(external)
        == {"helper", "client", "wire", "runtime_hook", "iv_contract", "proxy"},
        "unmapped_PD_external_source",
    )
    code_root = directory(
        sources.root,
        calibration_label(
            index.get("source_roots", {}).get("code", "code/runtime")
        ).as_posix(),
    )
    for label, identity in external.items():
        external_file = sources.root / safe_label(paths[label])
        require(
            (
                external_file.is_relative_to(code_root)
                or label == "helper"
                and external_file == sources.root / "code/cal/iv_pd_profile.py"
            )
            and external_file.suffix == ".py",
            "PD_external_source_not_frozen_code",
        )
        static_code_label(external_file.relative_to(sources.root / "code").as_posix())
        sources.read(external_file, identity)
    seeds = [
        row
        for row in plan.get("PD_seed_manifests", [])
        if row.get("workload_id") == entry["workload_id"]
    ]
    require(len(seeds) == 1, "PD_seed_manifest_not_unique_in_frozen_input_plan")
    seed_path = prepared / safe_label(seeds[0]["path"])
    seed_document = sources.document(seed_path, seeds[0]["sha256"])
    seed_ids = {
        "manifest": digest(sources.read(seed_path)),
        "entities": digest(
            sources.read(
                prepared / safe_label(seed_document["entities_file"]),
                seed_document["entities_sha256"],
            )
        ),
        "schedule": digest(
            sources.read(
                prepared / safe_label(seed_document["schedule_file"]),
                seed_document["schedule_sha256"],
            )
        ),
        "client": external["client"],
        "wire": external["wire"],
    }
    require(
        report.get("input_identities") == seed_ids,
        "PD_calibration_bank_or_wire_identity_mismatch",
    )
    require(
        report.get("output_tokens") == 64
        and paths["helper"] == "code/cal/iv_pd_profile.py",
        "PD_v2_helper_namespace_required",
    )
    helper_raw = sources.read(
        sources.root / safe_label(paths["helper"]), external["helper"]
    )
    contract_file = sources.root / safe_label(paths["iv_contract"])
    contract = types.ModuleType("_frozen_iv25_contract")
    contract.__file__ = str(contract_file)
    exec(
        compile(
            sources.read(contract_file, external["iv_contract"]),
            str(contract_file),
            "exec",
        ),
        contract.__dict__,
    )
    functions = (
        "select_reference",
        "validate_run_clock",
        "completion_intervals",
        "journal_status_checks",
        "sse_success",
        "validate_iv_seed_bank",
        "embedding_header",
    )
    tree = ast.parse(helper_raw)
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in functions
    ]
    require(
        len(nodes) == len(functions)
        and {node.name for node in nodes} == set(functions),
        "PD_v2_bound_function_inventory",
    )
    scope = {
        "math": math,
        "SELECTOR_POLICY": "all_six_terminal_two_steps_5percent_min_terminal_triple_v1",
        "LEVELS": (32, 64, 96, 128, 192, 256),
        "OUTPUTS": (64,),
        "SERVER_MAX_NUM_SEQS": 128,
        "iv_contract": contract,
        "sha": lambda path: digest(sources.read(path)),
        "Path": type(sources.root),
        "IV_MODEL": api.MODEL,
        "IV_REVISION": api.REVISION,
        "json": json,
        "struct": struct,
    }
    exec(
        compile(
            ast.Module(body=nodes, type_ignores=[]),
            "hash_bound_PD_v2_pure_functions",
            "exec",
        ),
        scope,
    )
    levels = report.get("levels")
    require(
        isinstance(levels, list)
        and all(isinstance(row, dict) for row in levels)
        and [row.get("level") for row in levels] == [32, 64, 96, 128, 192, 256],
        "PD_v2_exact_six_ordered_levels_required",
    )
    status = sources.document(deployment / "status.json")
    require(
        status.get("execution") == "completed"
        and status.get("cleanup_deadline_reached") is False
        and all(
            status.get(key) is True
            for key in (
                "children_reaped",
                "allocated_gpus_idle",
                "ec_directory_removed",
                "metrics_collector_stopped",
            )
        ),
        "PD_v2_closed_deployment_cleanup_required",
    )
    require(
        report.get("source_sweep_qualification") == "PASS"
        and report.get("producer_source_verified") is True,
        "PD_v2_all_sources_qualified_required",
    )
    for document in (report, *levels):
        require(
            document.get("duration_seconds") == 120
            and document.get("primary_interval_seconds") == [30, 120]
            and document.get("primary_duration_seconds") == 90
            and document.get("drain_seconds") == 90
            and document.get("server_max_num_seqs") == 128,
            "PD_v2_exact_clock_policy_required",
        )
    for checks in [
        report.get("producer_source_checks"),
        *[row.get("checks") for row in levels],
        *[row.get("producer_source_checks") for row in levels],
    ]:
        require(
            isinstance(checks, dict)
            and checks
            and all(value is True for value in checks.values()),
            "PD_v2_source_checks_incomplete",
        )
    parent = None
    checked_seed_banks = set()
    for level in levels:
        C = level["level"]
        labels = [
            name
            for name in inventory
            if PurePosixPath(name).parts[-2:] == ("level" + str(C), "run.json")
        ]
        require(len(labels) == 1, "PD_v2_raw_run_not_unique")
        current = PurePosixPath(labels[0]).parent
        require(
            parent is None or current.parent == parent,
            "PD_v2_levels_not_same_seed_bank",
        )
        parent = current.parent
        selected = {}
        for leaf in ("run.json", "gate.json", "events.jsonl", "drain.json"):
            label = (current / leaf).as_posix()
            require(label in inventory, "PD_v2_critical_level_source_missing")
            selected[leaf] = sources.read(
                deployment / calibration_label(label),
                inventory[label]["sha256"],
                inventory[label]["bytes"],
            )
        run, gate, drain = (
            json_object(selected[name])
            for name in ("run.json", "gate.json", "drain.json")
        )
        require(
            scope["validate_run_clock"](run, gate, C, report["output_tokens"]),
            "PD_v2_raw_run_clock_or_status_invalid",
        )
        run_sources = run.get("source_sha256", {})
        require(
            run_sources.get("gate") == digest(selected["gate.json"])
            and run_sources.get("events") == digest(selected["events.jsonl"])
            and run_sources.get("client") == external["client"]
            and run_sources.get("helper") == external["helper"]
            and run_sources.get("deployment_config") == qualification["config_sha256"],
            "PD_v2_run_source_binding",
        )
        seed_label = gate.get("seed_manifest_relative")
        require(
            seed_label in inventory
            and gate.get("seed_manifest_sha256") == inventory[seed_label]["sha256"],
            "PD_v2_seed_manifest_source_binding",
        )
        seed = sources.document(
            deployment / calibration_label(seed_label), gate["seed_manifest_sha256"]
        )
        scope["validate_iv_seed_bank"](seed)
        if seed_label not in checked_seed_banks:
            for seed_row in seed["seeds"].values():
                retained = (
                    PurePosixPath(seed_label).parent
                    / safe_label(seed_row["retained_embedding_file"])
                ).as_posix()
                require(
                    retained in inventory
                    and inventory[retained]["sha256"]
                    == seed_row["source_embedding_sha256"]
                    and inventory[retained]["bytes"]
                    == seed_row["source_embedding_bytes"],
                    "PD_retained_embedding_source_binding",
                )
                require(
                    scope["embedding_header"](deployment / calibration_label(retained))
                    == seed_row["embedding_header"],
                    "PD_actual_retained_header_not_declared_metadata",
                )
            checked_seed_banks.add(seed_label)
        expected_tiles = plan["PD_expected_tiles_by_entity"]
        require(
            set(seed["seeds"]) == set(expected_tiles)
            and all(
                seed["seeds"][key].get("actual_visual_tokens") == 256 * T
                and seed["seeds"][key].get("iv25_binding", {}).get("image_num_patches")
                == T
                for key, T in expected_tiles.items()
            ),
            "PD_observed_native_tiles_disagree_with_frozen_bank_geometry",
        )
        require(
            seed.get("seeds") == gate.get("seeds")
            and seed.get("input_identities") == seed_ids
            and seed.get("external_source_sha256") == external
            and seed.get("output_tokens") == report["output_tokens"],
            "PD_v2_gate_seed_bank_binding",
        )
        events = [
            json_object(line)
            for line in selected["events.jsonl"].splitlines()
            if line.strip()
        ]
        require(
            scope["journal_status_checks"](events, run),
            "PD_v2_journal_terminal_clock_or_status_invalid",
        )
        offered = [row for row in events if row.get("event") == "offered"]
        dispatched = [row for row in events if row.get("event") == "dispatch"]
        terminal = [row for row in events if row.get("event") == "result"]
        require(
            all(
                type(run.get(key)) is int
                for key in ("offered_count", "dispatch_count", "terminal_count")
            )
            and run["offered_count"] == len(offered)
            and run["dispatch_count"] == len(dispatched)
            and run["terminal_count"] == len(terminal)
            and sorted(row.get("index", -1) for row in offered)
            == list(range(len(offered))),
            "PD_v2_raw_capture_count_invalid",
        )
        grouped = {}
        for row in events:
            grouped.setdefault(row.get("request_id"), []).append(row)
        successes = [
            row
            for row in terminal
            if scope["sse_success"](
                row,
                grouped[row["request_id"]],
                seed["seeds"][row["entity_id"]]["expected_input_tokens"],
                report["output_tokens"],
            )
        ]
        require(
            all(
                row in successes
                for row in terminal
                if row.get("status") == "success"
                or row.get("transport_success") is True
            ),
            "PD_v2_success_not_full_length_typed_DONE",
        )
        start, cutoff = run["start_mono_ns"], run["cutoff_mono_ns"]
        count = sum(
            start + 30_000_000_000 <= row["done_mono_ns"] < cutoff for row in successes
        )
        require(
            type(level.get("primary_completion_count")) is int
            and level["primary_completion_count"] == count
            and level.get("raw_primary_completion_rps")
            == level.get("qualified_reference_rps")
            == count / 90,
            "PD_v2_primary_raw_SSE_count_arithmetic",
        )
        thirds = scope["completion_intervals"](successes, start)
        require(
            all(level.get(key) == value for key, value in thirds.items())
            and sum(row["completion_count"] for row in thirds["primary_thirds"])
            == count,
            "PD_v2_third_arithmetic",
        )
        original_label = drain.get("receipt_file")
        require(original_label in inventory, "PD_v2_original_drain_source_missing")
        original_raw = sources.read(
            deployment / calibration_label(original_label), drain.get("receipt_sha256")
        )
        receipt = json_object(original_raw)
        observations = receipt.get("observations", [])
        when = observations[-1].get("time_ns") if observations else None
        require(
            receipt == drain.get("receipt")
            and receipt.get("complete") is True
            and type(when) is int
            and max(cutoff, run["end_mono_ns"])
            <= when
            <= run["drain_deadline_mono_ns"],
            "PD_v2_bounded_combined_drain_invalid",
        )
    selection = scope["select_reference"](levels)
    require(
        selection["status"] != "ABSTAIN"
        and report.get("selection") == selection
        and report.get("primary_level") == selection["primary_level"]
        and report.get("primary_reference_rps") == selection["primary_reference_rps"]
        and report.get("primary_qualification") == selection["primary_qualification"]
        and report.get("plateau_qualification") == selection["plateau_qualification"],
        "PD_v2_selection_or_fallback_arithmetic",
    )
    rate = finite(selection["primary_reference_rps"])
    return {
        "status": "source_qualified_prospective_plateau"
        if selection["plateau_qualification"] == "PASS"
        else "source_qualified_finite_fallback",
        "rps": rate,
        "primary_level": selection["primary_level"],
        "duration_seconds": 120,
        "primary_interval_seconds": [30, 120],
        "primary_duration_s": 90,
        "drain_seconds": 90,
        "PD_runtime_settings": report.get("PD_runtime_settings"),
        "source_file": entry["file"],
        "source_file_sha256": entry["sha256"],
        "levels": levels,
        "selection": selection,
        "plateau_qualification": selection["plateau_qualification"],
        "scientific_verdict": "INCONCLUSIVE",
        "semantic_kind": "prospective_PD_sweep_finite_reference_not_peak_capacity_Eq17_or_SLO_safe_rate",
    }
