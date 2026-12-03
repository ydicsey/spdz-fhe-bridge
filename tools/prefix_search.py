"""Bounded prefix branch-and-bound for the existing P6 emission family.

A prefix is actual native HE rows, not a speculative operation count.
No future step deletes an emitted row. Cost and phase/key pruning are
therefore sound for this emitter; liveness and semantics are checked on
complete plans. A work cap may yield a certified incumbent, not an optimum.
"""
from collections import Counter
from copy import copy
import layout_search as p6
from compiler import N,require
from noise import INPUT_BOUND,SWITCH_BOUND,LIMIT,plaintext_norm


class PrefixEmitter(p6.Emitter):
    def __init__(self,n,batch,family,backend_decomp):
        super().__init__(n,batch,family,backend_decomp)
        self.bounds={z:INPUT_BOUND for z in self.inputs}
        self.over_limit=False
        self.standard=set();self.hoisted=set();self.has_relin=False

    def fork(self):
        # Existing rows, plaintext descriptors and cached value lists are
        # append-only/immutable by convention in the shared emitter.
        e=copy(self)
        for k in ('parts','pts','ptcache','reduced','converted','bounds'):
            setattr(e,k,getattr(self,k).copy())
        e.rows=self.rows.copy()
        e.standard=self.standard.copy();e.hoisted=self.hoisted.copy()
        return e

    def pt(self,w):
        z=super().pt(w)
        if z not in self.bounds:
            p=self.pts[z]
            self.bounds[z]=abs(p['value']) if p['kind']=='constant' else plaintext_norm(tuple(p['value']))
        return z

    def _bound(self,z,b):
        self.bounds[z]=b
        self.over_limit |= b>LIMIT

    def op(self,op,*args,shift=0):
        z=super().op(op,*args,shift=shift)
        a=self.bounds[args[0]]
        if op=='relin':
            b=a+SWITCH_BOUND;self.has_relin=True
        elif op=='rotate':
            b=a+SWITCH_BOUND;self.standard.add(shift)
        elif op=='add':
            b=a+self.bounds[args[1]]
        else:
            b=a*self.bounds[args[1]]*(N if self.parts[args[1]]==2 else 1)
        self._bound(z,b)
        return z

    def hoist(self,x,shifts):
        zs=super().hoist(x,shifts)
        self.hoisted.update(shifts)
        for z in zs:self._bound(z,self.bounds[x]+SWITCH_BOUND)
        return zs

    def keys(self):
        # The period divides the automorphism orbit, so shifts are
        # injective Galois identities within each key convention.
        return len(self.standard)+len(self.hoisted)+int(self.has_relin)


