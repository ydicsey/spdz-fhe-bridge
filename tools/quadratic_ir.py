"""Restricted quadratic SSA DAG; fixed test BGV context, native MUL/RELIN.
Logical polynomial degree and ciphertext component count are separate.
"""
import json,re
from pathlib import Path
from collections import Counter
import numpy as np
from compiler import N,T,ORBIT,PREFIX,reg,require
from semantic_ir import Layout,CipherType,Emitter,matrix_plan
from noise import LIMIT,INPUT_BOUND,SWITCH_BOUND,plaintext_norm,Q


def source(path):
    events=json.loads(Path(path).read_text());graphs=[e for e in events if e['event']=='graph']
    require(len(graphs)==1,'one basic block required');g=graphs[0]
    ds=[e for e in events if e['event']=='dce' and e['id']==g['id']]
    require(len(ds)==1 and not ds[0]['only_ldint'],'full DCE required');d=ds[0];edge=set(map(tuple,d['edges']))
    nodes=[x for x in g['nodes'] if x['node'] in d['remaining']];cst={};defs={};used_regs=set();ops=[];inp=None;opened=None;printed=False;ended=False;deg={}
    def define(r,ident,degree):
        require(len(reg(r))==n and r.startswith('s') and not set(reg(r))&used_regs,'invalid SSA vector definition')
        used_regs.update(reg(r));defs[r]=ident;deg[r]=degree
    for x in nodes:
        k,a,dd,uu,i=[x[z] for z in ('class','asm','defs','uses','node')];require(not ended,'instruction after final output')
        if k=='ldsi':
            m=re.fullmatch(r'ldsi (s\d+), (-?\d+)',a);require(opened is None and m and dd==[m[1]] and not uu and m[1] not in used_regs,'invalid public constant')
            cst[m[1]]=int(m[2])%T;defs[m[1]]=i;used_regs.add(m[1]);continue
        if k=='vinputmixed':
            m=re.fullmatch(r'vinputmixed (\d+), 3, 0, (s\d+\(\d+\)), (\d+)',a)
            require(m and inp is None and dd==[m[2]] and not uu and opened is None,'one secret vector input required')
            n=int(m[1]);require(2<=n<=16 and ORBIT%n==0,'quadratic width must divide orbit, 2..16');define(m[2],i,1);inp=dict(reg=m[2],n=n,party=int(m[3]));continue
        require(inp is not None,'missing input')
        if k in ('vadds','muls','matmuls'):
            require(opened is None and len(dd)==1 and len(uu)==2,'invalid operation arity')
            out=dd[0];args=uu if k!='matmuls' else uu[1:];require(all(r in deg and (defs[r],i) in edge for r in args),'missing secret dependency')
            if k=='vadds':
                require(a==f'vadds {n}, {out}, {uu[0]}, {uu[1]}','invalid ADD syntax');op='add';degree=max(deg[r] for r in args);extra={}
            elif k=='muls':
                require(a==f'muls 4, {n}, {out}, {uu[0]}, {uu[1]}' and x.get('muls_lanes')==[n],'invalid MUL syntax');op='mul';degree=sum(deg[r] for r in args);extra={};require(degree<=2,'logical polynomial degree exceeds two')
            else:
                require(a==f'matmuls 6, {out}, {uu[0]}, {uu[1]}, {n}, {n}, 1','invalid public matvec syntax');rs=reg(uu[0]);require(len(rs)==n*n and all(r in cst and (defs[r],i) in edge for r in rs),'matrix not proven public');op='matvec';degree=deg[args[0]];extra={'matrix':np.array([cst[r] for r in rs]).reshape(n,n).tolist()}
            define(out,i,degree);ops.append(dict(op=op,out=out,operands=args,node=i,degree=degree,**extra))
        elif k=='vasm_open':
            require(ops and opened is None and len(dd)==len(uu)==1 and uu[0] in deg and (defs[uu[0]],i) in edge and len(reg(dd[0]))==n and a==f'vasm_open {n}, 3, True, {dd[0]}, {uu[0]}','final reveal contract');opened=dd[0];output=uu[0];open_node=i
        elif k=='vprint_reg_plain':
            require(opened and not printed and not dd and uu==[opened] and (open_node,i) in edge and a==f'vprint_reg_plain {n}, {opened}','print contract');printed=True;pr=i
        elif k=='print_char':
            require(printed and not dd and not uu and a=='print_char 10' and (pr,i) in edge,'newline contract');ended=True
        else:raise ValueError('unsupported quadratic opcode '+k)
    require(ended and any(o['op']=='mul' for o in ops),'quadratic application required')
    return dict(input=inp,ops=ops,output=output)


