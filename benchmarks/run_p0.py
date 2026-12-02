#!/usr/bin/env python3
"""Re-run the original scalar-immediate prototype and its packed controls at matched widths.
Width 16 retains the frozen original case; 64/128/256 are scaled copies of the same workload.
"""
import argparse,hashlib,json,os,statistics,subprocess,sys,time,platform,shutil
from pathlib import Path
R=Path(__file__).resolve().parents[1]
MODES=['scalar_immediate','packed_immediate','packed_lazy']

def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('Assertions required')
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);p.add_argument('--build',choices=['debug','release'],default='release');p.add_argument('--repeats',type=int,default=3);p.add_argument('--warmups',type=int,default=1);p.add_argument('--width',type=int,choices=(16,64,128,256),default=16);a=p.parse_args()
    if a.repeats<1 or a.warmups<0:raise SystemExit('invalid repeats')
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise SystemExit('output directory must be empty')
    m=R/'.deps/mp_spdz';s=R/'.deps/intel_sdk/p-isa_tools';b=R/'build'/a.build/'bin';tools=R/'tools'
    env={**os.environ,'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'1','PYTHONHASHSEED':'0','FHE_RESULTS_DIR':str(out),'FIRST_SEED':'0'}
    def cmd(args,cwd=R,log=None):
        start=time.monotonic()
        with (out/log).open('w') as f:subprocess.run(list(map(str,args)),cwd=cwd,env=env,check=True,stdout=f,stderr=subprocess.STDOUT,timeout=1800)
        return time.monotonic()-start
    def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
    # Record the actual build and runner before any measured trials.
    import numpy,pydantic,pytest
    cpuinfo=Path('/proc/cpuinfo')
    cpu=next((line.split(':',1)[1].strip() for line in cpuinfo.read_text().splitlines() if line.startswith('model name')),platform.processor()) if cpuinfo.exists() else platform.processor()
    metadata={'workload':f'sumprod{a.width}','logical_width':a.width,'seed':0,'build':a.build,'threads':2,'openblas_threads':1,'python':sys.version,'numpy':numpy.__version__,'pydantic':pydantic.__version__,'pytest':pytest.__version__,'platform':platform.platform(),'cpu':cpu,'compiler':subprocess.check_output(['g++','--version'],text=True).splitlines()[0],'upstreams':json.loads((R/'upstreams.lock.json').read_text()),'patch_sha256':{f.name:sha(f) for f in sorted((R/'patches').glob('*.patch'))},'git_commit':os.environ.get('GITHUB_SHA','local/unpublished'),'binary_sha256':{f.name:sha(f) for f in [b/'program_mapper',b/'functional_modeler']},'cmake_flags':[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))]}
    (out/'environment.json').write_text(json.dumps(metadata,indent=2)+'\n')
    src=R/'cases'/f'sumprod{a.width}.mpc';tag='bridge_p0_'+sha(src)[:16];shutil.copyfile(src,m/'Programs/Source'/f'{tag}.mpc')
    cmd([sys.executable,'compile.py','-D','-a',out/'native',tag],m,'native.log');bc=m/'Programs/Bytecode'/f'{tag}-0.bc';digest=sha(bc)
    cmd([sys.executable,tools/'mp_probe.py',out/'graph.json','-D','-a',out/'probe',tag],m,'probe.log');assert digest==sha(bc)
    cmd([sys.executable,tools/'generate_p0_traces.py'],log='trace_generation.log')
    compile_times={}
    for mode in MODES:
        d=out/mode;compile_times[mode]=cmd([b/'program_mapper','--kernlib','CSV','trace.csv',s/'kerngen/kerngen.py'],d,f'{mode}_mapper.log')
    samples=[]
    for r in range(-a.warmups,a.repeats):
        shift=(r+a.warmups)%3;order=MODES[shift:]+MODES[:shift]
        cmd([sys.executable,tools/'verify_p0.py',b,'1',*order],log=f'verify_round{r}.log')
        rows=json.loads((out/'verification.json').read_text());assert len(rows)==3 and all(x['validation']=='SUCCESS' for x in rows);assert all(x['observed']==rows[0]['observed'] and len(x['observed'])==a.width for x in rows)
        for x in rows:
            x.update(round=r,warmup=r<0);samples.append(x);d=out/x['mode'];shutil.copyfile(d/'modeler-seed0.log',d/f'modeler-round{r}.log')
        (out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n')
    med={mode:{'execution_ms':statistics.median(x['execution_ms'] for x in samples if x['mode']==mode and not x['warmup']),'wall_seconds':statistics.median(x['wall_seconds'] for x in samples if x['mode']==mode and not x['warmup']),'pisa':next(x['pisa'] for x in samples if x['mode']==mode),'mapper_seconds':compile_times[mode]} for mode in MODES}
    for mode in MODES:
        measured=[x for x in samples if x['mode']==mode and not x['warmup']]
        assert len(measured)==a.repeats
        for metric in ('execution_ms','wall_seconds'):
            med[mode][metric+'_min']=min(x[metric] for x in measured)
            med[mode][metric+'_max']=max(x[metric] for x in measured)
    assert [med[x]['pisa'] for x in MODES]==[1108*a.width,1108,590]
    ratio=med['scalar_immediate']['execution_ms']/med['packed_lazy']['execution_ms'];summary={'status':'PASS','workload':f'sumprod{a.width}','logical_width':a.width,'baseline':'original scalar immediate P0 strategy','mode_medians':med,'modeler_execution_speedup':ratio,'modeler_wall_speedup':med['scalar_immediate']['wall_seconds']/med['packed_lazy']['wall_seconds'],'pisa_ratio':med['scalar_immediate']['pisa']/med['packed_lazy']['pisa'],'100x_modeler_execution_observed':ratio>=100,'100x_end_to_end_acceptance':'NOT_MEASURED','samples_per_mode':a.repeats,'warmups':a.warmups,'build':a.build,'platform':platform.platform(),'python':sys.version,'threads':2,'source_sha256':sha(src),'bytecode_sha256':digest,'binary_sha256':{f.name:sha(f) for f in [b/'program_mapper',b/'functional_modeler']},'cmake_flags':[l for l in (b.parent/'CMakeCache.txt').read_text().splitlines() if l.startswith(('CMAKE_CXX_FLAGS_RELEASE:','CMAKE_CXX_COMPILER:','CMAKE_BUILD_TYPE:'))]}
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
