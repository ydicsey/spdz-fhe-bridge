"""Finite, noise-constrained joint layout search on the quadratic SSA subset.

P packs interleaved features in one periodic orbit; F uses one ciphertext per
feature, with samples at block anchors. Both share the same physical period.
No free host-side conversion. This is not the natural-slot large-batch ABI.
"""
from itertools import product
from functools import lru_cache
from collections import Counter
import numpy as np
from compiler import N,T,ORBIT,PREFIX,require,build,partition
from noise import INPUT_BOUND,SWITCH_BOUND,LIMIT,Q,plaintext_norm
from quadratic_ir import reference,witnesses
from batch_ir import center

FAMILIES=('P','F')
MAX_PERIOD=128
DECOMP_SAVINGS=48
BACKEND_DECOMP=('native','diagonal')

def check_shape(n,batch):
    require(type(n) is int and type(batch) is int and 2<=n<=16 and batch>=1 and n*batch<=MAX_PERIOD and ORBIT%(n*batch)==0,'unsupported shared orbit tile')


def tile_witnesses(n,batch):
    """Complete representatives under cyclic translation by one sample block.

    Small periods keep the full witness set. For larger periods the caller
    MUST establish every periodic plaintext is invariant under shift by n.
    Rotations, pointwise ops and RELIN then commute with that translation;
    the source and both embeddings do too. Every degree-two witness is a
    translate of one here. Compare *all* output slots for each representative.
    """
    check_shape(n,batch);p=n*batch
    if p<=32:return witnesses(p)
    eye=np.eye(p,dtype=np.int64)
    return np.array([np.zeros(p,dtype=np.int64),*eye[:n],*(2*eye[:n]),*(eye[i]+eye[j] for i in range(n) for j in range(i+1,p))])


def embed(x,family,n,batch):
    x=np.asarray(x,dtype=np.int64).reshape(-1,batch,n)%T
    if family=='P':return [x.reshape(-1,n*batch)]
    require(family=='F','layout family')
    vals=[]
    for i in range(n):
        a=np.zeros((len(x),n*batch),dtype=np.int64);a[:,::n]=x[:,:,i];vals.append(a)
    return vals

@lru_cache(maxsize=128)
def matplan(n,batch,flat):
    a=np.kron(np.eye(batch,dtype=np.int64),np.asarray(flat,dtype=np.int64).reshape(n,n))
    return build({'input':{'n':n*batch},'stages':[{'matrix':a.tolist()}]},'joint')

