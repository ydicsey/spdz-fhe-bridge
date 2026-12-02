import copy,json,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import quadratic_ir as q
from compiler import T

FIX=Path(__file__).parent/'fixtures'

@pytest.fixture
def src():return q.source(FIX/'quadratic4_graph.json')


def test_lazy_relin_native_cost(src):
    a,b=[q.lower(src,'quadratic-'+m) for m in ('immediate','lazy')]
    assert [p['estimated_pisa'] for p in (a,b)]==[2480,1962]
    assert [p['counts']['relin'] for p in (a,b)]==[2,1]
    assert all(q.certify(p)['witnesses']==15 and p['noise']['qualified'] for p in (a,b))
    # Lazy preserves 3 components through homogeneous addition, but
    # relinearizes before the matvec and its rotations/CT-PT operations.
    assert [n['type']['components'] for n in b['typed_nodes']]==[2,2,3,3,3,2]


def test_mixed_degree_add_legalized():
    src=q.source(FIX/'quadratic4_mixed_graph.json');p=q.lower(src,'quadratic-lazy')
    assert p['counts']['relin']==1 and p['estimated_pisa']==1908
    assert [n['degree'] for n in p['typed_nodes']]==[1,1,2,2,2]
    assert p['typed_nodes'][3]['type']['components']==2


def test_real_dense_presquare_rejected():
    src=q.source(FIX/'quadratic4_unqualified_graph.json')
    for m in ('quadratic-immediate','quadratic-lazy'):
        with pytest.raises(ValueError,match='phase bound exceeds'):q.lower(src,m)


def test_quadratic_witnesses_not_just_basis():
    for n in (2,4,8,16):
        x=q.witnesses(n);assert len(x)==(n+1)*(n+2)//2
        # x^2 and x coincide on zero and all ordinary basis vectors;
        # the quadratic certificate must distinguish both this and cross terms.
        assert np.all((x[:n+1,0]**2-x[:n+1,0])%T==0)
        assert np.any((x[:,0]**2-x[:,0])%T!=0)
        assert np.any(x[:,0]*x[:,1]!=0)
        # Recover a random complete quadratic polynomial using the samples.
        rng=np.random.default_rng(n);c=int(rng.integers(T));l=rng.integers(T,size=n);s=rng.integers(T,size=n);pairs=[(i,j) for i in range(n) for j in range(i+1,n)];mix=rng.integers(T,size=len(pairs))
        y=(c+x@l+(x*x)@s+sum((a*x[:,i]*x[:,j] for (i,j),a in zip(pairs,mix))))%T
        got_s=(y[n+1:2*n+1]-2*y[1:n+1]+y[0])*pow(2,-1,T)%T
        got_l=(y[1:n+1]-y[0]-got_s)%T
        got_mix=np.array([(y[2*n+1+k]-y[i+1]-y[j+1]+y[0])%T for k,(i,j) in enumerate(pairs)])
        assert y[0]==c and np.array_equal(got_s,s) and np.array_equal(got_l,l) and np.array_equal(got_mix,mix)


@pytest.mark.parametrize('mutation',['mask','type','noise','degree','sink','relin_shape','binding'])
def test_certificate_rejects_corruption(src,mutation):
    p=q.lower(src,'quadratic-lazy')
    if mutation=='mask':p['pts'][next(iter(p['pts']))][0]=(p['pts'][next(iter(p['pts']))][0]+1)%T
    elif mutation=='type':p['typed_nodes'][2]['type']['key_id']='wrong'
    elif mutation=='noise':p['noise']['output_bound']='0'
    elif mutation=='degree':p['typed_nodes'][2]['degree']=1
    elif mutation=='sink':p['rows'].append(['add','BGV','16384','4','extra-2-3','ctin-2-3','ctin-2-3'])
    elif mutation=='relin_shape':next(r for r in p['rows'] if r[0]=='relin')[5]='ctin-2-3'
    else:p['bindings'][p['src']['ops'][1]['out']]='ctin'
    with pytest.raises(ValueError):q.certify(p)


def test_native_import_rejects_cubic_and_missing_edges(tmp_path):
    events=json.loads((FIX/'quadratic4_graph.json').read_text());g=next(e for e in events if e['event']=='graph');d=next(e for e in events if e['event']=='dce');m=[o for o in g['nodes'] if o['class']=='muls'];first,second=m
    second['uses'][0]=first['defs'][0];second['asm']='muls 4, 4, '+', '.join(second['defs']+second['uses']);d['edges'].append([first['node'],second['node']]);f=tmp_path/'graph.json';f.write_text(json.dumps(events))
    with pytest.raises(ValueError,match='degree exceeds'):q.source(f)
    events=json.loads((FIX/'quadratic4_graph.json').read_text());d=next(e for e in events if e['event']=='dce');d['edges']=[e for e in d['edges'] if e!=[16,18]];f.write_text(json.dumps(events))
    with pytest.raises(ValueError,match='missing secret dependency'):q.source(f)
