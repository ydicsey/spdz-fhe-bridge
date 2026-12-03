"""Pure row permutation, exact liveness and full P6 certificate replay."""
import copy,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import layout_search as p6
import lifetime as lt
import quadratic_ir as q

def test_independent_squares_release_early():
    e=p6.Emitter(2,1,'F')
    a,b=e.inputs
    x=e.op('mul',a,a);y=e.op('mul',b,b)
    z,w=e.relin(x),e.relin(y)
    p=dict(inputs=e.inputs,outputs=[z,w],rows=e.rows,pts=e.pts)
    s=lt.choose(p)
    assert s['before']['peak_live_components']==8
    assert s['after']['peak_live_components']==7
    assert s['after']['live_component_area']<s['before']['live_component_area']
    assert sorted(s['order'])==list(range(4))
    with pytest.raises(ValueError,match='dependencies'):
        lt.metrics(p,lt.graph(p),[2,0,1,3])

@pytest.mark.parametrize('order',['cost','prefix'])
def test_full_schedule_certificate(order):
    src=q.source(Path(__file__).parent/'fixtures/quadratic4_branches_graph.json')
    kw=dict(input_family='F',output_family='F',max_keys=1,search_order=order)
    a,c,_=p6.select(src,2,**kw)
    b,d,s=p6.select(src,2,schedule='lifetime',**kw)
    assert d['qualified'] and d['pisa']==c['pisa']==4136
    assert d['peak_live_components']<=c['peak_live_components']
    assert d['peak_live_components']==b['schedule']['after']['peak_live_components']
    assert s['schedule']=='lifetime' and p6.certify(b)==d
    broken=copy.deepcopy(b);broken['schedule']['after']['peak_live_components']-=1
    with pytest.raises(ValueError,match='metadata/emission mismatch'):p6.certify(broken)
    assert (b,d,s)==p6.select(src,2,schedule='lifetime',**kw)

def test_scheduling_keeps_hoist_atomic():
    src=q.source(Path(__file__).parent/'fixtures/quadratic4_graph.json')
    p,c,_=p6.select(src,2,input_family='P',output_family='F',schedule='lifetime')
    assert c['qualified'] and c['pisa']==2636
    assert any(r[0]=='hoist' and len(r[4:-2])>=2 for r in p['rows'])
    assert p6.certify(p)==c
