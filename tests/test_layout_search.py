"""P6 cross-family conversions, exact finite search and sound tile witnesses."""
import copy,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import layout_search as p6
import quadratic_ir as q
from compiler import T
FIX=Path(__file__).parent/'fixtures'


def src(name='quadratic4'):
    return q.source(FIX/(name+'_graph.json'))


@pytest.fixture(scope='module')
def hybrid():
    return p6.select(src(),2,input_family='P',output_family='F')


def test_hybrid_beats_uniform_with_identical_endpoints(hybrid):
    p,c,s=hybrid
    u,uc,us=p6.select(src(),2,input_family='P',output_family='F',uniform=True)
    assert c['qualified'] and uc['qualified']
    assert (c['pisa'],uc['pisa'])==(2636,4292)
    assert c['input_ciphertexts']==uc['input_ciphertexts']==1
    assert c['output_ciphertexts']==uc['output_ciphertexts']==4
    assert c['witnesses']==45 and c['evaluation_keys']==4
    assert any(e['target']=='F' and e['to']!='output' for e in p['conversions'])
    assert all(e['to']=='output' for e in u['conversions'])
    assert s['assignments']==512 and s['cost_pruned']>0


@pytest.mark.parametrize('name,kw',[
    ('quadratic4',dict(input_family='P',output_family='F')),
    ('quadratic4_unqualified',dict(input_family='F',output_family='P')),
    ('quadratic4_branches',dict(input_family='F',output_family='F',max_keys=1)),
])
def test_cost_pruning_matches_exhaustive(name,kw):
    a,ac,s=p6.select(src(name),2,**kw)
    b,bc,e=p6.select(src(name),2,search_order='exhaustive',**kw)
    assert a==b and ac==bc
    assert s['assignments']==e['assignments']
    assert s['cost_pruned']>0 and e['cost_pruned']==0
    for report in (s,e):
        assert report['qualified']+report['cost_pruned']+sum(report['rejections'].values())==report['assignments']
    assert all(x['pisa']>ac['pisa'] for x in s['candidates'] if x['status']=='cost-pruned')
    if name.endswith('branches'):
        assert ac['pisa']==4136 and ac['evaluation_keys']==1 and ac['relins']==4
        assert e['qualified']==32 and e['rejections']=={'unqualified-phase':4032,'resource-limit':32}


def test_dense_negative_and_auto_layout():
    s=src('quadratic4_unqualified')
    with pytest.raises(ValueError,match='no qualified'):
        p6.select(s,2,input_family='P',output_family='P',uniform=True)
    a,c,_=p6.select(s,2)
    assert set(a['layouts'].values())=={'F'} and a['output_family']=='F'
    assert c['pisa']==2912 and c['evaluation_keys']==1
    p,c,_=p6.select(s,2,input_family='F',output_family='P')
    assert c['pisa']==4808 and c['qualified'] and p['conversions'][-1]['source']=='F'


@pytest.mark.parametrize('kw',[dict(max_inputs=0),dict(max_outputs=0),dict(max_keys=0),dict(max_live_components=1)])
def test_infeasible_resource_limits(kw):
    with pytest.raises(ValueError,match='no qualified'):p6.select(src(),2,**kw)


@pytest.mark.parametrize('bad',['mask','constant','sink','binding','metadata','context','component','degree','period'])
def test_corruption_rejected(hybrid,bad):
    p=copy.deepcopy(hybrid[0]);pts=p['pts'];mask=next(z for z in pts if pts[z]['kind']=='period')
    if bad=='mask':pts[mask]['value'][0]^=1
    elif bad=='constant':pts[mask]={'kind':'constant','value':T}
    elif bad=='sink':p['outputs'].pop()
    elif bad=='binding':p['bindings'][p['src']['output']].reverse()
    elif bad=='metadata':p['conversions'][0]['target']='P'
    elif bad=='context':p['rows'][0][1]='CKKS'
    elif bad=='component':p['rows'][0][4]=p['rows'][0][4].rsplit('-',2)[0]+'-1-3'
    elif bad=='degree':p['rows'].append(['mul','BGV','16384','4','extra-3-3',p['outputs'][0]+'-2-3',p['inputs'][0]+'-2-3'])
    else:p['period']=7
    with pytest.raises(ValueError):p6.certify(p)


def test_large_tile_witness_orbits_are_complete():
    n,b=4,32;period=n*b
    # Each full witness has a block-translation representative, including
    # mixed terms between examples. No probabilistic sampling.
    ws=p6.tile_witnesses(n,b)
    reps={np.roll(w,k*n).tobytes() for w in ws for k in range(b)}
    assert reps=={w.tobytes() for w in q.witnesses(period)}
    assert len(ws)==511 and len(ws)<len(reps)
    assert any(np.count_nonzero(w[:n]) and np.count_nonzero(w[n:]) for w in ws)


def test_large_tile_hybrid_and_symmetry_gate():
    p,c,s=p6.select(src(),32,input_family='P',output_family='F')
    assert c['pisa']==2636 and c['qualified'] and c['witnesses']==511
    assert c['witness_method']=='sample-translation-representatives'
    # A wrong block displacement preserves symmetry but crosses samples.
    broken=copy.deepcopy(p);hoist=next(row for row in broken['rows'] if row[0]=='hoist')
    ge=hoist[-1].split(';');ge[0]=str(pow(5,5,2*16384));hoist[-1]=';'.join(ge)
    with pytest.raises(ValueError,match='physical boundary mismatch'):p6.certify(broken)
    mask=next(v for v in p['pts'].values() if v['kind']=='period')
    mask['value'][4]^=1
    with pytest.raises(ValueError,match='translation symmetry'):p6.certify(p)


@pytest.mark.parametrize('batch',[0,3,64,True])
def test_unsupported_shape(batch):
    with pytest.raises(ValueError,match='unsupported shared orbit tile'):p6.select(src(),batch)
