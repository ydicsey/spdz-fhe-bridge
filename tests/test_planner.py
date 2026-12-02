"""Fast tests: no native binaries needed. Native correctness is a separate required job."""
import copy, sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from compiler import source,build,certify,partition,select,T

@pytest.fixture
def src():return source(Path(__file__).parent/'fixtures/matvec8_graph.json')

def test_reference_costs(src):
    plans=[build(src,m) for m in ('naive','bsgs','joint')]
    assert [p['estimated_pisa'] for p in plans]==[4520,2660,2414]
    assert [p['selected'][0]['b'] for p in plans]==[8,2,4]
    assert [certify(p) for p in plans]==[64,64,64]

def test_no_hoist_when_disabled(src):
    p=build(src,'joint',1);assert 'hoist' not in p['counts'];assert p['estimated_pisa']==2660

@pytest.mark.parametrize('n',[2,4,8,16,32,64])
def test_random_matrix_basis(n):
    rng=np.random.default_rng(n)
    A=rng.integers(-5,6,(n,n)); A[rng.random((n,n))<.3]=0
    src={'input':{'n':n},'stages':[{'matrix':A.tolist()}]}
    for mode in ('naive','bsgs','joint'):
        assert certify(build(src,mode))==n*n

@pytest.mark.parametrize('A',[np.zeros((8,8),dtype=int),np.eye(8,dtype=int)])
def test_zero_identity(src,A):
    src['stages'][0]['matrix']=A.tolist();p=build(src,'joint');assert certify(p)==64 and 'hoist' not in p['counts']

def test_invalid_diagonal(src):
    p=build(src,'joint');pt=next(iter(p['pts']));p['pts'][pt][0]=(p['pts'][pt][0]+1)%T
    with pytest.raises(ValueError):certify(p)

def test_wrong_rotation_order(src):
    p=build(src,'joint');row=next(r for r in p['rows'] if r[0]=='hoist');gs=row[-1].split(';');row[-1]=';'.join(gs[::-1])
    with pytest.raises(ValueError):certify(p)
