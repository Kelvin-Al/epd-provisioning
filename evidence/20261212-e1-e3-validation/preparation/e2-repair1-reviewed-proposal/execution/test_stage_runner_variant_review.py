"""Independent CPU review checks; no serving, actual data or forecast execution.

Reviewer authored the referenced model interface, not this runner integration.
Forecast invocation/hashing and publication ACK are simulated below.
"""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock


HERE = Path(__file__).parent
ROOT = HERE.parents[2]
MODEL = HERE.parent / "model"
BASE = ROOT / "patch/execution/stage_runner.py"
HEAD = HERE / "stage_runner.py"
SOURCE_NAMES = ("freeze_forecast.py", "original_ols.py", "nonnegative_lstsq.py")


def load(path, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode() + b"\n"
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


class Rejected(ValueError):
    pass


class Common:
    def __init__(self, root):
        self.root = root
        self.dumps = {}
        self.commands = []
        self.progress_calls = []

    @staticmethod
    def require(condition, reason):
        if not condition:
            raise Rejected(reason)

    def dump(self, path, value):
        self.dumps[path.name] = value
        write(path, value)
        # Simulate an exactly bound, immediate publication acknowledgement.
        if path.name == "forecast-frozen.json":
            write(self.root / "forecast-publication-ack.json", {**value, "public_commit": "b" * 40})

    def invoke(self, command, log, timeout):
        self.commands.append((command, log.name, timeout))
        # Deliberately no subprocess, log, model, capture or forecast file.

    def progress(self, root, state, **fields):
        self.progress_calls.append((state, fields))


class FixedDatetime:
    @staticmethod
    def now(_):
        return datetime(2000, 1, 1, tzinfo=timezone.utc)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.temp.name)
        self.code = self.root / "code"
        self.head = load(HEAD, "_review_head_runner")
        self.base = load(BASE, "_review_base_runner")

    def tearDown(self):
        self.temp.cleanup()

    def valid(self):
        digest = write(self.code / "predictor/variant-source-lock.json", {"synthetic": "source-lock"})
        return {"module": "E2", "prospective_calibration_variant": {
            "id": "nonnegative_coefficients_v1", "source_lock_relative": "predictor/variant-source-lock.json",
            "source_lock_sha256": digest}}

    def test_every_unchanged_function_has_exact_source_bytes(self):
        baseline, candidate = BASE.read_text(), HEAD.read_text()
        old = {n.name: ast.get_source_segment(baseline, n) for n in ast.parse(baseline).body if isinstance(n, ast.FunctionDef)}
        new = {n.name: ast.get_source_segment(candidate, n) for n in ast.parse(candidate).body if isinstance(n, ast.FunctionDef)}
        self.assertEqual(set(new) - set(old), {"prospective_variant"})
        self.assertEqual(set(old) - set(new), set())
        for name in old.keys() - {"publish_fence"}:
            self.assertEqual(old[name], new[name], name)

    def test_complete_runner_restores_exact_baseline_when_additions_removed(self):
        baseline, candidate = BASE.read_bytes(), HEAD.read_bytes()
        start = candidate.index(b"def prospective_variant(")
        end = candidate.index(b"def publish_fence(", start)
        restored = candidate[:start] + candidate[end:]
        restored = restored.replace(b"    binding,variant_cli=prospective_variant(common,code,plan)\n    index.update(binding)\n", b"", 1)
        restored = restored.replace(b"str(forecast),*variant_cli]", b"str(forecast)]", 1)
        self.assertEqual(restored, baseline)

    def test_absent_and_explicit_none_descriptors_leave_baseline_empty(self):
        for plan in ({"module": "E2"}, {"module": "E2", "prospective_calibration_variant": None},
                     {"module": "E3"}):
            self.assertEqual(self.head.prospective_variant(Common(self.root), self.code, plan), ({}, []))

    def test_valid_binding_exact_flags_and_index_key(self):
        plan = self.valid()
        binding, flags = self.head.prospective_variant(Common(self.root), self.code, plan)
        digest = plan["prospective_calibration_variant"]["source_lock_sha256"]
        self.assertEqual(binding, {"prospective_variant_source_lock_sha256": digest})
        self.assertEqual(flags, ["--source-lock", str(self.code / "predictor/variant-source-lock.json"),
                                 "--source-lock-sha256", digest, "--primary-nonnegative-e2"])

    def test_unknown_descriptor_types_missing_and_extra_fields_rejected(self):
        valid = self.valid()["prospective_calibration_variant"]
        bad = (False, [], "NNLS", {}, {k: v for k, v in valid.items() if k != "id"}, {**valid, "extra": True})
        for descriptor in bad:
            with self.subTest(descriptor=descriptor):
                with self.assertRaisesRegex(Rejected, "Unknown prospective estimator descriptor"):
                    self.head.prospective_variant(Common(self.root), self.code,
                                                   {"module": "E2", "prospective_calibration_variant": descriptor})

    def test_other_modules_and_estimators_rejected(self):
        for module in ("E3", "e2", "E1", None):
            plan = self.valid()
            plan["module"] = module
            with self.subTest(module=module), self.assertRaisesRegex(Rejected, "E2-only"):
                self.head.prospective_variant(Common(self.root), self.code, plan)
        for estimator in ("original_ols", "NNLS", None, False):
            plan = self.valid()
            plan["prospective_calibration_variant"]["id"] = estimator
            with self.subTest(estimator=estimator), self.assertRaisesRegex(Rejected, "E2-only"):
                self.head.prospective_variant(Common(self.root), self.code, plan)

    def test_digest_typing_format_and_pin_change_rejected(self):
        for digest in (None, True, b"a" * 64, "a" * 63, "a" * 65, "A" * 64, "g" * 64):
            plan = self.valid()
            plan["prospective_calibration_variant"]["source_lock_sha256"] = digest
            with self.subTest(digest=digest), self.assertRaisesRegex(Rejected, "locator or digest"):
                self.head.prospective_variant(Common(self.root), self.code, plan)
        plan = self.valid()
        write(self.code / "predictor/variant-source-lock.json", b"changed lock bytes")
        with self.assertRaisesRegex(Rejected, "source lock changed"):
            self.head.prospective_variant(Common(self.root), self.code, plan)

    def test_fixed_path_prevents_outcome_or_escape_locations(self):
        for label in ("../variant-source-lock.json", "heldout/variant-source-lock.json", "results/lock.json",
                      "predictor/other.json", "/absolute/lock.json", "predictor\\variant-source-lock.json", None):
            plan = self.valid()
            plan["prospective_calibration_variant"]["source_lock_relative"] = label
            with self.subTest(label=label), self.assertRaisesRegex(Rejected, "locator or digest"):
                self.head.prospective_variant(Common(self.root), self.code, plan)

    def test_missing_file_symlink_or_resolved_escape_rejected_before_hash(self):
        plan = self.valid()
        with mock.patch.object(Path, "is_file", return_value=False), mock.patch.object(self.head, "sha") as hashed:
            with self.assertRaisesRegex(Rejected, "owned regular input"):
                self.head.prospective_variant(Common(self.root), self.code, plan)
            hashed.assert_not_called()
        with mock.patch.object(Path, "is_symlink", return_value=True), mock.patch.object(self.head, "sha") as hashed:
            with self.assertRaisesRegex(Rejected, "owned regular input"):
                self.head.prospective_variant(Common(self.root), self.code, plan)
            hashed.assert_not_called()
        resolve = Path.resolve
        def escaped(path, *args, **kwargs):
            if path.name == "variant-source-lock.json":
                return self.root / "outside-code/lock.json"
            return resolve(path, *args, **kwargs)
        with mock.patch.object(Path, "resolve", escaped), mock.patch.object(self.head, "sha") as hashed:
            with self.assertRaisesRegex(Rejected, "owned regular input"):
                self.head.prospective_variant(Common(self.root), self.code, plan)
            hashed.assert_not_called()

    def publish(self, module, suffix, descriptor=None, stage="E2"):
        root = self.root / suffix
        code = root / "code"
        write(root / "qualification/runtime.json", {"synthetic": "runtime"})
        write(root / "source-identity.json", {"public_commit": "a" * 40})
        plan = {"module": stage, "inputs": "prepared", "publication_idle_cap_seconds": 1800,
                "remaining_heldout_minimum_seconds": 1200}
        if descriptor is not None:
            digest = write(code / "predictor/variant-source-lock.json", {"synthetic": "source-lock"})
            plan["prospective_calibration_variant"] = {
                "id": "nonnegative_coefficients_v1", "source_lock_relative": "predictor/variant-source-lock.json",
                "source_lock_sha256": digest}
        common, actual_sha = Common(root), module.sha
        def synthetic_sha(path):
            return "c" * 64 if path.name == "forecast.json" else actual_sha(path)
        with mock.patch.object(module, "sha", side_effect=synthetic_sha), \
                mock.patch.object(module, "datetime", FixedDatetime), \
                mock.patch.object(module.time, "time", return_value=10000.), \
                mock.patch.object(module.time, "sleep", side_effect=AssertionError("Unexpected ACK wait")):
            forecast = module.publish_fence(common, root, code, plan, 20000., [], [])
        self.assertFalse(forecast.exists(), "Test must not create or execute a forecast")
        def normalized(value):
            if isinstance(value, str):
                return value.replace(str(root), "<ROOT>")
            if isinstance(value, list):
                return [normalized(v) for v in value]
            if isinstance(value, tuple):
                return tuple(normalized(v) for v in value)
            if isinstance(value, dict):
                return {k: normalized(v) for k, v in value.items()}
            return value
        return normalized(common.dumps), normalized(common.commands), normalized(common.progress_calls)

    def test_E2_and_E3_baseline_publication_index_command_ACK_exact(self):
        for stage in ("E2", "E3"):
            before = self.publish(self.base, f"baseline-{stage}", stage=stage)
            after = self.publish(self.head, f"candidate-{stage}", stage=stage)
            self.assertEqual(before, after, stage)

    def test_variant_publish_adds_only_exact_index_binding_and_flags(self):
        before = self.publish(self.base, "baseline-variant")
        after = self.publish(self.head, "candidate-variant", descriptor=True)
        old_index = before[0]["calibration-index.json"]
        new_index = dict(after[0]["calibration-index.json"])
        digest = new_index.pop("prospective_variant_source_lock_sha256")
        self.assertEqual(new_index, old_index)
        old_command = before[1][0][0]
        new_command = after[1][0][0]
        self.assertEqual(new_command[:-5], old_command)
        self.assertEqual(new_command[-5:], ["--source-lock", "<ROOT>\\code\\predictor\\variant-source-lock.json"
                                          if "\\" in old_command[2] else "<ROOT>/code/predictor/variant-source-lock.json",
                                          "--source-lock-sha256", digest, "--primary-nonnegative-e2"])
        self.assertEqual(before[2], after[2], "ACK and progress gates must remain exact")

    def compatible_wrapper(self):
        for name in SOURCE_NAMES:
            write(self.code / "predictor" / name, (MODEL / name).read_bytes())
        wrapper = load(self.code / "predictor/freeze_forecast.py", "_review_wrapper_binding")
        inventory = {name: {"path": f"code/predictor/{name}",
                            "sha256": hashlib.sha256((self.code / "predictor" / name).read_bytes()).hexdigest()}
                     for name in SOURCE_NAMES}
        digest = write(self.code / "predictor/variant-source-lock.json",
                       {"schema_version": 1, "estimator_id": "nonnegative_coefficients_v1", "files": inventory})
        plan = {"module": "E2", "prospective_calibration_variant": {
            "id": "nonnegative_coefficients_v1", "source_lock_relative": "predictor/variant-source-lock.json",
            "source_lock_sha256": digest}}
        binding, flags = self.head.prospective_variant(Common(self.root), self.code, plan)
        index = self.root / "calibration-index.json"
        write(index, {"stage": "e2", **binding})
        args = types.SimpleNamespace(source_lock=Path(flags[1]), source_lock_sha256=flags[3], calibration_index=index)
        return wrapper, args

    def test_runner_lock_and_index_binding_accepted_by_actual_wrapper(self):
        wrapper, args = self.compatible_wrapper()
        sources = wrapper.ols.Sources(self.root)
        wrapper.bind_sources(sources, args)
        for name in SOURCE_NAMES:
            self.assertIn(f"code/predictor/{name}", sources.hashes)

    def test_wrapper_rejects_changed_helper_despite_runner_lock_pin_match(self):
        wrapper, args = self.compatible_wrapper()
        helper = self.code / "predictor/nonnegative_lstsq.py"
        helper.write_bytes(helper.read_bytes() + b"\n# synthetic mutation\n")
        with self.assertRaisesRegex(wrapper.ols.Invalid, "source_SHA_mismatch"):
            wrapper.bind_sources(wrapper.ols.Sources(self.root), args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
