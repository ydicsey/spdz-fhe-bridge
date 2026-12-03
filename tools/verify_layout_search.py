"""Native verification of the P6 shared-orbit plan.
Usage: verify_layout_search.py <binary-directory> <sdk> <artifact-directory> <seed>.
"""
import csv,json,sys,hashlib
from pathlib import Path
import numpy as np
import validate as v
import layout_search as p6
import quadratic_ir as q
from noise import pack_period,encode_period,SLOTS
from test_native import setup,store,rot,perm
from check_rotate import ref_switch
from hoisted_rotation import inverse_keys
from check import run


def trial(path,seed):
    p=json.loads((path/'plan.json').read_text());src=q.source(path/'graph.json');assert p['src']==src
    search=json.loads((path/'search.json').read_text());manifest=json.loads((path/'manifest.json').read_text())
    assert set(manifest['artifact_hashes'])=={'plan.json','search.json','trace.csv','trace_pisa.csv','trace_pisa.tw.mem'}
    assert all(hashlib.sha256((path/f).read_bytes()).hexdigest()==h for f,h in manifest['artifact_hashes'].items())
    expected,c,s=p6.select(src,p['batch'],input_family=search['input_family'],output_family=search['output_family'],uniform=search['uniform'],placement=search['placement'],search_order=search['search_order'],schedule=search.get('schedule','source'),backend_decomp=search.get('backend_decomp','native'),**({'node_budget':search['node_budget']} if search['search_order']=='prefix' else {}),**search['limits']);assert p==expected and search==s and c==manifest['certificate']
    assert manifest.get('backend_decomp')==p.get('backend_decomp')
    if 'backend_decomp' in p:
        wrapper=Path(__file__).with_name('kerngen_diagonal.py')
        assert hashlib.sha256(wrapper.read_bytes()).hexdigest()==manifest['kerngen_wrapper_sha256']
        assert manifest['native_unoptimized_pisa']==c['pisa']+p6.DECOMP_SAVINGS*sum(row[0] in ('relin','hoist') for row in p['rows'])
    assert manifest.get('schedule')==p.get('schedule')
    assert all(manifest[k]==p[k] for k in ('batch','period','layouts','output_family','decisions','conversions'))
    assert manifest['native_probe_identical'] and hashlib.sha256((path/'source.mpc').read_bytes()).hexdigest()==manifest['source_sha256'] and hashlib.sha256((path/'program.bc').read_bytes()).hexdigest()==manifest['bytecode_sha256']
    assert c['qualified'] and c['pisa']==manifest['pisa']==sum(1 for _ in (path/'trace_pisa.csv').open())
    with (path/'trace.csv').open() as f:assert list(csv.reader(f))[1:]==p['rows']
    std=set(c['standard_ge']);hoist=set(c['hoisted_ge']);rng,sk,m,tw,itw,keys=setup(seed,std|hoist)
    hkeys={g:inverse_keys(m,sk,g,rng) for g in sorted(hoist)}
    for g in hoist-std:
        for z in list(m):
            if z.startswith(f'gkg{g}_'):del m[z]
    if c['relins']:v.keygen(m,sk,rng)
    n=src['input']['n'];b=p['batch'];x=np.random.default_rng(seed+9900).integers(-20,21,(b,n));want=q.reference(src,x)[src['output']]
    for z,a in zip(p['inputs'],p6.embed(x,p['layouts'][src['input']['reg']],n,b)):v.encrypt(m,z,pack_period(a[0]),sk,rng)
    val={z:v.extract(m,z,2) for z in p['inputs']}
    for z,t in p['pts'].items():
        if t['kind']=='constant':ct=[[np.full(v.N,t['value']%mod,dtype=np.int64) for mod in v.Q]]
        else:ct=[[v.ntt(encode_period(t['value']),mod,g) for mod,g in zip(v.Q,v.G)]]
        store(m,z,ct);val[z]=ct
    name=lambda f:f.split('-')[0]
    for row in p['rows']:
        op=row[0];f=row[4:];z=name(f[0]);a=name(f[1])
        if op=='hoist':
            a=name(f[-2]);gg=map(int,f[-1].split(';'))
            for z,g in zip(map(name,f[:-2]),gg):val[z]=[[r[perm(g)] for r in part] for part in ref_switch(hkeys[g],val[a])]
        elif op=='rotate':val[z]=rot(val[a],int(f[2]),keys)
        elif op=='relin':val[z]=v.relin_reference(m,val[a])
        elif op=='mul':val[z]=v.mult(val[a],val[name(f[2])])
        elif op=='add':val[z]=v.add(val[a],val[name(f[2])])
        else:raise ValueError(op)
    ref={}
    for z in p['outputs']:store(ref,z,val[z])
    got,stats=run(path,m,tw,itw,ref,f'modeler-seed{seed}')
    observed=[]
    for z,y in zip(p['outputs'],p6.embed(want,p['output_family'],n,b)):
        slots=v.decrypt(got,z,sk);np.testing.assert_array_equal(slots,pack_period(y[0]),err_msg=z);observed.append(slots[SLOTS[:p['period']]])
    decoded=observed[0].reshape(b,n) if p['output_family']=='P' else np.stack([a[::n] for a in observed],axis=-1)
    np.testing.assert_array_equal(decoded,want)
    stats.update(validation='PASS',seed=seed,slots_checked=len(observed)*v.N,logical_outputs_checked=b*n,logical_output_sha256=hashlib.sha256(decoded.astype('<i8').tobytes()).hexdigest(),certificate=c,layouts=p['layouts'],output_family=p['output_family'],conversions=p['conversions'])
    (path/f'verified-seed{seed}.json').write_text(json.dumps(stats,indent=2)+'\n');print(json.dumps(stats,indent=2));return stats

if __name__=='__main__':
    import os
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    trial(Path(sys.argv[3]).resolve(),int(sys.argv[4]))
