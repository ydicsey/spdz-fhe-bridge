#!/usr/bin/env python3
"""Fresh native correctness suite for typed periodic layout lowering, not a timing benchmark."""
import argparse,hashlib,json,os,platform,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CORE=[('matvec8-shift','matvec8.mpc','matvec8-shift.json',1400,3034,['uniform-shift']),('layout4-padded','layout4.mpc','layout4-padded.json',1402,2552,['translation-masks']),('layout4-bsgs','layout4.mpc','layout4-bsgs.json',1403,1980,['bsgs']),('layout4-chain','layout4_chain.mpc','layout4-chain.json',1404,2468,['translation-masks'])]
STRESS=[('chain8-padded','chain8.mpc','chain8-padded.json',1401,7644,[])]

def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('Assertions required')
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--suite',choices=('core','stress'),default='core');p.add_argument('--build',choices=('debug','release'),default='release');p.add_argument('--seeds',type=int,default=2);a=p.parse_args()
    if a.seeds<1:raise SystemExit('invalid seed count')
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise SystemExit('output directory must be empty')
    b=ROOT/'build'/a.build/'bin';mp=ROOT/'.deps/mp_spdz';sdk=ROOT/'.deps/intel_sdk/p-isa_tools';tools=ROOT/'tools'
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0','FHE_RESULTS_DIR':str(out)}
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    metadata=dict(build=a.build,python=sys.version,platform=platform.platform(),threads=2,git_commit=os.environ.get('GITHUB_SHA','local/unpublished'),binaries={x:sha(b/x) for x in ('program_mapper','functional_modeler')},upstreams=json.loads((ROOT/'upstreams.lock.json').read_text()),patch_sha256={f.name:sha(f) for f in sorted((ROOT/'patches').glob('*.patch'))},cmake_flags=[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))])
    (out/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')
    def run(args,log):
        with log.open('w') as f:subprocess.run(list(map(str,args)),cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=600)
    results=[]
    for name,app,profile,seed,count,kinds in (CORE if a.suite=='core' else STRESS):
        d=out/name
        args=[sys.executable,tools/'compile_mpc.py',ROOT/'cases'/app,'--mp-root',mp,'--sdk',sdk,'--mapper',b/'program_mapper','--layout-profile',ROOT/'cases/layouts'/profile]
        if a.suite=='stress':
            # Original failing program/profile must still be rejected by default.
            rejected=out/'explicit-rejected';log=out/'explicit-rejected.log'
            with log.open('w') as f:r=subprocess.run(list(map(str,[*args,'--out',rejected])),cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
            assert r.returncode!=0 and 'unqualified explicit layout plan' in log.read_text() and not (rejected/'trace.csv').exists()
            run([*args,'--out',d,'--allow-absorb-conversions'],out/f'{name}-compile.log')
            run([sys.executable,tools/'diagnose_layout_noise.py',b,sdk,d/'graph.json',ROOT/'cases/layouts'/profile,str(seed),out/'original-noise-diagnosis.json'],out/'original-noise-diagnosis.log')
            diagnosis=json.loads((out/'original-noise-diagnosis.json').read_text());assert diagnosis['static']['qualified'] is False and diagnosis['first_incorrect']['wrapped_coefficients']>0 and diagnosis['first_incorrect']['exact_lift_mod_q_matches']
        else:run([*args,'--out',d],out/f'{name}-compile.log')
        manifest=json.loads((d/'manifest.json').read_text());assert manifest['pisa']==count and manifest['native_probe_identical'] and manifest['basis_check']=='PASS';assert [x['kind'] for x in manifest['conversions']]==kinds
        assert manifest['noise']['qualified']
        if a.suite=='stress':assert manifest['lowering']=='absorb-conversions' and manifest['rejected_explicit']['estimated_pisa']==12304 and not manifest['rejected_explicit']['noise']['qualified']
        for i in range(a.seeds):
            s=seed+100*i
            run([sys.executable,tools/'verify.py',b,sdk,f'{name}:{s}'],out/f'{name}-{s}-verify.log')
            v=json.loads((d/f'verified-seed{s}.json').read_text());assert v['validation']=='PASS' and v['pisa']==count and v['coefficients_checked']==98304 and v['slots_checked']==16384
            results.append(dict(case=name,seed=s,pisa=count,logical_width=manifest['logical_width'],physical_period=manifest['physical_period'],conversions=manifest['conversions'],noise=manifest['noise'],lowering=manifest['lowering'],coefficients_checked=v['coefficients_checked'],slots_checked=v['slots_checked'],execution_ms=v['execution_ms'],wall_seconds=v['wall_seconds'],validation=v['validation']))
            (out/'samples.json').write_text(json.dumps(results,indent=2)+'\n')
    summary=dict(status='PASS',suite=a.suite,verified_trials=len(results),coefficients_checked=sum(v['coefficients_checked'] for v in results),slots_checked=sum(v['slots_checked'] for v in results),scope='native linear layout correctness only; timings are not matched speedup measurements',results=results)
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
