#!/usr/bin/env python3
"""Correctness-gated full-program benchmark of independent nonlinear examples."""
import argparse,hashlib,json,os,platform,statistics,subprocess,sys,time,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MODES=('scalar-immediate','batch-immediate','batch-global')
CASES={'dense':('quadratic4_unqualified.mpc',128,2912,2912),'branches':('quadratic4_branches.mpc',64,5872,4136)}


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('Assertions required')
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--out',type=Path,required=True);a.add_argument('--case',choices=CASES,required=True);a.add_argument('--batch',type=int,help='override default independent-example count');a.add_argument('--build',choices=('debug','release'),default='release');a.add_argument('--warmups',type=int,default=1);a.add_argument('--repeats',type=int,default=3);a.add_argument('--online',action='store_true',help='measure independently verified input-only CPU transaction');o=a.parse_args()
    app,default_batch,immediate,glob=CASES[o.case];batch=o.batch if o.batch is not None else default_batch
    if not 1<=batch<=256 or o.repeats<1 or o.warmups<0:raise ValueError('benchmark batch/repetitions')
    out=o.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('output directory must be empty')
    b=ROOT/'build'/o.build/'bin';mp=ROOT/'.deps/mp_spdz';sdk=ROOT/'.deps/intel_sdk/p-isa_tools';tools=ROOT/'tools'
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0'}
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    import numpy,pydantic
    cpu=next((x.split(':',1)[1].strip() for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('model name')),'unknown') if Path('/proc/cpuinfo').exists() else platform.processor()
    metadata=dict(workload=o.case,batch=batch,build=o.build,python=sys.version,numpy=numpy.__version__,pydantic=pydantic.__version__,platform=platform.platform(),cpu=cpu,threads=2,git_commit=os.environ.get('GITHUB_SHA','local/unpublished'),source_sha256=sha(ROOT/'cases'/app),binaries={x:sha(b/x) for x in ('program_mapper','functional_modeler')},upstreams=json.loads((ROOT/'upstreams.lock.json').read_text()),patch_sha256={f.name:sha(f) for f in sorted((ROOT/'patches').glob('*.patch'))},cmake_flags=[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))])
    (out/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')
    def run(args,log,timeout):
        t=time.monotonic()
        with log.open('w') as f:r=subprocess.run(list(map(str,args)),cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
        if r.returncode:raise RuntimeError(f'{log.name} failed:\n'+log.read_text()[-4000:])
        return time.monotonic()-t
    compile_times={};manifests={}
    for mode,count in zip(MODES,(batch*immediate,immediate,glob)):
        d=out/mode
        compile_times[mode]=run([sys.executable,tools/'compile_batch.py',ROOT/'cases'/app,'--mp-root',mp,'--sdk',sdk,'--mapper',b/'program_mapper','--out',d,'--batch',batch,'--mode',mode],out/f'{mode}-compile.log',600)
        m=json.loads((d/'manifest.json').read_text());assert m['pisa']==count and m['phase']['qualified'] and m['polynomial_check']=='PASS' and m['native_probe_identical'];manifests[mode]=m
        assert m['input_ciphertexts']==m['output_ciphertexts']==4*(batch if mode=='scalar-immediate' else 1)
    assert len({m['bytecode_sha256'] for m in manifests.values()})==1
    samples=[];seed=1801
    for round in range(-o.warmups,o.repeats):
        shift=(round+o.warmups)%len(MODES);order=MODES[shift:]+MODES[:shift];outputs=[]
        for mode in order:
            d=out/mode
            full=run([sys.executable,tools/('verify_batch_online.py' if o.online else 'verify_batch.py'),d,'--modeler',b/'functional_modeler','--seed',seed],out/f'{mode}-{round}-verify.log',1800)
            r=json.loads((d/f'verified-seed{seed}.json').read_text());m=manifests[mode]
            assert r['validation']=='PASS' and r['phase']['qualified'] and r['pisa']==m['pisa'] and r['logical_outputs_checked']==batch*4
            assert r['coefficients_checked']==m['output_ciphertexts']*98304 and r['slots_checked']==m['output_ciphertexts']*16384
            outputs.append(r['logical_output_sha256']);shutil.copyfile(d/f'modeler-seed{seed}.log',d/f'modeler-round{round}.log')
            r.update(mode=mode,round=round,warmup=round<0,verification_pipeline_seconds=full);samples.append(r);(out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n')
        assert len(set(outputs))==1,'strategies disagree'
    summary={}
    for mode in MODES:
        rows=[r for r in samples if r['mode']==mode and not r['warmup']];assert len(rows)==o.repeats
        m=manifests[mode];s=dict(pisa=m['pisa'],counts=m['counts'],input_ciphertexts=m['input_ciphertexts'],output_ciphertexts=m['output_ciphertexts'],compile_seconds=compile_times[mode],fixture_bytes=rows[0]['fixture_bytes'],samples=len(rows),phase=m['phase'],placement=m['placement'])
        if o.online:assert all(r['server_expected_outputs']==0 for r in rows)
        metrics=('key_setup_seconds','output_read_seconds','online_transaction_seconds') if o.online else ()
        for metric in (*metrics,'execution_ms','wall_seconds','encryption_seconds','decryption_seconds','reference_seconds','fixture_seconds','coefficient_comparison_seconds','verification_pipeline_seconds'):
            xs=[r[metric] for r in rows];s.update({metric+'_median':statistics.median(xs),metric+'_min':min(xs),metric+'_max':max(xs)})
        summary[mode]=s
    a,b,c=[summary[m] for m in MODES]
    report=dict(status='PASS',workload=app,independent_examples=batch,logical_width=4,baseline='matched scalar immediate, one feature ciphertext per example, whole program (no extrapolation/segmentation)',modes=summary,scalar_over_global_pisa=a['pisa']/c['pisa'],scalar_over_global_execution=a['execution_ms_median']/c['execution_ms_median'],scalar_over_global_modeler_wall=a['wall_seconds_median']/c['wall_seconds_median'],batch_immediate_over_global_pisa=b['pisa']/c['pisa'],batch_immediate_over_global_execution=b['execution_ms_median']/c['execution_ms_median'],verified_trials=len(samples),coefficients_checked=sum(r['coefficients_checked'] for r in samples),slots_checked=sum(r['slots_checked'] for r in samples),full_end_to_end_acceptance='NOT_MEASURED',scope='batch throughput on CPU Modeler; reference/fixture/client timings separately measured; no hardware or single-example latency claim')
    if o.online:
        ratio=a['online_transaction_seconds_median']/c['online_transaction_seconds_median']
        report.update(cpu_online_transaction_speedup=ratio,cpu_online_100x_observed=ratio>=100,scope='matched CPU local-file transaction; key setup/encryption/serialization/execution/read/decrypt inside timer; compile and independent verification outside; no physical device/network or single-example latency claim')
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
