"""Reproduce a rejected explicit-layout plan using the synthetic ring oracle.
No native evaluator timing or key export; record first incorrect plaintext
and, for a multiplication, prove any centered-modulus wrap by exact lift.
Usage: python tools/diagnose_layout_noise.py BIN SDK graph.json profile.json SEED report.json
"""
import json,sys
from pathlib import Path
import numpy as np
import validate as v
from compiler import source
from semantic_ir import _lower_candidate
from noise import centered_phase,multiply_lift,phase_bound,pack_period,encode_period,Q,LIMIT
from test_native import setup,store,rot,perm
from hoisted_rotation import inverse_keys
from check_rotate import ref_switch


def diagnose(p,seed):
    standard={int(r[6]) for r in p['rows'] if r[0]=='rotate'}
    hoisted={int(g) for r in p['rows'] if r[0]=='hoist' for g in r[-1].split(';')}
    rng,secret,m,tw,itw,keys=setup(seed,standard|hoisted)
    hkeys={g:inverse_keys(m,secret,g,rng) for g in sorted(hoisted)}
    x=np.random.default_rng(seed+9900).integers(-20,21,p['src']['input']['n'])
    slots=np.zeros(p['n'],dtype=np.int64);slots[p['layout_profile']['input']]=x%v.T
    v.encrypt(m,'ctin',pack_period(slots),secret,rng)
    ct={'ctin':v.extract(m,'ctin',2)};want={'ctin':slots};pts={k:encode_period(a) for k,a in p['pts'].items()}
    ptntt={k:[[v.ntt(a,q,g) for q,g in zip(v.Q,v.G)]] for k,a in pts.items()}
    gs={pow(5,i,2*v.N):i for i in range(p['n'])};name=lambda f:f.split('-')[0]
    phases={'ctin':centered_phase(ct['ctin'],secret)}
    def check(i,op,z,a,b=None):
        phase=centered_phase(ct[z],secret);phases[z]=phase
        obs=v.ntt(np.asarray(phase%v.T,dtype=np.int64),v.T,3)
        mismatches=int(np.count_nonzero(obs!=pack_period(want[z])))
        if not mismatches:return None
        r=dict(row=i,op=op,value=z,slot_mismatches=mismatches,centered_max_abs=str(max(map(abs,phase))))
        if op=='mul':
            lifted=multiply_lift(phases[a],pts[b]);wrapped=(lifted+LIMIT)%Q-LIMIT
            # Q odd, symmetric centered interval [-LIMIT,LIMIT].
            assert np.array_equal(wrapped,phase),'ring-oracle lift mismatch'
            r.update(lift_max_abs=str(max(map(abs,lifted))),wrapped_coefficients=int(np.count_nonzero(lifted!=phase)),exact_lift_mod_q_matches=True)
        return r
    assert np.array_equal(v.ntt(np.asarray(phases['ctin']%v.T,dtype=np.int64),v.T,3),pack_period(slots))
    for i,r in enumerate(p['rows']):
        op=r[0];z=name(r[4]);a=name(r[5]);b=None
        if op=='hoist':
            a=name(r[-2]);outputs=[]
            for f,g in zip(r[4:-2],map(int,r[-1].split(';'))):
                z=name(f);switched=ref_switch(hkeys[g],ct[a]);ct[z]=[[a0[perm(g)] for a0 in c] for c in switched];want[z]=np.roll(want[a],-gs[g]);outputs.append(z)
        else:
            outputs=[z]
            if op=='rotate':g=int(r[6]);ct[z]=rot(ct[a],g,keys);want[z]=np.roll(want[a],-gs[g])
            elif op=='mul':b=name(r[6]);ct[z]=v.mult(ct[a],ptntt[b]);want[z]=want[a]*np.asarray(p['pts'][b])%v.T
            elif op=='add':b=name(r[6]);ct[z]=v.add(ct[a],ct[b]);want[z]=(want[a]+want[b])%v.T
            else:raise ValueError(op)
        for z in outputs:
            bad=check(i,op,z,a,b)
            if bad:return dict(seed=seed,static=phase_bound(p),first_incorrect=bad,scope='independent synthetic ring oracle; no native timing')
    return dict(seed=seed,static=phase_bound(p),first_incorrect=None,scope='independent synthetic ring oracle; no native timing')

if __name__=='__main__':
    graph,profile,seed,out=sys.argv[3:];p=_lower_candidate(source(graph),json.loads(Path(profile).read_text()))
    result=diagnose(p,int(seed));Path(out).write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
