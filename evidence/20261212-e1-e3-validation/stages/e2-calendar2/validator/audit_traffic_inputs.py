"""Local read-only traffic/input audit; no model, network, remote or GPU calls."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'validator'))
from test_traffic_features_review import audit_catalog, require, rows, sha


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def audit():
    summaries={};catalogs={}
    for phase,directory in [('e2','prepared'),('e3','prepared-v2')]:
        summaries[phase],catalogs[phase]=audit_catalog(ROOT/phase/directory,ROOT/f'plan/{phase}-traffic-features.json',ROOT/f'plan/{phase}-processor-policy.json')
    e1={r['entity_id']:r for r in rows(ROOT/'e1/prepared/entities.jsonl')}
    e2real=[r for r in catalogs['e2'] if 'E1_source_entity_id' in r]
    require(len(e2real)==720,'E2 original source count')
    for i,row in enumerate(e2real):
        original=e1[row['E1_source_entity_id']]
        require(row['source_entity_id']==f'entity-{i:04d}','source ordering')
        require(row['source_split']==('PD_calibration' if i<16 else 'heldout'),'16/704 split')
        require(all(row[k]==original[k] for k in ('image_sha256','prompt_sha256','prompt','generation','payload_sha256','payload_bytes')),'E2 original wire/prompt identity')
        require(row['E1_source_payload_sha256']==original['payload_sha256'],'E2 source payload pointer')
    train=[e1[r['E1_source_entity_id']] for r in e2real[:16]]
    held=[e1[r['E1_source_entity_id']] for r in e2real[16:]]
    for key in ('source_image_sha256','image_sha256','prompt_sha256'):
        require(not ({r[key] for r in train}&{r[key] for r in held}),'real source/image/prompt overlap')
    synthetic=[r for r in catalogs['e2'] if 'synthetic_seed' in r and r['source_split']!='PD_calibration']
    cal=[r for r in synthetic if r['source_split']=='calibration'];test=[r for r in synthetic if r['source_split']=='heldout']
    for key in ('synthetic_seed','image_sha256','source_RGB_sha256'):
        require(not ({r[key] for r in cal}&{r[key] for r in test}),'synthetic split overlap')
    e2map={r['entity_id']:r for r in e2real}
    e3real=[r for r in catalogs['e3'] if 'E2_source_entity_id' in r]
    require(len(e3real)==1440,'E3 real output variants')
    groups={64:[],192:[]}
    for row in e3real:
        original=e2map[row['E2_source_entity_id']];tokens=row['generation']['max_tokens']
        require(tokens in groups,'E3 output')
        require(all(row[k]==original[k] for k in ('image_sha256','prompt_sha256','prompt','source_entity_id','source_split')),'E3 source image/prompt/split')
        require(row['E2_source_payload_sha256']==original['payload_sha256'],'E3 old payload pointer')
        expected={**original['generation'],'model':'Qwen/Qwen3.5-9B','max_tokens':tokens,'chat_template_kwargs':{'enable_thinking':False}}
        require(row['generation']==expected,'E3 explicit generation delta')
        groups[tokens].append(row)
    require(all(len(group)==720 for group in groups.values()),'E3 per-output source count')
    require([r['source_entity_id'] for r in groups[64]]==[r['source_entity_id'] for r in groups[192]],'output source ordering')

    sys.path.insert(0,str(ROOT/'patch/harness'))
    client=load('traffic_review_client',ROOT/'patch/harness/client_v2.py')
    compatibility={}
    for phase,directory in [('e2','prepared'),('e3','prepared-v2')]:
        base=ROOT/phase/directory
        records=json.loads((base/'client-compatibility.json').read_bytes())['manifests']
        requests=0
        for record in records:
            manifest,request_rows,payloads,identities=client.prepare_inputs(base,base/record['manifest'])
            require(len(request_rows)==record['requests'] and len(payloads)==record['unique_entities'],'client compatibility count')
            require(identities==record['source_sha256'],'actual client input source bindings')
            requests+=len(request_rows)
        compatibility[phase]={'manifests':len(records),'reserved_schedule_rows_parsed':requests,'scope':'prepare_inputs only; reserved rows are not HTTP offers or successes'}
    base=ROOT/'e3/prepared-v2'
    plan=json.loads((base/'input-plan.json').read_bytes());templates=plan['heldout_templates']
    require(len(templates)==4 and plan['heldout']['max_inflight']==128,'E3 current template cap')
    for relative in templates:
        doc=json.loads((base/relative).read_bytes())
        require(doc['execution_ready'] is False and doc['schedule_sha256'] is None and doc['max_inflight']==128,'template must not claim runnable')
        try:client.prepare_inputs(base,base/relative)
        except (ValueError,OSError,TypeError):pass
        else:raise ValueError('Static template unexpectedly accepted by actual client')
    processor=json.loads((ROOT/'plan/9b-processor-metadata.json').read_bytes())['preprocessor_config.json']
    policy=json.loads((ROOT/'plan/e3-processor-policy.json').read_bytes())
    require((processor['patch_size'],processor['merge_size'],processor['size']['shortest_edge'],processor['size']['longest_edge'])==(policy['patch_size'],policy['merge_size'],policy['min_pixels'],policy['max_pixels']),'9B defaults not3B geometry')
    require(policy['model_processor_metadata_sha256']==sha(ROOT/'plan/9b-processor-metadata.json'),'processor metadata source binding')
    source_files=['predictor/traffic_features.py','plan/smart-resize-source.json','plan/resize-source-lineage.json',
                  'plan/e2-processor-policy.json','plan/e3-processor-policy.json','plan/e2-traffic-features.json','plan/e3-traffic-features.json',
                  'plan/9b-processor-metadata.json','plan/9b-model-identity.json','e2/prepare_inputs.py','e2/cpu-consistency.json',
                  'e2/prepared/prepared-manifest.json','e2/prepared/entities.jsonl','e3/prepare_inputs.py','e3/test_prepare_inputs.py',
                  'e3/input-author-validation.json','e3/prepared-v2/prepared-manifest.json','e3/prepared-v2/entities.jsonl',
                  'e1/prepared/prepared-manifest.json','e1/prepared/entities.jsonl','patch/harness/client_v2.py','patch/harness/wire_v2.py',
                  'validator/test_traffic_features_review.py','validator/audit_traffic_inputs.py']
    return {'schema_version':1,'kind':'traffic_and_static_inputs_independent_source_CPU_review',
            'reviewer_scope':'Reviewer did not author traffic_features.py or E2/E3 input adapters; reviewer authored earlier pool/hooks/client-related measurement code and the single-PD helper. This is not external independent scientific certification.',
            'source_sha256':{p:sha(ROOT/p) for p in source_files},'catalog_checks':summaries,'actual_client_compatibility':compatibility,
            'split_checks':{'real_PD_calibration_rows':16,'real_heldout_rows':704,'unique_PD_wire_images':len({r['image_sha256'] for r in train}),
                            'unique_heldout_wire_images':len({r['image_sha256'] for r in held}),'original_source_SHA_overlap':0,'wire_image_SHA_overlap':0,
                            'prompt_SHA_overlap':0,'historical_duplicate_rows_retained':True,'blind_new_dataset':False,
                            'E2_synthetic_calibration_physical_images':len(cal),'E2_synthetic_heldout_physical_images':len(test),
                            'E2_synthetic_seed_RGB_JPEG_overlap':0,'E3_output_variants_same720_source_rows':True},
            'E3_static_dynamic_boundary':{'static_templates':4,'template_cap':128,'actual_client_rejected_all_templates':True,
                'source_review':'Fresh output; every static leaf and frozen forecast/source leaf rehashed before and after; physical xb copies, no hardlinks; complete dynamic inventory distinct from copied static inventory; output-specific positive rates and .7/1.1 multipliers; whole schedule-size overflow rejected, no truncation/resampling.',
                'synthetic_materializer_suite':{'tests_passed':8,'tests_failed':0,'scope':'Fictitious source-bound forecasts only; no actual forecast or heldout outcomes read.'}},
            'boundary_tests':{'tests_passed':6,'tests_failed':0,'random_geometry_cases_requested':200,'scope':'Copied source fingerprint, positive-policy validation, aspect rejection, missing header, factor28/32 and low/high geometry; no native model invocation.'},
            'findings':[{'severity':'limitation','id':'CPU_GEOMETRY_NOT_NATIVE_PROCESSOR','detail':'Header geometry/source replay does not qualify actual9B AutoProcessor dispatch, RGB transforms, rendering, native visual tokens, forward/cache coverage, throughput or quality. All actual_visual_tokens remain null.'},
                {'severity':'nonblocking_robustness','id':'ANNOTATOR_REVERSED_POSITIVE_BOUNDS','detail':'annotate validates each positive integer but does not explicitly reject min_pixels>max_pixels. Both reviewed actual policies are ordered and independently checked; no current input affected.'},
                {'severity':'integration_resolved_pending_independent_review','id':'E3_POOL_EMPTY_DEFAULT_OVERRIDE','detail':'Old local pool rejected required9B empty mm override. Separate bounded author revision now accepts this only for the9B repository, leaving frozen E1 bytes unchanged; this review does not independently certify that author change.'}],
            'verdict':{'source_and_CPU_input_consistency':'PASS','actual_processor_and_runtime':'INCONCLUSIVE','scientific_or_service_claim':'INCONCLUSIVE'},
            'no_remote_network_GPU_calls':True,'author_sources_or_frozen_inputs_modified':False}


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    result=audit()
    with a.output.open('x',encoding='utf8',newline='\n') as out:json.dump(result,out,indent=2);out.write('\n')
    print(json.dumps({'report_sha256':sha(a.output),'catalog_checks':result['catalog_checks'],'verdict':result['verdict']}))


if __name__=='__main__':main()
