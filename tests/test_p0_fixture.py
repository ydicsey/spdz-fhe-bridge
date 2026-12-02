"""Check the streamed fixture is byte-identical to the previous eager serializer."""
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from p0_fixture import grouped,write_fixture


def test_stream_equivalent(tmp_path):
    m={'ct0_0_0_0':np.array([0,1,2],dtype=np.uint64),'ct0_0_0_1':np.array([3,4,5],dtype=np.uint64),
       'one':np.ones(3,dtype=np.uint64),'ct1_1_0_1':np.array([8,9,10]),'ct1_1_0_0':np.array([6,7,8])}
    inputs,imm=grouped(m);outputs,_=grouped({'out_0_0_0':np.array([4,3,2]),'out_0_0_1':np.array([1,0,2])})
    metadata={'immediate':imm,'RNS_modulus':[17,19]}
    path=tmp_path/'fixture.json';digest=write_fixture(path,metadata,inputs,outputs)
    eager=lambda p:{k:np.concatenate([a[0],a[1]]).tolist() for k,a in p.items()}
    expected=json.dumps({'metadata':metadata,'input':eager(inputs),'output':eager(outputs)},separators=(',',':')).encode()
    assert path.read_bytes()==expected
    assert digest==hashlib.sha256(expected).hexdigest()


def test_missing_unit_rejected():
    with pytest.raises(AssertionError):grouped({'ct0_0_0_0':np.ones(3)})


def test_nonconstant_immediate_rejected():
    with pytest.raises(AssertionError):grouped({'one':np.array([1,2])})


@pytest.mark.parametrize('width',[64,128,256])
def test_same_workload(width):
    cases=Path(__file__).resolve().parents[1]/'cases'
    baseline=(cases/'sumprod16.mpc').read_text()
    assert (cases/f'sumprod{width}.mpc').read_text()==baseline.replace('size=16',f'size={width}')
