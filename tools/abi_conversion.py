"""Encrypted conversion between natural-slot and shared-orbit feature ABI.

One feature template, replicated independently across all feature ciphertexts.
Fixed BGV context and two components. Complete basis over declared sample
coordinates, all N slots, exact phase bound and native emitted cost.
"""
from collections import defaultdict
from functools import lru_cache
import numpy as np
from compiler import N,T,PREFIX,require,partition
from noise import ORBIT,SLOTS,INPUT_BOUND,SWITCH_BOUND,LIMIT
import validate as v

DIRECTIONS=('natural-to-anchor','anchor-to-natural')
MOD=2*N

def shape(n,b):
    require(type(n) is int and type(b) is int and 2<=n<=16 and 1<=b and n*b<=128 and ORBIT%(n*b)==0,'unsupported ABI tile')

def embedding(x,n,b,family):
    shape(n,b)
    x=np.asarray(x,dtype=np.int64)
    require(x.shape[-1]==b and family in ('natural','anchor'),'ABI shape/family')
    result=np.zeros((*x.shape[:-1],N),dtype=np.int64)
    if family=='natural':result[...,:b]=x%T
    else:
        for j in range(b):result[...,SLOTS[n*j::n*b]]=x[...,j,None]%T
    return result

@lru_cache(maxsize=128)
def permutation(g):
    require(type(g) is int and 1<=g<MOD and g%2==1,'invalid Galois element')
    a=((g*(2*np.arange(N,dtype=np.int64)+1)%MOD)-1)//2
    a.flags.writeable=False
    return a

