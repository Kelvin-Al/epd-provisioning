"""CPU synthetic known answers, clock regressions and source-bound adapter tests."""

import asyncio
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE / "patch/harness"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pd = load("_PD_v2_CPU", BASE / "e3/single_pd_profile_v2.py")
core = load("_original_PD_reader_context", BASE / "predictor/freeze_forecast.py")
scope = dict(vars(core))
exec(
    compile((HERE / "read_PD_v2_snippet.py").read_bytes(), "PD_v2_snippet", "exec"),
    scope,
)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        value
        if isinstance(value, bytes)
        else json.dumps(value, sort_keys=True).encode()
    )


def lines(path, rows):
    write(
        path, b"".join(json.dumps(row, sort_keys=True).encode() + b"\n" for row in rows)
    )


def level_rows(rates):
    return [
        {
            "level": C,
            "qualification": "PASS",
            "checks": {"synthetic": True},
            "duration_seconds": 120,
            "primary_interval_seconds": [30, 120],
            "primary_duration_seconds": 90,
            "primary_completion_count": round(rate * 90),
            "raw_primary_completion_rps": round(rate * 90) / 90,
            "qualified_reference_rps": round(rate * 90) / 90,
        }
        for C, rate in zip(pd.LEVELS, rates)
    ]


def clock_pair(C=32, output=64):
    gate = {
        "level": C,
        "PD_instance": 1,
        "output_tokens": output,
        "duration_seconds": 120,
        "primary_interval_seconds": [30, 120],
        "primary_duration_seconds": 90,
        "drain_seconds": 90,
        "selector_policy": pd.SELECTOR_POLICY,
        "server_max_num_seqs": 128,
    }
    run = {
        **gate,
        "status": "completed",
        "errors": [],
        "duration_s": 120,
        "primary_interval_s": [30, 120],
        "start_mono_ns": 1000,
        "cutoff_mono_ns": 120000001000,
        "end_mono_ns": 125000001000,
        "drain_deadline_mono_ns": 210000001000,
        "configured_closed_loop_lanes": C,
        "maximum_inflight": 1,
        "final_inflight": 0,
    }
    return run, gate


def success_events(key, index, done, start=1000):
    dispatch = done - 20_000_000_000
    fields = {
        "request_id": key,
        "entity_id": "entity",
        "index": index,
        "payload_sha256": "a" * 64,
        "expected_output_tokens": 64,
    }
    first, last = dispatch + 1000, done - 1000
    return [
        {"event": "offered", **fields, "planned_dispatch_mono_ns": dispatch},
        {
            "event": "dispatch",
            **fields,
            "actual_dispatch_mono_ns": dispatch,
            "executed_payload_sha256": "a" * 64,
        },
        {"event": "sse_first_content", "request_id": key, "time_ns": first},
        {
            "event": "sse_usage",
            "request_id": key,
            "input_tokens": 20,
            "output_tokens": 64,
        },
        {"event": "sse_finish", "request_id": key, "finish_reason": "length"},
        {
            "event": "final_last_content",
            "request_id": key,
            "last_content_mono_ns": last,
            "sealed_at_ns": done,
        },
        {"event": "sse_done", "request_id": key, "time_ns": done},
        {
            "event": "result",
            **fields,
            "status": "success",
            "http_status": 200,
            "transport_success": True,
            "sse_done_marker": True,
            "finish_reason": "length",
            "actual_dispatch_mono_ns": dispatch,
            "done_mono_ns": done,
            "sse_done_mono_ns": done,
            "stream_end_mono_ns": done,
            "first_token_mono_ns": first,
            "last_token_mono_ns": last,
            "input_tokens": 20,
            "output_tokens": 64,
        },
    ]


