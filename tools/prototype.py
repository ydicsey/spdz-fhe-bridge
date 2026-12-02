"""Restricted MP-SPDZ graph -> native kerngen -> independent Montgomery oracle.
Toy symmetric BGV-style RLWE arithmetic, no key switching or security claim.
All N slots verified; no fallback for unsupported opcodes or graph structures.
"""
import argparse, json, re, subprocess, sys, pathlib, csv, collections, time, hashlib
import numpy as np
import tempfile, struct, statistics
from functools import lru_cache
P=pathlib.Path(__file__).resolve().parents[1]
N=16384; U=8192; T=65537; Q=[786432001,787808257,788463617]; G=[7,5,3]; R=2**32; MASK=np.uint64(R-1)
REV=np.array([int(f'{i:014b}'[::-1],2) for i in range(N)])

def expand(r):
 m=re.fullmatch(r'([sc])(\d+)(?:\((\d+)\))?',r)
 if not m: raise ValueError(r)
 p,b,w=m.groups();return [p+str(int(b)+j) for j in range(int(w or 1))]

def graph(path):
 ev=json.loads(path.read_text()); gs=[e for e in ev if e['event']=='graph']; assert len(gs)==1
 dead={i for e in ev if e['event']=='dce' for i in e['removed']}; return [n for n in gs[0]['nodes'] if n['node'] not in dead]

def lower(nodes,packed):
 shapes={};commands=[];inputs={};zeros=[];outs=[];ref=[];value={};opened=[]
 def declare(x,k):
  assert x not in shapes;shapes[x]=k
 def new(d,k):
  name='ct'+d[1:];declare(name,k);return name
 def pad(x,k):
  if shapes[x]==k:return x
  p='pad'+str(len(zeros));declare(p,k);zeros.append(dict(name=p,start=shapes[x],end=k));commands.append(f'COPY {p} {x}');return p
 for n in nodes:
  kind=n['class'];ds=list(map(expand,n['defs']));us=list(map(expand,n['uses']))
  if kind in ('inputmixed','vinputmixed'):
   args=n['asm'].split(' ',1)[1].split(', '); args=args[1:] if kind.startswith('v') else args
   assert len(ds)==1 and args[:2]==['3','0'];party=int(args[-1]); lanes=ds[0]
   groups=[lanes] if packed else [[l] for l in lanes]
   for group in groups:
    x=new(group[0],2);inputs[x]={'lanes':group,'party':party};value.update({d:x for d in group})
   ref.extend(dict(op='input',out=d) for d in lanes)
  elif kind in ('muls','adds','vadds','subs','vsubs'):
   assert len(ds)==1 and len(us)==2 and len(ds[0])==len(us[0])==len(us[1]); op={'muls':'MUL','adds':'ADD','vadds':'ADD','subs':'SUB','vsubs':'SUB'}[kind]
   groups=[list(zip(ds[0],*us))] if packed else [[r] for r in zip(ds[0],*us)]
   for group in groups:
    d,a,b=group[0];x,y=value[a],value[b];assert all(value[l]==x and value[r]==y for _,l,r in group)
    if op=='MUL':k=shapes[x]+shapes[y]-1
    else:k=max(shapes[x],shapes[y]);x,y=pad(x,k),pad(y,k)
    z=new(d,k);commands.append(f'{op} {z} {x} {y}');value.update({o:z for o,_,_ in group})
   ref.extend(dict(op=op,out=d,inputs=[a,b]) for d,a,b in zip(ds[0],*us))
  elif kind in ('asm_open','vasm_open'):
   assert len(us)==len(ds)==1;opened+=ds[0];lanes=us[0];groups=[lanes] if packed else [[l] for l in lanes]
   for group in groups:
    x=value[group[0]];assert all(value[l]==x for l in group);outs.append(dict(name=x,lanes=group,parts=shapes[x]))
  elif kind in ('print_reg_plain','vprint_reg_plain','print_char','print_char4','print_str'):
   assert all(l in opened for g in us for l in g)
  else: raise ValueError('unsupported '+kind)
 assert outs
 ker='CONTEXT BGV 16384 4 3\n'+'\n'.join(f'DATA {x} {k}' for x,k in shapes.items())+'\n'+'\n'.join(commands)+'\n'
 return ker,dict(inputs=inputs,zeros=zeros,outputs=outs,ref=ref,shapes=shapes)

