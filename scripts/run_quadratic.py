#!/usr/bin/env python3
"""Native quadratic correctness and paired Immediate/Lazy RELIN comparison."""
import argparse, hashlib, json, os, platform, statistics, subprocess, sys, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MODES=('quadratic-immediate','quadratic-lazy')


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('Assertions required')
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--build',choices=('release','debug'),default='release');p.add_argument('--repeats',type=int,default=3);p.add_argument('--warmups',type=int,default=1);a=p.parse_args()
    if a.repeats<1 or a.warmups<0:raise SystemExit('invalid repetition count')
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise SystemExit('output directory must be empty')
    b=ROOT/'build'/a.build/'bin';mp=ROOT/'.deps/mp_spdz';sdk=ROOT/'.deps/intel_sdk/p-isa_tools';tools=ROOT/'tools'
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0','FHE_RESULTS_DIR':str(out)}
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    metadata=dict(build=a.build,python=sys.version,platform=platform.platform(),threads=2,git_commit=os.environ.get('GITHUB_SHA','local/unpublished'),binaries={x:sha(b/x) for x in ('program_mapper','functional_modeler')},upstreams=json.loads((ROOT/'upstreams.lock.json').read_text()),patch_sha256={f.name:sha(f) for f in sorted((ROOT/'patches').glob('*.patch'))},cmake_flags=[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))])
    (out/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')
    def run(args,log,negative=False):
        with log.open('w') as f:r=subprocess.run(list(map(str,args)),cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
        if negative:
            assert r.returncode!=0 and 'ValueError: unqualified quadratic plan: phase bound exceeds centered modulus' in log.read_text(),'expected phase-bound rejection'
        elif r.returncode:raise RuntimeError(f'Failed {log.name}: '+log.read_text()[-4000:])
    def compile_case(name,app,mode,count=None,negative=False):
        d=out/name
        run([sys.executable,tools/'compile_mpc.py',ROOT/'cases'/app,'--mp-root',mp,'--sdk',sdk,'--mapper',b/'program_mapper','--out',d,'--mode',mode],out/f'{name}-compile.log',negative)
        if negative:
            assert (d/'graph.json').exists() and not (d/'trace.csv').exists() and not (d/'manifest.json').exists();return
        m=json.loads((d/'manifest.json').read_text());assert m['native_probe_identical'] and m['polynomial_check']=='PASS' and m['noise']['qualified'] and m['pisa']==count
    samples=[]
    def trial(name,seed,round,warmup,kind):
        d=out/name
        run([sys.executable,tools/'verify.py',b,sdk,f'{name}:{seed}'],out/f'{name}-{seed}-{round}-verify.log')
        row=json.loads((d/f'verified-seed{seed}.json').read_text());assert row['validation']=='PASS' and row['noise']['qualified'] and row['coefficients_checked']==98304 and row['slots_checked']==16384 and row['quadratic_certificate']['witnesses']==15
        shutil.copyfile(d/f'modeler-seed{seed}.log',d/f'modeler-seed{seed}-round{round}.log')
        row.update(workload=kind,mode=name,round=round,warmup=warmup);samples.append(row);(out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n');return row
    for mode,count in zip(MODES,(2480,1962)):compile_case(mode,'quadratic4.mpc',mode,count)
    for r in range(-a.warmups,a.repeats):
        order=MODES if (r+a.warmups)%2==0 else MODES[::-1]
        rows=[trial(m,1601,r,r<0,'quadratic4-paired') for m in order];assert rows[0]['output']==rows[1]['output']
    rows=[trial(m,1701,0,False,'quadratic4-extra-seed') for m in MODES];assert rows[0]['output']==rows[1]['output']
    compile_case('quadratic-mixed','quadratic4_mixed.mpc','quadratic-lazy',1908)
    for seed in (1602,1702):trial('quadratic-mixed',seed,0,False,'quadratic4-mixed')
    for m in MODES:compile_case('reject-'+m,'quadratic4_unqualified.mpc',m,negative=True)
    summary={}
    for m in MODES:
        rows=[r for r in samples if r['mode']==m and not r['warmup'] and r['workload']=='quadratic4-paired'];assert len(rows)==a.repeats
        stats={'pisa':rows[0]['pisa'],'repetitions':len(rows)}
        for metric in ('execution_ms','wall_seconds'):
            vals=[r[metric] for r in rows];stats.update({metric+'_median':statistics.median(vals),metric+'_min':min(vals),metric+'_max':max(vals)})
        summary[m]=stats
    report=dict(status='PASS',comparison='matched quadratic4 immediate vs lazy (not scalar P0)',modes=summary,modeler_execution_speedup=summary[MODES[0]]['execution_ms_median']/summary[MODES[1]]['execution_ms_median'],modeler_wall_speedup=summary[MODES[0]]['wall_seconds_median']/summary[MODES[1]]['wall_seconds_median'],verified_trials=len(samples),coefficients_checked=sum(r['coefficients_checked'] for r in samples),slots_checked=sum(r['slots_checked'] for r in samples),dense_presquare_rejection='PASS in both modes',full_end_to_end_acceptance='NOT_MEASURED')
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