class SelectorTests(unittest.TestCase):
    def test_terminal_plateau_min_not_best_earlier_level(self):
        selected = pd.select_reference(level_rows([200, 100, 110, 100, 104, 108]))
        self.assertEqual(
            (
                selected["status"],
                selected["primary_level"],
                selected["primary_reference_rps"],
            ),
            ("qualified_prospective_plateau", 128, 100),
        )
        self.assertEqual(len(selected["adjacent_steps"]), 5)
        self.assertEqual(selected["monotonic_anomalies"][0]["from_level"], 32)

    def test_early_flat_then_late_growth_does_not_qualify(self):
        selected = pd.select_reference(level_rows([100, 100, 100, 110, 130, 150]))
        self.assertTrue(
            selected["candidate_plateau_triples"][0]["two_steps_within_five_percent"]
        )
        self.assertEqual(selected["status"], "finite_highest_level_fallback")
        self.assertEqual(
            (
                selected["primary_level"],
                selected["primary_reference_rps"],
                selected["plateau_qualification"],
            ),
            (256, 150, "INCONCLUSIVE"),
        )

    def test_exact_five_percent_boundary_and_monotonic_drops(self):
        selected = pd.select_reference(level_rows([50, 60, 80, 100, 95, 95]))
        self.assertEqual(selected["status"], "qualified_prospective_plateau")
        self.assertEqual(selected["primary_reference_rps"], 95)
        self.assertEqual(selected["primary_level"], 192)
        self.assertTrue(selected["monotonic_anomalies"])

    def test_zero_is_finite_fallback_never_imputed_plateau(self):
        selected = pd.select_reference(level_rows([0] * 6))
        self.assertEqual(selected["status"], "finite_highest_level_fallback")
        self.assertEqual(selected["primary_reference_rps"], 0)
        self.assertEqual(selected["plateau_qualification"], "INCONCLUSIVE")

    def test_missing_duplicate_bad_qualification_or_arithmetic_abstains(self):
        rows = level_rows([100] * 6)
        variants = [rows[:-1], [*rows[:-1], rows[0]], [*rows[:-1], None]]
        for field, value in [
            ("qualification", "INCONCLUSIVE"),
            ("qualified_reference_rps", float("nan")),
            ("primary_completion_count", True),
            ("checks", {"synthetic": 1}),
            ("primary_duration_seconds", 20),
        ]:
            changed = copy.deepcopy(rows)
            changed[-1][field] = value
            variants.append(changed)
        for changed in variants:
            self.assertEqual(pd.select_reference(changed)["status"], "ABSTAIN")


class ClockAndSSETests(unittest.TestCase):
    def test_strict_full_clock_status_no_old_bypass(self):
        run, gate = clock_pair(256, 192)
        self.assertTrue(pd.validate_run_clock(run, gate, 256, 192))
        for key, value in [
            ("cutoff_mono_ns", 30000001000),
            ("end_mono_ns", 120000000999),
            ("end_mono_ns", 210000001001),
            ("drain_deadline_mono_ns", 150000001000),
            ("status", "failed_or_incomplete"),
            ("errors", ["TimeoutError"]),
            ("final_inflight", 1),
            ("configured_closed_loop_lanes", 128),
            ("server_max_num_seqs", 256),
        ]:
            self.assertFalse(pd.validate_run_clock({**run, key: value}, gate, 256, 192))

    def test_primary_and_run_thirds_half_open_boundaries(self):
        done = [
            {"done_mono_ns": n * 10**9}
            for n in (0, 29, 30, 39, 40, 59, 60, 79, 80, 89, 90, 119, 120)
        ]
        result = pd.completion_intervals(done, 0)
        self.assertEqual(
            [row["completion_count"] for row in result["primary_thirds"]], [4, 4, 2]
        )
        self.assertEqual(
            [row["completion_count"] for row in result["run_thirds"]], [4, 4, 4]
        )

    def test_SSE_requires_http_full_length_TYPED_usage_and_completion_order(self):
        events = success_events("one", 0, 40_000_001_000)
        result = events[-1]
        self.assertTrue(pd.sse_success(result, events, 20, 64))
        for key, value in [
            ("http_status", 500),
            ("output_tokens", 63),
            ("input_tokens", True),
            ("done_mono_ns", True),
            ("actual_dispatch_mono_ns", result["done_mono_ns"] + 1),
        ]:
            self.assertFalse(pd.sse_success({**result, key: value}, events, 20, 64))
        bad = copy.deepcopy(events)
        bad[3]["input_tokens"] = True
        self.assertFalse(pd.sse_success(result, bad, 20, 64))

    def test_terminal_failures_retained_but_malformed_status_rejected(self):
        run, _ = clock_pair()
        events = success_events("one", 0, 40_000_001_000)
        self.assertTrue(pd.journal_status_checks(events, run))
        events[-1]["status"] = "timeout"
        events[-1]["transport_success"] = False
        self.assertTrue(pd.journal_status_checks(events, run))
        events[-1]["status"] = "unknown"
        self.assertFalse(pd.journal_status_checks(events, run))


