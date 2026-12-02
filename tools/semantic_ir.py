"""Typed linear FHE IR and encrypted periodic layout conversion, fixed BGV context.
Independent implementation of translation-mask lowering; reuses the existing Intel
joint planner for BSGS and hoisting. Not a general tensor or nonlinear compiler.
"""
from dataclasses import dataclass, asdict
from collections import Counter
import numpy as np
from compiler import N, T, ORBIT, PREFIX, require, partition, build, interpret
from noise import phase_bound

@dataclass(frozen=True)
class Layout:
    period: int
    positions: tuple

    def __post_init__(self):
        require(type(self.period) is int and 2 <= self.period <= 64 and ORBIT % self.period == 0, 'invalid layout period')
        require(isinstance(self.positions, tuple) and 2 <= len(self.positions) <= self.period, 'invalid logical width')
        require(all(type(i) is int and 0 <= i < self.period for i in self.positions), 'slot outside period')
        require(len(set(self.positions)) == len(self.positions), 'duplicate logical slot')

    @classmethod
    def read(cls, period, positions):
        require(isinstance(positions, list), 'positions must be a JSON array')
        return cls(period, tuple(positions))

    def embed(self, x):
        a = np.asarray(x, dtype=np.int64)
        require(a.ndim >= 1 and a.shape[-1] == len(self.positions), 'logical input width')
        out = np.zeros((*a.shape[:-1], self.period), dtype=np.int64)
        out[..., list(self.positions)] = a % T
        return out

    def decode(self, x):
        a = np.asarray(x)
        require(a.shape[-1] == self.period, 'physical input width')
        return a[..., list(self.positions)]

@dataclass(frozen=True)
class CipherType:
    layout: Layout
    scheme: str = 'BGV'
    ring_degree: int = N
    plaintext_modulus: int = T
    active_rns: int = 3
    key_rns: int = 4
    components: int = 2
    representation: str = 'NTT/Montgomery'
    key_id: str = 'test-key-0'
    padding: str = 'zero; other orbit zero'

    def __post_init__(self):
        require(isinstance(self.layout, Layout), 'layout type')
        require(all(type(v) is int for v in (self.ring_degree,self.plaintext_modulus,self.active_rns,self.key_rns,self.components)), 'nonintegral ciphertext type')
        require((self.scheme,self.ring_degree,self.plaintext_modulus,self.active_rns,self.key_rns,self.components,self.representation,self.key_id,self.padding)==('BGV',N,T,3,4,2,'NTT/Montgomery','test-key-0','zero; other orbit zero'), 'unsupported ciphertext context/type')

    def json(self):
        d=asdict(self);d['layout']['positions']=list(self.layout.positions);return d


def matrix(a, n):
    x=np.asarray(a)
    require(x.shape==(n,n) and np.issubdtype(x.dtype,np.integer), 'invalid public matrix shape/type')
    return x.astype(np.int64)%T


def make_ir(src, profile, absorbed=False):
    """Import the verified native linear chain; explicit layout constraints at each boundary."""
    require(isinstance(profile,dict) and set(profile)=={'period','input','stages','output'}, 'invalid layout profile fields')
    n=src['input']['n']; depth=len(src['stages']); period=profile['period']
    require(isinstance(profile['stages'],list) and len(profile['stages'])==depth and depth>0, 'layout stage count')
    layouts=[Layout.read(period,x) for x in [profile['input'],*profile['stages'],profile['output']]]
    require(all(len(l.positions)==n for l in layouts), 'layout logical shape mismatch')
    nodes=[]
    def node(op,l,args=(),**kw):
        name=f'v{len(nodes)}';nodes.append(dict(name=name,op=op,operands=list(args),type=CipherType(l).json(),**kw));return name
    cur=node('input',layouts[0]); old=layouts[0]
    for i,(stage,l) in enumerate(zip(src['stages'],layouts[1:-1])):
        if absorbed:
            # Internal profile boundaries are layout preferences, not observable outputs.
            # Absorb incoming and final conversions into a rectangular physical map.
            target=layouts[-1] if i==depth-1 else l
            cur=node('matvec',target,[cur],matrix=matrix(stage['matrix'],n).tolist(),source_stage=i)
            old=target
        else:
            if l!=old:cur=node('convert',l,[cur]);old=l
            cur=node('matvec',l,[cur],matrix=matrix(stage['matrix'],n).tolist(),source_stage=i)
    if old!=layouts[-1]:cur=node('convert',layouts[-1],[cur])
    ir=dict(version='fhe-semantic-ir-v3',logical_shape=[n],nodes=nodes,output=cur)
    if absorbed:ir['lowering']='absorb-conversions'
    return ir


def read_type(d):
    require(isinstance(d,dict) and 'layout' in d, 'missing ciphertext type')
    l=d['layout'];require(isinstance(l,dict) and set(l)=={'period','positions'},'invalid layout fields')
    try:return CipherType(layout=Layout.read(l['period'],l['positions']),**{k:v for k,v in d.items() if k!='layout'})
    except TypeError as e:raise ValueError('invalid type fields') from e


