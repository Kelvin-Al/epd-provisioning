"""Synthetic arithmetic tests, no campaign data imports."""
import hashlib
import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).with_name('replay_service_raw.py')
spec=importlib.util.spec_from_file_location('independent_raw_replay',path)
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)


class Tests(unittest.TestCase):
    def fixture(self, tokens=64):
        expected={'request_id':'synthetic-rid','entity_id':'synthetic-entity','index':0,'offset_ns':30*10**9,'payload_sha256':'a'*64}
        run={'start_mono_ns':0,'admission_cutoff_mono_ns':120*10**9,'drain_deadline_mono_ns':150*10**9}
        identity={**expected,'planned_dispatch_mono_ns':30*10**9}
        first_ns=31*10**9;last_ns=32*10**9;done_ns=33*10**9
        last={'event':'final_last_content','request_id':'synthetic-rid','record_seq':6,'time_ns':done_ns,
              'sealed_at_ns':done_ns,'last_content_mono_ns':last_ns}
        result={**identity,'event':'result','status':'success','error':None,'http_status':200,
            'sse_done_mono_ns':done_ns,'sse_done_marker':True,'done_mono_ns':done_ns,
            'input_tokens':100,'output_tokens':tokens,'finish_reason':'length',
            'last_content_milestone':{'record_seq':6,'sha256':r.sha(r.encoded(last))},
            'offered_ttft_ms':1000.0,'ttft_ms':1000.0,'tpot_ms':1000.0/(tokens-1),
            'SLO_goodput_eligible':tokens==64}
        rows=[{**identity,'event':'offered'},
            {**identity,'event':'dispatch','actual_dispatch_mono_ns':30*10**9,'executed_payload_sha256':'a'*64},
            {'event':'sse_first_content','time_ns':first_ns},
            {'event':'sse_finish','finish_reason':'length'},
            {'event':'sse_usage','input_tokens':100,'output_tokens':tokens},last,
            {'event':'sse_done','time_ns':done_ns},result]
        return expected,rows,run

    def test_type7_two_points(self):
        self.assertEqual(r.percentile([0,10],.5),5)
        self.assertEqual(r.percentile([0,10],.9),9)
        self.assertIsNone(r.percentile([], .9))

    def test_strict_success_from_milestones_not_terminal_metric(self):
        expected,rows,run=self.fixture()
        row=r.replay_request(expected,rows,run,64)
        self.assertTrue(row['fixed_output_success']);self.assertTrue(row['SLO_good'])
        self.assertEqual(row['issues'],[])
        rows[-1]['tpot_ms']=0
        self.assertIn('terminal_arithmetic_disagrees:tpot_ms',r.replay_request(expected,rows,run,64)['issues'])

    def test_wrong_usage_is_application_success_but_not_strict_generation(self):
        expected,rows,run=self.fixture(63)
        row=r.replay_request(expected,rows,run,64)
        self.assertTrue(row['application_success']);self.assertFalse(row['fixed_output_success'])

    def test_missing_offer_or_overflow_keeps_planned_population(self):
        expected,_,run=self.fixture()
        result={**expected,'event':'result','planned_dispatch_mono_ns':30*10**9,'status':'rejected_overflow'}
        row=r.replay_request(expected,[result],run,64)
        pop=r.population([row])
        self.assertEqual(pop['planned_ID_denominator'],1)
        self.assertEqual(pop['SLO_good_fraction_all_planned_IDs'],0)
        self.assertEqual(pop['offered_TTFT_ms']['missing'],1)
        self.assertIn('not_every_planned_arrival_offered',row['issues'])

    def test_last_milestone_tamper_is_detected(self):
        expected,rows,run=self.fixture()
        rows[-3]['last_content_mono_ns']+=1
        self.assertIn('last_content_seal_fingerprint_changed',r.replay_request(expected,rows,run,64)['issues'])

    def test_coalesced_content_zero_TPOT_is_not_missing(self):
        expected,rows,run=self.fixture()
        rows[-3]['last_content_mono_ns']=31*10**9
        rows[-1]['tpot_ms']=0
        rows[-1]['last_content_milestone']['sha256']=r.sha(r.encoded(rows[-3]))
        row=r.replay_request(expected,rows,run,64)
        self.assertEqual(row['TPOT_ms'],0)
        self.assertEqual(r.population([row])['TPOT_ms']['known'],1)


if __name__=='__main__':unittest.main(verbosity=2)
