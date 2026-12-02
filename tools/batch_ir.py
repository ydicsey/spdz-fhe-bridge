"""Feature-major SIMD lowering of the verified quadratic SSA subset.

Each feature occupies its own ciphertext, examples occupy the natural slots.
Scalar plaintext weights are constant polynomials (no slot permutations).
Exact bounded placement search over source-vector materialization decisions.
"""
from collections import Counter
from itertools import product
import numpy as np
from compiler import N,T,PREFIX,require
from noise import INPUT_BOUND,SWITCH_BOUND,LIMIT,Q
from quadratic_ir import reference,witnesses


def center(x):
    x=int(x)%T
    return x-T if x>T//2 else x


def emit_template(src, decisions):
    n=src['input']['n'];inputs=[f'in{i}' for i in range(n)];parts={x:2 for x in inputs}
    rows=[];pts={};weights={};serial=0;reduced={};bindings={src['input']['reg']:inputs};cost=0
    def emit(op,args,k):
        nonlocal serial,cost
        serial+=1;z=f'ct{serial}';parts[z]=k
        rows.append([op,*PREFIX,f'{z}-{k}-3',*(f'{a}-{parts[a]}-3' for a in args)])
        cost+=524 if op=='relin' else 6*k if op=='add' else 6*parts[args[0]]*parts[args[1]]
        if len(args)==2 and args[0]==args[1]:cost+=6*parts[args[0]]
        return z
    def pt(w):
        w=center(w)
        if w not in weights:
            name=f'pt{len(pts)}';weights[w]=name;pts[name]=w;parts[name]=1
        return weights[w]
    def relin(x):
        if parts[x]==2:return x
        if x not in reduced:reduced[x]=emit('relin',[x],2)
        return reduced[x]
    def add(a,b):
        if parts[a]!=parts[b]:a,b=relin(a),relin(b)
        return emit('add',[a,b],parts[a])
    def sum_terms(xs):
        while len(xs)>1:xs=[add(xs[i],xs[i+1]) if i+1<len(xs) else xs[i] for i in range(0,len(xs),2)]
        return xs[0]
    for o in src['ops']:
        args=[bindings[r] for r in o['operands']];op=o['op']
        if op=='mul':
            a,b=([relin(x) for x in v] for v in args)
            zs=[emit('mul',[x,y],3) for x,y in zip(a,b)]
        elif op=='add':zs=[add(x,y) for x,y in zip(*args)]
        elif op=='matvec':
            a=args[0];require(len({parts[x] for x in a})==1,'nonuniform vector components')
            # Keep zero terms too: no source-feature sink is silently discarded.
            # Centered scalar coefficients use the exact constant polynomial.
            zs=[sum_terms([emit('mul',[x,pt(w)],parts[x]) for x,w in zip(a,r)]) for r in o['matrix']]
        else:raise ValueError(op)
        if o['out'] in decisions:zs=[relin(x) for x in zs]
        bindings[o['out']]=zs
    outputs=[relin(x) for x in bindings[src['output']]]
    return dict(rows=rows,pts=pts,inputs=inputs,outputs=outputs,bindings=bindings,estimated_pisa=cost,counts=dict(Counter(r[0] for r in rows)),decisions=sorted(decisions))


