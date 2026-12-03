#!/usr/bin/env python3
"""Run native Mapper/Modeler on encrypted ABI conversions (fresh inputs).

Usage: abi_native.py <bin-dir> <sdk> <fresh-output-dir>
"""
import csv,json,os,subprocess,sys
from pathlib import Path
import numpy as np
import abi_conversion as abi
import validate as v
from test_native import setup,store,rot,perm
from hoisted_rotation import inverse_keys
from check_rotate import ref_switch
from check import run

def trial(path,n,b,direction,seed):
    p,c=abi.plan(direction,n,b);e=abi.expand(p)
    path.mkdir(parents=True,exist_ok=False)
    (path/'plan.json').write_text(json.dumps(p,indent=2)+'\n')
    (path/'certificate.json').write_text(json.dumps(c,indent=2)+'\n')
    with (path/'trace.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['op','scheme','n','key_rns','output','input0','input1']);w.writerows(e['rows'])
    mapper=Path(sys.argv[1]).resolve()/'program_mapper';kg=Path(sys.argv[2]).resolve()/'kerngen/kerngen.py'
    r=subprocess.run([str(mapper),'--kernlib','CSV','trace.csv',str(kg)],cwd=path,capture_output=True,text=True,timeout=180)
    (path/'mapper.log').write_text(r.stdout+r.stderr);assert r.returncode==0,r.stdout+r.stderr
    assert sum(1 for _ in (path/'trace_pisa.csv').open())==c['pisa']
    std=set(c['standard_ge']);hgs=set(c['hoisted_ge'])
    rng,sk,m,tw,itw,keys=setup(seed,sorted(std|hgs))
    hkeys={g:inverse_keys(m,sk,g,rng) for g in sorted(hgs)}
    for g in hgs-std:
        for name in list(m):
            if name.startswith(f'gkg{g}_'):del m[name]
    source,target=direction.split('-to-')
    x=np.random.default_rng(seed+9900).integers(-20,21,(n,b));x[0,0]=-20
    for z,y in zip(e['inputs'],abi.embedding(x,n,b,source)):v.encrypt(m,z,y,sk,rng)
    val={z:v.extract(m,z,2) for z in e['inputs']}
    for z,indices in e['pts'].items():
        coeff=abi.mask_coefficients(tuple(indices))
        ct=[[v.ntt(coeff,mod,g) for mod,g in zip(v.Q,v.G)]];store(m,z,ct);val[z]=ct
    name=lambda f:f.split('-')[0]
    for row in e['rows']:
        op=row[0];f=row[4:]
        if op=='hoist':
            a=name(f[-2])
            for z,g in zip(map(name,f[:-2]),map(int,f[-1].split(';'))):
                val[z]=[[r[perm(g)] for r in part] for part in ref_switch(hkeys[g],val[a])]
        else:
            z,a=map(name,f[:2])
            if op=='rotate':val[z]=rot(val[a],int(f[2]),keys)
            elif op=='add':val[z]=v.add(val[a],val[name(f[2])])
            elif op=='mul':val[z]=v.mult(val[a],val[name(f[2])])
            else:raise ValueError(op)
    ref={}
    for z in e['outputs']:store(ref,z,val[z])
    got,s=run(path,m,tw,itw,ref,'modeler')
    for z,y in zip(e['outputs'],abi.embedding(x,n,b,target)):np.testing.assert_array_equal(v.decrypt(got,z,sk),y,err_msg=z)
    assert s['pisa']==c['pisa'] and s['coefficients_checked']==n*98304
    s.update(validation='PASS',direction=direction,features=n,batch=b,seed=seed,slots_checked=n*v.N,certificate=c)
    (path/'verified.json').write_text(json.dumps(s,indent=2)+'\n');return s

def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    out=Path(sys.argv[3]).resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('fresh output required')
    samples=[]
    for n,b,seed in ((2,2,2301),(4,4,2302)):
        for direction in abi.DIRECTIONS:
            samples.append(trial(out/f'{direction}-{n}-{b}',n,b,direction,seed))
            (out/'samples.json').write_text(json.dumps(samples,indent=2)+'\n')
    summary=dict(status='PASS',verified_trials=len(samples),coefficients_checked=sum(s['coefficients_checked'] for s in samples),
        slots_checked=sum(s['slots_checked'] for s in samples),samples=samples,scope='standalone two-component ABI conversion from fresh encrypted inputs; not composed nonlinear application or end-to-end')
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