# Independent natural-order negacyclic NTT (not SDK butterfly execution).
@lru_cache(None)
def ntt_params(q,g,inverse):
 psi=pow(g,(q-1)//(2*N),q);assert pow(psi,N,q)==q-1
 w=pow(psi,2,q);w=pow(w,-1,q) if inverse else w
 twists=np.array([pow(psi,-i if inverse else i,q) for i in range(N)],dtype=np.int64)
 twiddles=[];m=2
 while m<=N:
  k=m//2;twiddles.append(np.array([pow(w,j*(N//m),q) for j in range(k)],dtype=np.int64));m*=2
 return twists,twiddles

def ntt(a,q,g,inverse=False):
 twists,twiddles=ntt_params(q,g,inverse)
 a=np.asarray(a,dtype=np.int64)%q
 if not inverse:a=a*twists%q
 a=a[REV].copy();m=2
 for tw in twiddles:
  k=m//2;z=a.reshape(-1,m);lo=z[:,:k].copy();hi=z[:,k:]*tw%q
  z[:,:k]=(lo+hi)%q;z[:,k:]=(lo-hi)%q;m*=2
 if inverse:a=a*pow(N,-1,q)%q*twists%q
 return a

def m_mul(a,b,q):
 u=a*b;m=((u&MASK)*np.uint64(q-2))&MASK;v=(u+m*np.uint64(q))>>np.uint64(32);return v-(v>=q)*np.uint64(q)
def mont(a,q):return (np.asarray(a,dtype=np.uint64)*np.uint64(R%q))%np.uint64(q)
def demont(a,q):return m_mul(a,np.ones_like(a),q).astype(np.int64)
def name(x,k,j,u):return f'{x}_{k}_{j}_{u}'
def write(mem,x,k,j,a):
 for u in range(N//U):mem[name(x,k,j,u)]=a[u*U:(u+1)*U].copy()
def read(mem,x,k,j):return np.concatenate([mem[name(x,k,j,u)] for u in range(N//U)])

def execute(lines,mem):
 counts=collections.Counter()
 for line in lines:
  _,op,z,*args=map(str.strip,line.split(','));counts[op]+=1
  if op=='copy': assert len(args)==1;mem[z]=mem[args[0]].copy();continue
  assert op in ('mul','mac','add','sub') and len(args)==3, line
  a,b,j=args;q=Q[int(j)];a,b=mem[a],mem[b];assert a.size==b.size==U
  if op in ('mul','mac'):
   v=m_mul(a,b,q)
   if op=='mac':v=(v+mem[z])%q
  elif op=='add':v=(a+b)%q
  else:v=(a+q-b)%q
  assert np.all(v<q);mem[z]=v
 return counts

def decrypt(mem,o,secret):
 residues=[]
 for j,(q,g) in enumerate(zip(Q,G)):
  v=np.zeros(N,dtype=np.int64);s=secret[j];sp=np.ones(N,dtype=np.int64)
  for k in range(o['parts']):
   v=(v+demont(read(mem,o['name'],k,j),q)*sp%q)%q;sp=sp*s%q
  residues.append(ntt(v,q,g,True))
 # Exact centered CRT reconstruction, then reduce mod plaintext t.
 M=int(np.prod(np.array(Q,dtype=object)));a=sum(r.astype(object)*(M//q)*pow(M//q,-1,q) for r,q in zip(residues,Q))%M
 a=np.where(a>M//2,a-M,a); coeff=np.array(a%T,dtype=np.int64)
 return ntt(coeff,T,3)

def native_eval(executable, csvfile, mem, plan, repeats):
 def write_str(f,s):
  b=s.encode();f.write(struct.pack('<I',len(b)));f.write(b)
 with tempfile.TemporaryDirectory() as d:
  f=pathlib.Path(d)/'in.bin';o=pathlib.Path(d)/'out.bin';outs=[name(x['name'],k,j,u) for x in plan['outputs'] for k in range(x['parts']) for j in range(len(Q)) for u in range(N//U)]
  with f.open('wb') as h:
   h.write(struct.pack('<I',len(Q))+struct.pack('<'+'I'*len(Q),*Q)+struct.pack('<I',len(mem)))
   for x,a in mem.items():write_str(h,x);h.write(a.astype('<u4').tobytes())
   h.write(struct.pack('<I',len(outs)))
   for x in outs:write_str(h,x)
  p=subprocess.run([str(executable),str(csvfile),str(f),str(o),str(repeats)],capture_output=True,text=True,check=True)
  with o.open('rb') as h:
   n=struct.unpack('<I',h.read(4))[0];assert n==len(outs);res={}
   for _ in range(n):
    l=struct.unpack('<I',h.read(4))[0];x=h.read(l).decode();res[x]=np.frombuffer(h.read(U*4),dtype='<u4').astype(np.uint64)
   assert h.read()==b'' and set(res)==set(outs)
  return res,json.loads(p.stdout)

def check(lines,plan,seed,values,native=None,csvfile=None,repeats=7):
 rng=np.random.default_rng(seed); sk=rng.integers(-1,2,N); secret=[ntt(sk,q,g) for q,g in zip(Q,G)];mem={}
 for x,meta in plan['inputs'].items():
  slots=np.zeros(N,dtype=np.int64);ls=meta['lanes'];slots[:len(ls)]=[values[l] for l in ls];p=ntt(slots,T,3,True);p=np.where(p>T//2,p-T,p);e=rng.integers(-1,2,N);p=p+T*e
  for j,(q,g) in enumerate(zip(Q,G)):
   a=rng.integers(0,q,N);b=(ntt(p,q,g)-a*secret[j])%q
   write(mem,x,0,j,mont(b,q));write(mem,x,1,j,mont(a,q))
 for z in plan['zeros']:
  for k in range(z['start'],z['end']):
   for j,q in enumerate(Q):write(mem,z['name'],k,j,np.zeros(N,dtype=np.uint64))
 native_result,bench=(native_eval(native,csvfile,mem,plan,repeats) if native else ({},{}))
 counts=execute(lines,mem); vals=dict(values)
 for k,a in native_result.items():
  assert np.array_equal(a,mem[k]),('native coefficient mismatch',k)
  mem[k]=a # decrypt actual SDK output after independent coefficient cross-check
 native_coefficients=sum(a.size for a in native_result.values())
 for r in plan['ref']:
  if r['op']=='input':continue
  a,b=[vals[x] for x in r['inputs']];vals[r['out']]={'MUL':a*b,'ADD':a+b,'SUB':a-b}[r['op']]%T
 checked=0;observed={}
 for o in plan['outputs']:
  want=np.zeros(N,dtype=np.int64);ls=o['lanes'];want[:len(ls)]=[vals[x] for x in ls];got=decrypt(mem,o,secret)
  if not np.array_equal(want,got):raise AssertionError((o['name'],seed,np.flatnonzero(want!=got)[:10].tolist(),want[:16].tolist(),got[:16].tolist()))
  checked+=N;observed.update({l:int(got[j]) for j,l in enumerate(ls)})
 return dict(seed=seed,slots_checked=checked,observed=observed,opcodes=dict(counts),native_coefficients_checked=native_coefficients,native_bench=bench)

def memfile(plan,path):
 rows=['dload, ntt_auxiliary_table, 0','dload, ntt_routing_table, 1','dload, intt_auxiliary_table, 2','dload, intt_routing_table, 3']+[f'dload, twid, {i}' for i in range(4,12)]+['dload, ones, 12'];addr=len(rows)
 for x,meta in plan['inputs'].items():
  for k in range(2):
   for j in range(len(Q)):
    for u in range(N//U):rows.append(f'dload, poly, {addr}, {name(x,k,j,u)}');addr+=1
 for z in plan['zeros']:
  for k in range(z['start'],z['end']):
   for j in range(len(Q)):
    for u in range(N//U):rows.append(f'dload, poly, {addr}, {name(z["name"],k,j,u)}');addr+=1
 for o in plan['outputs']:
  for k in range(o['parts']):
   for j in range(len(Q)):
    for u in range(N//U):rows.append(f'dstore, {name(o["name"],k,j,u)}, {addr}');addr+=1
 path.write_text('\n'.join(rows)+'\n')

def main():
 parser=argparse.ArgumentParser();parser.add_argument('sdk',type=pathlib.Path);parser.add_argument('--seeds',type=int,default=3);parser.add_argument('--native',type=pathlib.Path);parser.add_argument('--repeats',type=int,default=7);args=parser.parse_args();kg=args.sdk/'p-isa_tools/kerngen/kerngen.py';summary=[]
 for case in ['independent','vector16']:
  root=P/'results'/case;nodes=graph(root/'graph.json');results={}
  for mode in (['scalar'] if case=='independent' else ['scalar','packed']):
   dest=root/mode;dest.mkdir(exist_ok=True);ker,plan=lower(nodes,mode=='packed');(dest/'program.ker').write_text(ker);(dest/'plan.json').write_text(json.dumps(plan,indent=2)+'\n');memfile(plan,dest/'program.tw.mem')
   t=time.perf_counter();r=subprocess.run([sys.executable,str(kg),'-q'],input=ker,text=True,capture_output=True,check=True);elapsed=time.perf_counter()-t; (dest/'program.csv').write_text(r.stdout);(dest/'kerngen.stderr').write_text(r.stderr);lines=r.stdout.strip().splitlines()
   # same application inputs for scalar/packed, independent deterministic RNG for test values
   tests=[]
   for seed in range(args.seeds):
    rng=np.random.default_rng(100+seed);vs={r['out']:int(rng.integers(0,101)) for r in plan['ref'] if r['op']=='input'};t0=time.perf_counter();row=check(lines,plan,seed,vs,args.native,dest/'program.csv',args.repeats);row['oracle_seconds']=time.perf_counter()-t0;tests.append(row);print(case,mode,'seed',seed,'checked',row['slots_checked'],flush=True)
   (dest/'verification.json').write_text(json.dumps(tests,indent=2)+'\n');results[mode]=tests;summary.append(dict(case=case,mode=mode,inputs=len(plan['inputs']),outputs=len(plan['outputs']),pisa=len(lines),kerngen_seconds=elapsed,checked=sum(x['slots_checked'] for x in tests),seeds=args.seeds,opcodes=tests[0]['opcodes'],native_coefficients_checked=sum(x['native_coefficients_checked'] for x in tests),native_execution_median_ms=statistics.median([v for x in tests for v in x['native_bench']['execution_ms']]) if args.native else None))
  if 'packed' in results:assert all(a['observed']==b['observed'] for a,b in zip(results['scalar'],results['packed']))
 (P/'results'/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
