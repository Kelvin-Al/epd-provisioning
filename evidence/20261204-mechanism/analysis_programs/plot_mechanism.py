"""Source-bound mechanism figure; no fitting, rankings or new acceptance gate."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
from statistics import fmean

EXPECTED_B = "b23c4a3fee79eaf259c765adb1f78e0a0c77271f30de2e98edb78fb70ce5b44b"
CASES = ("N1", "N4", "P1", "P4", "X1", "X4")
SEEDS = (9120401, 9120402)
RESOURCES = ("media_pool", "processor_slot", "worker_slot", "gpu")


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load(path):return json.loads(Path(path).read_bytes())
def finite(value):return type(value) in (int,float) and math.isfinite(value)


def owned_path(root,relative):
    if not isinstance(relative,str) or "\\" in relative or ":" in relative:raise ValueError("Unsafe relative artifact path")
    path=Path(relative)
    if path.is_absolute() or ".." in path.parts:raise ValueError("Unsafe relative artifact path")
    target=(Path(root)/path).resolve()
    if not target.is_relative_to(Path(root).resolve()):raise ValueError("Artifact escapes its declared root")
    return target


def equal(a,b):
    return a==b if a is None or b is None else finite(a) and finite(b) and math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)


def build_data(comparison_path,index_path,arm_root,freeze_b_path,validation_root=None,expected_b=EXPECTED_B):
    comparison_path,index_path,arm_root,freeze_b_path=map(Path,(comparison_path,index_path,arm_root,freeze_b_path))
    if sha(freeze_b_path)!=expected_b:raise ValueError("Frozen B identity differs")
    comparison,index,frozen=load(comparison_path),load(index_path),load(freeze_b_path)
    if comparison.get('schema_version')!=2 or comparison.get('kind')!='semantics_separated_fixed_prediction_comparison':
        raise ValueError('Requires semantics-qualified comparison-v2')
    cited={row.get('sha256') for row in comparison.get('input_files',[])}
    if sha(index_path) not in cited or expected_b not in cited:raise ValueError('Comparison/index/frozenB source binding differs')
    compared={};reports={};identities=[];raw_checks=[]
    planned={(cell[0],int(cell[1:]),seed) for cell in CASES for seed in SEEDS}
    for row in comparison['arms']:
        key=(row['placement'],row['pool_workers'],row['seed'])
        if key not in planned or key in compared:raise ValueError('Unknown or duplicate comparison slot')
        compared[key]=row
    for entry in index['arms']:
        path=owned_path(arm_root,entry['file']);identity=sha(path)
        if identity!=entry['sha256'] or identity not in cited:raise ValueError('Arm report/index/comparison identity differs')
        report=load(path);key=(report['placement'],report['pool_workers'],report['seed'])
        if report.get('schema_version')!=2:raise ValueError('Requires readiness-conserving qualification v2')
        if key not in planned or key in reports:raise ValueError('Unknown or duplicate indexed report')
        reports[key]=report;identities.append({'file':entry['file'],'sha256':identity})
        other=compared.get(key)
        if other is None or other.get('status')=='not_run':raise ValueError('Indexed actual arm missing from comparison')
        qualification=report['qualification'];capability=report.get('capabilities',{})
        if other.get('eligible') and not (qualification.get('capture_complete') is True and qualification.get('consistency_audit_verdict')=='PASS'
            and all(capability.get(name) is True for name in ('service_readiness_conservation_checked','service_readiness_conservation_complete','current_capture_consistency_binding_checked','current_capture_consistency_binding_complete'))):
            raise ValueError('Comparison labels an unsupported arm eligible')
        if report.get('phase')!='service' or report['observed']['full']['interval_s']!=[0,300] or report['observed']['primary']['interval_s']!=[60,240]:
            raise ValueError('Natural/other study windows cannot be mixed into main12')
        checks=((other.get('isolated_e_ingress_to_ready_ms'),report['isolated'].get('native_output_ready_mean_ms')),
                (other.get('primary_completion_rps'),report['observed']['primary'].get('e_ready_completion_rps')),
                (other.get('primary_sse_completion_rps'),report['observed']['primary'].get('sse_success_completion_rps')))
        if not all(equal(a,b) for a,b in checks):raise ValueError('Comparison metric differs from its bound report')
        if validation_root:
            deployment=owned_path(validation_root,f'{key[2]}-{key[0]}{key[1]}')
            external=set(report.get('external_source_labels_without_deployment_relative_path',[]))
            for label,value in report['source_sha256'].items():
                if label in external:
                    raw_checks.append({'cell':report['cell'],'seed':key[2],'label':label,'checked':False,'reason':'External audit remains bound by report SHA, not re-read under deployment.'})
                else:
                    actual=owned_path(deployment,label)
                    if sha(actual)!=value:raise ValueError('Raw source differs from its audited report')
                    raw_checks.append({'cell':report['cell'],'seed':key[2],'label':label,'sha256':value,'checked':True})
    if any(row.get('eligible') is True and key not in reports for key,row in compared.items()):
        raise ValueError('Eligible comparison slot has no SHA-bound indexed report')
    b_rows={row['case_id']:row for row in frozen['predictions']}
    heat=[];bounds={};equivalence=[]
    for cell in CASES:
        source=b_rows[cell];method=source['methods']['components'];classic=source['methods']['trace_operational_same_basis']
        vector=method['normalized_resource_ms'];values=[vector[name] for name in RESOURCES]
        if not all(finite(value) and value>=0 for value in values):raise ValueError('Frozen resource matrix is incomplete')
        bound=method['rate_bound_rps'];difference=abs(bound-classic['rate_bound_rps'])
        if vector!=classic['normalized_resource_ms'] or difference!=0:raise ValueError('Frozen same-basis equivalence differs')
        if not equal(bound,1000/max(values)):raise ValueError('Frozen demand/bound arithmetic differs')
        equivalence.append(difference);bounds[cell]=bound
        heat.append({'cell':cell,'normalized_resource_ms':{name:vector[name] for name in RESOURCES},
                     'marked_max_resources':[name for name in RESOURCES if vector[name]==max(values)],'bound_rps':bound})
    slots=[]
    for cell in CASES:
        for seed in SEEDS:
            key=(cell[0],int(cell[1:]),seed);row=compared.get(key,{})
            for method_name in ('components','trace_operational_same_basis'):
                if row:
                    value=row['methods']['B'][method_name]['frozen_value_rps']
                    if not equal(value,b_rows[cell]['methods'][method_name]['rate_bound_rps']):raise ValueError('Comparison changed frozen B numeric values')
            slots.append({'cell':cell,'placement':cell[0],'pool_workers':int(cell[1:]),'seed':seed,
                'status':row.get('status','not_run'),'qualified':row.get('eligible') is True,
                'isolated_encoder_ready_mean_ms':row.get('isolated_e_ingress_to_ready_ms'),
                'primary_encoder_ready_rps':row.get('primary_completion_rps'),'primary_SSE_success_rps':row.get('primary_sse_completion_rps'),
                'qualification':row.get('qualification'),'frozen_B_necessary_bound_rps':bounds[cell]})
    groups=[]
    for cell in CASES:
        group={'cell':cell,'planned_seed_slots':2}
        for name in ('isolated_encoder_ready_mean_ms','primary_encoder_ready_rps','primary_SSE_success_rps'):
            values=[row[name] for row in slots if row['cell']==cell and row['qualified'] and finite(row[name])]
            group[name]={'n':len(values),'mean':fmean(values) if values else None,'minimum':min(values) if values else None,'maximum':max(values) if values else None,
                         'interval_kind':'observed deployment/seed min-max; not a confidence interval'}
        groups.append(group)
    return {'schema_version':1,'kind':'main12_mechanism_figure_data','planned_slots':12,'indexed_actual_slots':len(reports),
        'qualified_slots':sum(row['qualified'] for row in slots),'missing_or_unqualified_slots':sum(not row['qualified'] for row in slots),
        'case_order':list(CASES),'seeds':list(SEEDS),'slots':slots,'group_summaries':groups,'resource_columns':list(RESOURCES),'frozen_B_resource_matrix':heat,
        'same_basis_classic_max_absolute_difference_rps':max(equivalence),'displayed_bound_method':'Frozen B components; same-basis classic trace is equivalent',
        'inputs':{'comparison':{'file':comparison_path.name,'sha256':sha(comparison_path)},'arms_index':{'file':index_path.name,'sha256':sha(index_path)},
                  'frozen_B':{'file':freeze_b_path.name,'sha256':expected_b},'arm_reports':identities},'raw_source_identity_checks':raw_checks,
        'raw_sources_rechecked_by_this_program':validation_root is not None,
        'interpretation':'Conditional modeled necessary bounds, finite-window observations and isolated means are distinct. No fit, threshold, method ranking or missing-slot imputation.'}


def caption(data):
    return (f"Controlled mechanism experiment ({data['qualified_slots']}/12 qualified deployment/seed slots shown; two planned seeds per cell). "
        "N has no auxiliary work; P and X run the same frozen real JPEG-decode/RGB-digest work in the native media pool or synchronous logical E worker, respectively. "
        "All use synthetic RGB JPEG model inputs, 1E+3PD, closed-loop concurrency32 and output8. "
        "(a) Each dot is one seed's mean isolated encoder ingress-to-native-output-ready latency; bars show observed seed min-max, not confidence intervals. "
        "(b) Native encoder-ready and independent SSE successful completion rates use the fixed [60,240) 180-second primary interval of 300-second runs. "
        "The horizontal marker is the frozen B modeled necessary resource bound, conditional on demand transfer and the declared graph; it is not an attainable-throughput point forecast or an accuracy ranking. "
        "(c) Frozen B normalized resource demands (mean milliseconds divided by declared capacity); asterisks/outlines mark row maxima. GPU demand is nested inside worker X and is not stacked or added again. "
        f"The same-information classic trace bound is equivalent (maximum absolute difference {data['same_basis_classic_max_absolute_difference_rps']:.6g} rps). "
        "Grey regions and n labels preserve missing/unqualified slots without imputing zero. All conditions share observers; observer-off overhead is unknown. "
        "These data do not establish answer quality, production gain, stationary capacity or an SLO guarantee.\n")


def render(data,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    import numpy as np
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.titlesize':10,'axes.labelsize':9,
        'pdf.fonttype':42,'svg.fonttype':'none','svg.hashsalt':data['inputs']['comparison']['sha256']})
    fig,axes=plt.subplots(1,3,figsize=(14.8,4.8),gridspec_kw={'width_ratios':[1,1.12,1.23]})
    blue,orange,grey='#0072B2','#D55E00','#ECECEC'
    x=np.arange(6);summaries={row['cell']:row for row in data['group_summaries']}
    for panel,field in ((axes[0],'isolated_encoder_ready_mean_ms'),(axes[1],'primary_encoder_ready_rps')):
        for i,cell in enumerate(CASES):
            n=summaries[cell][field]['n']
            if n==0:panel.axvspan(i-.46,i+.46,color=grey,zorder=0)
            panel.text(i,.97,f'n={n}/2',ha='center',va='top',fontsize=7,color='#555555',transform=panel.get_xaxis_transform())
        panel.set_xticks(x,[f'{cell[0]}\nm={cell[1:]}' for cell in CASES]);panel.set_xlim(-.55,5.55);panel.set_ylim(bottom=0)
        panel.spines[['top','right']].set_visible(False);panel.grid(axis='y',color='#DADADA',linewidth=.5,zorder=0)
    for i,cell in enumerate(CASES):
        group=summaries[cell]['isolated_encoder_ready_mean_ms']
        if group['n']:
            axes[0].plot([i,i],[group['minimum'],group['maximum']],color=blue,linewidth=1.2,zorder=2)
            axes[0].plot([i-.10,i+.10],[group['mean']]*2,color=blue,linewidth=1,zorder=2)
        for seed_index,seed in enumerate(SEEDS):
            slot=next(row for row in data['slots'] if row['cell']==cell and row['seed']==seed)
            if slot['qualified'] and finite(slot['isolated_encoder_ready_mean_ms']):
                axes[0].scatter(i+(-.075 if seed_index==0 else .075),slot['isolated_encoder_ready_mean_ms'],s=24,color=blue,edgecolor='white',linewidth=.45,zorder=3)
        for field,offset,color,marker in [('primary_encoder_ready_rps',-.13,blue,'o'),('primary_SSE_success_rps',.13,orange,'s')]:
            summary=summaries[cell][field]
            if summary['n']:axes[1].plot([i+offset]*2,[summary['minimum'],summary['maximum']],color=color,linewidth=1.1,zorder=2)
            for seed_index,seed in enumerate(SEEDS):
                slot=next(row for row in data['slots'] if row['cell']==cell and row['seed']==seed)
                if slot['qualified'] and finite(slot[field]):
                    axes[1].scatter(i+offset+(-.035 if seed_index==0 else .035),slot[field],s=23,color=color,marker=marker,edgecolor='white',linewidth=.4,zorder=3)
        bound=next(row['bound_rps'] for row in data['frozen_B_resource_matrix'] if row['cell']==cell)
        axes[1].plot([i-.29,i+.29],[bound,bound],color='black',linewidth=1.5,zorder=2)
    a_values=[row['isolated_encoder_ready_mean_ms'] for row in data['slots'] if row['qualified'] and finite(row['isolated_encoder_ready_mean_ms'])]
    b_values=[row[field] for row in data['slots'] for field in ('primary_encoder_ready_rps','primary_SSE_success_rps') if row['qualified'] and finite(row[field])]
    b_values.extend(row['bound_rps'] for row in data['frozen_B_resource_matrix'])
    axes[0].set_ylim(0,max(a_values,default=1)*1.19);axes[1].set_ylim(0,max(b_values,default=1)*1.19)
    axes[0].set_title('(a) Isolated encoder readiness',loc='left');axes[0].set_ylabel('Mean ingress to native-ready (ms)')
    axes[1].set_title('(b) Primary finite-window rates',loc='left');axes[1].set_ylabel('Completions / second')
    axes[1].legend(handles=[Line2D([],[],color=blue,marker='o',linestyle='none',label='E-ready'),Line2D([],[],color=orange,marker='s',linestyle='none',label='SSE'),Line2D([],[],color='black',linewidth=1.5,label='B necessary bound')],
                   loc='lower left',bbox_to_anchor=(0,1.095),ncol=3,fontsize=7,frameon=False,columnspacing=.8,handlelength=1.2)
    matrix=np.array([[row['normalized_resource_ms'][name] for name in RESOURCES] for row in data['frozen_B_resource_matrix']])
    image=axes[2].imshow(matrix,cmap='cividis',vmin=0,vmax=matrix.max(),aspect='auto')
    axes[2].set_title('(c) Frozen B normalized demand',loc='left',pad=11)
    axes[2].set_xticks(range(4),['Media / m','Processor','Worker X','GPU G']);axes[2].set_yticks(range(6),CASES)
    for row in range(6):
        maxima=data['frozen_B_resource_matrix'][row]['marked_max_resources']
        for col,name in enumerate(RESOURCES):
            maximum=name in maxima
            axes[2].text(col,row,f'{matrix[row,col]:.1f}'+('*' if maximum else ''),ha='center',va='center',fontsize=8,
                color='black' if matrix[row,col]/matrix.max()>.55 else 'white')
            if maximum:axes[2].add_patch(Rectangle((col-.48,row-.48),.96,.96,fill=False,edgecolor='black',linewidth=1.2))
    fig.colorbar(image,ax=axes[2],fraction=.047,pad=.035,label='Demand / capacity (ms)')
    footer=(f"{data['qualified_slots']}/12 qualified slots; grey = missing/unqualified. Dots: seed means; min–max is not CI.  "
            "m = native media-pool workers. GPU is nested in X.\n"
            "B marker = conditional necessary bound = same-basis classic trace; no point-accuracy ranking. Shared observers; observer-off overhead unknown.")
    fig.text(.055,.025,footer,fontsize=8,color='#333333',va='bottom')
    fig.subplots_adjust(left=.058,right=.98,top=.84,bottom=.20,wspace=.34)
    for extension in ('png','pdf','svg'):
        metadata={'Creator':'Source-bound mechanism plotting program'}
        if extension=='pdf':metadata.update(CreationDate=None,ModDate=None)
        elif extension=='svg':metadata.update(Date=None)
        fig.savefig(output/f'mechanism.{extension}',dpi=220,bbox_inches='tight',metadata=metadata)
    plt.close(fig)
    return {'matplotlib':matplotlib.__version__,'numpy':np.__version__,'python':platform.python_version()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--comparison',type=Path,required=True);parser.add_argument('--arms-index',type=Path,required=True)
    parser.add_argument('--arm-root',type=Path,required=True);parser.add_argument('--frozen-b',type=Path,required=True)
    parser.add_argument('--validation-root',type=Path);parser.add_argument('--expected-frozen-b-sha256',default=EXPECTED_B)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():raise ValueError('Refuse existing plot output directory')
    data=build_data(args.comparison,args.arms_index,args.arm_root,args.frozen_b,args.validation_root,args.expected_frozen_b_sha256)
    args.output.mkdir(parents=True)
    (args.output/'figure-data.json').write_bytes((json.dumps(data,indent=2,allow_nan=False)+'\n').encode())
    versions=render(data,args.output)
    (args.output/'caption.txt').write_bytes(caption(data).encode())
    provenance={'schema_version':1,'plot_source_sha256':sha(__file__),'generated_utc':datetime.now(timezone.utc).isoformat(),
        'versions':versions,'input_identities':data['inputs'],'raw_sources_rechecked':data['raw_sources_rechecked_by_this_program'],
        'fitting_operations':0,'remote_operations':0,'GPU_operations':0,'new_numeric_PASS_thresholds':False,
        'outputs':{path.name:sha(path) for path in sorted(args.output.iterdir()) if path.is_file()}}
    (args.output/'provenance.json').write_bytes((json.dumps(provenance,indent=2)+'\n').encode())
    print(json.dumps({'qualified_slots':data['qualified_slots'],'missing_or_unqualified_slots':data['missing_or_unqualified_slots'],'plot_source_sha256':provenance['plot_source_sha256']}))


if __name__=='__main__':main()