def select_prefix(src,batch,*,input_family,output_family,max_inputs,max_outputs,
                  max_keys,max_live_components,uniform,placement,node_budget,schedule,backend_decomp):
    n=src['input']['n'];p6.check_shape(n,batch)
    ops=src['ops'];regs=[src['input']['reg'],*(o['out'] for o in ops)]
    require(len(regs)<=64,'prefix search cap: 64 source SSA values')
    require(input_family in ('auto',*p6.FAMILIES) and output_family in ('auto',*p6.FAMILIES),'endpoint layout')
    require(placement in ('full','policies'),'placement search')
    require(type(node_budget) is int and 1<=node_budget<=50000,'prefix node budget (1..50000)')
    limits=(max_inputs,max_outputs,max_keys,max_live_components)
    require(all(type(i) is int and i>=0 for i in limits),'resource budget')
    inputs=tuple(f for f in p6.FAMILIES if (input_family in ('auto',f)) and (1 if f=='P' else n)<=max_inputs)
    outputs=tuple(f for f in p6.FAMILIES if (output_family in ('auto',f)) and (1 if f=='P' else n)<=max_outputs)
    require(inputs and outputs,'no qualified P6 assignment within endpoint budgets')
    eligible=tuple(o['out'] for o in ops if o['degree']==2)
    immediate=tuple(sorted(o['out'] for o in ops if o['op']=='mul'))
    best=None;report=[];seen=set();pruned=Counter();expanded=0;halted=False
    # At least one binary ciphertext operation per future ADD/MUL.
    # Matvec may alias an existing value, so use zero for its lower bound.
    suffix=[0]*(len(ops)+1)
    for i in range(len(ops)-1,-1,-1):
        suffix[i]=suffix[i+1]+{'add':12,'mul':24,'matvec':0}[ops[i]['op']]

    def leaf(assignment,out,decisions):
        nonlocal best
        decisions=tuple(sorted(decisions));identity=(assignment,out,decisions)
        if identity in seen:return
        seen.add(identity)
        p=p6.emit(src,batch,assignment,decisions,out,backend_decomp)
        cost=p['estimated_pisa']
        entry=dict(layouts=''.join(assignment),output=out,decisions=list(decisions),pisa=cost)
        if best is not None and cost>best[0][0]:
            entry['status']='cost-pruned'
        else:
            try:
                if schedule=='lifetime':
                    from lifetime import schedule_plan
                    p=schedule_plan(p)
                c=p6.certify(p)
            except ValueError as exc:
                if str(exc)!='exact sink/input coverage':raise
                entry['status']='invalid-sinks'
            else:
                entry.update({k:c[k] for k in ('evaluation_keys','peak_live_components','input_ciphertexts','output_ciphertexts','max_bound','first_unqualified')})
                resources=(c['input_ciphertexts'],c['output_ciphertexts'],c['evaluation_keys'],c['peak_live_components'])
                if not c['qualified']:entry['status']='unqualified-phase'
                elif any(a>b for a,b in zip(resources,limits)):entry['status']='resource-limit'
                else:
                    entry['status']='qualified'
                    key=(cost,c['evaluation_keys'],c['peak_live_components'],int(c['max_bound']),assignment,out,decisions)
                    if best is None or key<best[0]:best=(key,p,c)
        report.append(entry)

    # Deterministic feasible-seed attempts outside the prefix work budget:
    # at most 16 distinct uniform/input-transition policies. They are
    # certified like every other leaf, never assumed legal.
    for f in inputs:
        for target in (f,) if uniform else p6.FAMILIES:
            assignment=(f,)+(target,)*len(ops)
            for out in outputs:
                for decisions in ((),immediate):leaf(assignment,out,decisions)

    def reason(e,i):
        if e.over_limit:return 'phase'
        if e.keys()>max_keys:return 'keys'
        if best is not None and e.cost+suffix[i]>best[0][0]:return 'cost'
        return None

    def visit(e,layouts,bindings,edges,assignment,decisions,i,policy):
        nonlocal expanded,halted
        why=reason(e,i)
        if why:
            pruned[why]+=1;return
        if i==len(ops):
            for out in outputs:leaf(assignment,out,decisions)
            return
        if halted:return
        o=ops[i];r=o['out'];children=[]
        for f in (assignment[0],) if uniform else p6.FAMILIES:
            choices=(False,True) if placement=='full' and r in eligible else (r in immediate if policy else False,)
            for reduced in choices:
                if expanded>=node_budget:
                    halted=True;return
                expanded+=1
                child=e.fork();ls=layouts.copy();bs=bindings.copy();es=edges.copy()
                ls[r]=f;ds=decisions+(r,) if reduced else decisions
                p6.emit_step(child,o,ls,bs,es,ds)
                why=reason(child,i+1)
                if why:pruned[why]+=1;continue
                children.append((child,ls,bs,es,assignment+(f,),ds))
        # Greedy cost order obtains incumbents early; strict cost pruning
        # preserves ties. Prefix DFS uses O(depth * branching) states.
        children.sort(key=lambda x:(x[0].cost,x[4],x[5]))
        for child in children:
            if halted:return
            visit(*child,i+1,policy)

    for f in inputs:
        for policy in ((False,True) if placement=='policies' else (False,)):
            if halted:break
            e=PrefixEmitter(n,batch,f,backend_decomp)
            visit(e,{regs[0]:f},{regs[0]:e.inputs},[],(f,),(),0,policy)
        if halted:break
    if best is None:
        raise ValueError('prefix search budget exhausted without qualified incumbent' if halted else 'no qualified P6 assignment within budgets')
    _,p,c=best
    return p,c,dict(search='prefix-branch-and-bound',search_order='prefix',node_budget=node_budget,
        **({'backend_decomp':backend_decomp} if backend_decomp!='native' else {}),
        **({'schedule':schedule} if schedule!='source' else {}),
        expanded_prefixes=expanded,pruned_prefixes=dict(pruned),complete=not halted,
        optimality='finite-model-optimal' if not halted else 'budget-limited-incumbent',
        limits=dict(zip(('max_inputs','max_outputs','max_keys','max_live_components'),limits)),
        input_family=input_family,output_family=output_family,uniform=uniform,placement=placement,
        assignments=len(report),qualified=sum(e['status']=='qualified' for e in report),
        cost_pruned=sum(e['status']=='cost-pruned' for e in report),
        rejections=dict(Counter(e['status'] for e in report if e['status'] not in ('qualified','cost-pruned'))),candidates=report)