def validate_ir(ir,src,profile):
    # Reconstruct independently from the original post-DCE graph and public constraints.
    # Exact equality also checks the SSA order, type/context, source-stage and final sink.
    require(ir==make_ir(src,profile,absorbed=ir.get('lowering')=='absorb-conversions'),'semantic IR does not match original graph/profile')
    for node in ir['nodes']:read_type(node['type'])
    return ir


def translation_masks(a,b):
    """Destination masks, with R_k(x)[j] = x[(j+k) mod period]."""
    require(a.period==b.period and len(a.positions)==len(b.positions),'incompatible conversion')
    masks={}
    for src,dst in zip(a.positions,b.positions):
        shift=(src-dst)%a.period
        masks.setdefault(shift,np.zeros(a.period,dtype=np.int64))[dst]=1
    return masks


def conversion_matrix(a,b):
    m=np.zeros((a.period,a.period),dtype=np.int64)
    require(a.period==b.period and len(a.positions)==len(b.positions),'incompatible conversion')
    m[list(b.positions),list(a.positions)]=1
    return m


def matrix_plan(a,cap):
    return build({'input':{'n':len(a)},'stages':[{'matrix':a.tolist()}]},'joint',cap)


class Emitter:
    def __init__(self,cap):
        require(type(cap) is int and 1<=cap<=8,'hoist capacity')
        self.cap=cap;self.rows=[];self.pts={};self.serial=0;self.cost=0
    def fresh(self):
        self.serial+=1;return f'ctv{self.serial}'
    def pt(self,v):
        name=f'pt{len(self.pts)}';self.pts[name]=list(map(int,np.asarray(v)%T));return name
    def field(self,x):return f'{x}-{1 if x in self.pts else 2}-3'
    def op(self,op,*args,shift=0):
        z=self.fresh();r=[op,*PREFIX,self.field(z),*(self.field(x) for x in args)]
        if op=='rotate':r.extend([str(pow(5,shift,2*N)),'1','3','3'])
        self.rows.append(r);self.cost+=620 if op=='rotate' else 12;return z
    def hoist(self,x,shifts):
        require(2<=len(shifts)<=self.cap,'invalid hoist group')
        zs=[self.fresh() for _ in shifts]
        self.rows.append(['hoist',*PREFIX,*(self.field(z) for z in zs),self.field(x),';'.join(str(pow(5,s,2*N)) for s in shifts)])
        self.cost+=276+446*len(zs);return zs
    def sum(self,xs):
        while len(xs)>1:xs=[self.op('add',xs[i],xs[i+1]) if i+1<len(xs) else xs[i] for i in range(0,len(xs),2)]
        return xs[0]
    def append(self,p,cur):
        # Namespace existing compiler output; preserve parameter fields verbatim.
        mapping={'ctin':cur};mapping.update({k:self.pt(v) for k,v in p['pts'].items()})
        def bind(f):
            name,parts,rns=f.split('-');require(rns=='3','unexpected RNS');
            if name not in mapping:mapping[name]=self.fresh()
            result=self.field(mapping[name]);require(result.endswith(f'-{parts}-{rns}'),'component mismatch');return result
        for row in p['rows']:
            op=row[0];f=row[4:];end=len(f)-(4 if op=='rotate' else 1 if op=='hoist' else 0)
            self.rows.append([*row[:4],*(bind(x) for x in f[:end]),*f[end:]])
        self.cost+=p['estimated_pisa'];return mapping[p['output']]
    def convert(self,cur,a,b):
        masks=translation_masks(a,b);shifts=sorted(masks);moves=[k for k in shifts if k]
        # A uniform shift preserves zero padding, so no mask is required.
        if len(shifts)==1:
            k=shifts[0];return (self.op('rotate',cur,shift=k) if k else cur),{'kind':'uniform-shift','shifts':shifts,'estimated_pisa':620 if k else 0}
        cost,groups=partition(len(moves),self.cap)
        direct=cost+12*len(shifts)+12*(len(shifts)-1)
        p=matrix_plan(conversion_matrix(a,b),self.cap)
        if p['estimated_pisa']<direct:
            return self.append(p,cur),{'kind':'bsgs','shifts':shifts,'direct_pisa':direct,'estimated_pisa':p['estimated_pisa']}
        rotated={0:cur};offset=0
        for size in groups:
            ss=moves[offset:offset+size];offset+=size
            zs=[self.op('rotate',cur,shift=ss[0])] if size==1 else self.hoist(cur,ss)
            rotated.update(zip(ss,zs))
        result=self.sum([self.op('mul',rotated[k],self.pt(masks[k])) for k in shifts])
        return result,{'kind':'translation-masks','shifts':shifts,'groups':list(groups),'bsgs_pisa':p['estimated_pisa'],'estimated_pisa':direct}


