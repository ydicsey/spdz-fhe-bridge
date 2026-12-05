"""Restricted public-matrix compiler, native MP-SPDZ post-DCE graph to Intel CSV.
HEIR-inspired BSGS + cost-driven same-source rotation grouping; not a general FHE compiler.
All values are fixed-context BGV NTT/Montgomery, under one test key. Public constants only.
"""
from pathlib import Path
from collections import Counter
from functools import lru_cache
import csv, json, re, sys
import numpy as np

import os
D=Path(os.environ.get('FHE_RESULTS_DIR', Path(__file__).resolve().parents[1]/'results')).resolve()
N,T,ORBIT=16384,65537,8192
PREFIX=['BGV','16384','4']
PUBLIC_DOT_MODES = ('joint', 'bsgs', 'naive')

def require(ok, msg):
    if not ok: raise ValueError(msg)

def reg(r):
    m=re.fullmatch(r'([sc])(\d+)(?:\((\d+)\))?',r)
    require(m is not None,'register syntax')
    p,b,w=m.groups(); return [p+str(int(b)+i) for i in range(int(w or 1))]

def source(path, *, public_dot=False):
    events=json.loads(Path(path).read_text()); graphs=[e for e in events if e['event']=='graph']
    require(len(graphs)==1,'only one basic block supported')
    graph=graphs[0]; ds=[e for e in events if e['event']=='dce' and e['id']==graph['id']]
    require(len(ds)==1 and not ds[0]['only_ldint'],'full native DCE required')
    d=ds[0]; nodes=[x for x in graph['nodes'] if x['node'] in d['remaining']]
    cst={}; secret={}; defnodes={}; stages=[]; inp=None; opened=None; printed=False; ended=False
    clear_literal = None
    bias = None
    edge=set(map(tuple,d['edges']))
    for x in nodes:
        k=x['class']; a=x['asm']; defs=x['defs']; uses=x['uses']; ident=x['node']
        require(not ended,'instruction after output')
        if k=='ldsi':
            if public_dot:
                require(not stages, 'public weights must be defined before the dot product')
            m=re.fullmatch(r'ldsi (s\d+), (-?\d+)',a)
            require(m and defs==[m[1]] and not uses and m[1] not in cst,'invalid public constant')
            cst[m[1]]=int(m[2])%T; defnodes[m[1]]=ident
        elif public_dot and k=='ldi':
            m = re.fullmatch(r'ldi (c\d+), (-?\d+)', a)
            require(clear_literal is None and bias is None and opened is None
                    and m and defs == [m[1]] and not uses, 'public bias requires one direct scalar ldi')
            clear_literal = (m[1], int(m[2]), ident)
        elif k=='vinputmixed':
            m=re.fullmatch(r'vinputmixed (\d+), 3, 0, (s\d+\(\d+\)), (\d+)',a)
            require(m and inp is None and defs==[m[2]] and not uses,'only one secret vector input')
            n=int(m[1]); require(n==len(reg(m[2])) and n>=2 and n<=64 and ORBIT%n==0,'unsupported orbit layout')
            inp=dict(reg=m[2],n=n,party=int(m[3]));secret[m[2]]=ident
            if public_dot:
                require(inp['party']==0, 'public dot requires an input owned by party 0')
        elif k=='matmuls':
            a=a.split(', ')
            require(len(a)==7 and a[0]=='matmuls 6' and a[1:4]==defs+uses and len(defs)==1 and len(uses)==2,'MATMULS syntax')
            m,kdim,ncol=map(int,a[4:])
            if public_dot:
                require(inp is not None and not stages and (m,kdim,ncol)==(1,inp['n'],1),
                        'public dot requires one 1-by-n public row times the original input')
            else:
                require(inp is not None and m==kdim==inp['n'] and ncol==1,
                        'square public matrix times vector only')
            expected=inp['reg'] if not stages else stages[-1]['out']
            require(uses[1]==expected and expected in secret and (secret[expected],ident) in edge,'nonlinear or disconnected graph')
            ars=reg(uses[0]); require(len(ars)==m*kdim and all(r in cst and (defnodes[r],ident) in edge for r in ars),'matrix not proven public constants')
            require(len(reg(defs[0]))==m and defs[0] not in secret,'shape or SSA violation')
            if public_dot:
                input_lanes = set(reg(expected))
                require(not input_lanes.intersection(cst) and re.fullmatch(r's\d+', defs[0])
                        and defs[0] not in input_lanes and defs[0] not in cst,
                        'public dot requires distinct weights, input lanes and scalar result')
            stages.append(dict(matrix=np.array([cst[r] for r in ars],dtype=np.int64).reshape(m,kdim).tolist(),src=expected,out=defs[0],node=ident)); secret[defs[0]]=ident
        elif public_dot and k in ('addsi', 'addm'):
            require(stages and bias is None and opened is None and len(defs) == 1,
                    'public bias requires one addition after the dot product')
            dot = stages[0]['out']
            result = defs[0]
            require(re.fullmatch(r's\d+', result) and result not in secret and result not in cst
                    and result not in reg(inp['reg']) and (secret[dot], ident) in edge,
                    'public bias requires a fresh scalar result and the dot dependency')
            if k == 'addsi':
                m = re.fullmatch(r'addsi (s\d+), (s\d+), (-?\d+)', a)
                require(clear_literal is None and m and m[1] == result and m[2] == dot and uses == [dot],
                        'public bias requires a scalar immediate on the dot result')
                value = int(m[3])
            else:
                require(clear_literal is not None, 'public bias clear register must be defined by ldi')
                clear, value, literal_node = clear_literal
                require(uses == [dot, clear] and a == f'addm {result}, {dot}, {clear}'
                        and (literal_node, ident) in edge, 'public bias requires the direct ldi dependency')
            bias = dict(value=value % T, src=dot, out=result, node=ident, op=k)
            if clear_literal is not None:
                bias['literal_node'] = clear_literal[2]
            secret[result] = ident
        elif k==('asm_open' if public_dot else 'vasm_open'):
            require(stages and opened is None and len(defs)==1,'only final reveal allowed')
            sink = bias['out'] if bias is not None else stages[-1]['out']
            require(uses == [sink] and (secret[sink], ident) in edge, 'only final reveal allowed')
            if public_dot:
                require(re.fullmatch(r'c\d+', defs[0]) and a==f'asm_open 3, True, {defs[0]}, {uses[0]}'
                        and (clear_literal is None or defs[0] != clear_literal[0]),
                        'public dot requires a checked scalar reveal')
            else:
                require(len(reg(defs[0]))==inp['n'] and a==f"vasm_open {inp['n']}, 3, True, {defs[0]}, {uses[0]}",'unsupported reveal')
            opened=defs[0]; opnode=ident
        elif k==('print_reg_plain' if public_dot else 'vprint_reg_plain'):
            require(opened and not printed and uses==[opened] and not defs and (opnode,ident) in edge,'print contract'); printed=True; prnode=ident
            if public_dot:
                require(a==f'print_reg_plain {opened}', 'public dot requires printing the revealed scalar')
        elif k=='print_char':
            require(printed and a=='print_char 10' and not defs and not uses and (prnode,ident) in edge,'newline contract'); ended=True
        else: raise ValueError('unsupported opcode: '+str(k))
    require(inp and stages and ended,'incomplete graph')
    src = dict(input=inp,stages=stages,nodes_before=len(graph['nodes']),nodes_after=len(nodes),removed=d['removed'])
    if public_dot:
        src['output_width'] = 1
        require(clear_literal is None or bias is not None, 'public bias literal must feed the result')
        if bias is not None:
            src['bias'] = bias
    return src


