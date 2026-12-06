"""Fail-closed tests and native multi-key/cache regression."""
import sys, json, copy, subprocess, hashlib, tempfile, csv
from pathlib import Path
import numpy as np
from compiler import D, source, certify, build, choices
from verify import B,S,compile_native
from test_native import setup,store,rot,perm
from check import run
from check_rotate import ref_switch
from hoisted_rotation import inverse_keys
import validate as v

def test_invalid_ir():
    p=json.loads((D/'matvec8_joint'/'plan.json').read_text()); results=[]
    def reject(label, q):
        try:certify(q)
        except (ValueError,KeyError,AssertionError):results.append(label);return
        raise AssertionError('accepted '+label)
    hidx=next(i for i,row in enumerate(p['rows']) if row[0]=='hoist')
    q=copy.deepcopy(p); row=q['rows'][hidx]; a,b,*rest=row[-1].split(';');row[-1]=';'.join([b,a,*rest]);reject('swapped Galois/output binding',q)
    q=copy.deepcopy(p);row=q['rows'][hidx];row[-1]='5;5;125';reject('duplicate Galois',q)
    q=copy.deepcopy(p);row=q['rows'][hidx];row[-2]=row[-2].replace('-2-3','-3-3');reject('3-component HOIST',q)
    q=copy.deepcopy(p);q['rows'][hidx][4]=q['rows'][hidx][5];reject('duplicate output SSA',q)
    q=copy.deepcopy(p);q['rows'][hidx][2]='32768';reject('incompatible context',q)
    q=copy.deepcopy(p);pt=next(iter(q['pts']));q['pts'][pt][0]=(q['pts'][pt][0]+1)%65537;reject('incorrect diagonal',q)
    src=json.loads((D/'matvec8_graph.json').read_text()); g=next(e for e in src if e['event']=='graph'); const=next(n for n in g['nodes'] if n['class']=='ldsi');const['class']='inputmixed'
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'bad.json';f.write_text(json.dumps(src))
        try:source(f)
        except ValueError:results.append('unproven public matrix')
        else:raise AssertionError('accepted secret matrix')
    return results

def test_cases():
    # Planner edge cases: identity and zero matrix, memory cap disables hoisting.
    src=json.loads((D/'matvec8_joint'/'plan.json').read_text())['src']; results=[]
    for name,A in [('identity',np.eye(8,dtype=int)),('zero',np.zeros((8,8),dtype=int)),('single_diagonal',np.roll(np.eye(8,dtype=int),1,axis=1))]:
        s=copy.deepcopy(src);s['stages'][0]['matrix']=A.tolist();p=build(s,'joint');assert not p['counts'].get('hoist');results.append(dict(case=name,estimated_pisa=p['estimated_pisa'],counts=p['counts']))
    p=build(src,'joint',cap=1);assert not p['counts'].get('hoist');results.append(dict(case='capacity1',estimated_pisa=p['estimated_pisa'],counts=p['counts']))
    # Every candidate (not only the chosen one) is checked against actual matrix algebra
    # using the independent algorithm implementation in algorithms.py separately.
    return results

def test_native_bad():
    p=D/'negative';p.mkdir(exist_ok=True);out=[]
    tests={'even':'ct0-2-3,ct1-2-3,ctin-2-3,2;5','duplicate':'ct0-2-3,ct1-2-3,ctin-2-3,5;5','arity':'ct0-2-3,ct1-2-3,ctin-2-3,5','alias':'ct0-2-3,ct0-2-3,ctin-2-3,5;25','parts':'ct0-2-3,ct1-2-3,ctin-3-3,5;25'}
    for name,args in tests.items():
        d=p/name;d.mkdir(exist_ok=True);(d/'trace.csv').write_text('op,scheme,n,key_rns,output,input0,input1\nhoist,BGV,16384,4,'+args+'\n')
        r=subprocess.run([str(B/'program_mapper'),'--kernlib','CSV','trace.csv',str(S/'kerngen/kerngen.py')],cwd=d,capture_output=True,text=True,timeout=20);(d/'reject.log').write_text(r.stdout+r.stderr);assert r.returncode!=0 and not (d/'trace_pisa.csv').exists();out.append(dict(case=name,returncode=r.returncode))

    missing_input = p / 'missing_input0'
    missing_input.mkdir()
    (missing_input / 'trace.csv').write_text(
        'op,scheme,n,key_rns,output,input0,input1\n'
        'hoist,BGV,16384,4,ct0-2-3,ct1-2-3,ctin-2-3,5;25\n')
    kernel = missing_input / 'kerngen'
    kernel.write_text(
        '#!/bin/sh\n'
        "printf '%s\\n' '14, add, output0_0_0_0, aux_0_0_0, aux_0_0_1, 0' "
        "'14, add, output1_0_0_0, aux_0_0_0, aux_0_0_1, 0'\n")
    kernel.chmod(0o755)
    result = subprocess.run([str(B / 'program_mapper'), '--kernlib', 'CSV', 'trace.csv', str(kernel)],
                            cwd=missing_input, capture_output=True, text=True, timeout=20)
    log = result.stdout + result.stderr
    (missing_input / 'reject.log').write_text(log)
    assert result.returncode != 0 and 'HOIST kernel is missing ciphertext input0' in log, log
    assert not (missing_input / 'trace_pisa.csv').exists()
    out.append(dict(case='missing_input0', returncode=result.returncode))
    return out