class AdapterFixture:
    """Synthetic complete calibration graph, not native source qualification."""

    def __init__(self, root, counts=(3, 3, 3, 3, 3, 3)):
        self.root = root
        self.dep = root / "E3/calibration/B1"
        self.runtime = "b" * 64
        self.prepared = root / "code/e3/prepared"
        self.prepared.mkdir(parents=True)
        self.workload = "synthetic_o64"
        self.stem = "pd_isolation/synthetic_o64/o64"
        config = {"calibration_only": True, "settings": {"synthetic": True}}
        write(self.dep / "deployment-config.json", config)
        q = {
            "audit_verdict": "PASS",
            "config_sha256": pd.sha(self.dep / "deployment-config.json"),
            "runtime_qualification_sha256": self.runtime,
        }
        write(self.dep / "source-qualification.json", q)
        write(
            self.dep / "status.json",
            {
                "execution": "completed",
                "cleanup_deadline_reached": False,
                **{
                    k: True
                    for k in (
                        "children_reaped",
                        "allocated_gpus_idle",
                        "ec_directory_removed",
                        "metrics_collector_stopped",
                    )
                },
            },
        )
        write(self.dep / "metrics.jsonl", b"")
        self.paths = {
            "helper": "code/e3/single_pd_profile_v2.py",
            "client": "code/patch/harness/client_v2.py",
            "wire": "code/patch/harness/wire_v2.py",
            "runtime_hook": "code/patch/harness/runtime_hook.py",
        }
        for key, label in self.paths.items():
            write(
                root / label,
                (BASE / "e3/single_pd_profile_v2.py").read_bytes()
                if key == "helper"
                else b"# synthetic frozen dependency\n",
            )
        external = {key: pd.sha(root / label) for key, label in self.paths.items()}
        write(self.prepared / "bank/entities.jsonl", b'{"synthetic":true}\n')
        write(self.prepared / "bank/schedule.jsonl", b'{"synthetic":true}\n')
        manifest = {
            "entities_file": "bank/entities.jsonl",
            "entities_sha256": pd.sha(self.prepared / "bank/entities.jsonl"),
            "schedule_file": "bank/schedule.jsonl",
            "schedule_sha256": pd.sha(self.prepared / "bank/schedule.jsonl"),
        }
        write(self.prepared / "bank/manifest.json", manifest)
        ids = {
            "manifest": pd.sha(self.prepared / "bank/manifest.json"),
            "entities": manifest["entities_sha256"],
            "schedule": manifest["schedule_sha256"],
            "client": external["client"],
            "wire": external["wire"],
        }
        seed = {
            "seeds": {
                "entity": {"expected_input_tokens": 20, "expected_output_tokens": 64}
            },
            "output_tokens": 64,
            "input_identities": ids,
            "external_source_sha256": external,
        }
        seed_label = self.stem + "/seed-manifest.json"
        write(self.dep / seed_label, seed)
        levels = []
        for C, count in zip(pd.LEVELS, counts):
            directory = self.dep / self.stem / ("level" + str(C))
            run, gate = clock_pair(C)
            gate.update(
                seed_manifest_relative=seed_label,
                seed_manifest_sha256=pd.sha(self.dep / seed_label),
                seeds=seed["seeds"],
            )
            write(directory / "gate.json", gate)
            times = [
                round((31 + (i + 0.5) * 88 / count) * 1e9) + 1000 for i in range(count)
            ]
            events = [
                row
                for i, when in enumerate(times)
                for row in success_events(f"c{C}-{i}", i, when)
            ]
            lines(directory / "events.jsonl", events)
            run.update(
                offered_count=count,
                dispatch_count=count,
                terminal_count=count,
                source_sha256={
                    "gate": pd.sha(directory / "gate.json"),
                    "events": pd.sha(directory / "events.jsonl"),
                    "helper": external["helper"],
                    "client": external["client"],
                    "deployment_config": q["config_sha256"],
                },
            )
            write(directory / "run.json", run)
            receipt = {"complete": True, "observations": [{"time_ns": 130000001000}]}
            receipt_label = f"drains/c{C}.json"
            write(self.dep / receipt_label, receipt)
            write(
                directory / "drain.json",
                {
                    "receipt_file": receipt_label,
                    "receipt_sha256": pd.sha(self.dep / receipt_label),
                    "receipt": receipt,
                },
            )
            successes = [row for row in events if row.get("event") == "result"]
            levels.append(
                {
                    "level": C,
                    "qualification": "PASS",
                    "checks": {"synthetic_source": True},
                    "producer_source_checks": {"synthetic_source": True},
                    "duration_seconds": 120,
                    "primary_interval_seconds": [30, 120],
                    "primary_duration_seconds": 90,
                    "drain_seconds": 90,
                    "server_max_num_seqs": 128,
                    "primary_completion_count": count,
                    "raw_primary_completion_rps": count / 90,
                    "qualified_reference_rps": count / 90,
                    **pd.completion_intervals(successes, 1000),
                }
            )
        selection = pd.select_reference(levels)
        inventory = {
            path.relative_to(self.dep).as_posix(): {
                "sha256": pd.sha(path),
                "bytes": path.stat().st_size,
            }
            for path in self.dep.rglob("*")
            if path.is_file()
        }
        self.report = {
            "schema_version": 2,
            "kind": "single_PD_sweep_reference_v2",
            "workload_id": self.workload,
            "output_tokens": 64,
            "runtime_qualification_sha256": self.runtime,
            "PD_runtime_settings": config["settings"],
            "external_source_sha256": external,
            "source_sha256": inventory,
            "input_identities": ids,
            "levels": levels,
            "selection": selection,
            "producer_source_verified": True,
            "producer_source_checks": {"synthetic_source": True},
            "source_sweep_qualification": "PASS",
            "duration_seconds": 120,
            "primary_interval_seconds": [30, 120],
            "primary_duration_seconds": 90,
            "drain_seconds": 90,
            "server_max_num_seqs": 128,
            **{
                key: selection[key]
                for key in (
                    "primary_level",
                    "primary_reference_rps",
                    "primary_qualification",
                    "plateau_qualification",
                )
            },
        }
        self.index = {
            "source_roots": {"code": "code"},
            "external_source_paths": {"helper": self.paths["helper"]},
        }
        self.plan = {
            "PD_seed_manifests": [
                {
                    "workload_id": self.workload,
                    "path": "bank/manifest.json",
                    "sha256": ids["manifest"],
                }
            ]
        }
        self.save()

    def save(self):
        file = self.root / "profiles/PD.json"
        write(file, self.report)
        self.entry = {
            "file": "profiles/PD.json",
            "sha256": pd.sha(file),
            "workload_id": self.workload,
            "output_tokens": 64,
            "deployment_dir": "E3/calibration/B1",
        }

    def read(self):
        return scope["read_PD"](
            core.Sources(self.root),
            self.index,
            self.entry,
            self.runtime,
            self.prepared,
            self.plan,
        )


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix="adapter-")
        self.addCleanup(self.temp.cleanup)
        self.f = AdapterFixture(Path(self.temp.name))

    def test_full_bound_synthetic_graph_positive(self):
        result = self.f.read()
        self.assertEqual(result["rps"], 3 / 90)
        self.assertEqual(result["primary_level"], 128)
        self.assertEqual(result["plateau_qualification"], "PASS")

    def test_full_bound_no_plateau_uses_only_highest_finite_fallback_INCONCLUSIVE(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="fallback-") as root:
            fixture = AdapterFixture(Path(root), (3, 6, 9, 12, 15, 18))
            result = fixture.read()
            self.assertEqual(result["primary_level"], 256)
            self.assertEqual(result["rps"], 18 / 90)
            self.assertEqual(result["plateau_qualification"], "INCONCLUSIVE")
            self.assertEqual(result["status"], "source_qualified_finite_fallback")

    def test_rehash_summary_cannot_rescue_wrong_count_or_thirds_or_selection(self):
        original = copy.deepcopy(self.f.report)
        for mutate in (
            lambda r: r["levels"][0].update(primary_completion_count=4),
            lambda r: r["levels"][0]["primary_thirds"][0].update(completion_count=0),
            lambda r: r.update(primary_reference_rps=100),
        ):
            self.f.report = copy.deepcopy(original)
            mutate(self.f.report)
            self.f.save()
            with self.assertRaises(ValueError):
                self.f.read()

    def test_missing_level_unqualified_status_and_changed_bound_helper_reject(self):
        original = copy.deepcopy(self.f.report)
        self.f.report["levels"].pop()
        self.f.save()
        with self.assertRaises(ValueError):
            self.f.read()
        self.f.report = original
        self.f.save()
        write(self.f.dep / "status.json", {"execution": "running"})
        with self.assertRaises(ValueError):
            self.f.read()

    def test_changed_helper_cannot_keep_old_external_binding(self):
        write(self.f.root / self.f.paths["helper"], b"# changed after source freeze\n")
        with self.assertRaises(ValueError):
            self.f.read()

    def test_rehash_raw_run_cannot_rescue_short_clock_or_failed_status(self):
        label = self.f.stem + "/level64/run.json"
        path = self.f.dep / label
        original = pd.read(path)
        for key, value in [
            ("cutoff_mono_ns", original["start_mono_ns"] + 30_000_000_000),
            ("status", "failed_or_incomplete"),
        ]:
            write(path, {**original, key: value})
            self.f.report["source_sha256"][label] = {
                "sha256": pd.sha(path),
                "bytes": path.stat().st_size,
            }
            self.f.save()
            with self.assertRaisesRegex(ValueError, "raw_run_clock_or_status_invalid"):
                self.f.read()

    def test_rehash_raw_journal_cannot_rescue_short_generation(self):
        prefix = self.f.stem + "/level64/"
        path = self.f.dep / (prefix + "events.jsonl")
        events = pd.records(path)
        for row in events:
            if row.get("event") in ("sse_usage", "result"):
                row["output_tokens"] = 63
        lines(path, events)
        run_path = self.f.dep / (prefix + "run.json")
        run = pd.read(run_path)
        run["source_sha256"]["events"] = pd.sha(path)
        write(run_path, run)
        for leaf in ("run.json", "events.jsonl"):
            file = self.f.dep / (prefix + leaf)
            self.f.report["source_sha256"][prefix + leaf] = {
                "sha256": pd.sha(file),
                "bytes": file.stat().st_size,
            }
        self.f.save()
        with self.assertRaisesRegex(ValueError, "success_not_full_length_typed_DONE"):
            self.f.read()


