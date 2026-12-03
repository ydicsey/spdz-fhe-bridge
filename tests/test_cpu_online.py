"""Regression for the hosted online measurement failure (PR #36)."""
import sys
from pathlib import Path
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from verify_batch_online import execution_ms


@pytest.mark.parametrize('text,want',[
    ('Execution: 118.578ms\n',118.578),
    ('Setup: 4ms\nExecution: 42ms\nSUCCESS\n',42),
    ('Execution: 1.25e+2ms\r\n',125),
    ('Execution: 0ms\n',0),
])
def test_native_execution_measurement(text,want):
    assert execution_ms(text)==want


@pytest.mark.parametrize('text',[
    '', 'SUCCESS\n', 'Execution: nanms\n', 'Execution: infms\n',
    'Execution: -1ms\n', 'Execution: nonsensems\n',
    'Execution: 1ms\nExecution: 2ms\n',
])
def test_reject_missing_ambiguous_or_invalid_measurement(text):
    with pytest.raises(ValueError,match='Modeler Execution measurement'):
        execution_ms(text)
