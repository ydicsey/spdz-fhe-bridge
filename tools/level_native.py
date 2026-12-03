#!/usr/bin/env python3
"""Actual native BGV Mod 3->2, independent full coefficient/slot oracle.

The pinned Mapper does not register standalone mod in its CSV parser.
Reuse native Kerngen's Mod object directly, with explicit typed input/output.
Not general level scheduling or reduced-level relinearization.
Usage: level_native.py BIN_DIR SDK_P_ISA OUT
"""
import json,sys,os
from pathlib import Path
from math import prod
import numpy as np
import validate as v
from test_native import setup,store
from noise import INPUT_BOUND, SWITCH_BOUND, centered_phase
from level_modulus import Level,drop,select
import check


def lower(sdk,path):
    sys.path.insert(0,str(Path(sdk).resolve()/'kerngen'))
    from high_parser import Context,KernelContext,Polys
    from high_parser.config import Config
    from pisa_generators.mod import Mod
    Config.legacy_mode=True
    ctx=KernelContext.from_context(Context.from_string('BGV 16384 4 2'),label='14')
    ops=Mod(ctx,Polys('z',2,2),Polys('a',2,3)).to_pisa()
    lines=[str(x) for x in ops if not str(x).lstrip().startswith('#')]
    assert len(lines)==140
    (path/'trace_pisa.csv').write_text('\n'.join(lines)+'\n')


def independent_drop(ct):
    q=v.Q[2];g=v.G[2]
    result=[]
    for part in ct:
        delta=v.ntt(part[2],q,g,True)*(-pow(v.T,-1,q)%q)%q
        result.append([((part[j]+v.T*v.ntt(delta%p,p,v.G[j]))%p)*pow(q,-1,p)%p for j,p in enumerate(v.Q[:2])])
    return result


def phase(ct,secret):
    residues=[];qs=v.Q[:len(ct[0])];M=prod(qs)
    for j,q in enumerate(qs):
        acc=(ct[0][j]+ct[1][j]*secret[j]%q)%q
        residues.append(v.ntt(acc,q,v.G[j],True))
    a=sum(r.astype(object)*(M//q)*pow(M//q,-1,q) for r,q in zip(residues,qs))%M
    return np.where(a>M//2,a-M,a)


def trial(path,seed,evaluated):
    path.mkdir(parents=True,exist_ok=False);lower(sys.argv[2],path)
    rng,secret,m,tw,itw,keys=setup(seed,[]);v.keygen(m,secret,rng)
    slots=np.zeros(v.N,dtype=np.int64);slots[:32]=rng.integers(-20,21,32)
    v.encrypt(m,'a',slots,secret,rng);ct=v.extract(m,'a',2);want=slots%v.T;B=INPUT_BOUND
    if evaluated:
        # Use the independent full ring oracle to prepare a genuine
        # relinearized product. Native verification below concerns Mod.
        ct=v.relin_reference(m,v.mult(ct,ct));store(m,'a',ct)
        want=want*want%v.T;B=v.N*B*B+SWITCH_BOUND
    level=Level(3,B);out=drop(level);assert max(map(abs,centered_phase(ct,secret)))<=B
    q=v.Q[2];v.imm(m,'it_mod_qLast_2',-pow(v.T,-1,q)*v.R%q)
    for j,p in enumerate(v.Q[:2]):v.imm(m,f'iq_mod_qLast_2_{j}',pow(q,-1,p)*v.R%p)
    # Extend only the fixture's scalar-immediate classifier; same native
    # validator, output sink set and exact coefficient comparison.
    original=check.grouped
    def grouped(mem):
        extra={k:int(a[0]) for k,a in mem.items() if k.startswith(('it_mod_qLast_','iq_mod_qLast_'))}
        assert all(np.all(mem[k]==x) for k,x in extra.items())
        ps,ims=original({k:a for k,a in mem.items() if k not in extra});return ps,{**ims,**extra}
    check.grouped=grouped
    ref={};expected=independent_drop(ct);store(ref,'z',expected)
    try:got,stats=check.run(path,m,tw,itw,ref,'modeler')
    finally:check.grouped=original
    observed=[[v.load(got,'z',k,j) for j in range(2)] for k in range(2)]
    after=phase(observed,secret);actual=max(map(abs,after));assert actual<=out.bound
    decoded=v.ntt(np.array(after%v.T,dtype=np.int64),v.T,3)*pow(out.factor,-1,v.T)%v.T
    np.testing.assert_array_equal(decoded,want)
    stats.update(validation='PASS',seed=seed,evaluated_input=evaluated,slots_checked=v.N,actual_phase_bound=str(actual),plan=select(B,1))
    assert stats['coefficients_checked']==2*2*v.N
    (path/'verified.json').write_text(json.dumps(stats,indent=2)+'\n');return stats


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    out=Path(sys.argv[3]);out.mkdir(parents=True,exist_ok=False)
    samples=[]
    for evaluated in (False,True):
        for seed in (2701,2702):samples.append(trial(out/f'{int(evaluated)}-{seed}',seed,evaluated))
    summary=dict(status='PASS',scope='standalone native Mod via typed Kerngen; Mapper CSV and hardware not qualified',samples=samples,verified_trials=len(samples),coefficients_checked=sum(x['coefficients_checked'] for x in samples),slots_checked=sum(x['slots_checked'] for x in samples))
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
