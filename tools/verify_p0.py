import sys,pathlib,json,subprocess,tempfile,re,time,csv,hashlib
import numpy as np
import validate as v
from p0_fixture import grouped, write_fixture, file_sha256
import os
D=pathlib.Path(os.environ['FHE_RESULTS_DIR']).resolve()
B=pathlib.Path(sys.argv[1]); modes=sys.argv[3:] or ['packed_lazy','packed_immediate','scalar_immediate'];seeds=int(sys.argv[2]);results=[]
import os
start_seed=int(os.environ.get("FIRST_SEED",0))
if start_seed and (D/"verification.json").exists():results=json.loads((D/"verification.json").read_text())
def verify(mode,seed,meta,tw,itw,secret,values,expected):
 p=D/mode;plan=json.loads((p/'plan.json').read_text());groups=json.loads((p/'groups.json').read_text());m=dict(meta);rng=np.random.default_rng(seed+1900)
 for x,inp in plan['inputs'].items():
  slots=np.zeros(v.N,dtype=np.int64);ls=inp['lanes'];slots[:len(ls)]=[values[l] for l in ls];v.encrypt(m,x,slots,secret,rng)
 rows=[list(map(str.strip,r)) for r in csv.reader((p/'trace_pisa.tw.mem').open())]; dloads={r[3] for r in rows if r[:2]==['dload','poly']};stores={r[1] for r in rows if r[0]=='dstore'}
 assert dloads<=m.keys(),dloads-m.keys()
 want_names={x for o in plan['outputs'] for x in v.names(o['name'],2)};assert stores==want_names,(stores-want_names,want_names-stores)
 ref={};observed={}
 for o in plan['outputs']:
  z=o['name'];(a,b),(c,d)=groups[z];x=v.mult(v.extract(m,a,2),v.extract(m,b,2));y=v.mult(v.extract(m,c,2),v.extract(m,d,2));r=v.relin_reference(m,v.add(x,y)) if mode.endswith('lazy') else v.add(v.relin_reference(m,x),v.relin_reference(m,y))
  for k in range(2):
   for j,q in enumerate(v.Q):v.store(ref,z,k,j,r[k][j])
 ip,imm=grouped(m);op,_=grouped(ref)
 metadata={'RNS_modulus':v.QS,'twiddle':{'ntt':[a.tolist() for a in tw],'intt':[a.tolist() for a in itw]},'immediate':imm}
 with tempfile.TemporaryDirectory() as td:
  f=pathlib.Path(td)/'fixture.json';out=pathlib.Path(td)/'output.csv';fixture_sha=write_fixture(f,metadata,ip,op)
  # The native process needs the complete program, not a tiled/summed timing proxy.
  # Release Python input buffers before allocating Modeler registers.
  del m,ip,op,metadata,imm
  cmd=[str(B/'functional_modeler'),str(p/'trace_pisa.csv'),'--json',str(f),'--pof',str(out)]
  start=time.monotonic();r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=600);elapsed=time.monotonic()-start
  (p/f'modeler-seed{seed}.log').write_text(r.stdout);print(mode,seed,'rc',r.returncode,'wall',round(elapsed,2),flush=True)
  assert r.returncode==0 and 'Validation: SUCCESS' in r.stdout and 'FAILURE' not in r.stdout,r.stdout[-2000:]
  res={}
  for line in out.open():
   tag,k,rest=line.rstrip().split(',',2);assert tag=='memory' and k not in res;res[k]=np.fromstring(rest,dtype=np.uint64,sep=',')
  assert set(res)==want_names,(set(res)-want_names,want_names-set(res));assert all(a.shape==(v.U,) for a in res.values())
  for k,a in ref.items():np.testing.assert_array_equal(res[k],a,err_msg=f'{mode} seed{seed} {k}')
  for o in plan['outputs']:
   z=o['name'];ls=o['lanes'];got=v.decrypt(res,z,secret);want=np.zeros(v.N,dtype=np.int64);want[:len(ls)]=[expected[l] for l in ls];np.testing.assert_array_equal(got,want,err_msg=f'{mode} seed{seed} {z}');observed.update({l:int(got[i]) for i,l in enumerate(ls)})
  return dict(mode=mode,seed=seed,pisa=sum(1 for _ in (p/'trace_pisa.csv').open()),coefficients_checked=sum(len(a) for a in ref.values()),slots_checked=len(plan['outputs'])*v.N,observed=observed,fixture_sha256=fixture_sha,output_sha256=file_sha256(out),returncode=r.returncode,validation='SUCCESS',wall_seconds=elapsed,execution_ms=float(re.search(r'Execution: ([\d.eE+-]+)ms',r.stdout)[1]))
for seed in range(start_seed,start_seed+seeds):
 rng=np.random.default_rng(1700+seed);sk=rng.integers(-1,2,v.N);secret=[v.ntt(sk,q,g) for q,g in zip(v.QS,v.GS)];meta,tw,itw=v.metadata();v.keygen(meta,secret,rng)
 plan=json.loads((D/'scalar_immediate/plan.json').read_text());values={r['out']:int(rng.integers(0,101)) for r in plan['ref'] if r['op']=='input'}
 width=len(plan['outputs']);assert width in (16,64,128,256)
 # The same boundary case in the first logical lane of each native input vector.
 # Use the graph-derived input order instead of assuming register numbering.
 input_lanes=[r['out'] for r in plan['ref'] if r['op']=='input'];assert len(input_lanes)==4*width
 for lane in input_lanes[::width]:values[lane]=100
 assert len({l for o in plan['outputs'] for l in o['lanes']})==width
 expected=dict(values)
 for r in plan['ref']:
  if r['op']=='input':continue
  a,b=[expected[x] for x in r['inputs']];expected[r['out']]=a*b if r['op']=='MUL' else a+b
 for mode in modes:
  row=verify(mode,seed,meta,tw,itw,secret,values,expected);assert set(row['observed'])=={l for o in plan['outputs'] for l in o['lanes']};results.append(row);(D/'verification.json').write_text(json.dumps(results,indent=2)+'\n');print(mode,seed,'PASS',row['coefficients_checked'],row['slots_checked'],flush=True)
 assert all(r['observed']==results[-1]['observed'] for r in results if r['seed']==seed)
