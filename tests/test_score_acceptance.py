"""Scalar control semantics and rejection of mismatched timed comparisons."""
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compiler as linear
from noise import pack_period
import validate as v
from verify_score_online import check_pair, scalar_phase, scalar_plan, scalar_reference


def test_scalar_reference_matches_modular_score_and_padding():
    graph = Path(__file__).parent / 'fixtures' / 'public_score_clear_graph.json'
    src = linear.source(graph, public_dot=True)
    plan = scalar_plan(src)
    assert plan['estimated_pisa'] == 96 and scalar_phase(src)['qualified']
    rng = np.random.default_rng(8301)
    sk = rng.integers(-1, 2, v.N)
    secret = [v.ntt(sk, q, g) for q, g in zip(v.QS, v.GS)]
    memory = {}
    for name, value in zip(plan['inputs'], [65536, 7, 11, 3]):
        v.encrypt(memory, name, pack_period([value, 0, 0, 0]), secret, rng)
    result = scalar_reference(plan, memory)
    np.testing.assert_array_equal(v.decrypt(result, plan['output'], secret), pack_period([13, 0, 0, 0]))


@pytest.mark.parametrize('field,corrupt', [
    ('input_sha256', 'different logical input'),
    ('score', 14),
    ('coefficients_checked', 98303),
])
def test_pair_rejects_disagreement_or_incomplete_validation(field, corrupt):
    sample = dict(seed=9401, input_sha256='same logical input', score=13, validation='PASS',
                  coefficients_checked=98304, slots_checked=16384, server_expected_outputs=0)
    a, b = dict(sample, mode='scalar-p0'), dict(sample, mode='fhecc')
    check_pair([a, b])
    b[field] = corrupt
    with pytest.raises(AssertionError):
        check_pair([a, b])
