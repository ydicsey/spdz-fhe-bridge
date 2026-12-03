"""HE-level SSA list scheduling for ciphertext lifetime.

This is a proxy above native Mapper and hardware scheduling. No kernel
is split, no ciphertext is recomputed, and no memory/spill model is assumed.
Every candidate is a permutation of the exact original HE rows.
"""
from collections import Counter
from compiler import PREFIX,require


def graph(p):
    types={z:2 for z in p['inputs']}
    require(len(types)==len(p['inputs']) and not set(types)&set(p['pts']),'input SSA')
    types.update({z:1 for z in p['pts']})
    producer={};deps=[];ins=[];outs=[];used=set()
    for i,row in enumerate(p['rows']):
        op=row[0];require(row[1:4]==PREFIX,'context')
        f=row[4:]
        if op=='hoist':a,z=f[-2:-1],f[:-2]
        elif op=='rotate':require(len(f)==6,'rotate arity');a,z=f[1:2],f[:1]
        elif op=='relin':require(len(f)==2,'relin arity');a,z=f[1:],f[:1]
        elif op in ('mul','add'):require(len(f)==3,'binary arity');a,z=f[1:],f[:1]
        else:raise ValueError('unsupported scheduling opcode')
        def read(s):
            x,k,r=s.split('-');require(x in types and str(types[x])==k and r=='3','schedule dependency/type');return x
        a=[read(s) for s in a];used.update(a)
        deps.append(set(producer[x] for x in a if x in producer));ins.append([x for x in a if types[x]>1])
        zz=[]
        for s in z:
            x,k,r=s.split('-');require(x not in types and k in ('2','3') and r=='3','schedule SSA output')
            types[x]=int(k);producer[x]=i;zz.append(x)
        outs.append(zz)
    require(set(producer)-used==set(p['outputs']) and len(set(p['outputs']))==len(p['outputs']) and set(p['inputs'])<=used and set(p['pts'])<=used,'exact sink/input coverage')
    succ=[set() for _ in deps]
    for i,dd in enumerate(deps):
        for j in dd:succ[j].add(i)
    return types,producer,deps,succ,ins,outs


def usage(p,ins):
    uses=Counter(x for a in ins for x in a)
    uses.update(p['outputs']) # final outputs stay live through the program
    return uses


def metrics(p,g,order):
    types,producer,deps,succ,ins,outs=g
    require(len(order)==len(ins) and set(order)==set(range(len(ins))),'schedule must be a permutation')
    uses=usage(p,ins);live=set(p['inputs']);done=set()
    count=sum(types[x] for x in live);peak=count;area=0
    for i in order:
        require(deps[i]<=done and set(ins[i])<=live,'schedule violates dependencies')
        done.add(i);live.update(outs[i]);count+=sum(types[x] for x in outs[i]);peak=max(peak,count)
        for x in ins[i]:
            uses[x]-=1
            if uses[x]==0:live.remove(x);count-=types[x]
        area+=count
    require(live==set(p['outputs']),'schedule final live set')
    return dict(peak_live_components=peak,live_component_area=area)


def output_dfs(g,roots,reverse=False):
    _,producer,deps,_,_,_=g;done=set();order=[]
    for root in roots:
        stack=[(producer[root],False)]
        while stack:
            i,after=stack.pop()
            if i in done:continue
            if after:done.add(i);order.append(i)
            else:
                stack.append((i,True))
                stack.extend((j,False) for j in sorted(deps[i],reverse=not reverse))
    return order


def ready_order(p,g):
    types,_,deps,succ,ins,outs=g;remaining=[len(d) for d in deps]
    height=[1]*len(deps)
    for i in range(len(deps)-1,-1,-1):
        height[i]=1+max((height[j] for j in succ[i]),default=0)
    ready={i for i,n in enumerate(remaining) if n==0}
    uses=usage(p,ins);count=sum(types[x] for x in p['inputs']);peak=count;order=[]
    weights=[sum(types[x] for x in z) for z in outs]
    reads=[Counter(a) for a in ins]
    def release(i):return sum(types[x] for x,n in reads[i].items() if uses[x]==n)
    while ready:
        # Peak before freeing inputs, then live count after the row,
        # then critical path length and stable original position.
        i=min(ready,key=lambda i:(max(peak,count+weights[i]),count+weights[i]-release(i),-height[i],i))
        ready.remove(i);order.append(i)
        peak=max(peak,count+weights[i]);count+=weights[i]-release(i);uses.subtract(reads[i])
        for j in succ[i]:
            remaining[j]-=1
            if remaining[j]==0:ready.add(j)
    require(len(order)==len(deps),'cyclic schedule')
    return order


def choose(p):
    g=graph(p);original=list(range(len(p['rows'])))
    orders=[('source',original),('output-dfs',output_dfs(g,p['outputs'])),
            ('reverse-output-dfs',output_dfs(g,list(reversed(p['outputs'])),True))]
    # Bound the quadratic ready-set scan; DFS alternatives remain linear
    # in the emitted graph for bigger programs.
    if len(original)<=2048:orders.append(('ready-release',ready_order(p,g)))
    candidates=[(name,order,metrics(p,g,order)) for name,order in orders]
    best=min(enumerate(candidates),key=lambda t:(t[1][2]['peak_live_components'],t[1][2]['live_component_area'],t[0]))[1]
    name,order,after=best
    return dict(version='he-lifetime-v1',method=name,order=order,before=candidates[0][2],after=after,
                candidates={name:stat for name,_,stat in candidates})


def schedule_plan(p):
    require('schedule' not in p,'plan already scheduled')
    s=choose(p)
    return dict(p,rows=[p['rows'][i] for i in s['order']],schedule=s)
