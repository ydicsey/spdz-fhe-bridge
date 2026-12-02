#!/usr/bin/env python3
"""Compare cost-aware global fusion with unchanged v2 on matched linear chains.
Deeper chains are global-only correctness cases: unfused noise budget is unproven.
"""
import argparse,hashlib,json,os,platform,statistics,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parents[1]
PAIRS={'chain8':1202,'fusion_sparse':1204}
DEEP={f'fusion_chain{d}':1300+d for d in (4,8,16,32)}

def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);p.add_argument('--build',choices=['debug','release'],default='release');p.add_argument('--repeats',type=int,default=3);p.add_argument('--warmups',type=int,default=1);p.add_argument('--case',choices=[*PAIRS,*DEEP],action='append');a=p.parse_args()
    if a.repeats<1 or a.warmups<0:raise SystemExit('invalid trial counts')
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise SystemExit('output directory must be empty')
    mp=R/'.deps/mp_spdz';sdk=R/'.deps/intel_sdk/p-isa_tools';b=R/'build'/a.build/'bin';tools=R/'tools'
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0','FHE_RESULTS_DIR':str(out)}
    def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
    def cmd(args,log):
        t=time.monotonic()
        with (out/log).open('w') as f:subprocess.run(list(map(str,args)),cwd=R,env=env,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=600)
        return time.monotonic()-t
    import numpy,pydantic,pytest
    cpuinfo=Path('/proc/cpuinfo');cpu=next((x.split(':',1)[1].strip() for x in cpuinfo.read_text().splitlines() if x.startswith('model name')),platform.processor()) if cpuinfo.exists() else platform.processor()
    metadata={'build':a.build,'threads':2,'python':sys.version,'numpy':numpy.__version__,'pydantic':pydantic.__version__,'pytest':pytest.__version__,'platform':platform.platform(),'cpu':cpu,'compiler':subprocess.check_output(['g++','--version'],text=True).splitlines()[0],'upstreams':json.loads((R/'upstreams.lock.json').read_text()),'binary_sha256':{f.name:sha(f) for f in [b/'program_mapper',b/'functional_modeler']},'patch_sha256':{f.name:sha(f) for f in (R/'patches').glob('*.patch')},'cmake_flags':[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))],'git_commit':os.environ.get('GITHUB_SHA','local/unpublished')}
    (out/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')
    samples=[];comparisons=[]
    for case in a.case or [*PAIRS,*DEEP]:
        paired=case in PAIRS; modes=['joint','global'] if paired else ['global']; seed=(PAIRS|DEEP)[case]; manifests={};times={}
        for mode in modes:
            name=f'{case}_{mode}';d=out/name
            times[mode]=cmd([sys.executable,tools/'compile_mpc.py',R/'cases'/f'{case}.mpc','--mp-root',mp,'--sdk',sdk,'--mapper',b/'program_mapper','--out',d,'--mode',mode],f'{name}_compile.log')
            manifests[mode]=json.loads((d/'manifest.json').read_text());assert manifests[mode]['native_probe_identical'] and manifests[mode]['basis_check']=='PASS'
        g=manifests['global'];f=g['fusion'];assert g['pisa']==f['estimated_pisa']<=f['baseline_pisa']
        if paired:assert manifests['joint']['pisa']==f['baseline_pisa'] and manifests['joint']['bytecode_sha256']==g['bytecode_sha256']
        if case=='chain8':assert g['pisa']==2414 and f['selected_stages']==1 and f['baseline_pisa']==4828
        if case=='fusion_sparse':assert g['pisa']==1860 and f['selected_stages']==2
        warmups=a.warmups if paired else 0; repeats=a.repeats if paired else 1
        for r in range(-warmups,repeats):
            offset=(r+warmups)%len(modes);observed=[]
            for mode in modes[offset:]+modes[:offset]:
                name=f'{case}_{mode}';d=out/name
                cmd([sys.executable,tools/'verify.py',b,sdk,f'{name}:{seed}'],f'{name}_round{r}.log')
                s=json.loads((d/f'verified-seed{seed}.json').read_text());assert s['validation']=='PASS' and s['pisa']==manifests[mode]['pisa'];observed.append(s['output'])
                s.update(workload=case,mode=mode,round=r,warmup=r<0);samples.append(s)
                (d/f'modeler-round{r}.log').write_bytes((d/f'modeler-seed{seed}.log').read_bytes())
                (out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n')
            assert all(x==observed[0] for x in observed),'strategies disagree'
        report={'workload':case,'seed':seed,'fusion':f,'native_pisa':g['pisa'],'static_pisa_ratio':f['baseline_pisa']/g['pisa'],'mode':'paired' if paired else 'global_correctness_only','timing':{}}
        for mode in modes:
            rows=[s for s in samples if s['workload']==case and s['mode']==mode and not s['warmup']]
            stats={'n':len(rows),'compile_seconds':times[mode]}
            for metric in ('execution_ms','wall_seconds'):
                vals=[s[metric] for s in rows];stats[metric+'_median']=statistics.median(vals);stats[metric+'_min']=min(vals);stats[metric+'_max']=max(vals)
            report['timing'][mode]=stats
        if paired:
            t=report['timing'];report['modeler_execution_speedup']=t['joint']['execution_ms_median']/t['global']['execution_ms_median'];report['modeler_wall_speedup']=t['joint']['wall_seconds_median']/t['global']['wall_seconds_median']
        else:report['unfused_runtime']='NOT_MEASURED: deeper-chain noise budget not established'
        comparisons.append(report)
    result={'status':'PASS','comparisons':comparisons,'verified_trials':len(samples),'timing_scope':'CPU Modeler only; deeper cases have no matched runtime comparison','100x_end_to_end_acceptance':'NOT_MEASURED'}
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