def test_cache_keys():
    p=D/'mixed_keys';p.mkdir(exist_ok=True)
    rows=['hoist,BGV,16384,4,ctout0-2-3,ctout1-2-3,ctin-2-3,5;25','rotate,BGV,16384,4,ctout2-2-3,ctin-2-3,5,1,3,3']
    def write(): (p/'trace.csv').write_text('op,scheme,n,key_rns,output,input0,input1\n'+'\n'.join(rows)+'\n')
    def hashes():return {k:hashlib.sha256((p/k).read_bytes()).hexdigest() for k in ('trace_pisa.csv','trace_pisa.tw.mem')}
    write();compile_native(p); h=hashes();compile_native(p,True);assert hashes()==h
    rng,secret,m,tw,itw,keys=setup(1205,{5,25});hkeys={g:inverse_keys(m,secret,g,rng) for g in (5,25)};slots=rng.integers(-15,16,v.N);v.encrypt(m,'ctin',slots,secret,rng);ct=v.extract(m,'ctin',2)
    def refs(gs):
        ref={}
        for i,g in enumerate(gs):store(ref,'ctout'+str(i),[[a[perm(g)] for a in c] for c in ref_switch(hkeys[g],ct)])
        store(ref,'ctout2',rot(ct,5,keys));return ref
    ref=refs([5,25]);got,r=run(p,m,tw,itw,ref,'mixed_keys');
    for i,g in enumerate([5,25,5]):np.testing.assert_array_equal(v.decrypt(got,'ctout'+str(i),secret),slots[perm(g)]%v.T)
    # Swap the key convention at same g. Native evaluator must detect failure, not merely return success.
    wrong=dict(m)
    for k,a in keys[5].items():wrong[k.replace('gk_','gkhg5_',1)]=a
    try:run(p,wrong,tw,itw,ref,'wrong_key')
    except AssertionError:assert 'Validation: FAILURE' in (p/'wrong_key.log').read_text()
    else:raise AssertionError('wrong convention accepted')
    # Same cache directory, swapped Galois order. Must generate another cache entry and correct bindings.
    rows[0]=rows[0].replace('5;25','25;5');write();compile_native(p);h2=hashes();assert h2['trace_pisa.csv']!=h['trace_pisa.csv'];ref=refs([25,5]);got,r2=run(p,m,tw,itw,ref,'reversed_keys')
    for i,g in enumerate([25,5,5]):np.testing.assert_array_equal(v.decrypt(got,'ctout'+str(i),secret),slots[perm(g)]%v.T)
    files=sorted(x.name for x in (p/'kernel_cache').glob('*hoist*.csv'));assert len(files)==2
    return dict(cache_on_off_identical=True,first_hash=h,reversed_hash=h2,cache_files=files,wrong_key_rejected=True,runs=[r,r2],slots_checked=6*v.N)

if __name__=='__main__':
    if sys.argv[3]=='basic':
        r=dict(ir_rejections=test_invalid_ir(),planner_edge_cases=test_cases(),mapper_rejections=test_native_bad());(D/'negative_tests.json').write_text(json.dumps(r,indent=2)+'\n');print(r)
    else:
        r=test_cache_keys();(D/'mixed_keys_verification.json').write_text(json.dumps(r,indent=2)+'\n');print(r)