def reference(src,x):
    val={src['input']['reg']:np.asarray(x,dtype=np.int64)%T}
    for o in src['ops']:
        a,*rest=[val[r] for r in o['operands']]
        val[o['out']]=((a@np.asarray(o['matrix'],dtype=np.int64).T) if o['op']=='matvec' else a+rest[0] if o['op']=='add' else a*rest[0])%T
    return val


def witnesses(n):
    # At most degree 2 over odd prime t. 0,e_i,2e_i,e_i+e_j uniquely
    # determine constant, linear, square and mixed coefficients.
    eye=np.eye(n,dtype=np.int64)
    return np.array([np.zeros(n,dtype=np.int64),*eye,*(2*eye),*(eye[i]+eye[j] for i in range(n) for j in range(i+1,n))])


def lower(src,mode,cap=8):
    require(mode in ('quadratic-immediate','quadratic-lazy'),'bad quadratic mode')
    n=src['input']['n'];layout=Layout(n,tuple(range(n)));em=Emitter(cap);parts={'ctin':2};binding={src['input']['reg']:'ctin'};converted={};typed=[]
    def emit(op,args,k):
        z=em.fresh();em.rows.append([op,*PREFIX,f'{z}-{k}-3',*(f'{a}-{parts[a]}-3' for a in args)]);parts[z]=k
        em.cost+=524 if op=='relin' else 24 if op=='mul' else 6*k
        # Native Mapper inserts copies for duplicate operands (two-part inputs).
        if len(args)==2 and args[0]==args[1]:em.cost+=6*parts[args[0]]
        return z
    def relin(x):
        if parts[x]==2:return x
        if x not in converted:converted[x]=emit('relin',[x],2)
        return converted[x]
    def node(o,z):
        ty=CipherType(layout).json();ty['components']=parts[z]
        typed.append(dict(**o,physical=z,type=ty))
    node(dict(op='input',out=src['input']['reg'],operands=[],degree=1),'ctin')
    for o in src['ops']:
        args=[binding[r] for r in o['operands']];op=o['op']
        if op=='mul':
            require(all(parts[a]==2 for a in args),'MUL requires two components');z=emit('mul',args,3)
            if mode=='quadratic-immediate':z=relin(z)
        elif op=='add':
            if parts[args[0]]!=parts[args[1]]:args=[relin(a) for a in args]
            z=emit('add',args,parts[args[0]])
        elif op=='matvec':
            a=relin(args[0]);z=em.append(matrix_plan(np.asarray(o['matrix'],dtype=np.int64),cap),a);parts[z]=2
        else:raise ValueError(op)
        binding[o['out']]=z;node(o,z)
    out=relin(binding[src['output']]);p=dict(mode=mode,src=src,n=n,rows=em.rows,pts=em.pts,output=out,bindings=binding,typed_nodes=typed,estimated_pisa=em.cost,counts=dict(Counter(r[0] for r in em.rows)))
    cert=certify(p,check_noise=False);p['noise']=cert['noise'];require(p['noise']['qualified'],'unqualified quadratic plan: phase bound exceeds centered modulus');certify(p);return p


