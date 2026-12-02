#!/usr/bin/env python3
"""Correctness-gated P6 matched layout benchmark and native resource regressions."""
import argparse,hashlib,json,os,platform,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--out',type=Path,required=True)
    a.add_argument('--suite',choices=('hybrid-small','hybrid-large','core','scalable','scalable-lifetime','diagonal'),required=True)
    a.add_argument('--build',choices=('debug','release'),default='release');a.add_argument('--warmups',type=int,default=1);a.add_argument('--repeats',type=int,default=3);o=a.parse_args()
    if o.warmups<0 or o.repeats<1:raise ValueError('invalid repetitions')
    out=o.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('output directory must be empty')
    b=ROOT/'build'/o.build/'bin';mp=ROOT/'.deps/mp_spdz';sdk=ROOT/'.deps/intel_sdk/p-isa_tools';tools=ROOT/'tools'
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0'}
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    import numpy,pydantic
    cpu=next((x.split(':',1)[1].strip() for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('model name')),'unknown') if Path('/proc/cpuinfo').exists() else platform.processor()
    meta=dict(suite=o.suite,build=o.build,python=sys.version,numpy=numpy.__version__,pydantic=pydantic.__version__,platform=platform.platform(),cpu=cpu,threads=2,git_commit=os.environ.get('GITHUB_SHA','local/unpublished'),binaries={x:sha(b/x) for x in ('program_mapper','functional_modeler')},upstreams=json.loads((ROOT/'upstreams.lock.json').read_text()),patch_sha256={f.name:sha(f) for f in sorted((ROOT/'patches').glob('*.patch'))},cmake_flags=[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))])
    (out/'environment.json').write_text(json.dumps(meta,indent=2)+'\n')
    def run(args,log,timeout=600):
        start=time.monotonic()
        with log.open('w') as f:r=subprocess.run(list(map(str,args)),cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
        if r.returncode:raise RuntimeError(log.name+' failed:\n'+log.read_text()[-5000:])
        return time.monotonic()-start
    manifests={};times={};samples=[]
    def compile(name,app,batch,opts,count,ins,outs,keys):
        d=out/name
        times[name]=run([sys.executable,tools/'compile_layout_search.py',ROOT/'cases'/app,'--mp-root',mp,'--sdk',sdk,'--mapper',b/'program_mapper','--out',d,'--batch',batch,*opts],out/f'{name}-compile.log')
        m=json.loads((d/'manifest.json').read_text());c=m['certificate'];s=json.loads((d/'search.json').read_text())
        assert m['native_probe_identical'] and c['qualified'] and m['pisa']==c['pisa']
        if count is not None:assert m['pisa']==count
        assert (c['input_ciphertexts'],c['output_ciphertexts'],c['evaluation_keys'])==(ins,outs,keys)
        assert c['witness_method']==('full' if m['period']<=32 else 'sample-translation-representatives')
        assert s['qualified']+s['cost_pruned']+sum(s['rejections'].values())==s['assignments']
        manifests[name]=m
    def trial(name,seed,round,warmup):
        d=out/name;m=manifests[name];c=m['certificate']
        elapsed=run([sys.executable,tools/'verify_layout_search.py',b,sdk,d,seed],out/f'{name}-{round}-verify.log')
        r=json.loads((d/f'verified-seed{seed}.json').read_text());assert r['validation']=='PASS' and r['pisa']==m['pisa'] and r['certificate']==c
        assert r['coefficients_checked']==c['output_ciphertexts']*98304 and r['slots_checked']==c['output_ciphertexts']*16384
        assert r['logical_outputs_checked']==4*m['batch']
        r.update(mode=name,round=round,warmup=warmup,verification_pipeline_seconds=elapsed);samples.append(r);(out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n')
        return r['logical_output_sha256']
    if o.suite.startswith('hybrid'):
        batch=2 if o.suite=='hybrid-small' else 32
        opts=['--input-family','P','--output-family','F']
        compile('uniform','quadratic4.mpc',batch,[*opts,'--uniform'],4292,1,4,7)
        compile('global','quadratic4.mpc',batch,opts,2636,1,4,4)
        assert len({m['bytecode_sha256'] for m in manifests.values()})==1
        assert all(e['to']=='output' for e in manifests['uniform']['conversions'])
        assert any(e['target']=='F' and e['to']!='output' for e in manifests['global']['conversions'])
        for i in range(-o.warmups,o.repeats):
            order=('uniform','global') if (i+o.warmups)%2==0 else ('global','uniform')
            assert len({trial(name,1901,i,i<0) for name in order})==1,'matched outputs disagree'
    elif o.suite=='diagonal':
        # Nonidentity automorphism must not be bypassed by the diagonal rule.
        source='CONTEXT BGV 16384 4 3\nDATA a 2\nDATA z 2\nROTATE z a 5\n'
        base=subprocess.check_output([sys.executable,str(sdk/'kerngen/kerngen.py'),'-q','-l'],input=source,text=True,env=env)
        opt=subprocess.check_output([sys.executable,str(tools/'kerngen_diagonal.py'),'-q','-l'],input=source,text=True,env={**env,'FHE_BRIDGE_SDK':str(sdk)})
        assert base==opt,'nonidentity rotation changed'
        opts=['--input-family','P','--output-family','F']
        compile('native','quadratic4.mpc',2,opts,2636,1,4,4)
        compile('diagonal','quadratic4.mpc',2,[*opts,'--backend-decomp','diagonal'],2540,1,4,4)
        x,y=(json.loads((out/name/'plan.json').read_text()) for name in ('native','diagonal'))
        assert x['rows']==y['rows'] and len({m['bytecode_sha256'] for m in manifests.values()})==1
        assert manifests['diagonal']['native_unoptimized_pisa']==manifests['native']['pisa']
        for i in range(-o.warmups,o.repeats):
            order=('native','diagonal') if (i+o.warmups)%2==0 else ('diagonal','native')
            assert len({trial(name,2403,i,i<0) for name in order})==1,'matched outputs disagree'
    elif o.suite=='scalable-lifetime':
        opts=['--input-family','F','--output-family','F','--max-keys','1','--search-order','prefix','--node-budget','4096']
        compile('source','quadratic4_scalable.mpc',2,opts,5192,4,4,1)
        compile('lifetime','quadratic4_scalable.mpc',2,[*opts,'--schedule','lifetime'],5192,4,4,1)
        assert len({m['bytecode_sha256'] for m in manifests.values()})==1
        x,y=manifests['source'],manifests['lifetime']
        assert y['certificate']['peak_live_components']<=x['certificate']['peak_live_components']
        assert y['schedule']['after']['peak_live_components']==y['certificate']['peak_live_components']
        for i in range(-o.warmups,o.repeats):
            order=('source','lifetime') if (i+o.warmups)%2==0 else ('lifetime','source')
            assert len({trial(name,2303,i,i<0) for name in order})==1,'matched outputs disagree'
    elif o.suite=='scalable':
        opts=['--input-family','F','--output-family','F','--max-keys','1','--search-order','prefix','--node-budget','4096']
        compile('scalable','quadratic4_scalable.mpc',2,opts,None,4,4,1)
        m=manifests['scalable'];s=json.loads((out/'scalable'/'search.json').read_text())
        assert len(m['layouts'])>8 and s['expanded_prefixes']<=4096
        for i,seed in enumerate((2101,2201)):trial('scalable',seed,i,False)
    else:
        compile('merge','quadratic4_unqualified.mpc',32,['--input-family','F','--output-family','P'],4808,4,1,4)
        compile('auto','quadratic4_unqualified.mpc',32,[],2912,4,4,1)
        compile('branch-key-budget','quadratic4_branches.mpc',2,['--input-family','F','--output-family','F','--max-keys','1'],4136,4,4,1)
        for i,seed in enumerate((1902,2002)):
            assert trial('merge',seed,i,False)==trial('auto',seed,i,False)
            trial('branch-key-budget',seed,i,False)
    modes={}
    for name,m in manifests.items():
        rows=[r for r in samples if r['mode']==name and not r['warmup']];assert len(rows)==(2 if o.suite in ('core','scalable') else o.repeats)
        s=dict(pisa=m['pisa'],batch=m['batch'],compile_seconds=times[name],certificate=m['certificate'],conversions=m['conversions'],samples=len(rows))
        if 'schedule' in m:s['schedule']=m['schedule']
        for metric in ('execution_ms','wall_seconds','verification_pipeline_seconds'):
            x=[r[metric] for r in rows];s.update({metric+'_median':statistics.median(x),metric+'_min':min(x),metric+'_max':max(x)})
        modes[name]=s
    report=dict(status='PASS',suite=o.suite,verified_trials=len(samples),coefficients_checked=sum(r['coefficients_checked'] for r in samples),slots_checked=sum(r['slots_checked'] for r in samples),modes=modes,scope='matched fixed endpoint CPU Modeler for hybrid, diagonal and scalable-lifetime suites; core/scalable are correctness only; not scalar P0 or end-to-end')
    if o.suite.startswith('hybrid'):
        x,y=modes['uniform'],modes['global'];report.update(pisa_ratio=x['pisa']/y['pisa'],modeler_execution_speedup=x['execution_ms_median']/y['execution_ms_median'],modeler_wall_speedup=x['wall_seconds_median']/y['wall_seconds_median'])
    if o.suite=='diagonal':
        x,y=modes['native'],modes['diagonal'];report.update(pisa_ratio=x['pisa']/y['pisa'],modeler_execution_speedup=x['execution_ms_median']/y['execution_ms_median'],modeler_wall_speedup=x['wall_seconds_median']/y['wall_seconds_median'],nonidentity_rotation_byte_identical=True)
    if o.suite=='scalable-lifetime':
        x,y=modes['source'],modes['lifetime'];report.update(peak_components_before=x['certificate']['peak_live_components'],peak_components_after=y['certificate']['peak_live_components'],modeler_execution_speedup=x['execution_ms_median']/y['execution_ms_median'],modeler_wall_speedup=x['wall_seconds_median']/y['wall_seconds_median'])
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