def periodic_matrix(matrix, width):
    """Embed a public row in lane zero of the existing square periodic layout."""
    a = np.asarray(matrix)
    if a.shape == (width, width):
        return a
    require(a.shape == (1, width), 'linear matrix must be square or one public row')
    padded = np.zeros((width, width), dtype=a.dtype)
    padded[0] = a[0]
    return padded

def diagonals(A):
    n=len(A); A=np.asarray(A,dtype=np.int64)%T
    out={k:A[np.arange(n),(np.arange(n)+k)%n] for k in range(n)}
    # All-zero public matrix: multiply by public zero, retaining output shape.
    return {k:d for k,d in out.items() if np.any(d)} or {0:out[0]}

def chunk_cost(m): return 620 if m==1 else 276+446*m

@lru_cache(None)
def partition(m, cap):
    if not m:return (0,())
    return min((chunk_cost(k)+partition(m-k,cap)[0], (k,)+partition(m-k,cap)[1]) for k in range(1,min(m,cap)+1))

def choices(A,cap=8):
    n=len(A); active=sorted(diagonals(A)); out=[]
    for b in range(1,n+1):
        baby=sorted({k%b for k in active}-{0}); giant=sorted({k//b*b for k in active}-{0}); m=len(baby)
        for allow in (False,True):
            cost,batches=partition(m,cap) if allow else (620*m,(1,)*m)
            out.append(dict(b=b,baby=baby,giant=giant,batches=list(batches),hoist=any(x>1 for x in batches),allow=allow,active=active,estimated_pisa=cost+620*len(giant)+12*len(active)+12*(len(active)-1),decompositions=len(batches)+len(giant),rotations=m+len(giant)))
    return out

def select(A,mode,cap=8):
    c=choices(A,cap); n=len(A)
    if mode=='naive': c=[x for x in c if x['b']==n and not x['allow']]
    elif mode=='bsgs': c=[x for x in c if not x['allow']]
    elif mode=='joint': pass
    else: raise ValueError(mode)
    return min(c,key=lambda x:(x['estimated_pisa'],x['decompositions'],x['rotations'],x['b'],x['allow']))

def fusion_partition(src, cap=8):
    """Find a minimum estimated P-ISA contiguous partition of a verified linear chain.

    Only public square matrices, a single input, and final-only reveal are accepted
    by source(). Composition is over Z_T, with the same fixed layout/context.
    Keep the original graph for independent certification. Width <= 64 makes
    int64 products of canonical residues safe (64 * (T-1)**2 < 2**63).
    """
    n=src['input']['n']; stages=src['stages']; depth=len(stages)
    require(2<=n<=64 and ORBIT%n==0 and depth>0,'unsupported fusion shape')
    matrices=[]
    for stage in stages:
        a=np.asarray(stage['matrix'])
        require(a.shape==(n,n) and np.issubdtype(a.dtype,np.integer),'invalid fusion matrix')
        matrices.append(a.astype(np.int64)%T)
    # best[j] = (cost, block count, boundaries) for the first j stages.
    best=[(0,0,())]+[None]*depth
    blocks={}; candidates=[]
    for i in range(depth):
        product=np.eye(n,dtype=np.int64)
        for j in range(i+1,depth+1):
            product=(matrices[j-1]@product)%T
            selected=select(product,'joint',cap)
            cost=selected['estimated_pisa']
            blocks[i,j]=product.copy()
            candidates.append(dict(start=i,stop=j,estimated_pisa=cost,active=selected['active'],b=selected['b'],batches=selected['batches']))
            prev=best[i]; candidate=(prev[0]+cost,prev[1]+1,prev[2]+(j,))
            if best[j] is None or candidate<best[j]: best[j]=candidate
    baseline=sum(select(a,'joint',cap)['estimated_pisa'] for a in matrices)
    require(best[-1][0]<=baseline,'fusion cost exceeds unfused baseline')
    chosen=[];i=0
    for j in best[-1][2]:
        chosen.append(dict(start=i,stop=j,matrix=blocks[i,j].tolist()));i=j
    return dict(original_stages=depth,selected_stages=len(chosen),baseline_pisa=baseline,
                estimated_pisa=best[-1][0],blocks=chosen,candidates=candidates)

def build(src,mode,cap=8):
    require(1<=cap<=8,'batch capacity')
    if src.get('output_width') == 1:
        require(mode in PUBLIC_DOT_MODES and len(src['stages']) == 1,
                'public dot requires a single row and a supported linear mode')
    n=src['input']['n']; rows=[]; pts={}; shapes={'ctin':2}; counter=0; cur='ctin'; selected=[]; cnt=Counter()
    def fresh(parts):
        nonlocal counter
        counter+=1; z=f'ctv{counter}';shapes[z]=parts; return z
    def fmt(x): return f'{x}-{shapes[x]}-3'
    def emit(op,*args,shift=0):
        z=fresh(2); r=[op,*PREFIX,fmt(z),*(fmt(x) for x in args)]
        if op=='rotate':r.extend([str(pow(5,shift,2*N)),'1','3','3'])
        rows.append(r);cnt[op]+=1;return z
    def hoist(x,shifts):
        require(2<=len(shifts)<=cap,'invalid grouping')
        zs=[fresh(2) for _ in shifts]; gs=[pow(5,s,2*N) for s in shifts]
        rows.append(['hoist',*PREFIX,*(fmt(z) for z in zs),fmt(x),';'.join(map(str,gs))]);cnt['hoist']+=1;cnt['hoisted_rotations']+=len(zs);return zs
    def pt(d):
        name=f'pt{len(pts)}';pts[name]=list(map(int,d%T));shapes[name]=1;return name
    def addall(xs):
        while len(xs)>1:
            xs=[emit('add',xs[i],xs[i+1]) if i+1<len(xs) else xs[i] for i in range(0,len(xs),2)]
        return xs[0]
    fusion=fusion_partition(src,cap) if mode=='global' else None
    stages=fusion['blocks'] if fusion else src['stages']
    for stage in stages:
        A=periodic_matrix(stage['matrix'],n);diags=diagonals(A);s=select(A,'joint' if fusion else mode,cap);selected.append(s);b=s['b'];babies={0:cur};offset=0
        for batch in s['batches']:
            shifts=s['baby'][offset:offset+batch];offset+=batch
            outs=[emit('rotate',cur,shift=shifts[0])] if batch==1 else hoist(cur,shifts)
            babies.update(zip(shifts,outs))
        require(offset==len(s['baby']),'uncovered baby rotation')
        groups=[]
        for j in sorted({k//b for k in diags}):
            terms=[emit('mul',babies[k%b],pt(np.roll(diags[k],j*b))) for k in sorted(diags) if k//b==j]
            g=addall(terms);groups.append(emit('rotate',g,shift=j*b) if j else g)
        cur=addall(groups)
    cost = sum(x['estimated_pisa'] for x in selected)
    if 'bias' in src:
        bias = src['bias']['value']
        require(src.get('output_width') == 1 and type(bias) is int and 0 <= bias < T,
                'public bias requires a scalar field residue')
        stripe = np.zeros(n, dtype=np.int64)
        stripe[0] = bias
        cur = emit('add', cur, pt(stripe))
        # Per active limb and native unit, ADD on c0 and COPY of c1.
        cost += 12
    plan=dict(n=n,mode=mode,src=src,pts=pts,output=cur,rows=rows,selected=selected,estimated_pisa=cost,counts=dict(cnt))
    if fusion:
        require(plan['estimated_pisa']==fusion['estimated_pisa'],'fusion emission cost mismatch')
        plan['fusion']=fusion
    certify(plan);return plan

def interpret(plan,x):
    """Interpret *emitted trace*, not selected plan's claimed layout. x may be all basis vectors."""
    n=plan['n']; val={'ctin':np.asarray(x,dtype=np.int64)}; val.update({k:np.asarray(v,dtype=np.int64) for k,v in plan['pts'].items()})
    shape={'ctin':2,**{k:1 for k in plan['pts']}}; gs={pow(5,i,2*N):i for i in range(n)}
    def sym(f):
        a,p,r=f.split('-');require(r=='3' and a in val and int(p)==shape[a],'invalid trace input');return a
    def store(f,a):
        z,p,r=f.split('-');require(p=='2' and r=='3' and z not in val,'invalid output SSA');val[z]=a%T;shape[z]=2
    for row in plan['rows']:
        op,*ctx=row[:4];require(ctx==PREFIX,'context mismatch')
        f=row[4:]
        if op=='hoist':
            ge=list(map(int,f[-1].split(';'))); require(2<=len(ge)<=8 and len(f)==len(ge)+2 and len(set(ge))==len(ge),'hoist arity')
            a=sym(f[-2]);require(shape[a]==2,'hoist type')
            for z,g in zip(f[:-2],ge):require(g in gs and g!=1,'wrong rotation orbit');store(z,np.roll(val[a],-gs[g],axis=-1))
        elif op=='rotate':
            require(len(f)==6 and f[3:]==['1','3','3'],'rotate shape');a=sym(f[1]);g=int(f[2]);require(shape[a]==2 and g in gs and g!=1,'rotation type');store(f[0],np.roll(val[a],-gs[g],axis=-1))
        elif op in ('add','mul'):
            require(len(f)==3,'binary arity');a,b=map(sym,f[1:])
            right_parts = 2 if op == 'add' else 1
            if op == 'add' and shape[b] == 1:
                require('bias' in plan['src'] and plan['src'].get('output_width') == 1
                        and f[0].split('-')[0] == plan['output'], 'mixed ADD requires the final scalar bias')
                right_parts = 1
            require((shape[a],shape[b])==(2,right_parts),'binary type')
            store(f[0],val[a]+val[b] if op=='add' else val[a]*val[b])
        else:raise ValueError('unsupported HE operation')
    return val[plan['output']]

def certify(p):
    # Full basis for the linear map. An affine map also needs its origin.
    n = p['n']
    witnesses = np.eye(n, dtype=np.int64)
    bias = p['src'].get('bias')
    if bias is not None:
        witnesses = np.vstack((np.zeros((1, n), dtype=np.int64), witnesses))
    want = witnesses
    for s in p['src']['stages']:want=(want@np.asarray(s['matrix']).T)%T
    width = p['src'].get('output_width', n)
    require(want.shape == (len(witnesses), width), 'logical linear-map output width mismatch')
    if bias is not None:
        require(width == 1, 'public bias requires a scalar result')
        want = (want + bias['value']) % T
    got = interpret(p, witnesses)
    require(got.shape == (len(witnesses), n) and np.array_equal(got[:, :width], want)
            and not np.any(got[:, width:]), 'symbolic linear-map mismatch or nonzero padding')
    return len(witnesses) * n

if __name__=='__main__':
    for name in sys.argv[1:]:
        src=source(D/f'{name}_graph.json')
        (D/f'{name}_candidates.json').write_text(json.dumps([choices(x['matrix']) for x in src['stages']],indent=2)+'\n')
        for mode in ('naive','bsgs','joint'):
            p=build(src,mode);d=D/f'{name}_{mode}';d.mkdir(exist_ok=True)
            (d/'plan.json').write_text(json.dumps(p,indent=2)+'\n')
            with (d/'trace.csv').open('w') as f:
                w=csv.writer(f,lineterminator='\n');w.writerow(['op','scheme','n','key_rns','output','input0','input1']);w.writerows(p['rows'])
            print(name,mode,p['estimated_pisa'],[(s['b'],s['batches']) for s in p['selected']])