def certify(p,check_noise=True):
    n=p['src']['input']['n'];require(p['n']==n and 2<=n<=16 and ORBIT%n==0,'width');x=witnesses(n);w=reference(p['src'],x);val={'ctin':x};parts={'ctin':2};degree={'ctin':1};bound={'ctin':INPUT_BOUND};cost=0;used=set();outs=set();first=None
    for k,a in p['pts'].items():
        require(k not in val and isinstance(a,list) and len(a)==n and all(type(z) is int and 0<=z<T for z in a),'invalid plaintext');val[k]=np.asarray(a,dtype=np.int64);parts[k]=1;degree[k]=0;bound[k]=plaintext_norm(tuple(a))
    gs={pow(5,i,2*N):i for i in range(1,n)}
    def read(f):
        a,k,r=f.split('-');require(a in val and str(parts[a])==k and r=='3','invalid operand type');used.add(a);return a
    def write(f,y,k,d,b):
        nonlocal first
        z,c,r=f.split('-');require(z not in val and c==str(k) and r=='3' and d<=2,'invalid SSA output/degree');val[z]=y%T;parts[z]=k;degree[z]=d;bound[z]=b;outs.add(z)
        if b>LIMIT and first is None:first={'row':i,'op':op,'bound':str(b)}
    for i,row in enumerate(p['rows']):
        op=row[0];require(row[1:4]==PREFIX,'context mismatch');f=row[4:]
        if op in ('rotate','hoist'):
            if op=='rotate':require(len(f)==6 and f[3:]==['1','3','3'],'rotation shape');a=read(f[1]);zz=f[:1];gg=[int(f[2])];cost+=620
            else:gg=list(map(int,f[-1].split(';')));zz=f[:-2];require(2<=len(gg)<=8 and len(zz)==len(gg) and len(set(gg))==len(gg),'hoist arity');a=read(f[-2]);cost+=276+446*len(gg)
            require(parts[a]==2 and all(g in gs for g in gg),'rotation type/element')
            for z,g in zip(zz,gg):write(z,np.roll(val[a],-gs[g],axis=-1),2,degree[a],bound[a]+SWITCH_BOUND)
        elif op=='relin':
            require(len(f)==2,'relin arity');a=read(f[1]);require(parts[a]==3,'relin requires 3 components');write(f[0],val[a],2,degree[a],bound[a]+SWITCH_BOUND);cost+=524
        elif op in ('mul','add'):
            require(len(f)==3,'binary arity');a,b=map(read,f[1:]);k,l=parts[a],parts[b]
            if a==b:cost+=6*k
            if op=='add':require(k==l and k in (2,3),'mixed-component ADD');write(f[0],val[a]+val[b],k,max(degree[a],degree[b]),bound[a]+bound[b]);cost+=6*k
            elif (k,l)==(2,1):write(f[0],val[a]*val[b],2,degree[a],bound[a]*bound[b]);cost+=12
            else:require((k,l)==(2,2),'CT MUL requires two parts');write(f[0],val[a]*val[b],3,degree[a]+degree[b],N*bound[a]*bound[b]);cost+=24
        else:raise ValueError('unknown quadratic HE op')
    require(outs-used=={p['output']} and set(p['pts'])<=used and parts[p['output']]==2 and 'ctin' in used,'invalid final sink')
    require(cost==p['estimated_pisa'] and p['counts']==dict(Counter(r[0] for r in p['rows'])),'cost/count mismatch');require(np.array_equal(val[p['output']],w[p['src']['output']]),'quadratic output mismatch')
    original=[dict(op='input',out=p['src']['input']['reg'],operands=[],degree=1),*p['src']['ops']];require(len(original)==len(p['typed_nodes']),'typed node count')
    require(set(p['bindings'])==set(w),'binding domain');layout=Layout(n,tuple(range(n)))
    for o,node in zip(original,p['typed_nodes']):
        z=p['bindings'][o['out']];ty=CipherType(layout).json();ty['components']=parts[z];require(node==dict(**o,physical=z,type=ty) and degree[z]==o['degree'] and np.array_equal(val[z],w[o['out']]),'typed boundary mismatch')
    noise=dict(model='fixed-ternary-quadratic-phase-v1',qualified=first is None,modulus=str(Q),limit=str(LIMIT),first_unqualified=first,output_bound=str(bound[p['output']]))
    if check_noise:require(noise['qualified'] and p.get('noise')==noise,'unqualified or altered quadratic phase certificate')
    return dict(witnesses=len(x),boundary_values=len(x)*n*len(original),noise=noise)
