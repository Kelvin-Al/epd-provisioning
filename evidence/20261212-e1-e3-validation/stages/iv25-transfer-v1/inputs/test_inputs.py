"""CPU input identity, phase clocks, fixed RNG, wire and safety tests."""
import collections
import json
from pathlib import Path
import random
import tempfile
import unittest
import prepare_inputs as p

HERE=Path(__file__).resolve().parent
STATIC=HERE/'prepared'


class ActualStaticInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory=p.verify_inventory(STATIC)
        cls.rows=[json.loads(x) for x in (STATIC/'entities.jsonl').read_bytes().splitlines()]
        cls.entities={r['entity_id']:r for r in cls.rows}
        cls.plan=p.load(STATIC/'input-plan.json')
        cls.traffic=p.load(HERE/'cpu-traffic-features.json')
    def test_inventory_split_and_declared_source_weights(self):
        self.assertEqual(len(self.inventory['files']),776);self.assertEqual(len(self.rows),727)
        self.assertEqual(collections.Counter(x['source_split'] for x in self.rows),{'calibration':5,'heldout_interpolation':1,'heldout_support_extrapolation':1,'PD_calibration':16,'heldout':704})
        split=p.load(STATIC/'train-heldout-split.json')
        self.assertFalse(split['source_ID_overlap']);self.assertFalse(split['image_SHA_overlap']);self.assertEqual(len(split['heldout_source_ids']),704)
        self.assertLess(split['heldout_unique_image_SHA'],704)
    def test_all_exact_image_wire_and_generation_no_thinking(self):
        for e in self.rows:
            raw=(STATIC/e['image_relative_path']).read_bytes()
            self.assertEqual(p.sha(raw),e['image_sha256']);self.assertEqual(p.sha(p.payload_bytes(e,raw)),e['payload_sha256'])
            self.assertEqual(e['generation']['model'],p.MODEL);self.assertNotIn('chat_template_kwargs',e['generation'])
            self.assertIsNone(e['actual_visual_tokens']);self.assertIsNone(e['actual_tile_count'])
            self.assertEqual(e['original_image_count'],1);self.assertEqual(e['cpu_expected_visual_tokens'],256*e['expected_tile_count'])
    def test_anchors_expected_T_not_request_batch_size(self):
        anchors={e['anchor_T']:e for e in self.rows if 'anchor_T' in e}
        self.assertEqual(set(anchors),{1,3,5,6,7,10,13})
        for T,e in anchors.items():self.assertEqual((e['expected_tile_count'],e['cpu_expected_visual_tokens'],e['original_image_count']),(T,256*T,1))
    def test_22_actual_manifests_clocks_bank_and_wire(self):
        records=p.load(STATIC/'client-compatibility.json')['manifests'];self.assertEqual(len(records),22)
        for r in records:
            m=p.load(STATIC/r['manifest']);self.assertEqual(m['recommended_drain_s'],30)
            if m['phase']=='backlog':
                self.assertEqual((r['request_count'],m['duration_s'],m['primary_start_s'],m['primary_end_s'],m['max_inflight']),(16384,45,15,45,64))
            elif m['phase']=='serial':self.assertEqual((r['request_count'],m['duration_s'],m['max_inflight']),(24,240,1))
            elif m['phase']=='warm':self.assertEqual((r['request_count'],m['duration_s'],m['max_inflight']),(12,120,1))
            else:self.assertEqual((m['phase'],r['request_count'],m['duration_s']),('PD_seed',16,240))
        seed=p.load(STATIC/'pd_calibration/o64/seeds/manifest.json')
        requests=[json.loads(x) for x in (STATIC/seed['schedule_file']).read_bytes().splitlines()]
        self.assertEqual({self.entities[x['entity_id']]['source_occurrence'] for x in requests},set(range(16)))
    def test_CPU_traffic_log_explicitly_not_native_and_exact_two_input_pins(self):
        log=self.traffic
        self.assertEqual(log['kind'],'CPU_processor_traffic_feature_log');self.assertFalse(log['actual_native_V_populated']);self.assertEqual(log['GPU_calls'],0)
        self.assertEqual(log['prepared_manifest_sha256'],p.sha((STATIC/'prepared-manifest.json').read_bytes()))
        self.assertEqual(log['entities_sha256'],p.sha((STATIC/'entities.jsonl').read_bytes()))
        self.assertEqual(set(log['entities']),set(self.entities))
        for key,row in log['entities'].items():
            self.assertEqual(row['visual_tokens'],256*row['expected_tile_count'])
            self.assertEqual(row['image_sha256'],self.entities[key]['image_sha256']);self.assertEqual(row['payload_sha256'],self.entities[key]['payload_sha256']);self.assertIsNone(row['error'])
        held=[r['cpu_expected_visual_tokens'] for r in self.rows if r['source_split']=='heldout']
        self.assertEqual(log['heldout_equal_occurrence_moments']['mean_V'],sum(held)/704)


class DynamicInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work=HERE/'cpu-test-work';work.mkdir(exist_ok=True)
        cls.temp=tempfile.TemporaryDirectory(dir=work);root=Path(cls.temp.name)
        cls.forecast=root/'forecast.json';p.write(cls.forecast,{'schema_version':1,'static_prepared_manifest_sha256':p.sha((STATIC/'prepared-manifest.json').read_bytes()),'outputs':[{'output_tokens':64,'base_rate':30.0}]})
        cls.output=root/'runtime_inputs';cls.cells=p.materialize(STATIC,cls.forecast,cls.output);cls.plan=p.load(cls.output/'evaluation-plan.json')
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_twelve_fully_client_accepted_open_windows_not_C128(self):
        self.assertEqual(len(self.cells),12);self.assertEqual(self.plan['combined_drain_s'],420)
        self.assertEqual(len(p.load(self.output/'materialization.json')['client_compatibility']),12)
        self.assertEqual(len({(c['order'],c['layout'],c['mode']) for c in self.cells}),12)
        for c in self.cells:
            m=p.load(self.output/c['manifest_relative']);schedule=(self.output/m['schedule_file']).read_bytes().splitlines()
            self.assertEqual((m['phase'],m['load_id'],m['block']),(c['mode'],c['mode'],c['order']))
            self.assertEqual(m['arrival_policy'],'absolute_open_loop');self.assertEqual(m['recommended_drain_s'],420)
            self.assertEqual((m['duration_s'],m['primary_start_s'],m['primary_end_s']),(120,30,120))
            self.assertEqual(c['expected_max_inflight'],len(schedule));self.assertEqual(m['max_inflight'],len(schedule));self.assertGreater(len(schedule),128)
            self.assertTrue(c['run_relative'].startswith('IV25/heldout/'+c['order']+'/'+c['layout']+'/o64-'+c['mode']+'/service'))
    def test_schedules_identical_across_layouts_and_fresh_across_rounds(self):
        group=collections.defaultdict(list);ids={}
        for c in self.cells:
            m=p.load(self.output/c['manifest_relative']);raw=(self.output/m['schedule_file']).read_bytes()
            group[(c['order'],c['mode'])].append(p.sha(raw));ids[(c['order'],c['mode'])]={json.loads(x)['request_id'] for x in raw.splitlines()}
            rows=[json.loads(x) for x in raw.splitlines()]
            self.assertTrue(all(0<=x['offset_ns']<120*10**9 for x in rows))
            entities={json.loads(x)['entity_id']:json.loads(x) for x in (self.output/'entities.jsonl').read_bytes().splitlines()}
            self.assertTrue(all(entities[x['entity_id']]['source_split']=='heldout' for x in rows))
        self.assertTrue(all(len(set(v))==1 and len(v)==3 for v in group.values()))
        self.assertFalse(ids['R1','low']&ids['R2','low']);self.assertFalse(ids['R1','low']&ids['R1','high'])
    def test_fixed_rng_exact_offsets_independent_reconstruction(self):
        for c in self.cells:
            m=p.load(self.output/c['manifest_relative']);rows=[json.loads(x) for x in (self.output/m['schedule_file']).read_bytes().splitlines()]
            factor={'low':.85,'high':1.15}[c['mode']];seed=613251000+100*(['R1','R2'].index(c['order']))+{'low':0,'high':1}[c['mode']]
            rng=random.Random(seed);t=0.;expected=[]
            while True:
                t+=rng.expovariate(30*factor)
                if t>=120:break
                at=round(t*10**9)
                if at<120*10**9:expected.append(at)
            self.assertEqual([x['offset_ns'] for x in rows],expected)
    def test_runtime_inventory_exact_and_no_source_overwrite(self):
        p.verify_inventory(self.output,filename='runtime-inputs-manifest.json');p.verify_inventory(STATIC)
        before=p.sha((self.output/'runtime-inputs-manifest.json').read_bytes())
        with self.assertRaises(ValueError):p.materialize(STATIC,self.forecast,self.output)
        self.assertEqual(p.sha((self.output/'runtime-inputs-manifest.json').read_bytes()),before)


class Guards(unittest.TestCase):
    def test_zero_nonfinite_and_missing_forecast_reject(self):
        for f in ({}, {'outputs':[]}):
            with self.assertRaises(ValueError):p.forecast_rate(f)
        for rate in (0,-1,True,float('nan'),float('inf')):
            with self.assertRaises(ValueError):p.forecast_rate({'outputs':[{'output_tokens':64,'base_rate':rate}]})
        with self.assertRaises(ValueError):p.forecast_rate({'outputs':[{'output_tokens':64,'base_rate':1},{'output_tokens':64,'base_rate':2}]})
    def test_path_escape_overlap_and_bad_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('../escape','/outside','C:/private/fixture','bad\\path'):
                with self.assertRaises(ValueError):p.relative(root,name)
            source=root/'source';source.mkdir()
            with self.assertRaises(ValueError):p.fresh(source/'child',source)
        with self.assertRaises((ValueError,OSError)):p.make_entity('id','work','image.jpg',b'not-image','prompt',64,'heldout')
    def test_equal_occurrence_weight_cycles_and_unsupported_generation(self):
        ids=['a','b','c'];values=p.sequence(ids,123,9);self.assertEqual(collections.Counter(values),{'a':3,'b':3,'c':3})
        with self.assertRaises(ValueError):p.generation(192)


if __name__=='__main__':unittest.main()
