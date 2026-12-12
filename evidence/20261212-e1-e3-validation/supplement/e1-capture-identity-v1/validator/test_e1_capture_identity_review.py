"""Independent E1 source-identity counterexamples; synthetic CPU trees only."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('e1_identity_fixture',ROOT/'e1/test_qualify_capture.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.code,self.capture,self.pin=fixture.fixture(Path(self.temp.name))
    def tearDown(self):self.temp.cleanup()
    def audit(self):return fixture.q.audit(self.capture,self.code,self.pin,fixture.COMMIT)
    def mutate(self,label,fn):
        value=fixture.load(self.capture,label);fn(value);fixture.write(self.capture,label,value)
    def test_positive_identity_is_eight_source_only_rows(self):
        report=self.audit();self.assertEqual(report['source_identity_verdict'],'PASS')
        self.assertEqual(len(report['arms']),8);self.assertEqual(report['scientific_verdict'],'INCONCLUSIVE')
        self.assertNotIn(self.temp.name,json.dumps(report))
    def test_external_pins_are_required_and_freeze_mismatch_not_qualified(self):
        with self.assertRaises(ValueError):fixture.q.audit(self.capture,self.code,'',fixture.COMMIT)
        report=fixture.q.audit(self.capture,self.code,'0'*64,fixture.COMMIT)
        self.assertEqual(report['source_identity_verdict'],'INCONCLUSIVE')
    def test_all_windows_before_reported_owned_lifetime_is_inconclusive(self):
        self.mutate('E1/arm1/status.json',lambda d:d.update(started_mono_ns=1600*fixture.NS,finished_mono_ns=1900*fixture.NS))
        report=self.audit();self.assertEqual(report['source_identity_verdict'],'INCONCLUSIVE')
        self.assertTrue(all(row['qualification']=='INCONCLUSIVE' for row in report['arms'] if row['ordinal']==1))
    def test_second_workload_warm_cannot_precede_first_service_drain(self):
        previous=fixture.load(self.capture,'E1/arm1/drains/service-N4.json')['observations'][-1]['time_ns']
        def overlap(d):
            d['start_mono_ns']=previous-1
            d['admission_cutoff_mono_ns']=d['start_mono_ns']+120*fixture.NS
            d['drain_deadline_mono_ns']=d['admission_cutoff_mono_ns']+30*fixture.NS
        self.mutate('E1/arm1/cold_mmmu/warm/run.json',overlap)
        report=self.audit()
        self.assertTrue(all(row['qualification']=='INCONCLUSIVE' for row in report['arms'] if row['ordinal']==1 and row['workload_id']=='cold_mmmu'))
    def test_native_worker_foreign_process_is_not_identified(self):
        label='E1/arm1/epd-profile/encoder-1/native.jsonl'
        rows=[json.loads(x) for x in (self.capture/label).read_bytes().splitlines()]
        for row in rows:row['pid']=999999999
        fixture.lines(self.capture,label,rows);report=self.audit()
        self.assertTrue(all(row['qualification']=='INCONCLUSIVE' for row in report['arms'] if row['ordinal']==1))
    def test_native_worker_outside_service_clock_is_not_corroboration(self):
        label='E1/arm1/epd-profile/encoder-1/native.jsonl'
        rows=[json.loads(x) for x in (self.capture/label).read_bytes().splitlines()]
        for row in rows:row.update(start_ns=-2,end_ns=-1)
        fixture.lines(self.capture,label,rows);report=self.audit()
        self.assertTrue(all(row['qualification']=='INCONCLUSIVE' for row in report['arms'] if row['ordinal']==1))
    def test_native_worker_after_closed_deployment_is_not_corroboration(self):
        self.mutate('E1/arm1/status.json',lambda d:d.update(finished_mono_ns=1544*fixture.NS))
        label='E1/arm1/epd-profile/encoder-1/native.jsonl'
        rows=[json.loads(x) for x in (self.capture/label).read_bytes().splitlines()]
        for row in rows:
            if any('cold_mmmu' in key for key in row['request_ids']):
                row.update(start_ns=1560*fixture.NS,end_ns=1561*fixture.NS)
        fixture.lines(self.capture,label,rows);report=self.audit()
        self.assertTrue(all(row['qualification']=='INCONCLUSIVE' for row in report['arms']
                            if row['ordinal']==1 and row['workload_id']=='cold_mmmu'))
    def test_failed_application_is_retained_without_identity_gain_gate(self):
        label='E1/arm1/N4/service/events.jsonl'
        rows=[json.loads(x) for x in (self.capture/label).read_bytes().splitlines()]
        next(row for row in rows if row.get('event')=='result' and row.get('status')=='success')['status']='failed'
        digest=fixture.lines(self.capture,label,rows)
        self.mutate('E1/arm1/N4/service/run.json',lambda d:d.update(events_sha256=digest))
        report=self.audit();self.assertEqual(report['source_identity_verdict'],'PASS')
        self.assertEqual(len(report['arms']),8)
    def test_identity_sidecar_matches_unchanged_analysis_index_seam(self):
        source=ROOT/'e1/analyze.py'
        spec=importlib.util.spec_from_file_location('frozen_e1_identity_consumer',source)
        consumer=importlib.util.module_from_spec(spec);spec.loader.exec_module(consumer)
        report=self.audit()
        self.assertTrue(all(consumer.native_identity_verified(row) for row in report['arms']))
        unknown=fixture.q.audit(self.capture,self.code,'0'*64,fixture.COMMIT)
        self.assertTrue(all(not consumer.native_identity_verified(row) for row in unknown['arms']))


if __name__=='__main__':unittest.main()