def certify_template(src,p):
    """Independent complete degree-two certificate and integer phase propagation.

    No operation couples slots, and every public plaintext is constant in *all*
    slots. The proof for one lane therefore applies to all N lanes, including
    zero-padded lanes (source is homogeneous with no additive constants).
    """
    n=src['input']['n'];require(2<=n<=16,'feature width');x=witnesses(n);want=reference(src,x)
    require(p['inputs']==[f'in{i}' for i in range(n)],'input map')
    val={z:x[:,i] for i,z in enumerate(p['inputs'])};parts={z:2 for z in val};deg={z:1 for z in val};bounds={z:INPUT_BOUND for z in val}
    for z,w in p['pts'].items():
        require(z not in val and type(w) is int and -T//2<w<=T//2,'invalid scalar weight')
        val[z]=w%T;parts[z]=1;deg[z]=0;bounds[z]=abs(w)
    used=set();outs=set();cost=0;first=None
    def read(f):
        z,k,r=f.split('-');require(z in val and k==str(parts[z]) and r=='3','invalid operand');used.add(z);return z
    for i,row in enumerate(p['rows']):
        op=row[0];require(row[1:4]==PREFIX,'context');f=row[4:];z,k,r=f[0].split('-');require(z not in val and r=='3','SSA');a=read(f[1]);pa=parts[a]
        if op=='relin':
            require(len(f)==2 and pa==3,'RELIN type');y=val[a];d=deg[a];bnd=bounds[a]+SWITCH_BOUND;pk=2;cost+=524
        else:
            require(len(f)==3,'binary arity');b=read(f[2]);pb=parts[b]
            if a==b:cost+=6*pa
            if op=='add':
                require(pa==pb and pa in (2,3),'ADD components');pk=pa;y=val[a]+val[b];d=max(deg[a],deg[b]);bnd=bounds[a]+bounds[b];cost+=6*pk
            elif op=='mul':
                require((pa,pb) in ((2,2),(2,1),(3,1)),'MUL components');pk=pa+pb-1;y=val[a]*val[b];d=deg[a]+deg[b];bnd=bounds[a]*bounds[b]*(N if pb==2 else 1);cost+=6*pa*pb
            else:raise ValueError('unsupported op')
        require(k==str(pk) and d<=2,'output type or degree');val[z]=y%T;parts[z]=pk;deg[z]=d;bounds[z]=bnd;outs.add(z)
        if bnd>LIMIT and first is None:first={'row':i,'op':op,'bound':str(bnd)}
    require(len(set(p['outputs']))==n and outs-used==set(p['outputs']) and set(p['inputs'])<=used and set(p['pts'])<=used,'exact sink/input coverage')
    require(all(parts[z]==2 for z in p['outputs']),'output component count')
    require(cost==p['estimated_pisa'] and p['counts']==dict(Counter(r[0] for r in p['rows'])),'cost mismatch')
    require(set(p['bindings'])==set(want) and p['bindings'][src['input']['reg']]==p['inputs'],'binding domain')
    for reg,expected in want.items():
        zs=p['bindings'][reg];require(len(zs)==n and len(set(zs))==n,'binding shape')
        require(np.array_equal(np.stack([val[z] for z in zs],axis=-1),expected),'source boundary mismatch '+reg)
    require(np.array_equal(np.stack([val[z] for z in p['outputs']],axis=-1),want[src['output']]),'final output mismatch')
    return dict(witnesses=len(x),boundary_values=len(x)*n*len(want),qualified=first is None,first_unqualified=first,limit=str(LIMIT),modulus=str(Q),max_bound=str(max(bounds.values())),output_bound=str(max(bounds[z] for z in p['outputs'])))


def select(src,policy):
    eligible=[o['out'] for o in src['ops'] if o['degree']==2]
    require(len(eligible)<=10,'placement search cap (10 quadratic SSA nodes)')
    require(policy in ('immediate','global'),'placement policy')
    choices=[tuple(o['out'] for o in src['ops'] if o['op']=='mul')] if policy=='immediate' else [tuple(z for z,v in zip(eligible,bits) if v) for bits in product((False,True),repeat=len(eligible))]
    best=None;qualified=0
    for decisions in choices:
        p=emit_template(src,decisions)
        try:c=certify_template(src,p)
        except ValueError as e:
            # Some placement assignments create unused reduced copies or an
            # extra sink; those are not valid native plans. Other failures are bugs.
            if 'exact sink/input coverage' not in str(e):raise
            continue
        if not c['qualified']:continue
        qualified+=1;key=(p['estimated_pisa'],p['counts'].get('relin',0),int(c['max_bound']),tuple(sorted(decisions)))
        if best is None or key<best[0]:best=(key,p,c)
    require(best is not None,'no qualified feature-major placement')
    _,p,c=best;p['certificate']=c;p['search']={'policy':policy,'assignments':len(choices),'qualified':qualified,'eligible':eligible}
    return p


def expand(src,template,batch,tile):
    require(type(batch) is int and 1<=batch<=N and type(tile) is int and 1<=tile<=batch,'batch/tile bounds')
    # Repeat the *entire* verified template for each disjoint tile. Shared
    # constants are not encrypted and have the same coefficient in every tile.
    rows=[];groups=[];n=src['input']['n'];pts=template['pts']
    for i,start in enumerate(range(0,batch,tile)):
        def bind(s):
            z,k,r=s.split('-');return f'{z if z in pts else "g"+str(i)+z}-{k}-{r}'
        rows.extend([*r[:4],*(bind(f) for f in r[4:])] for r in template['rows'])
        groups.append(dict(start=start,stop=min(batch,start+tile),prefix=f'g{i}',inputs=[f'g{i}'+z for z in template['inputs']],outputs=[f'g{i}'+z for z in template['outputs']]))
    return dict(version='feature-major-v1',batch=batch,tile=tile,src=src,template=template,groups=groups,rows=rows,estimated_pisa=template['estimated_pisa']*len(groups),input_ciphertexts=n*len(groups),output_ciphertexts=n*len(groups))


def certify(p):
    t=p['template'];c=certify_template(p['src'],t);require(c['qualified'] and c==t['certificate'],'phase certificate mismatch')
    require(p==expand(p['src'],t,p['batch'],p['tile']),'batch coverage or trace mismatch')
    return c
