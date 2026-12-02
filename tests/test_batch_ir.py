"""Feature-major legality, exact degree-two witnesses and tiling contracts."""
import copy,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import batch_ir as b
import quadratic_ir as q
from compiler import T

FIX=Path(__file__).parent/'fixtures'

@pytest.fixture
def branches():return q.source(FIX/'quadratic4_branches_graph.json')


def test_dense_presquare_layout_qualifies():
    src=q.source(FIX/'quadratic4_unqualified_graph.json')
    with pytest.raises(ValueError,match='phase bound exceeds'):q.lower(src,'quadratic-lazy')
    t=b.select(src,'global');p=b.expand(src,t,128,128)
    assert p['estimated_pisa']==2912 and b.certify(p)['qualified']
    assert p['input_ciphertexts']==p['output_ciphertexts']==4
    assert t['counts']['relin']==4
    assert int(t['certificate']['max_bound'])<int(t['certificate']['limit'])


def test_global_placement_branches(branches):
    a,g=[b.select(branches,m) for m in ('immediate','global')]
    assert [x['estimated_pisa'] for x in (a,g)]==[5872,4136]
    assert [x['counts']['relin'] for x in (a,g)]==[8,4]
    assert g['search']['assignments']==g['search']['qualified']==32
    # Deferred RELIN crosses both public matvecs and the three-component join.
    assert any(r[0]=='mul' and r[4].endswith('-3-3') and r[6].endswith('-1-3') for r in g['rows'])
    assert any(r[0]=='add' and r[4].endswith('-3-3') for r in g['rows'])
    assert all(r[0]=='relin' for r in g['rows'][-4:])
    # Two distinct dense presquare maps; verify at least one true cross term.
    e=np.eye(4,dtype=np.int64)
    ref=lambda x:q.reference(branches,x)[branches['output']]
    assert any(np.any((ref(e[i]+e[j])-ref(e[i])-ref(e[j]))%T) for i in range(4) for j in range(i+1,4))


@pytest.mark.parametrize('batch,tile',[(1,1),(7,3),(128,1),(128,128),(16384,16384)])
def test_exact_tiling(branches,batch,tile):
    t=b.select(branches,'global');p=b.expand(branches,t,batch,tile);assert b.certify(p)['qualified']
    assert [i for g in p['groups'] for i in range(g['start'],g['stop'])]==list(range(batch))
    assert p['estimated_pisa']==t['estimated_pisa']*((batch+tile-1)//tile)


@pytest.mark.parametrize('bad',['weight','sink','row','binding','certificate','tile','group','component','context'])
def test_corruption_rejected(branches,bad):
    t=b.select(branches,'global');p=b.expand(branches,t,5,3)
    if bad=='weight':p['template']['pts'][next(iter(t['pts']))]+=1
    elif bad=='sink':p['template']['outputs'][0]=p['template']['inputs'][0]
    elif bad=='row':p['rows'][0][5]=p['rows'][1][5]
    elif bad=='binding':p['template']['bindings'][branches['output']].reverse()
    elif bad=='certificate':p['template']['certificate']['max_bound']='0'
    elif bad=='tile':p['tile']=6
    elif bad=='group':p['groups'][1]['start']=2
    elif bad=='component':p['template']['rows'][0][4]='ct1-3-3'
    else:p['template']['rows'][0][1]='CKKS'
    with pytest.raises(ValueError):b.certify(p)


def test_resource_rejection(branches):
    s=copy.deepcopy(branches)
    # Huge weights, while the fixed parameter tuple and ternary bound stay unchanged.
    for o in s['ops']:
        if o['op']=='matvec':o['matrix']=[[32768]*4 for _ in range(4)]
    with pytest.raises(ValueError,match='no qualified'):b.select(s,'global')


def test_zero_padded_lanes(branches):
    x=np.zeros((3,4),dtype=np.int64);assert np.all(q.reference(branches,x)[branches['output']]==0)


def test_shared_fixture_writer(tmp_path):
    # The exact serializer used by the scaling branch; retain schema and bytes.
    import json
    from p0_fixture import grouped,write_fixture,file_sha256
    memory={'x_0':np.array([1,2],dtype=np.uint64),'x_1':np.array([3,4],dtype=np.uint64),'one':np.ones(2,dtype=np.uint64)}
    polys,imm=grouped(memory);metadata={'immediate':imm};p=tmp_path/'fixture.json'
    digest=write_fixture(p,metadata,polys,polys)
    expected=json.dumps({'metadata':metadata,'input':{'x':[1,2,3,4]},'output':{'x':[1,2,3,4]}},separators=(',',':'))
    assert p.read_text()==expected and digest==file_sha256(p)