class Emitter:
    def __init__(self,n,batch,family,backend_decomp='native'):
        require(backend_decomp in BACKEND_DECOMP,'backend decomposition policy')
        self.diagonal=backend_decomp=='diagonal'
        self.n=n;self.batch=batch;self.period=n*batch;self.inputs=['in'+str(i) for i in range(1 if family=='P' else n)]
        self.parts={z:2 for z in self.inputs};self.rows=[];self.pts={};self.ptcache={};self.reduced={};self.converted={};self.serial=0;self.cost=0
    def fresh(self,k):
        self.serial+=1;z='ct'+str(self.serial);self.parts[z]=k;return z
    def field(self,z):return f'{z}-{self.parts[z]}-3'
    def pt(self,w):
        key=('constant',center(w)) if np.isscalar(w) else ('period',tuple(int(i)%T for i in w))
        if key not in self.ptcache:
            z='pt'+str(len(self.pts));self.ptcache[key]=z;self.parts[z]=1;self.pts[z]={'kind':key[0],'value':key[1] if key[0]=='constant' else list(key[1])}
        return self.ptcache[key]
    def op(self,op,*args,shift=0):
        a=self.parts[args[0]]
        if op=='relin':require(a==3,'relin type');k=2;cost=524-DECOMP_SAVINGS*int(self.diagonal)
        elif op=='rotate':require(a==2 and 0<shift<self.period,'rotation type');k=2;cost=620
        elif op=='add':require(a==self.parts[args[1]] and a in (2,3),'add type');k=a;cost=6*k
        elif op=='mul':
            b=self.parts[args[1]];require((a,b) in ((2,2),(2,1),(3,1)),'mul type');k=a+b-1;cost=6*a*b
        else:raise ValueError(op)
        if len(args)==2 and args[0]==args[1]:cost+=6*a
        z=self.fresh(k);r=[op,*PREFIX,self.field(z),*(self.field(i) for i in args)]
        if op=='rotate':r.extend([str(pow(5,shift,2*N)),'1','3','3'])
        self.rows.append(r);self.cost+=cost;return z
    def hoist(self,x,shifts):
        require(self.parts[x]==2 and 2<=len(shifts)<=8,'hoist type');zs=[self.fresh(2) for _ in shifts]
        self.rows.append(['hoist',*PREFIX,*(self.field(z) for z in zs),self.field(x),';'.join(str(pow(5,k,2*N)) for k in shifts)])
        self.cost+=276+446*len(shifts)-DECOMP_SAVINGS*int(self.diagonal);return zs
    def relin(self,x):
        if self.parts[x]==2:return x
        if x not in self.reduced:self.reduced[x]=self.op('relin',x)
        return self.reduced[x]
    def add(self,a,b):
        if self.parts[a]!=self.parts[b]:a,b=self.relin(a),self.relin(b)
        return self.op('add',a,b)
    def sum(self,xs):
        require(bool(xs),'empty sum')
        while len(xs)>1:xs=[self.add(xs[i],xs[i+1]) if i+1<len(xs) else xs[i] for i in range(0,len(xs),2)]
        return xs[0]
    def convert(self,zs,a,b):
        if a==b:return zs
        key=(tuple(zs),a,b)
        if key in self.converted:return self.converted[key]
        xs=[self.relin(x) for x in zs]
        if a=='P':
            # R_i moves feature i to block anchor. Mask removes other features.
            mask=np.zeros(self.period,dtype=np.int64);mask[::self.n]=1;pt=self.pt(mask)
            shifts=list(range(1,self.n));rot=[xs[0]];offset=0
            for k in partition(len(shifts),8)[1]:
                ss=shifts[offset:offset+k];offset+=k
                rot.extend([self.op('rotate',xs[0],shift=ss[0])] if k==1 else self.hoist(xs[0],ss))
            out=[self.op('mul',x,pt) for x in rot]
        else:
            # Anchors already zero elsewhere. Rotation moves each to its column;
            # disjoint supports mean no mask or host intervention is needed.
            out=[self.sum([x if i==0 else self.op('rotate',x,shift=self.period-i) for i,x in enumerate(xs)])]
        self.converted[key]=out;return out
    def matvec(self,xs,family,A):
        if family=='F':return [self.sum([self.op('mul',x,self.pt(w)) for x,w in zip(xs,r)]) for r in A]
        # Reuse the native-validated BSGS/HOIST emitter for block diagonal map.
        p=matplan(self.n,self.batch,tuple(int(w) for r in A for w in r));bind={'ctin':self.relin(xs[0])};bind.update({k:self.pt(v) for k,v in p['pts'].items()})
        for row in p['rows']:
            op=row[0];f=row[4:];name=lambda x:x.split('-')[0]
            if op=='hoist':
                ss=[next(i for i in range(1,self.period) if pow(5,i,2*N)==int(g)) for g in f[-1].split(';')]
                bind.update(zip(map(name,f[:-2]),self.hoist(bind[name(f[-2])],ss)))
            elif op=='rotate':
                shift=next(i for i in range(1,self.period) if pow(5,i,2*N)==int(f[2]));bind[name(f[0])]=self.op(op,bind[name(f[1])],shift=shift)
            else:bind[name(f[0])]=self.op(op,bind[name(f[1])],bind[name(f[2])])
        return [bind[p['output']]]

def emit_step(e,o,layouts,bindings,edges,decisions):
    """Append exactly one original SSA node; shared by both search engines."""
    f=layouts[o['out']];args=[]
    for r in o['operands']:
        a=layouts[r];v=e.convert(bindings[r],a,f);args.append(v)
        if a!=f:edges.append({'from':r,'to':o['out'],'source':a,'target':f,'values':v})
    if o['op']=='mul':
        zs=[e.op('mul',e.relin(a),e.relin(b)) for a,b in zip(*args)]
    elif o['op']=='add':zs=[e.add(a,b) for a,b in zip(*args)]
    elif o['op']=='matvec':zs=e.matvec(args[0],f,o['matrix'])
    else:raise ValueError('unsupported op')
    if o['out'] in decisions:zs=[e.relin(z) for z in zs]
    bindings[o['out']]=zs


