import json
from pathlib import Path
import tempfile
import unittest

from cache_events import audit_cache, client_request_id


class CacheEventTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-cache-validator-fixture-")
        self.path = Path(self.temporary.name) / "cache.jsonl"
        self.requests = {f"epd-7-{i:06d}": {"image_sha256": ["a" * 64], "in_primary": True} for i in range(3)}
        self.terminals = {key: {"status": "success", "actual_dispatch_mono_ns": 100 + i} for i, key in enumerate(self.requests)}
        self.events = []
        for i, key in enumerate(self.requests):
            self.events += [{"stage": "ec_miss", "time_ns": 200 + i * 10, "request": f"chatcmpl-{key}:0:abcdef", "image": 0},
                            {"stage": "visual_forward", "time_ns": 201 + i * 10, "items": 1}]

    def tearDown(self):
        self.temporary.cleanup()

    def result(self):
        self.path.write_text("\n".join(json.dumps(row) for row in self.events), encoding="utf-8")
        return audit_cache([self.path], self.requests, self.terminals, 100, 400, 150, 300)

    @staticmethod
    def check(result, identifier):
        return next(row for row in result["checks"] if row["id"] == identifier)

    def test_exact_engine_child_mapping_and_complete_items(self):
        self.assertEqual(self.result()["audit_verdict"], "PASS")
        self.assertIsNone(client_request_id("prefix-epd-7-000000-suffix", self.requests))
        self.assertIsNone(client_request_id("chatcmpl-epd-7-000000:0:not-a-child", self.requests))
        self.assertEqual(client_request_id("chatcmpl-epd-7-000000:0:abcdef-1234abcd", self.requests), "epd-7-000000")

    def test_later_resident_access_is_not_cross_request_reuse(self):
        self.events.append({"stage": "resident", "time_ns": 290, "request": "chatcmpl-epd-7-000000:0:abcdef", "image": 0})
        result = self.result()
        self.assertEqual(result["audit_verdict"], "PASS")
        self.assertEqual(result["full_wave_first_decisions"], {"ec_miss": 3})

    def test_actual_first_ec_hit_rejects_cold_claim(self):
        self.events[0]["stage"] = "ec_hit"
        self.assertEqual(self.check(self.result(), "cold_first_decisions")["verdict"], "FAIL")

    def test_forward_count_is_not_assumed_equal_to_image_count(self):
        for request in self.requests.values():
            request["image_sha256"] *= 2
        for i, key in enumerate(self.requests):
            self.events[i * 2 + 1]["items"] = 2
            self.events.append({"stage": "ec_miss", "time_ns": 200 + i * 10, "request": f"chatcmpl-{key}:0:abcdef", "image": 1})
        result = self.result()
        self.assertEqual(result["audit_verdict"], "PASS")
        self.assertEqual(result["full_wave_visual_forward_calls"], 3)
        self.assertEqual(result["full_wave_visual_items"], 6)

    def test_pd_timeout_does_not_erase_verified_encoder_work(self):
        self.terminals["epd-7-000001"]["status"] = "timeout"
        self.assertEqual(self.result()["audit_verdict"], "PASS")

    def test_unmapped_decision_and_missing_work_remain_inconclusive(self):
        self.events[0]["request"] = "chatcmpl-unmapped:0:abcdef"
        result = self.result()
        self.assertEqual(result["audit_verdict"], "INCONCLUSIVE")
        self.assertEqual(self.check(result, "server_cache_request_mapping")["verdict"], "INCONCLUSIVE")
        self.events[0]["request"] = "chatcmpl-epd-7-000000:0:abcdef"
        self.events[1]["items"] = 0
        self.assertEqual(self.check(self.result(), "visual_work_aggregate")["verdict"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
