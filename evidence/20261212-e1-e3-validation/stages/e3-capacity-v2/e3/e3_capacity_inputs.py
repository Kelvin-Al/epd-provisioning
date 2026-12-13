"""E3 v2 input contract. The old C128 templates are archival, never dispatched."""
import argparse
import json
import shutil
from pathlib import Path
from prepare_inputs import (verify_inventory, sha, write_json, require, forecast_contract,
                            inventory, encoded, poisson_offsets, sequence, manifest_document,
                            fresh_output, client_compatibility, CLIENT_SHA, WIRE_SHA)

LAYOUTS = {f"{i}e{4-i}pd": {"encoders": i, "pd": 4-i} for i in (1, 2, 3)}
ORDERS = {"R1": list(LAYOUTS), "R2": list(reversed(LAYOUTS))}
OUTPUTS = [64, 192]
PHASES = ["capacity", "slo"]


def waves(order, layout):
    outputs = OUTPUTS if (order == 'R1') == (layout != '2e2pd') else OUTPUTS[::-1]
    modes = PHASES if order == "R1" else PHASES[::-1]
    for tok in outputs:
        for i, mode in enumerate(modes):
            name = f"o{tok}-{mode}"
            yield dict(id=name, workload_id=f"ColdMMMU_o{tok}", output_tokens=tok,
                       load=mode, warm_count=16, warm_timeout_seconds=120,
                       warm_manifest=f"pd_calibration/o{tok}/seeds/manifest.json" if not i else None,
                       service_manifest=f"v2/{order}/{layout}/{name}/manifest.json")


def build(code, root):
    code, root = Path(code).resolve(), Path(root).resolve()
    static = code / "e3/prepared"
    output = root / "runtime_inputs"
    forecast = root / "forecast.json"
    frozen = json.loads((root / 'forecast-frozen.json').read_bytes())
    require(not (root/'E3/heldout').exists(),'no prior heldout deployment')
    require(frozen['forecast_sha256']==sha(forecast)
            and frozen['heldout_deployments_started']==0, 'forecast binding')
    fresh_output(output, static, forecast)
    client, wire = [code / 'patch/harness' / (name+'.py') for name in ('client_v2','wire_v2')]
    require(sha(client)==CLIENT_SHA and sha(wire)==WIRE_SHA,'client identity')
    pin = sha(static/'prepared-manifest.json')
    verify_inventory(static, pin)
    document = json.loads(forecast.read_bytes())
    rates, _ = forecast_contract(document, pin, root)
    entities = {x['entity_id']:x for x in map(json.loads,(static/'entities.jsonl').read_bytes().splitlines())}
    shutil.copytree(static, output)
    token_hash = sha(output/'entities.jsonl')
    plan = dict(schema_version=1, pd_max_num_seqs=128, orders=list(ORDERS), layouts=LAYOUTS, outputs=OUTPUTS,
                duration_s=120, primary_seconds=[30,120], combined_drain_s=180,
                SLO={'ttft_ms':2000,'tpot_ms':50,'scope':'Descriptive reference; no prediction/gain/equivalence gate is implied.'}, cells=[], forecast_sha256=sha(forecast),
                overload='backlogged closed loop per PD, finite clients',
                slo_scope='fixed 70 percent arrival rate, measured not promised',
                scientific_verdict='INCONCLUSIVE')
    records=[]
    for ri,(order, layouts) in enumerate(ORDERS.items()):
        for layout in layouts:
            dep=f"E3/heldout/{order}/{layout}"
            for w in waves(order,layout):
                tok, mode, label = w["output_tokens"],w['load'],w['id']
                seed = 612130500 + 1000*ri + tok
                rate = rates[tok]*.7 if mode=='slo' else None
                offsets = poisson_offsets(rate,seed) if rate is not None else [0]*16384
                require(len(offsets)>0,'empty schedule')
                clients = len(offsets) if rate is not None else LAYOUTS[layout]['pd']*256+64
                policy = 'absolute_open_loop' if rate is not None else 'closed_loop'
                order_ids = sequence([f"e3-Cold-o{tok}-{i:04d}" for i in range(16,720)],612130806+ri,len(offsets))
                target=output/w['service_manifest']
                target.parent.mkdir(parents=True,exist_ok=False)
                schedule = target.parent/'schedule.jsonl'
                with schedule.open('xb') as stream:
                    for i,(offset,key) in enumerate(zip(offsets,order_ids)):
                        require(entities[key]['source_split']=='heldout','source split')
                        stream.write(encoded(dict(index=i,request_id=f"sel4-v2-{order}-{label}-{i:06d}",
                                 entity_id=key,offset_ns=offset,payload_sha256=entities[key]['payload_sha256']))+b'\n')
                mf=manifest_document(token_hash,w['workload_id'],mode,schedule.relative_to(output).as_posix(),
                                      sha(schedule),policy,120,(30,120),clients,order,180)
                mf.update(output_tokens=tok,base_rate=rates[tok],rate_factor=.7 if rate else None,
                          offered_rate_rps=rate,forecast_sha256=frozen['forecast_sha256'],
                          static_prepared_manifest_sha256=pin,execution_ready=True)
                write_json(target,mf)
                plan['cells'].append(dict(order=order,layout=layout,output_tokens=tok,mode=mode,
                                         deployment_relative=dep,run_relative=dep+'/'+label+'/service',
                                         manifest_relative=w['service_manifest'],input_root_relative="runtime_inputs",
                                         expected_max_inflight=clients))
                records.append(dict(path=w['service_manifest'],request_count=len(offsets),sha256=sha(target),
                                    schedule_sha256=sha(schedule),arrival_seed=seed if rate else None,entity_order_seed=612130806+ri))
    write_json(output/'evaluation-plan.json',plan)
    checked=client_compatibility(client,wire,output,records)
    write_json(output/'materialization.json',dict(protocol='E3-v2',manifests=records,checked=checked,
              forecast_sha256=sha(forecast),reserved_bank=16384,prior_templates_superseded=True))
    require(sha(forecast)==frozen['forecast_sha256'],'forecast changed during input generation')
    verify_inventory(static,pin)
    write_json(output/'runtime-inputs-manifest.json',dict(schema_version=2,forecast_sha256=sha(forecast),
          static_prepared_manifest_sha256=pin,files=inventory(output,'runtime-inputs-manifest.json')))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--code',type=Path,required=True)
    parser.add_argument('--root',type=Path,required=True)
    args=parser.parse_args()
    build(args.code,args.root)

