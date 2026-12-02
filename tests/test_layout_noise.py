import copy,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from semantic_ir import lower,_lower_candidate,certify_layout
from noise import phase_bound,plaintext_norm,encode_period,multiply_lift,INPUT_BOUND,SWITCH_BOUND,LIMIT,Q
from compiler import T


def stress():
    n=8
    A=[[((i*7+j*3+1)%11)-5 for j in range(n)] for i in range(n)]
    B=[[((i*3+j*7+2)%13)-6 for j in range(n)] for i in range(n)]
    src={'input':{'n':n},'stages':[{'matrix':A},{'matrix':B}]}
    profile={'period':16,'input':list(range(8)),'stages':[list(range(8)),list(range(0,16,2))],'output':list(range(7,-1,-1))}
    return src,profile


def test_original_stress_rejected_and_absorbed_qualified():
    src,profile=stress();old=_lower_candidate(src,profile)
    assert old['estimated_pisa']==12304 and not phase_bound(old)['qualified']
    with pytest.raises(ValueError,match='unqualified explicit'):lower(src,profile)
    p=lower(src,profile,allow_absorb=True)
    assert p['estimated_pisa']==7644 and p['noise']['qualified'] and certify_layout(p)==128
    assert p['semantic_ir']['nodes'][0]['type']['layout']['positions']==profile['input']
    assert p['semantic_ir']['nodes'][-1]['type']['layout']['positions']==profile['output']
    assert len(p['requested_semantic_ir']['nodes'])>len(p['semantic_ir']['nodes'])
    for mutate in ('noise','requested_semantic_ir'):
        q=copy.deepcopy(p);q.pop(mutate)
        with pytest.raises(ValueError):certify_layout(q)


def test_reject_even_absorbed_when_bound_too_large():
    src,profile=stress();src['stages']*=3;profile['stages']*=3
    with pytest.raises(ValueError,match='both explicit and absorbed'):lower(src,profile,allow_absorb=True)


def test_integer_bounds_and_encoding():
    assert Q==488498645124929813216493569 and LIMIT==Q//2
    assert INPUT_BOUND==98305 and SWITCH_BOUND==4283701924
    assert plaintext_norm((0,0,0,0))==0
    assert plaintext_norm((1,0,1,0))==int(np.abs(encode_period((1,0,1,0))).sum())
    # Negacyclic wrap: x^(N-1) times x = -1, not cyclic +1.
    n=16384;a=np.zeros(n,dtype=object);a[-1]=LIMIT;p=np.zeros(n,dtype=np.int64);p[1]=2
    z=multiply_lift(a,p);assert z[0]==-2*LIMIT and all(x==0 for x in z[1:])
