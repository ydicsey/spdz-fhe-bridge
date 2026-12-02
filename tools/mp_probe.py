"""Read-only dynamic tracing of upstream compiler; graph indices refer to original block positions."""
import sys, pathlib, json, runpy, time
root=pathlib.Path.cwd(); out=pathlib.Path(sys.argv[1]).resolve(); sys.argv=['compile.py',*sys.argv[2:]]; sys.path.insert(0,str(root))
from Compiler import allocator as al
from Compiler import instructions_base as ib
from Compiler import graph
from collections import defaultdict
log=[]; serial=0; active={}; frames={}
def emit(event,**kw):
    log.append(dict(event=event,**kw))
def stable(x):
    if isinstance(x, (tuple,list)):return [stable(y) for y in x]
    if isinstance(x, type):return x.__module__+'.'+x.__name__
    if callable(x):return getattr(x,'__qualname__',str(x))
    if isinstance(x,(int,str,bool,float,type(None))):return x
    return str(x)
def inst(x,i):
    r={'node':i,'class':type(x).__name__,'asm':str(x),'defs':[str(z) for z in x.get_def()],'uses':[str(z) for z in x.get_used()]}
    if hasattr(x,'calls'):
        r.update(calls=[{'args':[str(a) for a in args],'kwargs':stable(sorted(kw.items())),'width':args[0].vector_size()} for args,kw in x.calls],merge_key=stable(x.merge_id()))
    if type(x).__name__=='muls':r['muls_lanes']=list(x.args[::4]);r['merge_key']=stable(x.merge_id())
    return r
def edges(m):return [[i,j] for i in range(m.G.n) for j in m.G[i]]
def state(m):return [inst(x,i) for i,x in enumerate(m.instructions) if x is not None]
def dg(orig):
    def wrapped(m,*a,**k):
        global serial
        ans=orig(m,*a,**k); serial+=1; m._probe_id=serial
        nodes=state(m); e=edges(m)
        emit('graph',id=serial,tape=m.block.parent.name,block=m.block.name,nodes=nodes,edges=e,depths=m.depths[:],real_depths=m.real_depths[:],merge_nodes=sorted(m.open_nodes),merge_keys={str(i):stable(m.instructions[i].merge_id()) for i in sorted(m.open_nodes)})
        return ans
    return wrapped
def dce(orig):
    def wrapped(m,*a,**k):
        before={i for i,x in enumerate(m.instructions) if x is not None};ans=orig(m,*a,**k);after={i for i,x in enumerate(m.instructions) if x is not None}
        emit('dce',id=m._probe_id,removed=sorted(before-after),remaining=sorted(after),edges=edges(m),only_ldint=k.get('only_ldint',a[0] if a else False));return ans
    return wrapped
def merge(orig):
    def wrapped(m,*a,**k):
        before={id(x):i for i,x in enumerate(m.instructions) if x is not None}; groups=defaultdict(list)
        for i in sorted(m.open_nodes):groups[m.depths[i]].append(i)
        ans=orig(m,*a,**k)
        emit('merge',id=m._probe_id,rounds=ans,proposed_groups=dict(groups),nodes=[inst(x,before[id(x)]) for x in m.instructions if x is not None],edges=edges(m),contractions={str(i):m.G.get_attr(i,'merges') for i in range(m.G.n) if m.G.get_attr(i,'merges')});return ans
    return wrapped
al.Merger.dependency_graph=dg(al.Merger.dependency_graph);al.Merger.eliminate_dead_code=dce(al.Merger.eliminate_dead_code);al.Merger.longest_paths_merge=merge(al.Merger.longest_paths_merge)
def trace(frame,event,arg):
    if event=='call' and frame.f_code.co_filename.endswith('/Compiler/instructions_base.py') and frame.f_code.co_name in ('expand_merged','expand_chunk','new_instructions','expand_to_tape','expand_to_function'):
        v=frame.f_locals; obj=v.get('self'); fn=frame.f_code.co_name
        if obj is None or not hasattr(obj,'calls'):return None
        if fn=='new_instructions': key=obj.merge_id(); cache=obj.instructions
        elif fn in ('expand_to_tape','expand_to_function'):
            key=obj.base_key(v['size'],v['new_regs']);key=key+(ib.program.curr_tape,) if fn=='expand_to_function' else key;cache=obj.functions
        else:key=None;cache={}
        row=dict(method=fn,name=obj.function.__name__,tape=ib.program.curr_tape.name,width=v.get('size'),call_widths=[a[0].vector_size() for a,k in obj.calls],merge_key=stable(obj.merge_id()),cache_hit=(key in cache if key is not None else None),cache_key=stable(key))
        emit('cisc_enter',**row); frames[id(frame)]=(row,time.perf_counter(),len(cache),cache)
        return trace
    if event=='return' and id(frame) in frames:
        row,start,n,cache=frames.pop(id(frame));emit('cisc_exit',**row,cache_size_before=n,cache_size_after=len(cache),elapsed_ms=round((time.perf_counter()-start)*1000,3))
    return trace
try:
    sys.settrace(trace);runpy.run_path(str(root/'compile.py'),run_name='__main__')
finally:
    sys.settrace(None);out.write_text(json.dumps(log,indent=2,default=str)+'\n')
