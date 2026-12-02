"""Conservative fixed-test-context output-level planner for BGV.

A drop divides the coefficient phase by q_last modulo the remaining
product and changes the plaintext factor by q_last^{-1} modulo t.
Only a two-component terminal drop from 3 to 2 active limbs is qualified
here. No lowered-level key switching or security estimation is implied.
"""
from dataclasses import dataclass, asdict
from math import prod
import validate as v


@dataclass(frozen=True)
class Level:
    limbs: int
    bound: int
    factor: int = 1

    def __post_init__(self):
        if (type(self.limbs) is not int or self.limbs not in (2,3)
                or type(self.bound) is not int or self.bound<0
                or self.bound>prod(v.Q[:self.limbs])//2
                or type(self.factor) is not int or not 0<self.factor<v.T):
            raise ValueError('unqualified BGV level state')

    @property
    def limit(self):return prod(v.Q[:self.limbs])//2


def drop(level):
    if level.limbs!=3:raise ValueError('only qualified 3-to-2 terminal drop supported')
    q=v.Q[2]
    # c'_k=(c_k+t*delta_k)/q modulo Q'. delta in [0,q-1].
    # s ternary: ||delta_0+delta_1*s||_inf <= (q-1)*(1+N).
    bound=(level.bound+v.T*(q-1)*(1+v.N)+q-1)//q
    return Level(2,bound,level.factor*pow(q,-1,v.T)%v.T)


def select(input_bound, outputs, max_extra_pisa=140, max_output_bytes=None):
    """Enumerate exact finite terminal policy; minimize transmitted limbs.

    Output bytes count dense u32 coefficients only, not protocol overhead.
    Additional operations counted by verified native Mod kernel (140/drop).
    """
    if type(outputs) is not int or outputs<=0 or type(max_extra_pisa) is not int or max_extra_pisa<0:
        raise ValueError('invalid budget')
    if max_output_bytes is not None and (type(max_output_bytes) is not int or max_output_bytes<=0):raise ValueError('invalid output byte budget')
    base=Level(3,input_bound)
    choices=[(base,0)]
    try:choices.append((drop(base),140*outputs))
    except ValueError:pass
    rows=[]
    for level,cost in choices:
        size=outputs*2*level.limbs*v.N*4
        rows.append(dict(level=asdict(level),extra_pisa=cost,output_bytes=size,qualified=cost<=max_extra_pisa and (max_output_bytes is None or size<=max_output_bytes)))
    valid=[x for x in rows if x['qualified']]
    if not valid:raise ValueError('no qualified terminal level policy')
    return dict(policy='terminal-output-level-v1',selected=min(valid,key=lambda x:(x['output_bytes'],x['extra_pisa'])),candidates=rows,security='NOT_ESTIMATED')
