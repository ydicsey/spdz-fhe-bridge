"""Use native MP-SPDZ graph after DCE, same workload in scalar/packed, immediate/lazy modes."""
import validate as v
import sys,pathlib,collections,json,statistics
import numpy as np

def lower(nodes,packed,lazy):
 ker,plan=v.base.lower(nodes,packed)
 # Strict single-use two-products plus add. No arbitrary reassociation.
 ops=[x.split() for x in ker.splitlines() if x.split()[0] in ('MUL','ADD')]
 mul={z:(a,b) for op,z,a,b in ops if op=='MUL'}; adds={z:(a,b) for op,z,a,b in ops if op=='ADD'}
 uses=collections.Counter(x for _,_,a,b in ops for x in (a,b)); output_names={o['name'] for o in plan['outputs']}
 assert set(adds)==output_names and len(mul)==2*len(adds)
 assert all(uses[m]==1 for m in mul) and all(x in mul for ab in adds.values() for x in ab)
 assert all(x in plan['inputs'] for ab in mul.values() for x in ab)
 shapes={x:2 for x in plan['inputs']}; commands=[]; groups={}
 for z,(m0,m1) in adds.items():
  for m in (m0,m1):
   shapes[m]=3;commands.append(f'MUL {m} {" ".join(mul[m])}')
   if not lazy:
    shapes['rr'+m]=2;commands.append(f'RELIN rr{m} {m}')
  shapes[z]=2
  if lazy:
   shapes['sum'+z]=3;commands.extend((f'ADD sum{z} {m0} {m1}',f'RELIN {z} sum{z}'))
  else:commands.append(f'ADD {z} rr{m0} rr{m1}')
  groups[z]=[mul[m0],mul[m1]]
 assert all(x.startswith(('ct','rrct','sumct')) for x in shapes)
 result='CONTEXT BGV 16384 4 3\n'+''.join(f'DATA {x} {k}\n' for x,k in shapes.items())+'\n'.join(commands)+'\n'
 return result,plan,groups

def main():
 kg=pathlib.Path(sys.argv[1]);exe=pathlib.Path(sys.argv[2]);nodes=v.base.graph(v.OUT/'vector16/graph.json');results=[]
 modes=[('scalar_immediate',False,False),('packed_immediate',True,False),('packed_lazy',True,True)]
 programs={}
 for name,packed,lazy in modes:
  ker,plan,groups=lower(nodes,packed,lazy);path,cnt=v.gen(kg,'vector16/'+name,ker);programs[name]=path,cnt,plan,groups,lazy
  (path.parent/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
 for seed in range(int(sys.argv[3]) if len(sys.argv)>3 else 1):
  rng=np.random.default_rng(1700+seed);sk=rng.integers(-1,2,v.N);secret=[v.ntt(sk,q,g) for q,g in zip(v.QS,v.GS)];meta,tw,itw=v.metadata();v.keygen(meta,secret,rng)
  values={r['out']:int(rng.integers(0,101)) for r in programs['scalar_immediate'][2]['ref'] if r['op']=='input'}
  # Boundary lane, in original integer domain (no modular wrap).
  for index in (0,16,32,48):values['s'+str(index)]=100
  expected=dict(values)
  for r in programs['scalar_immediate'][2]['ref']:
   if r['op']=='input':continue
   a,b=[expected[x] for x in r['inputs']];expected[r['out']]=a*b if r['op']=='MUL' else a+b
  observed={}
  for mode,(path,cnt,plan,groups,lazy) in programs.items():
   m=dict(meta);encrypt_rng=np.random.default_rng(seed+1900)
   for x,inp in plan['inputs'].items():
    slots=np.zeros(v.N,dtype=np.int64);ls=inp['lanes'];slots[:len(ls)]=[values[l] for l in ls];v.encrypt(m,x,slots,secret,encrypt_rng)
   outputs=[s for o in plan['outputs'] for s in v.names(o['name'],2)]
   res,bench=v.native(exe,path,m,tw,itw,outputs,3);obs={}
   for o in plan['outputs']:
    z=o['name'];ls=o['lanes'];(a,b),(c,d)=groups[z];x=v.mult(v.extract(m,a,2),v.extract(m,b,2));y=v.mult(v.extract(m,c,2),v.extract(m,d,2))
    ref=v.relin_reference(m,v.add(x,y)) if lazy else v.add(v.relin_reference(m,x),v.relin_reference(m,y))
    for k in range(2):
     for j in range(3):np.testing.assert_array_equal(v.load(res,z,k,j),ref[k][j],err_msg=f'{mode} seed {seed} {z}/{k}/{j}')
    got=v.decrypt(res,z,secret);want=np.zeros(v.N,dtype=np.int64);want[:len(ls)]=[expected[l] for l in ls];np.testing.assert_array_equal(got,want,err_msg=f'{mode} seed {seed} {z} slots');obs.update({l:int(got[i]) for i,l in enumerate(ls)})
   observed[mode]=obs
   row=dict(mode=mode,seed=seed,inputs=len(plan['inputs']),outputs=len(plan['outputs']),pisa=sum(cnt.values()),opcodes=dict(cnt),coefficients_checked=len(plan['outputs'])*2*3*v.N,slots_checked=len(plan['outputs'])*v.N,bench=bench,observed=obs);results.append(row)
   (v.OUT/'vector16/verification.json').write_text(json.dumps(results,indent=2)+'\n')
   print(mode,seed,'PASS',row['pisa'],bench,flush=True)
  assert observed['scalar_immediate']==observed['packed_immediate']==observed['packed_lazy']
 (v.OUT/'vector16/verification.json').write_text(json.dumps(results,indent=2)+'\n')
 for mode,_,_ in modes:print(mode,'median ms',statistics.median(t for r in results if r['mode']==mode for t in r['bench']['execution_ms']))
if __name__=='__main__':main()
