"""Independent arithmetic/provenance replay; no estimator refit or win gate."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('results','predictors','protocol','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists(): raise ValueError('Refuse to replace a prior replay')
    result,predictors,protocol=(json.loads(path.read_text()) for path in (args.results,args.predictors,args.protocol))
    assert result['predictor_sha256']==sha(args.predictors)
    assert result['protocol_sha256']==predictors['protocol_sha256']==sha(args.protocol)
    train={row['visual_tokens'] for row in predictors['training']}
    assert not train.intersection(row['visual_tokens'] for row in result['rows'])
    train_hashes={value for row in predictors['training'] for value in row['image_hashes']}
    test_hashes=[value for row in result['rows'] for value in row['image_hashes']]
    assert not train_hashes.intersection(test_hashes)
    assert len(set(test_hashes))==len(test_hashes)
    grouped=defaultdict(lambda:defaultdict(list))
    for row in result['rows']:
        assert row['predictions']==predictors['predictions'][str(row['visual_tokens'])]
        assert math.isclose(row['observed_e_rps'],row['central_completions']/row['central_seconds'],rel_tol=1e-12)
        grouped[row['group']][row['visual_tokens']].append(row)
    recomputed={}; per_anchor=[]
    for group,anchors in grouped.items():
        complete=[]
        for tokens,rows in sorted(anchors.items()):
            assert len({row['repeat'] for row in rows})==len(rows)
            qualified=len(rows)==len(protocol['config']['heldout_seed_bases']) and all(row['eligible'] for row in rows)
            observed=fmean(row['observed_e_rps'] for row in rows)
            estimates=predictors['predictions'][str(tokens)]['rate_rps']
            record={'group':group,'visual_tokens':tokens,'repeat_count':len(rows),'all_eligible':qualified,
                    'repeat_observed_e_rps':[row['observed_e_rps'] for row in sorted(rows,key=lambda r:r['repeat'])],
                    'mean_observed_e_rps':observed,'frozen_predicted_e_rps':estimates,
                    'absolute_percentage_error':{method:100*abs(value-observed)/observed if value is not None else None for method,value in estimates.items()}}
            per_anchor.append(record)
            if qualified: complete.append(record)
        metrics={}
        for method in predictors['predictions'][str(next(iter(anchors)))]['rate_rps']:
            estimates=[row['frozen_predicted_e_rps'][method] for row in complete]
            if not complete or any(value is None for value in estimates): continue
            errors=[value-row['mean_observed_e_rps'] for value,row in zip(estimates,complete)]
            metrics[method]={'mae_rps':fmean(abs(value) for value in errors),
                             'mape_pct':100*fmean(abs(value)/row['mean_observed_e_rps'] for value,row in zip(errors,complete)),
                             'rmse_rps':math.sqrt(fmean(value*value for value in errors)), 'bias_rps':fmean(errors)}
            for key,value in metrics[method].items():
                assert math.isclose(value,result['summary'][group]['metrics'][method][key],rel_tol=1e-11,abs_tol=1e-12)
        assert len(complete)==result['summary'][group]['qualified_anchor_count']
        recomputed[group]={'qualified_anchor_count':len(complete),'metrics':metrics}
    max_x_delta=max(abs(row['rate_rps']['components']-row['rate_rps']['frozen_X_only']) for row in predictors['predictions'].values())
    report={'created_utc':datetime.now(timezone.utc).isoformat(),'audit_kind':'independent_arithmetic_and_provenance_replay',
            'reviewer_relation':'Root agent did not author the P0 estimator/capture implementation; this replay uses the standard library and never refits estimators.',
            'script_sha256':sha(Path(__file__)),'source_sha256':{'results':sha(args.results),'predictors':sha(args.predictors),'protocol':sha(args.protocol)},
            'all_recorded_rows':len(result['rows']),'all_rows_eligible':all(row['eligible'] for row in result['rows']),
            'training_heldout_anchor_overlap':0,'training_heldout_generated_JPEG_overlap':0,
            'heldout_duplicate_generated_JPEGs':0,'heldout_generated_JPEG_count':len(test_hashes),
            'all_frozen_row_predictions_match':True,'all_completion_rate_arithmetic_matches':True,
            'all_reported_summary_arithmetic_matches':True,'max_full_vs_X_only_predicted_rate_difference':max_x_delta,
            'per_anchor':per_anchor,'recomputed_summary':recomputed,'campaign_verdict':'INCONCLUSIVE',
            'limits':['Three distinct anchors per regime, two repeats per anchor, one qualified model/runtime/resource setting.',
                      'Mean errors are descriptive point estimates; no new superiority threshold or post-result estimator choice is introduced.',
                      'P0 instrumented capacity calibration is separate from unprofiled P1 serving and from semantic answer quality.',
                      'The component model and its frozen X-only curve coincide on these held-out predictions.']}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'arithmetic_replay':'matched','heldout_rows':len(result['rows']),'all_eligible':report['all_rows_eligible'],
                      'component_MAPE':{k:v['metrics']['components']['mape_pct'] for k,v in recomputed.items()},
                      'direct_saturation_MAPE':{k:v['metrics']['direct_saturation']['mape_pct'] for k,v in recomputed.items()},
                      'full_X_prediction_delta':max_x_delta}))
if __name__=='__main__': main()
