"""Affine witness, phase, and source provenance regressions."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compiler as linear
from noise import encode_period, phase_bound
import unified_driver as driver

GRAPH = Path(__file__).parent / 'fixtures' / 'public_score_clear_graph.json'


def test_public_bias_adds_only_to_the_scalar_and_extends_the_phase_bound():
    choice, decision = driver.select_path(GRAPH, contract=driver.PUBLIC_DOT_CONTRACT)
    plan = choice['plan']
    assert decision['output_width'] == 1
    assert plan['src']['bias']['value'] == 65520
    assert plan['rows'][-1][0] == 'add' and plan['rows'][-1][-1].endswith('-1-3')
    np.testing.assert_array_equal(linear.interpret(plan, [65536, 7, 11, 3]), [13, 0, 0, 0])
    assert linear.certify(plan) == 20
    dot = linear.build(linear.source(GRAPH.with_name('public_dot4_graph.json'), public_dot=True), 'joint')
    assert plan['estimated_pisa'] == dot['estimated_pisa'] + 12
    lift_bound = int(np.abs(encode_period([65520, 0, 0, 0])).max())
    assert int(choice['proof']['output_bound']) == int(phase_bound(dot)['output_bound']) + lift_bound


def test_basis_vectors_alone_cannot_certify_an_affine_trace():
    src = linear.source(GRAPH, public_dot=True)
    expected = linear.build(src, 'joint')
    corrupt = deepcopy(src)
    weights = corrupt['stages'][0]['matrix'][0]
    corrupt['stages'][0]['matrix'][0] = [(w + 1) % linear.T for w in weights]
    corrupt['bias']['value'] -= 1
    plan = linear.build(corrupt, 'joint')
    plan['src'] = src
    basis = np.eye(4, dtype=np.int64)
    np.testing.assert_array_equal(linear.interpret(plan, basis), linear.interpret(expected, basis))
    with pytest.raises(ValueError, match='linear-map mismatch'):
        linear.certify(plan)


def test_bias_must_leave_padding_zero():
    plan = linear.build(linear.source(GRAPH, public_dot=True), 'joint')
    bias_name = plan['rows'][-1][-1].split('-')[0]
    plan['pts'][bias_name][1] = 1
    with pytest.raises(ValueError, match='nonzero padding'):
        linear.certify(plan)


@pytest.mark.parametrize('mutation,message', [
    ('nonliteral', 'must be defined by ldi'),
    ('missing-literal-dependency', 'direct ldi dependency'),
    ('alias', 'fresh scalar result'),
    ('early-reveal', 'only final reveal'),
])
def test_scalar_bias_requires_literal_and_exact_sink(tmp_path, mutation, message):
    graph, dce = json.loads(GRAPH.read_text())
    nodes = graph['nodes']
    if mutation == 'nonliteral':
        graph['nodes'] = [node for node in nodes if node['node'] != 6]
        dce['remaining'].remove(6)
        dce['edges'].remove([6, 7])
    elif mutation == 'missing-literal-dependency':
        dce['edges'].remove([6, 7])
    elif mutation == 'alias':
        nodes[7].update(defs=['s1'], asm='addm s1, s12, c0')
    else:
        nodes[8].update(uses=['s12'], asm='asm_open 3, True, c1, s12')
        dce['edges'].remove([7, 8])
        dce['edges'].append([5, 8])
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps([graph, dce]))
    with pytest.raises(ValueError, match=message):
        driver.select_path(path, contract=driver.PUBLIC_DOT_CONTRACT)