def _lower_candidate(src,profile,cap=8,absorbed=False):
    ir=make_ir(src,profile,absorbed=absorbed);validate_ir(ir,src,profile);em=Emitter(cap);values={};types={};conversions=[];selected=[]
    for node in ir['nodes']:
        name=node['name'];typ=read_type(node['type']);types[name]=typ
        if node['op']=='input':values[name]='ctin';continue
        operand=node['operands'][0];cur=values[operand];l=typ.layout
        if node['op']=='convert':
            cur,c=em.convert(cur,types[operand].layout,l);conversions.append(dict(node=name,**c))
        elif node['op']=='matvec':
            a=np.zeros((l.period,l.period),dtype=np.int64);a[np.ix_(l.positions,types[operand].layout.positions)]=matrix(node['matrix'],len(l.positions))
            p=matrix_plan(a,cap);cur=em.append(p,cur);selected.extend(p['selected'])
        else:raise ValueError('unsupported semantic operation')
        values[name]=cur
    plan=dict(bindings=values,n=profile['period'],mode='semantic-layout',src=src,semantic_ir=ir,layout_profile=profile,rows=em.rows,pts=em.pts,output=values[ir['output']],selected=selected,conversions=conversions,estimated_pisa=em.cost,counts=dict(Counter(r[0] for r in em.rows)))
    if absorbed:plan['requested_semantic_ir']=make_ir(src,profile)
    certify_layout(plan, check_noise=False)
    return plan


def lower(src,profile,cap=8,allow_absorb=False):
    """Prefer the explicitly materialized layout path when qualified.
    If not, absorb conversion into adjacent public maps; never emit an
    unqualified plan. The original profile and logical graph stay intact.
    """
    explicit=_lower_candidate(src,profile,cap)
    bound=phase_bound(explicit)
    if bound['qualified']:
        explicit['noise']=bound;certify_layout(explicit);return explicit
    require(allow_absorb,'unqualified explicit layout plan: phase bound exceeds centered modulus; opt in to conversion absorption')
    absorbed=_lower_candidate(src,profile,cap,absorbed=True)
    absorbed['noise']=phase_bound(absorbed)
    absorbed['requested_semantic_ir']=explicit['semantic_ir']
    absorbed['rejected_explicit']={'estimated_pisa':explicit['estimated_pisa'],'noise':bound}
    require(absorbed['noise']['qualified'],'unqualified layout plan: both explicit and absorbed paths exceed phase bound')
    certify_layout(absorbed);return absorbed


def endpoints(p):
    validate_ir(p['semantic_ir'],p['src'],p['layout_profile']);nodes=p['semantic_ir']['nodes']
    return read_type(nodes[0]['type']).layout,read_type(nodes[-1]['type']).layout


def logical_reference(p,x):
    y=np.asarray(x,dtype=np.int64)%T
    for stage in p['src']['stages']:y=(y@matrix(stage['matrix'],p['src']['input']['n']).T)%T
    return y


def certify_layout(p, check_noise=True):
    a,b=endpoints(p);n=len(a.positions)
    require(p['n']==a.period==b.period,'physical period mismatch')
    # A plan must not expose extra live results via native dstore. Also keep
    # public plaintexts canonical so the int64 interpreter cannot overflow.
    require(all(isinstance(v,list) and len(v)==a.period and all(type(z) is int and 0<=z<T for z in v) for v in p['pts'].values()), 'invalid plaintext mask')
    defined={'ctin'}|set(p['pts']);used=set();outputs=set()
    for row in p['rows']:
        op=row[0];f=row[4:];require(op in ('rotate','hoist','mul','add'),'unsupported trace op')
        if op=='hoist':outs=f[:-2];ins=f[-2:-1]
        elif op=='rotate':outs=f[:1];ins=f[1:2]
        else:outs=f[:1];ins=f[1:]
        oo=[v.split('-')[0] for v in outs];ii=[v.split('-')[0] for v in ins]
        require(len(set(oo))==len(oo) and not set(oo)&defined and set(ii)<=defined,'invalid trace SSA')
        defined.update(oo);outputs.update(oo);used.update(ii)
    require(outputs-used=={p['output']} and set(p['pts'])<=used and 'ctin' in used,'unexpected trace sink or unused input')
    x=np.eye(n,dtype=np.int64);physical=a.embed(x);want=x
    nodes=p['semantic_ir']['nodes'];bindings=p['bindings']
    require(set(bindings)=={node['name'] for node in nodes} and bindings[nodes[0]['name']]=='ctin' and bindings[nodes[-1]['name']]==p['output'],'invalid boundary bindings')
    for node in nodes[1:]:
        if node['op']=='matvec':want=(want@matrix(p['src']['stages'][node['source_stage']]['matrix'],n).T)%T
        expected=read_type(node['type']).layout.embed(want)
        require(np.array_equal(interpret({**p,'output':bindings[node['name']]},physical),expected),'emitted layout trace differs from original logical graph at '+node['name'])
    require(np.array_equal(want,logical_reference(p,x)),'logical reference mismatch')
    if p['semantic_ir'].get('lowering')=='absorb-conversions':
        require(p.get('requested_semantic_ir')==make_ir(p['src'],p['layout_profile']),'missing original requested layout IR')
    if check_noise:
        bound=phase_bound(p)
        require(bound['qualified'],'unqualified layout plan: phase bound exceeds centered modulus')
        require(p.get('noise')==bound,'phase-bound certificate mismatch')
    return n*a.period
