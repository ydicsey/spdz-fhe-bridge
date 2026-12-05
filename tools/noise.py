"""Conservative coefficient-phase bound for the fixed *test* BGV context.
Not a security estimator or a general BGV noise model. Assumes the existing
ternary secret/errors, CRT-selector digits, and native switch conventions.
"""
import math
from functools import lru_cache
import numpy as np
import validate as v

Q = math.prod(v.Q)
LIMIT = Q // 2
# Each switch digit has canonical coefficients in [0,q_i-1], and key error
# is t times a ternary polynomial. Mod-P correction polys have coefficients
# in [0,P-1]; the target secret (possibly automorphed) is ternary.
SWITCH_BOUND = v.T * (v.N * sum(q-1 for q in v.Q) + (v.special-1)*(1+v.N)) // v.special
INPUT_BOUND = v.T + v.T//2
ORBIT = 8192
SLOTS = np.array([(pow(5,i,2*v.N)-1)//2 for i in range(ORBIT)])


def pack_period(x):
    if len(x)==0 or ORBIT%len(x): raise ValueError('invalid periodic packing')
    a=np.zeros(v.N,dtype=np.int64);a[SLOTS]=np.tile(x,ORBIT//len(x));return a


def encode_period(x):
    c=v.ntt(pack_period(x)%v.T,v.T,3,True)
    return np.where(c>v.T//2,c-v.T,c)


@lru_cache(maxsize=4096)
def plaintext_norm(x):
    return int(np.abs(encode_period(x)).sum())


def phase_bound(plan):
    """Exact Python-int propagation of sufficient absolute phase bounds.
    Values exceeding LIMIT are *unqualified*, not necessarily incorrect.
    Must be used only after verifying the restricted trace and type contract.
    """
    norms={k:plaintext_norm(tuple(x)) for k,x in plan['pts'].items()}
    b={'ctin':INPUT_BOUND}; first=None
    for i,row in enumerate(plan['rows']):
        op=row[0];f=row[4:];name=lambda x:x.split('-')[0]
        if op=='hoist':
            outputs=[name(x) for x in f[:-2]]; value=b[name(f[-2])]+SWITCH_BOUND
        elif op=='rotate':outputs=[name(f[0])];value=b[name(f[1])]+SWITCH_BOUND
        elif op=='mul':outputs=[name(f[0])];value=b[name(f[1])]*norms[name(f[2])]
        elif op=='add':
            outputs = [name(f[0])]
            right = name(f[2])
            # The two-component BGV factor is 1. A public add changes only
            # c0 by the centered plaintext lift; bound its max coefficient.
            added_bound = (int(np.abs(encode_period(plan['pts'][right])).max())
                           if right in plan['pts'] else b[right])
            value = b[name(f[1])] + added_bound
        else:raise ValueError('unsupported phase-bound operation '+op)
        for z in outputs:
            b[z]=value
            if value>LIMIT and first is None:first=dict(row=i,op=op,value=z,bound=str(value))
    return dict(model='fixed-ternary-phase-linf-v1',qualified=first is None,
                modulus=str(Q),limit=str(LIMIT),input_bound=str(INPUT_BOUND),switch_bound=str(SWITCH_BOUND),
                output_bound=str(b[plan['output']]),max_bound=str(max(b.values())),first_unqualified=first)


def centered_phase(ct,secret):
    """Exact centered CRT phase, for synthetic-key diagnostics only."""
    residues=[]
    for j,(q,g) in enumerate(zip(v.Q,v.G)):
        a=np.zeros(v.N,dtype=np.int64);s=np.ones(v.N,dtype=np.int64)
        for part in ct:a=(a+part[j]*s%q)%q;s=s*secret[j]%q
        residues.append(v.ntt(a,q,g,True))
    a=sum(r.astype(object)*(Q//q)*pow(Q//q,-1,q) for r,q in zip(residues,v.Q))%Q
    return np.where(a>LIMIT,a-Q,a)


def multiply_lift(phase,pt):
    """Exact negacyclic convolution with centered plaintext coefficients."""
    a=np.asarray(phase,dtype=object);z=np.zeros(v.N,dtype=object)
    for i in np.flatnonzero(pt):
        i=int(i);c=int(pt[i]);z[i:]+=a[:v.N-i]*c
        if i:z[:i]-=a[v.N-i:]*c
    return z