@lru_cache(maxsize=4096)
def mask_coefficients(indices):
    a=np.zeros(N,dtype=np.int64);a[list(indices)]=1
    c=v.ntt(a,T,3,True);c=np.where(c>T//2,c-T,c)
    c.flags.writeable=False
    return c

@lru_cache(maxsize=256)
def canonical_ge(g,period):
    # Multiplying g by a member of <5^period> changes which repeated
    # anchor occurrence is used, not the logical sample. Pick the
    # deterministic smallest representative of the coset.
    return min(g*pow(5,k,MOD)%MOD for k in range(0,ORBIT,period))

def translations(direction,n,b):
    shape(n,b);require(direction in DIRECTIONS,'ABI direction')
    period=n*b;groups=defaultdict(list)
    for j in range(b):
        natural=2*j+1;anchor=pow(5,n*j,MOD)
        if direction=='natural-to-anchor':
            g=canonical_ge(natural*pow(anchor,-1,MOD)%MOD,period)
            dst=(natural*pow(g,-1,MOD)%MOD-1)//2
        else:
            g=canonical_ge(anchor*pow(natural,-1,MOD)%MOD,period)
            dst=j
        groups[g].append(dst)
    return {g:sorted(ids) for g,ids in sorted(groups.items())}

def emit(direction,n,b,*,hoist=True,input_bound=INPUT_BOUND):
    shape(n,b);require(direction in DIRECTIONS,'ABI direction')
    require(type(hoist) is bool and type(input_bound) is int and 0<input_bound<=LIMIT,'ABI bound/policy')
    groups=translations(direction,n,b)
    rows=[];pts={};serial=0;cost=0
    def fresh():
        nonlocal serial
        serial+=1;return 'ct'+str(serial)
    def field(z,k=2):return f'{z}-{k}-3'
    def rotate(a,g):
        nonlocal cost
        if g==1:return a
        z=fresh();rows.append(['rotate',*PREFIX,field(z),field(a),str(g),'1','3','3']);cost+=620;return z
    def binary(op,a,b):
        nonlocal cost
        z=fresh();rows.append([op,*PREFIX,field(z),field(a),field(b,1 if op=='mul' else 2)]);cost+=12;return z
    def reduce(xs):
        while len(xs)>1:xs=[binary('add',xs[i],xs[i+1]) if i+1<len(xs) else xs[i] for i in range(0,len(xs),2)]
        return xs[0]
    gs=[g for g in groups if g!=1];rot={1:'ctin'};offset=0
    for m in partition(len(gs),8)[1] if hoist else (1,)*len(gs):
        ss=gs[offset:offset+m];offset+=m
        if m==1:rot[ss[0]]=rotate('ctin',ss[0])
        else:
            zs=[fresh() for _ in ss];rows.append(['hoist',*PREFIX,*(field(z) for z in zs),field('ctin'),';'.join(map(str,ss))])
            cost+=276+446*m;rot.update(zip(ss,zs))
    terms=[]
    for g,mask in groups.items():
        pt='pt'+str(len(pts));pts[pt]=mask
        terms.append(binary('mul',rot[g],pt))
    out=reduce(terms)
    if direction=='natural-to-anchor':
        # Each sample has one selected representative of its disjoint
        # coset. Doubling by period fills that coset without overlap.
        k=n*b
        while k<ORBIT:
            out=binary('add',out,rotate(out,pow(5,k,MOD)));k*=2
    return dict(version='natural-anchor-v1',direction=direction,n=n,batch=b,hoist=hoist,input_bound=str(input_bound),
                rows=rows,pts=pts,output=out,pisa_per_feature=cost,translations={str(g):ids for g,ids in groups.items()})

def certify(p):
    n,b=p['n'],p['batch'];shape(n,b);direction=p['direction']
    require(direction in DIRECTIONS and p['version']=='natural-anchor-v1','ABI version/direction')
    ib=int(p['input_bound']);require(str(ib)==p['input_bound'] and 0<ib<=LIMIT,'invalid input bound')
    source,target=direction.split('-to-')
    x=np.eye(b,dtype=np.int64);val={'ctin':embedding(x,n,b,source)}
    bounds={'ctin':ib};parts={'ctin':2};used=set();defined=set();cost=0;std=set();hgs=set();first=None
    for z,idx in p['pts'].items():
        require(z not in val and isinstance(idx,list) and idx and all(type(i) is int and 0<=i<N for i in idx) and idx==sorted(set(idx)),'invalid destination mask')
        a=np.zeros(N,dtype=np.int64);a[idx]=1;val[z]=a;parts[z]=1
        bounds[z]=int(np.abs(mask_coefficients(tuple(idx))).sum())
    def read(f,k):
        z,c,r=f.split('-');require(z in val and c==str(k) and parts[z]==k and r=='3','operand type');used.add(z);return z
    def write(f,y,B):
        nonlocal first
        z,c,r=f.split('-');require(z not in val and c=='2' and r=='3','SSA/type')
        val[z]=y%T;parts[z]=2;bounds[z]=B;defined.add(z)
        if first is None and B>LIMIT:first={'row':i,'op':op,'bound':str(B)}
    for i,row in enumerate(p['rows']):
        op=row[0];require(row[1:4]==PREFIX,'context mismatch');f=row[4:]
        if op=='rotate':
            require(len(f)==6 and f[3:]==['1','3','3'],'rotation shape')
            a=read(f[1],2);g=int(f[2]);require(g!=1,'identity rotation')
            write(f[0],val[a][:,permutation(g)],bounds[a]+SWITCH_BOUND);cost+=620;std.add(g)
        elif op=='hoist':
            gs=list(map(int,f[-1].split(';')));zs=f[:-2];a=read(f[-2],2)
            require(2<=len(gs)<=8 and len(gs)==len(zs)==len(set(gs)) and 1 not in gs,'hoist shape')
            for z,g in zip(zs,gs):write(z,val[a][:,permutation(g)],bounds[a]+SWITCH_BOUND)
            hgs.update(gs);cost+=276+446*len(gs)
        elif op in ('add','mul'):
            require(len(f)==3,'binary arity');a=read(f[1],2);c=read(f[2],1 if op=='mul' else 2)
            require(a!=c,'duplicate operands not in ABI emitter')
            y=val[a]*val[c] if op=='mul' else val[a]+val[c]
            B=bounds[a]*bounds[c] if op=='mul' else bounds[a]+bounds[c]
            write(f[0],y,B);cost+=12
        else:raise ValueError('unsupported ABI operation')
    require(defined-used=={p['output']} and 'ctin' in used and set(p['pts'])<=used,'exact ABI sink/input coverage')
    require(np.array_equal(val[p['output']],embedding(x,n,b,target)),'ABI basis mismatch')
    require(cost==p['pisa_per_feature'],'cost mismatch')
    require(p==emit(direction,n,b,hoist=p['hoist'],input_bound=ib),'ABI emission metadata mismatch')
    return dict(qualified=first is None,first_unqualified=first,input_bound=str(ib),output_bound=str(bounds[p['output']]),limit=str(LIMIT),
                basis_samples=b,slots_per_basis=N,features=n,pisa_per_feature=cost,pisa=n*cost,
                standard_ge=sorted(std),hoisted_ge=sorted(hgs),evaluation_keys=len(std)+len(hgs))

def plan(direction,n,b,*,hoist=True,input_bound=INPUT_BOUND):
    p=emit(direction,n,b,hoist=hoist,input_bound=input_bound);c=certify(p)
    require(c['qualified'],'unqualified ABI conversion phase bound')
    return p,c

def expand(p):
    """Replicate independently across features; share only public masks/keys."""
    n=p['n'];rows=[];inputs=[];outputs=[]
    for i in range(n):
        prefix='f'+str(i)
        def rename(f):
            z,k,r=f.split('-');return f if z in p['pts'] else prefix+f
        inputs.append(prefix+'ctin');outputs.append(prefix+p['output'])
        for row in p['rows']:
            op=row[0];f=row[4:]
            if op=='rotate':args=[rename(f[0]),rename(f[1]),*f[2:]]
            elif op=='hoist':args=[*(rename(z) for z in f[:-1]),f[-1]]
            else:args=[rename(z) for z in f]
            rows.append([*row[:4],*args])
    return dict(rows=rows,inputs=inputs,outputs=outputs,pts=p['pts'],pisa=n*p['pisa_per_feature'])
