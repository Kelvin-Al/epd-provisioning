"""Independent arithmetic replay of already audited seed-pair effects; no refit."""
import argparse,hashlib,json,math,statistics
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--summary',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if args.output.exists(): raise FileExistsError(args.output)
data=json.loads(args.summary.read_bytes())
pairs=[p for p in data['pairs'] if p['complete_identity_matched_pair']]
assert len(pairs)==data['complete_identity_matched_pair_count']
recomputed={}
def match(a,b):
    if a is None or b is None: assert a is b
    else: assert math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)
for metric,aggregate in data['paired_aggregates'].items():
    effects=[p['effects'][metric] for p in pairs if metric in p.get('effects',{})]
    for effect in effects:
        a,b=effect['reference'],effect['comparison']
        if a is not None and b is not None:
            match(b-a,effect['comparison_minus_reference'])
            match(b/a if a!=0 else None,effect['comparison_over_reference'])
    reference=[e['reference'] for e in effects if e['reference'] is not None and e['comparison'] is not None]
    comparison=[e['comparison'] for e in effects if e['reference'] is not None and e['comparison'] is not None]
    deltas=[b-a for a,b in zip(reference,comparison)]
    ratios=[b/a for a,b in zip(reference,comparison) if a!=0]
    result={}
    for name,values in [('reference',reference),('comparison',comparison),('paired_delta',deltas),('paired_ratio',ratios)]:
        stats={'n':len(values),'mean':statistics.fmean(values) if values else None,
               'median':statistics.median(values) if values else None,
               'minimum':min(values) if values else None,'maximum':max(values) if values else None}
        for key,value in stats.items(): match(value,aggregate[name][key])
        result[name]=stats
    positive=sum(x>0 for x in deltas); negative=sum(x<0 for x in deltas)
    n=positive+negative
    p=min(1.0,2*sum(math.comb(n,i) for i in range(min(positive,negative)+1))/2**n) if deltas else None
    recorded=aggregate['sign_test']
    for key,value in [('positive',positive),('negative',negative),('nonzero_pairs',n),('p_value',p)]:
        match(value,recorded[key])
    result['sign_test']={'positive':positive,'negative':negative,'nonzero_pairs':n,'p_value':p}
    recomputed[metric]=result
report={'check':'independent_pair_aggregate_arithmetic_replay',
        'source_summary_sha256':hashlib.sha256(args.summary.read_bytes()).hexdigest(),
        'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'complete_pair_count':len(pairs),'metric_count':len(recomputed),'all_arithmetic_matches':True,
        'recomputed':recomputed,'campaign_verdict':'INCONCLUSIVE',
        'limits':['Reads already audited per-pair effects, not raw request events; the separate SSE and provenance audits remain required.',
                  'Floating-point equality uses numerical roundoff tolerance only; it is not a scientific victory threshold.',
                  'Sign-test values retain the original unadjusted descriptive interpretation and independent-sign assumption; no new acceptance cutoff is introduced.']}
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_bytes((json.dumps(report,indent=2)+'\n').encode())
print(json.dumps({'complete_pairs':len(pairs),'metrics_replayed':len(recomputed),'all_arithmetic_matches':True}))
