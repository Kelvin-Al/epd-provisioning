"""Synthetic only: no actual experiment outcome is read."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import qualify_attainment as q


class AttainmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="epd-attainment-synthetic-")
        self.root=Path(self.temp.name);self.start=10**12
        self.hooks=[];self.native=[];self.cache=[]
        self.write_json("status.json",{"execution":"completed","children_reaped":True,"allocated_gpus_idle":True,"worker_roles":{"1":"encoder","2":"pd","3":"pd","4":"pd"}})
        for phase,offsets in [("service",[1,100]),("isolated",[-2])]:
            prefix=f"mech3-{phase}-N1-9120401-"
            run={"cell":"N1","phase":phase,"seed":9120401,"duration_s":300 if phase=="service" else 120,
                "primary_start_s":60 if phase=="service" else 0,"primary_end_s":240 if phase=="service" else 120,
                "start_mono_ns":self.start if phase=="service" else self.start-10**10,"request_id_prefix":prefix,
                "concurrency":32 if phase=="service" else 1,"admitted_count":len(offsets)}
            events=[]
            for index,offset in enumerate(offsets):
                key=prefix+f"{index:06d}";child="chatcmpl-"+key+":0:abcdef";worker_child=child+"-12345678"
                at=self.start+round(offset*1e9)
                events.extend([{"event":"admit","request_id":key,"admitted_mono_ns":at},
                    {"event":"result","request_id":key,"status":"success","finish_reason":"length","sse_done_marker":True,"done_mono_ns":at+40_000_000,"e2e_ms":40}])
                common={"schema":"epd-mechanism-v1","config_sha256":"a"*64,"fixture_sha256":"b"*64,"scientific":True}
                self.hooks.extend([
                    {**common,"event":"api_span","request":child,"pid":11,"tid":1,"start_ns":at,"end_ns":at+27_000_000,"status":"returned"},
                    {**common,"event":"worker_span","request_ids":[worker_child],"pid":22,"tid":23,"start_ns":at+10_000_000,"end_ns":at+25_000_000,"status":"completed","successful_forward_items":1,"failed_forward_calls":0},
                    {**common,"event":"physical_forward","request_ids":[worker_child],"pid":22,"tid":23,"start_ns":at+12_000_000,"end_ns":at+20_000_000,"status":"completed","items":1},
                    {**common,"event":"native_media_queued","request":child,"pid":11,"tid":1,"submitted_ns":at+1},
                    {**common,"event":"native_media","request":child,"pid":11,"tid":12,"submitted_ns":at+1,"start_ns":at+5,"end_ns":at+9,"thread_cpu_ns":3,"status":"completed"}])
                self.native.extend([{"stage":"output_ready","pid":11,"thread":1,"start_ns":at+26_000_000,"end_ns":at+26_000_000},
                    {"stage":"worker","pid":22,"thread":23,"request_ids":[worker_child],"start_ns":at+9_000_000,"end_ns":at+25_500_000,"gpu_ms":8}])
                self.cache.append({"stage":"ec_miss","request":worker_child,"image":0,"time_ns":at+10_000_000})
            self.write_json(phase+"/run.json",run);self.write_lines(phase+"/events.jsonl",events)
        self.write_lines("traces/mechanism.jsonl",self.hooks);self.write_lines("epd-profile/native.jsonl",self.native);self.write_lines("ec-audit.jsonl",self.cache)
        metrics=[]
        for seconds in (-2,1,59,61,239,241,299,301):
            count=int(seconds>=2)+int(seconds>=101)
            for instance in range(1,5):
                metrics.append({"role":"encoder" if instance==1 else "pd","instance":instance,
                    "start_ns":self.start+seconds*10**9,"end_ns":self.start+seconds*10**9+100_000_000,
                    "metrics":[f'vllm:request_success_total{{finished_reason="length"}} {count}',
                        'vllm:request_success_total{finished_reason="abort"} 7','vllm:num_requests_waiting 1',
                        'vllm:num_requests_running 1','vllm:kv_cache_usage_perc 0.2','vllm:num_preemptions_total 0']})
        self.write_lines("metrics.jsonl",metrics)
        self.write_json("audit.json",{"audit_verdict":"PASS"})

    def tearDown(self):self.temp.cleanup()
    def write_json(self,name,value):
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
    def write_lines(self,name,rows):
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
    def report(self):return q.diagnose(self.root,consistency_audit=self.root/"audit.json",bindings=["media_pool"])

    def test_fixed_windows_and_three_isolated_boundaries(self):
        report=self.report()
        self.assertEqual(report["observed"]["full"]["e_ready_completion_count"],2)
        self.assertEqual(report["observed"]["primary"]["e_ready_completion_count"],1)
        self.assertEqual(report["observed"]["primary"]["sse_success_completion_count"],1)
        self.assertAlmostEqual(report["isolated"]["native_output_ready_mean_ms"],26)
        self.assertAlmostEqual(report["isolated"]["api_elapsed_mean_ms"],27)
        self.assertAlmostEqual(report["isolated"]["sse_e2e_mean_ms"],40)
        self.assertTrue(report["qualification"]["capture_complete"],report["qualification"])
        self.assertEqual(report["qualification"]["attainment_verdict"],"INCONCLUSIVE")
        self.assertIn("service/run.json",report["source_sha256"])

    def test_no_API_return_substitution_for_missing_native_ready(self):
        self.write_lines("epd-profile/native.jsonl",[row for row in self.native if row["stage"]!="output_ready"])
        report=self.report()
        self.assertIsNone(report["isolated"]["native_output_ready_mean_ms"])
        self.assertEqual(report["isolated"]["api_elapsed_mean_ms"],27)
        self.assertIsNone(report["observed"]["primary"]["e_ready_completion_count"])

    def test_counter_bounds_exclude_abort(self):
        report=self.report()
        row=report["server_telemetry"]["primary"]["per_instance"][0]
        self.assertEqual(row["success_stop_or_length_counter"]["lower_delta"],1)
        self.assertEqual(row["success_stop_or_length_counter"]["upper_delta"],1)
        self.assertEqual(row["non_success_reason_counter_last"]["abort"],7)

    def test_per_instance_union_does_not_double_count_nested_rows(self):
        rows=[{"pid":1,"tid":1,"start_ns":0,"end_ns":10},{"pid":1,"tid":1,"start_ns":2,"end_ns":8},{"pid":1,"tid":2,"start_ns":2,"end_ns":5}]
        result=q.occupancy(rows,0,10)
        self.assertEqual(result["mean_effective_concurrency"],1.3)
        self.assertEqual(result["peak_observed_concurrency"],2)
        self.assertEqual(result["any_owner_active_fraction"],1)

    def test_counter_reset_is_unknown(self):
        rows=[{"start_ns":i*10,"end_ns":i*10+1,"parsed":{"value":v}} for i,v in enumerate([5,6,1,2])]
        result=q.counter_bounds(rows,"value",5,25)
        self.assertEqual(result["status"],"INCONCLUSIVE")
        self.assertEqual(result["observed_counter_resets"],1)

    def test_sparse_counter_endpoints_are_unknown(self):
        result=q.counter_bounds([{"start_ns":10,"end_ns":11,"parsed":{"value":3}}],"value",0,20)
        self.assertEqual(result["status"],"INCONCLUSIVE")
        self.assertIsNone(result["upper_delta"])

    def test_missing_metrics_is_not_zero_queue_or_headroom_PASS(self):
        (self.root/"metrics.jsonl").unlink()
        report=self.report()
        self.assertFalse(report["qualification"]["capture_complete"])
        self.assertEqual(report["server_telemetry"]["primary"]["PD_headroom_verdict"],"INCONCLUSIVE")

    def test_CUDA_absolute_union_remains_unknown(self):
        value=self.report()["resource_diagnostics"]["primary"]["CUDA"]
        self.assertIsNone(value["absolute_CUDA_interval_union_fraction"])
        self.assertEqual(len(value["per_worker_instance"]),1)
        self.assertEqual(value["ready_event_duration_ms_fully_contained_sum"],8)


if __name__=="__main__":unittest.main(verbosity=2)
