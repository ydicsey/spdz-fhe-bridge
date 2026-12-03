"""Prefix search must agree with exact finite controls when complete."""
import sys
from pathlib import Path
import copy
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import layout_search as p6
import quadratic_ir as q

FIX=Path(__file__).parent/'fixtures'

def src(name='quadratic4'):
    return q.source(FIX/(name+'_graph.json'))

@pytest.mark.parametrize('name,kw',[
    ('quadratic4',dict(input_family='P',output_family='F')),
    ('quadratic4_unqualified',dict(input_family='F',output_family='P')),
    ('quadratic4_branches',dict(input_family='F',output_family='F',max_keys=1)),
])
def test_prefix_matches_small_exact(name,kw):
    a,c,_=p6.select(src(name),2,**kw)
    b,d,s=p6.select(src(name),2,search_order='prefix',node_budget=50000,**kw)
    assert s['complete'] and s['optimality']=='finite-model-optimal'
    assert (a,c)==(b,d)
    assert s['expanded_prefixes']>0 and s['pruned_prefixes']
    assert s['qualified']+s['cost_pruned']+sum(s['rejections'].values())==s['assignments']

def test_budget_returns_certified_incumbent_and_is_deterministic():
    kw=dict(input_family='F',output_family='F',search_order='prefix',node_budget=1)
    a,c,s=p6.select(src('quadratic4_unqualified'),2,**kw)
    assert c==p6.certify(a) and c['qualified']
    assert s['expanded_prefixes']==1 and not s['complete']
    assert s['optimality']=='budget-limited-incumbent'
    assert (a,c,s)==p6.select(src('quadratic4_unqualified'),2,**kw)

def test_no_legal_seed_is_not_a_pass():
    with pytest.raises(ValueError,match='without qualified incumbent'):
        p6.select(src(),2,input_family='P',output_family='F',max_keys=0,search_order='prefix',node_budget=1)
    with pytest.raises(ValueError,match='no qualified'):
        p6.select(src('quadratic4_unqualified'),2,input_family='P',output_family='P',uniform=True,search_order='prefix',node_budget=50000)

def test_larger_dag_exceeds_previous_cap():
    # Append a real fanout/join chain in logical SSA. Native source import
    # is separately tested with an actual .mpc in the scalable suite.
    s=copy.deepcopy(src('quadratic4_branches'))
    orig=s['output']
    for i in range(8):
        out='extra'+str(i)
        s['ops'].append(dict(op='add',out=out,operands=[s['output'],orig],node=10000+i,degree=2))
        s['output']=out
    with pytest.raises(ValueError,match='8 source SSA'):
        p6.select(s,2)
    p,c,r=p6.select(s,2,input_family='F',output_family='F',max_keys=1,search_order='prefix',node_budget=2048)
    assert len(p['layouts'])>8 and c['qualified'] and c['evaluation_keys']==1
    assert r['expanded_prefixes']<=2048 and c==p6.certify(p)

@pytest.mark.parametrize('budget',[0,50001,True])
def test_invalid_budget(budget):
    with pytest.raises(ValueError,match='node budget'):
        p6.select(src(),2,search_order='prefix',node_budget=budget)
