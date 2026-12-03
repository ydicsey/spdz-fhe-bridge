import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import validate as v
from level_modulus import Level,drop,select
from noise import INPUT_BOUND,SWITCH_BOUND

@pytest.mark.parametrize('bound',[INPUT_BOUND,v.N*INPUT_BOUND**2+SWITCH_BOUND])
def test_terminal_drop(bound):
    out=drop(Level(3,bound));assert out.limbs==2 and out.factor*v.Q[2]%v.T==1
    assert out.bound<=out.limit
    assert select(bound,1)['selected']['output_bytes']==2*2*v.N*4

def test_factor_and_budget():
    out=drop(Level(3,INPUT_BOUND,7));assert out.factor*v.Q[2]%v.T==7
    assert select(INPUT_BOUND,4,max_extra_pisa=560)['selected']['extra_pisa']==560
    assert select(INPUT_BOUND,4,max_extra_pisa=559)['selected']['level']['limbs']==3
    with pytest.raises(ValueError,match='no qualified'):select(INPUT_BOUND,4,0,4*2*2*v.N*4)
    with pytest.raises(ValueError,match='only qualified'):drop(out)

def test_unqualified():
    with pytest.raises(ValueError,match='unqualified'):Level(3,10**40)
    with pytest.raises(ValueError,match='unqualified'):drop(Level(3,Level(3,0).limit))
    with pytest.raises(ValueError,match='unqualified'):Level(3,1,0)
    with pytest.raises(ValueError,match='invalid budget'):select(INPUT_BOUND,0)