class ExecutionClockTests(unittest.TestCase):
    def test_measure_CLI_cannot_exit_success_for_failed_full_length_status(self):
        run, gate = clock_pair()
        run["status"] = "failed_or_incomplete"

        def fake_loop(coroutine):
            coroutine.close()
            return run

        with (
            mock.patch.object(
                sys,
                "argv",
                [
                    "helper",
                    "measure",
                    "--deployment",
                    "synthetic",
                    "--level-dir",
                    "synthetic/level32",
                    "--cpu-affinity",
                    "0,1",
                    "--deadline-utc",
                    "synthetic",
                ],
            ),
            mock.patch.object(pd.asyncio, "run", side_effect=fake_loop),
            mock.patch.object(pd, "read", return_value=gate),
        ):
            with self.assertRaisesRegex(ValueError, "full exact clock/status"):
                pd.main()

    def test_measure_exercises_full120_second_fake_clock_not_old60_timeout(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="measure-") as temp:
            root = Path(temp)
            directory = root / "level32"
            directory.mkdir()
            run, gate = clock_pair()
            gate.update(
                PD_port=12345,
                workload_id="synthetic",
                request_prefixes={"1": "req-"},
                max_requests_per_instance=1000000,
                entity_order_by_instance={"1": ["entity"]},
                seeds={
                    "entity": {
                        "expected_input_tokens": 20,
                        "expected_output_tokens": 64,
                        "body_template": {
                            "max_tokens": 64,
                            "messages": [
                                {"content": [{"type": "image_embeds", "uuid": "x"}]}
                            ],
                        },
                    }
                },
            )
            write(root / "deployment-config.json", {})
            gate["deployment_config_sha256"] = pd.sha(root / "deployment-config.json")
            write(directory / "gate.json", gate)
            write(root / "pd-clone-gate.json", gate)
            now = [1_000_000_000]

            class Journal:
                def __init__(self, path):
                    self.path = path
                    self.rows = []
                    self.results = []
                    self.counts = {}

                def write(self, row):
                    self.rows.append(row)
                    self.counts[row["event"]] = self.counts.get(row["event"], 0) + 1
                    if row["event"] == "result":
                        self.results.append(row)

                def close(self):
                    lines(self.path, self.rows)

            async def send(
                session,
                endpoint,
                request,
                payload,
                journal,
                planned,
                cutoff,
                drain,
                slo,
            ):
                journal.write({"event": "dispatch", **request})
                await asyncio.sleep(0)
                now[0] += 1_000_000_000
                journal.write(
                    {
                        "event": "result",
                        **request,
                        "status": "failed",
                        "done_mono_ns": now[0],
                    }
                )

            client_file = root / "fake-client.py"
            client_file.write_text("# synthetic only\n")
            client = types.SimpleNamespace(
                __file__=str(client_file),
                Journal=Journal,
                epoch=lambda _: 100000.0,
                send=send,
            )

            def spec(key, gate, config):
                entity, payload, digest = pd.request_body(gate, key)
                return {
                    "entity_id": entity,
                    "body_template": json.loads(payload),
                    "payload_sha256": digest,
                    "expected_output_tokens": 64,
                }

            class Session:
                def __init__(self, **kwargs):
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args):
                    pass

            fake_aiohttp = types.SimpleNamespace(
                ClientSession=Session, TCPConnector=lambda **kwargs: None
            )
            with (
                mock.patch.dict(
                    sys.modules,
                    {
                        "client_v2": client,
                        "aiohttp": fake_aiohttp,
                        "runtime_hook": types.SimpleNamespace(pd_request_spec=spec),
                    },
                ),
                mock.patch.object(pd, "source_context", return_value=({}, {})),
                mock.patch.object(
                    pd, "select_pd", return_value={"instance": 1, "port": 12345}
                ),
                mock.patch.object(
                    pd.os, "sched_getaffinity", return_value={0, 1}, create=True
                ),
                mock.patch.object(pd.os, "sched_setaffinity", create=True),
                mock.patch.object(pd.time, "time", return_value=1000.0),
                mock.patch.object(pd.time, "monotonic_ns", side_effect=lambda: now[0]),
            ):
                result = asyncio.run(
                    pd.measure(root, directory, "0,1", "synthetic-deadline")
                )
            self.assertEqual(result["status"], "completed")
            self.assertEqual(
                result["cutoff_mono_ns"] - result["start_mono_ns"], 120_000_000_000
            )
            self.assertEqual(
                result["drain_deadline_mono_ns"] - result["cutoff_mono_ns"],
                90_000_000_000,
            )
            self.assertGreaterEqual(
                result["end_mono_ns"] - result["start_mono_ns"], 120_000_000_000
            )
            self.assertEqual(result["server_max_num_seqs"], 128)
            self.assertEqual(result["final_inflight"], 0)

    def test_runner_all12_levels_and_strict_short_clock_fail_before_drain(self):
        driver = load("_PD_v2_driver", BASE / "e3/pd_sweep_runner.py")
        for corrupt in (False, True):
            with tempfile.TemporaryDirectory(dir=HERE, prefix="driver-") as temp:
                root = Path(temp)
                dep = root / "deployment"
                dep.mkdir()
                seed = dep / "seed.json"
                write(seed, {})
                calls = []

                def prepare(pool, path, level, pd_instance):
                    directory = (
                        dep
                        / ("o" + str(len([c for c in calls if c[0] == "export"])))
                        / ("level" + str(level))
                    )
                    directory.mkdir(parents=True)
                    run, gate = clock_pair(
                        level,
                        64 if len([c for c in calls if c[0] == "export"]) == 1 else 192,
                    )
                    if corrupt:
                        run["end_mono_ns"] = run["cutoff_mono_ns"] - 1
                    write(directory / "run.json", run)
                    write(directory / "gate.json", gate)
                    return directory

                def export(*args):
                    calls.append(("export",))
                    return seed

                fake = types.SimpleNamespace(
                    export_seeds=export,
                    prepare_level=prepare,
                    read=pd.read,
                    validate_run_clock=pd.validate_run_clock,
                    deactivate=lambda *args: calls.append(("deactivate",)),
                )
                pool = types.SimpleNamespace(
                    root=dep,
                    drain=lambda *args: calls.append(("drain", args)),
                    healthy=lambda: calls.append(("healthy",)),
                )

                def require(value, reason):
                    if not value:
                        raise ValueError(reason)

                common = types.SimpleNamespace(
                    require=require,
                    invoke=lambda command, log, timeout: calls.append(
                        ("invoke", timeout, command)
                    ),
                )
                specs = [
                    {
                        "manifest": "fake64.json",
                        "workload_id": "fake64",
                        "output_tokens": 64,
                    },
                    {
                        "manifest": "fake192.json",
                        "workload_id": "fake192",
                        "output_tokens": 192,
                    },
                ]
                with (
                    mock.patch.dict(
                        sys.modules,
                        {
                            "single_pd_profile_v2": fake,
                            "pool": types.SimpleNamespace(
                                affinity_command=lambda patch, cmd, ids: cmd
                            ),
                        },
                    ),
                    mock.patch.object(driver.time, "time", return_value=1000.0),
                    mock.patch.object(driver.time, "monotonic", return_value=100.0),
                ):

                    def invoke():
                        return driver.pd_measurements(
                            common,
                            root,
                            root / "code",
                            root / "inputs",
                            pool,
                            {"client_logical_ids": [0, 1]},
                            specs,
                            20000.0,
                            20000.0,
                            profile_fn=lambda *args: calls.append(("seed_profile",)),
                        )

                    if corrupt:
                        with self.assertRaisesRegex(ValueError, "clock/status"):
                            invoke()
                        self.assertEqual(sum(c[0] == "invoke" for c in calls), 1)
                        self.assertEqual(sum(c[0] == "drain" for c in calls), 0)
                    else:
                        self.assertEqual(len(invoke()), 2)
                        self.assertEqual(sum(c[0] == "invoke" for c in calls), 12)
                        self.assertEqual(sum(c[0] == "drain" for c in calls), 12)
                        self.assertTrue(
                            all(c[1] == 215 for c in calls if c[0] == "invoke")
                        )

    def test_runner_does_not_shorten_level_when_only210_seconds_remain(self):
        driver = load("_PD_v2_short_driver", BASE / "e3/pd_sweep_runner.py")
        with tempfile.TemporaryDirectory(dir=HERE, prefix="short-driver-") as temp:
            root = Path(temp)
            calls = []

            def require(value, reason):
                if not value:
                    raise ValueError(reason)

            common = types.SimpleNamespace(
                require=require, invoke=lambda *args: calls.append("invoke")
            )
            fake = types.SimpleNamespace(
                export_seeds=lambda *args: root / "seed.json",
                prepare_level=lambda *args, **kwargs: calls.append("prepare"),
            )
            specs = [
                {"manifest": "a", "workload_id": "a", "output_tokens": 64},
                {"manifest": "b", "workload_id": "b", "output_tokens": 192},
            ]
            with (
                mock.patch.dict(
                    sys.modules,
                    {
                        "single_pd_profile_v2": fake,
                        "pool": types.SimpleNamespace(
                            affinity_command=lambda *args: None
                        ),
                    },
                ),
                mock.patch.object(driver.time, "time", return_value=1000.0),
                mock.patch.object(driver.time, "monotonic", return_value=100.0),
            ):
                with self.assertRaisesRegex(ValueError, "do not fit"):
                    driver.pd_measurements(
                        common,
                        root,
                        root / "code",
                        root / "inputs",
                        types.SimpleNamespace(root=root),
                        {"client_logical_ids": [0, 1]},
                        specs,
                        20000.0,
                        100 + 45 + 210,
                        profile_fn=lambda *args: None,
                    )
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
