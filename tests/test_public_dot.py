"""Contract and padding regressions for the public-weight scalar dot product."""
import json
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compiler as linear
import unified_driver as driver

GRAPH = Path(__file__).parent / 'fixtures' / 'public_dot4_graph.json'


def test_public_dot_plan_matches_scalar_and_zero_padding():
    selected, decision = driver.select_path(GRAPH, contract=driver.PUBLIC_DOT_CONTRACT)
    plan = selected['plan']
    assert decision['source_kind'] == 'public-dot'
    assert (decision['width'], decision['output_width']) == (4, 1)
    assert plan['src']['stages'][0]['matrix'] == [[1, 65535, 3, 4]]
    assert selected['physical_abi']['output_period_lanes'] == [0]
    assert selected['proof']['qualified']
    assert decision['selected'] == 'public-dot-joint'
    assert selected['estimated_pisa'] == min(c['estimated_pisa'] for c in decision['candidates'])
    np.testing.assert_array_equal(linear.interpret(plan, [65536, 7, 11, 3]), [30, 0, 0, 0])

    # Lane zero still contains the right scalar if an otherwise unused lane
    # becomes nonzero. The full-period basis check must reject that trace.
    simple = linear.build(plan['src'], 'naive')
    simple['pts']['pt0'][1] = 1
    got = linear.interpret(simple, [65536, 7, 11, 3])
    assert got[0] == 30 and got[1] != 0
    with pytest.raises(ValueError, match='padding'):
        linear.certify(simple)


def test_public_dot_zero_weights_keep_the_scalar_shape():
    src = linear.source(GRAPH, public_dot=True)
    src['stages'][0]['matrix'] = [[0, 0, 0, 0]]
    plan = linear.build(src, 'joint')
    assert linear.certify(plan) == 16
    np.testing.assert_array_equal(linear.interpret(plan, [65536, 4, 8, 2]), [0, 0, 0, 0])


def test_public_dot_requires_its_scalar_contract_and_batch_one():
    with pytest.raises(ValueError, match='square public matrix'):
        driver.select_path(GRAPH)
    with pytest.raises(ValueError, match='batch=1'):
        driver.select_path(GRAPH, 2, contract=driver.PUBLIC_DOT_CONTRACT)
    with pytest.raises(ValueError, match='1-by-n'):
        driver.select_path(GRAPH.with_name('matvec8_graph.json'), contract=driver.PUBLIC_DOT_CONTRACT)


@pytest.mark.parametrize('mutation,message', [
    ('owner', 'party 0'),
    ('secret-weights', 'not proven public'),
    ('missing-weight-edge', 'not proven public'),
    ('aliased-result', 'distinct weights'),
    ('unchecked-reveal', 'checked scalar reveal'),
    ('mismatched-print', 'printing the revealed scalar'),
])
def test_public_dot_rejects_invalid_source(tmp_path, mutation, message):
    graph, dce = json.loads(GRAPH.read_text())
    nodes = graph['nodes']
    if mutation == 'owner':
        nodes[0]['asm'] = 'vinputmixed 4, 3, 0, s0(4), 1'
    elif mutation == 'secret-weights':
        nodes[5].update(uses=['s0(4)', 's0(4)'], asm='matmuls 6, s12, s0(4), s0(4), 1, 4, 1')
    elif mutation == 'missing-weight-edge':
        dce['edges'].remove([2, 5])
    elif mutation == 'aliased-result':
        nodes[5].update(defs=['s4'], asm='matmuls 6, s4, s4(4), s0(4), 1, 4, 1')
    elif mutation == 'unchecked-reveal':
        nodes[6]['asm'] = 'asm_open 3, False, c0, s12'
    else:
        nodes[7]['asm'] = 'print_reg_plain c1'
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps([graph, dce]))
    with pytest.raises(ValueError, match=message):
        driver.select_path(path, contract=driver.PUBLIC_DOT_CONTRACT)
