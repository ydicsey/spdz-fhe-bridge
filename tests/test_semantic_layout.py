import copy,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from semantic_ir import Layout,CipherType,translation_masks,conversion_matrix,lower,certify_layout,make_ir,validate_ir,Emitter
from compiler import interpret,T,source

@pytest.mark.parametrize('period,n',[(4,2),(8,8),(16,8),(32,8),(64,16)])
def test_conversion_basis(period,n):
    rng=np.random.default_rng(period+n)
    for _ in range(4):
        a,b=[Layout(period,tuple(map(int,rng.choice(period,n,replace=False)))) for _ in range(2)]
        x=a.embed(np.eye(n,dtype=np.int64));expected=b.embed(np.eye(n,dtype=np.int64))
        masks=translation_masks(a,b)
        assert np.array_equal(sum(np.roll(x,-k,axis=-1)*v for k,v in masks.items())%T,expected)
        assert np.array_equal(x@conversion_matrix(a,b).T,expected)
        e=Emitter(8);z,c=e.convert('ctin',a,b)
        p=dict(n=period,rows=e.rows,pts=e.pts,output=z)
        assert np.array_equal(interpret(p,x),expected)
        assert c['estimated_pisa']==e.cost

@pytest.mark.parametrize('positions',[(0,0),(0,8),(-1,2),(0,True),(1,)])
def test_bad_layout(positions):
    with pytest.raises(ValueError):Layout(8,positions)

def test_uniform_shift():
    a=Layout(8,(0,1,2,3));b=Layout(8,(2,3,4,5));e=Emitter(8);z,c=e.convert('ctin',a,b)
    assert c['kind']=='uniform-shift' and e.cost==620 and len(e.rows)==1 and not e.pts
    assert np.array_equal(interpret(dict(n=8,rows=e.rows,pts=e.pts,output=z),a.embed(np.arange(4))),b.embed(np.arange(4)))

def test_identity():
    a=Layout(8,(0,2,4,6));e=Emitter(8);assert e.convert('ctin',a,a)[0]=='ctin' and e.cost==0

def test_native_graph_import():
    src=source(Path(__file__).parent/'fixtures/matvec8_graph.json');profile=dict(period=16,input=list(range(8)),stages=[list(range(0,16,2))],output=list(range(7,-1,-1)))
    with pytest.raises(ValueError,match='unqualified explicit layout plan'):lower(src,profile)
    p=lower(src,profile,allow_absorb=True);assert certify_layout(p)==128;assert p['semantic_ir']['lowering']=='absorb-conversions' and len(p['requested_semantic_ir']['nodes'])==4
    for field,value in [('components',3),('active_rns',2),('key_id','wrong'),('representation','coeff')]:
        q=copy.deepcopy(p);q['semantic_ir']['nodes'][1]['type'][field]=value
        with pytest.raises(ValueError):certify_layout(q)
    q=copy.deepcopy(p);q['semantic_ir']['nodes'][1]['operands']=['missing']
    with pytest.raises(ValueError):certify_layout(q)
    q=copy.deepcopy(p);q['semantic_ir']['nodes'][1]['type']['layout']['positions'][0]=1
    with pytest.raises(ValueError):certify_layout(q)
    # Corrupt every plaintext mask coefficient to make even a valid-looking trace fail.
    q=copy.deepcopy(p);q['pts']={k:[0]*16 for k in q['pts']}
    with pytest.raises(ValueError):certify_layout(q)
    q=copy.deepcopy(p);q['layout_profile']['stages']=[]
    with pytest.raises(ValueError):certify_layout(q)

@pytest.mark.parametrize('kw',[dict(active_rns=2),dict(components=3),dict(key_id='other'),dict(representation='coefficient')])
def test_bad_type(kw):
    with pytest.raises(ValueError):CipherType(Layout(8,(0,1)),**kw)

def test_reject_extra_sink():
    src=source(Path(__file__).parent/'fixtures/matvec8_graph.json');profile=dict(period=8,input=list(range(8)),stages=[list(range(8))],output=list(range(8)))
    p=lower(src,profile);q=copy.deepcopy(p);q['rows'].append(['add','BGV','16384','4','ctleak-2-3','ctin-2-3','ctin-2-3'])
    with pytest.raises(ValueError,match='sink'):certify_layout(q)

def test_conversion_incompatible():
    with pytest.raises(ValueError):translation_masks(Layout(8,(0,1)),Layout(16,(0,1)))
    with pytest.raises(ValueError):translation_masks(Layout(8,(0,1)),Layout(8,(0,1,2)))

def test_bsgs_conversion_choice():
    a=Layout(8,(0,2,4,6));b=Layout(8,(0,1,2,3));e=Emitter(8);z,c=e.convert('ctin',a,b)
    assert c['kind']=='bsgs' and e.cost==1324 and c['direct_pisa']==1698
    assert np.array_equal(interpret(dict(n=8,rows=e.rows,pts=e.pts,output=z),a.embed(np.arange(4))),b.embed(np.arange(4)))
