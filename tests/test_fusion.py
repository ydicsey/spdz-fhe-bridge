"""Exact chain partition and original-graph certificate regressions."""
import copy,itertools,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from compiler import build,certify,fusion_partition,select,T

def chain(*mats):
    return {'input':{'n':len(mats[0])},'stages':[{'matrix':a.tolist()} for a in mats]}

def test_order_and_original_graph():
    a=np.array([[1,2],[3,4]]);b=np.array([[0,1],[1,0]])
    src=chain(a,b);original=copy.deepcopy(src);p=build(src,'global')
    assert src==original and p['src']==original
    assert p['fusion']['selected_stages']==1
    assert p['fusion']['blocks'][0]['matrix']==(b@a%T).tolist()
    assert certify(p)==4
    pt=next(iter(p['pts']));p['pts'][pt][0]=(p['pts'][pt][0]+1)%T
    with pytest.raises(ValueError,match='linear-map mismatch'):certify(p)

def test_densification_rejected():
    a=np.zeros((8,8),dtype=np.int64);b=a.copy();i=np.arange(8)
    for k in (5,6):a[i,(i+k)%8]=1
    for k in (0,4):b[i,(i+k)%8]=1
    p=build(chain(a,b),'global');f=p['fusion']
    assert f['selected_stages']==2
    assert f['estimated_pisa']==f['baseline_pisa']==1860
    assert next(c['estimated_pisa'] for c in f['candidates'] if c['start']==0 and c['stop']==2)==1872

@pytest.mark.parametrize('n,depth',[(2,1),(4,3),(8,4),(8,5),(16,3)])
def test_dp_against_exhaustive(n,depth):
    rng=np.random.default_rng(n*100+depth)
    matrices=[rng.integers(-T+1,T,(n,n)) for _ in range(depth)]
    src=chain(*matrices);f=fusion_partition(src)
    costs=[]
    for bits in itertools.product((False,True),repeat=depth-1):
        a=np.eye(n,dtype=np.int64);cost=0
        for i,m in enumerate(matrices):
            a=(m@a)%T
            if i==depth-1 or bits[i]:cost+=select(a,'joint')['estimated_pisa'];a=np.eye(n,dtype=np.int64)
        costs.append(cost)
    assert f['estimated_pisa']==min(costs)
    assert certify(build(src,'global'))==n*n

@pytest.mark.parametrize('depth',[2,4,8,16,32])
def test_deep_chain_symbolic(depth):
    rng=np.random.default_rng(depth);a=rng.integers(-3,4,(8,8));b=rng.integers(-3,4,(8,8));src=chain(*[a if i%2==0 else b for i in range(depth)])
    p=build(src,'global');assert p['estimated_pisa']<=build(src,'joint')['estimated_pisa'];assert certify(p)==64

def test_zero_and_identity():
    a=np.eye(8,dtype=np.int64);b=np.zeros((8,8),dtype=np.int64);p=build(chain(a,b,a),'global');assert p['fusion']['selected_stages']==1;assert p['estimated_pisa']==12
