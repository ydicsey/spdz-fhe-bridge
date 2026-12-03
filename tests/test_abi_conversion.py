"""Full-slot linear proof, exact ABI expansion and fail-closed phase gate."""
import copy,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import abi_conversion as abi
from noise import LIMIT,SLOTS

@pytest.mark.parametrize('direction',abi.DIRECTIONS)
@pytest.mark.parametrize('n,b',[(2,1),(4,2),(4,8),(4,32)])
def test_full_basis(direction,n,b):
    p,c=abi.plan(direction,n,b)
    assert c['qualified'] and c['basis_samples']==b and c['slots_per_basis']==16384
    e=abi.expand(p)
    assert len(e['inputs'])==len(e['outputs'])==n
    assert e['pisa']==c['pisa'] and len(e['rows'])==n*len(p['rows'])
    a=abi.embedding(np.arange(b),n,b,'anchor')
    assert np.array_equal(a[SLOTS[n*np.arange(b)]],np.arange(b))
    assert np.count_nonzero(a)==(b-1)*8192//(n*b)
    assert not set(e['inputs'])&set(e['outputs'])

@pytest.mark.parametrize('direction',abi.DIRECTIONS)
def test_hoist_cost_not_worse(direction):
    a,c=abi.plan(direction,4,8)
    b,d=abi.plan(direction,4,8,hoist=False)
    assert c['pisa']<=d['pisa'] and c['output_bound']==d['output_bound']

def test_cross_orbit_and_phase_rejection():
    p,c=abi.plan('natural-to-anchor',4,4)
    # Natural slot 1 is in the other orbit. At least one odd-coset
    # Galois element is needed; a power-of-five-only converter is wrong.
    assert any(g%4==3 for g in c['standard_ge']+c['hoisted_ge'])
    with pytest.raises(ValueError,match='unqualified ABI'):
        abi.plan('natural-to-anchor',4,4,input_bound=LIMIT)

@pytest.mark.parametrize('bad',['mask','rotation','sink','cost','direction','bounds'])
def test_certificate_corruption(bad):
    p,_=abi.plan('natural-to-anchor',4,4)
    if bad=='mask':p['pts'][next(iter(p['pts']))].append(16384)
    elif bad=='rotation':
        r=next(r for r in p['rows'] if r[0] in ('rotate','hoist'))
        if r[0]=='rotate':r[6]='2'
        else:r[-1]=';'.join(['2',*r[-1].split(';')[1:]])
    elif bad=='sink':p['output']='ctin'
    elif bad=='cost':p['pisa_per_feature']+=1
    elif bad=='direction':p['direction']='anchor-to-natural'
    else:p['input_bound']='0'
    with pytest.raises(ValueError):abi.certify(p)

@pytest.mark.parametrize('n,b',[(4,0),(4,3),(4,64),(3,2)])
def test_invalid_shapes(n,b):
    with pytest.raises(ValueError,match='unsupported ABI tile'):abi.plan('anchor-to-natural',n,b)
