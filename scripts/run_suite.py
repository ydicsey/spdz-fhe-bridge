#!/usr/bin/env python3
"""Run fresh native correctness or benchmark trials; never read historical measurements."""
import argparse, hashlib, json, os, platform, shutil, statistics, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CASES={'matvec8':1200,'matvec16':1203,'sparse8':1201,'chain8':1202}
EXPECTED={'matvec8':(4520,2660,2414),'matvec16':(9672,4092,3846),'sparse8':(3232,1992,1920),'chain8':(9040,5320,4828)}
MODES=('naive','bsgs','joint')

def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'): raise SystemExit('Do not disable assertions: correctness harness depends on them')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=('smoke','full','benchmark'),default='smoke')
    p.add_argument('--build',choices=('release','debug'),default='release')
    p.add_argument('--out',type=Path,required=True,help='new/empty directory for fresh results')
    p.add_argument('--case',choices=CASES,action='append',help='benchmark-only case filter')
    p.add_argument('--repeats',type=int,default=3);p.add_argument('--warmups',type=int,default=1)
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise SystemExit('output directory must be empty')
    if a.repeats<1 or a.warmups<0:raise SystemExit('invalid sample count')
    if a.case and a.suite!='benchmark':raise SystemExit('--case only applies to benchmark')
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0','FHE_RESULTS_DIR':str(out)}
    mp=ROOT/'.deps/mp_spdz';sdk=ROOT/'.deps/intel_sdk/p-isa_tools';b=ROOT/'build'/a.build/'bin';tools=ROOT/'tools'
    for f in (b/'program_mapper',b/'functional_modeler'):
        if not f.is_file():raise SystemExit('Run scripts/build.sh first')
    def cmd(args,cwd=ROOT,log=None,timeout=600):
        args=list(map(str,args));start=time.monotonic()
        if log:
            with Path(log).open('w') as stream:subprocess.run(args,cwd=cwd,env=env,stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=timeout)
        else:subprocess.run(args,cwd=cwd,env=env,check=True,timeout=timeout)
        return time.monotonic()-start
    def capture(args):return subprocess.check_output(args,text=True).strip()
    def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
    import numpy,pydantic,pytest
    cache=b.parent/'CMakeCache.txt'; flags=[x for x in cache.read_text().splitlines() if x.startswith(('CMAKE_CXX_COMPILER:','CMAKE_CXX_FLAGS_RELEASE:','CMAKE_BUILD_TYPE:'))]
    metadata={'suite':a.suite,'python':sys.version,'numpy':numpy.__version__,'pydantic':pydantic.__version__,'pytest':pytest.__version__,'platform':platform.platform(),'cpu':next((x.split(':',1)[1].strip() for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('model name')),'unknown') if Path('/proc/cpuinfo').exists() else platform.processor(),'compiler':capture(['g++','--version']).splitlines()[0],'cmake_flags':flags,'threads':2,'build':a.build,'upstreams':json.loads((ROOT/'upstreams.lock.json').read_text()),'binaries_sha256':{f.name:sha(f) for f in (b/'program_mapper',b/'functional_modeler')},'patch_sha256':{f.name:sha(f) for f in (ROOT/'patches').glob('*.patch')},'git_commit':os.environ.get('GITHUB_SHA','local/unpublished')}
    (out/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')
    if a.suite!='benchmark':
        cmd([sys.executable,'-m','pytest','-q','tests'],cwd=sdk/'kerngen',log=out/'kerngen.log')
    cases=list(a.case or (['matvec8'] if a.suite=='smoke' else CASES));samples=[];compile_times={}
    for case in cases:
        for mode,count in zip(MODES,EXPECTED[case]):
            d=out/f'{case}_{mode}'
            compile_times[f'{case}_{mode}']=cmd([sys.executable,tools/'compile_mpc.py',ROOT/'cases'/f'{case}.mpc','--mp-root',mp,'--sdk',sdk,'--mapper',b/'program_mapper','--out',d,'--mode',mode],log=out/f'{case}_{mode}_compile.log')
            m=json.loads((d/'manifest.json').read_text());assert m['native_probe_identical'] and m['basis_check']=='PASS'
            assert m['pisa']==count,(case,mode,m['pisa'],count)
            if mode=='joint':shutil.copyfile(d/'graph.json',out/f'{case}_graph.json')
        warmups=a.warmups if a.suite=='benchmark' else 0;repeats=a.repeats if a.suite=='benchmark' else 1
        for r in range(-warmups,repeats):
            # Rotate order to avoid systematically giving one strategy the warmest CPU.
            order=MODES[(r+warmups)%3:]+MODES[:(r+warmups)%3];observed=[]
            for mode in order:
                name=f'{case}_{mode}';seed=CASES[case];d=out/name
                cmd([sys.executable,tools/'verify.py',b,sdk,f'{name}:{seed}'],log=out/f'{name}_trial_{r}.log')
                s=json.loads((d/f'verified-seed{seed}.json').read_text());assert s['validation']=='PASS';observed.append(s['output'])
                s.update(round=r,warmup=r<0,mode=mode,workload=case);samples.append(s)
                shutil.copyfile(d/f'modeler-seed{seed}.log',d/f'modeler-round{r}.log')
                (out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n')
            assert all(x==observed[0] for x in observed),'strategies disagree'
    if a.suite!='benchmark':
        for kind in ('basic','mixed'):cmd([sys.executable,tools/'test_extra.py',b,sdk,kind],log=out/f'negative_{kind}.log')
        reg=out/'arithmetic_regression';shutil.copytree(ROOT/'tests/fixtures/arithmetic_regression',reg)
        cmd([b/'program_mapper','--kernlib','CSV','trace.csv',sdk/'kerngen/kerngen.py'],cwd=reg,log=reg/'mapper.log')
        cmd(['sha256sum','-c','hashes.txt'],cwd=reg,log=reg/'regression.log')
    comparisons=[]
    for case in cases:
        vals={}
        for mode in MODES:
            rs=[s for s in samples if s['workload']==case and s['mode']==mode and not s['warmup']]
            vals[mode]={'pisa':rs[0]['pisa'],'n':len(rs),'compile_seconds':compile_times[f'{case}_{mode}']}
            for metric in ('execution_ms','wall_seconds','mapper_seconds'):
                vals[mode][metric+'_median']=statistics.median(s[metric] for s in rs)
                vals[mode][metric+'_min']=min(s[metric] for s in rs);vals[mode][metric+'_max']=max(s[metric] for s in rs)
        comparisons.append({'workload':case,'modes':vals,'naive_over_joint_pisa':vals['naive']['pisa']/vals['joint']['pisa'],'naive_over_joint_execution':vals['naive']['execution_ms_median']/vals['joint']['execution_ms_median'],'naive_over_joint_modeler_wall':vals['naive']['wall_seconds_median']/vals['joint']['wall_seconds_median'],'bsgs_over_joint_execution':vals['bsgs']['execution_ms_median']/vals['joint']['execution_ms_median']})
    report={'status':'PASS','comparisons':comparisons,'verified_trials':len(samples),'benchmark_baseline':'packed naive diagonal (not original scalar P0)','100x_acceptance':'NOT_MEASURED','timing_scope':'CPU modeler execution and modeler subprocess wall; excludes client encryption/decryption/keygen and hardware transport','environment':'environment.json'}
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