def emit(src,batch,assignment,decisions,output_family,backend_decomp='native'):
    n=src['input']['n'];check_shape(n,batch)
    eligible={o['out'] for o in src['ops'] if o['degree']==2};require(set(decisions)<=eligible and len(set(decisions))==len(decisions),'placement decisions');regs=[src['input']['reg'],*(o['out'] for o in src['ops'])]
    require(len(assignment)==len(regs) and set(assignment)<=set(FAMILIES) and output_family in FAMILIES,'layout assignment')
    layouts=dict(zip(regs,assignment));e=Emitter(n,batch,assignment[0],backend_decomp);bindings={regs[0]:e.inputs};edges=[]
    for o in src['ops']:
        emit_step(e,o,layouts,bindings,edges,decisions)
    r=src['output'];zs=e.convert(bindings[r],layouts[r],output_family)
    if layouts[r]!=output_family:edges.append({'from':r,'to':'output','source':layouts[r],'target':output_family,'values':zs})
    outputs=[e.relin(z) for z in zs]
    return dict(version='p6-shared-orbit-v1',**({'backend_decomp':backend_decomp} if backend_decomp!='native' else {}),src=src,batch=batch,period=n*batch,layouts=layouts,decisions=sorted(decisions),output_family=output_family,inputs=e.inputs,outputs=outputs,rows=e.rows,pts=e.pts,bindings=bindings,conversions=edges,estimated_pisa=e.cost)

