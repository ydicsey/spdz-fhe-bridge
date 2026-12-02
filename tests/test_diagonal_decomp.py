"""Native diagonal decomposition count model; real Mapper tests in CI."""
import sys,copy
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import layout_search as p6
import quadratic_ir as q

@pytest.mark.parametrize('search',['cost','prefix'])
def test_backend_count_and_certificate(search):
    src=q.source(Path(__file__).parent/'fixtures/quadratic4_graph.json')
    kw=dict(input_family='P',output_family='F',search_order=search)
    a,c,_=p6.select(src,2,**kw)
    b,d,s=p6.select(src,2,backend_decomp='diagonal',**kw)
    assert a['rows']==b['rows'] and c['pisa']==2636 and d['pisa']==2540
    assert c['pisa']-d['pisa']==48*sum(r[0] in ('relin','hoist') for r in b['rows'])
    assert d['qualified'] and c['max_bound']==d['max_bound']
    assert s['backend_decomp']=='diagonal' and p6.certify(b)==d
    broken=copy.deepcopy(b);del broken['backend_decomp']
    with pytest.raises(ValueError,match='cost mismatch'):p6.certify(broken)