def certify(p):
    """Complete degree-two witnesses across *all* independent sample variables.
    Include physical padding and every original source SSA boundary. Exact
    phase and resource accounting is performed on actual emitted trace.
    """
    mode=p.get('backend_decomp','native');require(mode in BACKEND_DECOMP,'backend decomposition policy')
    saved=DECOMP_SAVINGS if mode=='diagonal' else 0
    src=p['src'];n=src['input']['n'];b=p['batch'];period=n*b
    check_shape(n,b);require(period==p['period'] and p['version']=='p6-shared-orbit-v1','period/version')
    regs=[src['input']['reg'],*(o['out'] for o in src['ops'])];layout=p['layouts'];require(set(layout)==set(regs) and set(layout.values())<=set(FAMILIES),'layouts')
    x=tile_witnesses(n,b);w=reference(src,x.reshape(-1,b,n));iv=embed(x,layout[regs[0]],n,b)
    require(p['inputs']==['in'+str(i) for i in range(len(iv))],'input map')
    val=dict(zip(p['inputs'],iv));parts={z:2 for z in val};deg={z:1 for z in val};bounds={z:INPUT_BOUND for z in val}
    for z,t in p['pts'].items():
        require(z not in val and set(t)=={'kind','value'},'plaintext SSA/type');a=t['value']
        if t['kind']=='constant':require(type(a) is int and -T//2<a<=T//2,'constant');val[z]=a%T;bounds[z]=abs(a)
        else:
            require(t['kind']=='period' and isinstance(a,list) and len(a)==period and all(type(i) is int and 0<=i<T for i in a),'mask')
            require(period<=32 or a==a[:n]*b,'mask breaks sample translation symmetry')
            val[z]=np.array(a,dtype=np.int64);bounds[z]=plaintext_norm(tuple(a))
        parts[z]=1;deg[z]=0
    used=set();outs=set();cost=0;first=None;standard=set();hoisted=set();uses=Counter();steps=[]
    gs={pow(5,i,2*N):i for i in range(1,period)}
    def read(f):
        a,k,r=f.split('-');require(a in val and k==str(parts[a]) and r=='3','operand type');used.add(a);return a
    def write(f,y,k,d,B):
        nonlocal first
        z,c,r=f.split('-');require(z not in val and c==str(k) and r=='3' and d<=2,'SSA/type/degree');val[z]=y%T;parts[z]=k;deg[z]=d;bounds[z]=B;outs.add(z)
        if B>LIMIT and first is None:first={'row':i,'op':op,'bound':str(B)}
        return z
    for i,row in enumerate(p['rows']):
        op=row[0];require(row[1:4]==PREFIX,'context');f=row[4:];new=[]
        if op in ('rotate','hoist'):
            if op=='rotate':require(len(f)==6 and f[3:]==['1','3','3'],'rotation shape');a=read(f[1]);zz=f[:1];gg=[int(f[2])];standard.update(gg);cost+=620
            else:gg=list(map(int,f[-1].split(';')));zz=f[:-2];require(2<=len(gg)<=8 and len(gg)==len(zz)==len(set(gg)),'hoist shape');a=read(f[-2]);hoisted.update(gg);cost+=276+446*len(gg)-saved
            require(parts[a]==2 and all(g in gs for g in gg),'rotation type');ins=[a]
            for z,g in zip(zz,gg):new.append(write(z,np.roll(val[a],-gs[g],axis=-1),2,deg[a],bounds[a]+SWITCH_BOUND))
        elif op=='relin':
            require(len(f)==2,'relin arity');a=read(f[1]);require(parts[a]==3,'relin type');ins=[a];new=[write(f[0],val[a],2,deg[a],bounds[a]+SWITCH_BOUND)];cost+=524-saved
        elif op in ('add','mul'):
            require(len(f)==3,'binary arity');a,c=map(read,f[1:]);pa,pc=parts[a],parts[c];ins=[a,c]
            if a==c:cost+=6*pa
            if op=='add':require(pa==pc and pa in (2,3),'ADD type');k=pa;y=val[a]+val[c];d=max(deg[a],deg[c]);B=bounds[a]+bounds[c];cost+=6*k
            else:require((pa,pc) in ((2,2),(2,1),(3,1)),'MUL type');k=pa+pc-1;y=val[a]*val[c];d=deg[a]+deg[c];B=bounds[a]*bounds[c]*(N if pc==2 else 1);cost+=6*pa*pc
            new=[write(f[0],y,k,d,B)]
        else:raise ValueError('unknown op')
        ins=[a for a in ins if parts[a]>1];uses.update(ins);steps.append((ins,new))
    require(outs-used==set(p['outputs']) and len(set(p['outputs']))==len(p['outputs']) and all(parts[z]==2 for z in p['outputs']) and set(p['inputs'])<=used and set(p['pts'])<=used,'exact sink/input coverage')
    require(p['estimated_pisa']==cost,'cost mismatch');require(set(p['bindings'])==set(regs) and p['bindings'][regs[0]]==p['inputs'],'binding domain')
    def check(zs,expected,f):
        values=embed(expected,f,n,b);require(len(zs)==len(values) and len(set(zs))==len(zs) and all(parts[z] in (2,3) for z in zs),'binding arity/type')
        require(all(np.array_equal(val[z],v) for z,v in zip(zs,values)),'physical boundary mismatch')
    for r in regs:check(p['bindings'][r],w[r],layout[r])
    check(p['outputs'],w[src['output']],p['output_family'])
    # Reconstruct the expected conversions and policy from public source and
    # assignment; bind their metadata to the exact actual certified trace.
    expected=emit(src,b,[layout[r] for r in regs],p['decisions'],p['output_family'],mode)
    if 'schedule' in p:
        from lifetime import schedule_plan
        expected=schedule_plan(expected)
    require(p==expected,'plan metadata/emission mismatch')
    # HE-operation liveness proxy: component count, not physical SPAD/HBM.
    live=set(p['inputs']);uses.update(p['outputs']);peak=sum(parts[z] for z in live)
    for ins,new in steps:
        live.update(new);peak=max(peak,sum(parts[z] for z in live))
        for a in ins:
            uses[a]-=1
            if uses[a]==0:live.remove(a)
    relins=sum(r[0]=='relin' for r in p['rows']);keys=len(standard)+len(hoisted)+bool(relins)
    return dict(qualified=first is None,first_unqualified=first,limit=str(LIMIT),modulus=str(Q),max_bound=str(max(bounds.values())),witnesses=len(x),witness_method='full' if period<=32 else 'sample-translation-representatives',boundary_slots=len(x)*period*sum(len(z) for z in p['bindings'].values()),pisa=cost,relins=relins,standard_ge=sorted(standard),hoisted_ge=sorted(hoisted),evaluation_keys=keys,input_ciphertexts=len(p['inputs']),output_ciphertexts=len(p['outputs']),peak_live_components=peak)

def select(src,batch=1,*,input_family='auto',output_family='auto',max_inputs=16,max_outputs=16,max_keys=64,max_live_components=256,uniform=False,placement='full',search_order='cost',node_budget=10000,schedule='source',backend_decomp='native'):
    require(backend_decomp in BACKEND_DECOMP,'backend decomposition policy')
    require(schedule in ('source','lifetime'),'schedule policy')
    if search_order=='prefix':
        from prefix_search import select_prefix
        return select_prefix(src,batch,input_family=input_family,output_family=output_family,max_inputs=max_inputs,max_outputs=max_outputs,max_keys=max_keys,max_live_components=max_live_components,uniform=uniform,placement=placement,node_budget=node_budget,schedule=schedule,backend_decomp=backend_decomp)
    check_shape(src['input']['n'],batch)
    regs=[src['input']['reg'],*(o['out'] for o in src['ops'])];require(len(regs)<=8,'P6 search cap: 8 source SSA values')
    require(input_family in ('auto',*FAMILIES) and output_family in ('auto',*FAMILIES),'endpoint layout')
    require(all(type(i) is int and i>=0 for i in (max_inputs,max_outputs,max_keys,max_live_components)),'resource budget')
    eligible=[o['out'] for o in src['ops'] if o['degree']==2];require(placement in ('full','policies'),'placement search')
    require(placement!='full' or len(regs)+len(eligible)<=13,'P6 joint decision cap: 13 bits')
    require(search_order in ('cost','exhaustive'),'search order')
    choices=[tuple(r for r,v in zip(eligible,bits) if v) for bits in product((False,True),repeat=len(eligible))] if placement=='full' else [(),tuple(o['out'] for o in src['ops'] if o['op']=='mul')]
    best=None;report=[];limits=(max_inputs,max_outputs,max_keys,max_live_components);candidates=[]
    # Compute exact additive model cost for every emitted candidate, not a
    # heuristic lower bound on measured runtime. Re-emit only for certification.
    for assignment in product(FAMILIES,repeat=len(regs)):
        if input_family!='auto' and assignment[0]!=input_family:continue
        if uniform and len(set(assignment))!=1:continue
        for out in (FAMILIES if output_family=='auto' else (output_family,)):
            for decisions in choices:
                p=emit(src,batch,assignment,decisions,out,backend_decomp)
                candidates.append((p['estimated_pisa'],assignment,out,tuple(sorted(decisions))))
    if search_order=='cost':candidates.sort()
    for cost,assignment,out,decisions in candidates:
        entry=dict(layouts=''.join(assignment),output=out,decisions=list(decisions),pisa=cost)
        # Strict > preserves every tie, including the key/liveness/bound
        # tie-break. Skipped candidates are NOT declared legal or illegal.
        if search_order=='cost' and best is not None and cost>best[0][0]:
            entry.update(status='cost-pruned');report.append(entry);continue
        p=emit(src,batch,assignment,decisions,out,backend_decomp)
        try:
            if schedule=='lifetime':
                from lifetime import schedule_plan
                p=schedule_plan(p)
            c=certify(p)
        except ValueError as e:
            if str(e)!='exact sink/input coverage':raise
            entry.update(status='invalid-sinks');report.append(entry);continue
        entry.update({k:c[k] for k in ('evaluation_keys','peak_live_components','input_ciphertexts','output_ciphertexts','max_bound','first_unqualified')})
        resources=(c['input_ciphertexts'],c['output_ciphertexts'],c['evaluation_keys'],c['peak_live_components'])
        if not c['qualified']:entry.update(status='unqualified-phase')
        elif any(a>z for a,z in zip(resources,limits)):entry.update(status='resource-limit')
        else:
            entry.update(status='qualified');key=(c['pisa'],c['evaluation_keys'],c['peak_live_components'],int(c['max_bound']),assignment,out,decisions)
            if best is None or key<best[0]:best=(key,p,c)
        report.append(entry)
    require(best is not None,'no qualified P6 assignment within budgets')
    _,p,c=best
    return p,c,dict(search='finite-per-SSA-layout-and-placement',search_order=search_order,**({'backend_decomp':backend_decomp} if backend_decomp!='native' else {}),**({'schedule':schedule} if schedule!='source' else {}),limits=dict(zip(('max_inputs','max_outputs','max_keys','max_live_components'),limits)),input_family=input_family,output_family=output_family,uniform=uniform,placement=placement,assignments=len(report),qualified=sum(e['status']=='qualified' for e in report),cost_pruned=sum(e['status']=='cost-pruned' for e in report),rejections=dict(Counter(e['status'] for e in report if e['status'] not in ('qualified','cost-pruned'))),candidates=report)
