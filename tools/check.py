import sys,pathlib,json,subprocess,tempfile,re,time,csv,hashlib
import numpy as np
import validate as v
import os
D=pathlib.Path(os.environ.get('FHE_RESULTS_DIR', pathlib.Path(__file__).resolve().parents[1]/'results')).resolve()
B=pathlib.Path(sys.argv[1]); results_file=D/'verification.json'
def grouped(m):
 polys={};imm={}
 for k,a in m.items():
  if k in ('one','iN') or k.startswith(('R2_','t_','it_mod_p_','iq_mod_p_')):imm[k]=int(a[0]);assert np.all(a==a[0]);continue
  root,u=k.rsplit('_',1);polys.setdefault(root,{})[int(u)]=a
 assert all(set(a)=={0,1} for a in polys.values())
 return {k:np.concatenate([a[0],a[1]]).tolist() for k,a in polys.items()},imm

def run(p,m,tw,itw,ref,label):
 if (p/'trace_pisa.tw.mem').exists():
  rows=[list(map(str.strip,r)) for r in csv.reader((p/'trace_pisa.tw.mem').open())];dloads={r[3] for r in rows if r[:2]==['dload','poly']};stores={r[1] for r in rows if r[0]=='dstore'}
  assert dloads<=m.keys(),dloads-m.keys();assert stores==ref.keys(),(stores-ref.keys(),ref.keys()-stores)
 else:
  # Standalone kernel experiment: the native modeler checks actual outputs against the reference.
  stores=set(ref)
 ip,imm=grouped(m);op,_=grouped(ref)
 fixture={'metadata':{'RNS_modulus':v.QS,'twiddle':{'ntt':[a.tolist() for a in tw],'intt':{k:[a.tolist() for a in rows] for k,rows in itw.items()} if isinstance(itw,dict) else [a.tolist() for a in itw]},'immediate':imm},'input':ip,'output':op}
 with tempfile.TemporaryDirectory() as td:
  f=pathlib.Path(td)/'fixture.json';out=pathlib.Path(td)/'output.csv';
  with f.open('w') as stream:json.dump(fixture,stream,separators=(',',':'))
  del fixture,ip,op,imm
  import gc;gc.collect()
  start=time.monotonic();r=subprocess.run([str(B/'functional_modeler'),str(p/'trace_pisa.csv'),'--json',str(f),'--pof',str(out)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=180);elapsed=time.monotonic()-start
  (p/f'{label}.log').write_text(r.stdout);assert r.returncode==0 and 'Validation: SUCCESS' in r.stdout and 'FAILURE' not in r.stdout,r.stdout[-2000:]
  res={}
  for line in out.open():
   tag,k,rest=line.rstrip().split(',',2);assert tag=='memory' and k not in res;res[k]=np.fromstring(rest,dtype=np.uint64,sep=',')
  assert set(res)==stores;assert all(a.shape==(v.U,) for a in res.values())
  for k,a in ref.items():np.testing.assert_array_equal(res[k],a,err_msg=k)
  return res,dict(pisa=sum(1 for _ in (p/'trace_pisa.csv').open()),coefficients_checked=sum(len(a) for a in ref.values()),execution_ms=float(re.search(r'Execution: ([\d.eE+-]+)ms',r.stdout)[1]),wall_seconds=elapsed,fixture_sha256=hashlib.sha256(f.read_bytes()).hexdigest(),output_sha256=hashlib.sha256(out.read_bytes()).hexdigest())

def check(name,seed):
 p=D/name;plan=json.loads((p/'plan.json').read_text());w=plan['width'];mode=plan['mode'];rng=np.random.default_rng(seed+6500);sk=rng.integers(-1,2,v.N);secret=[v.ntt(sk,q,g) for q,g in zip(v.QS,v.GS)];m,tw,itw=v.metadata();v.keygen(m,secret,rng)
 vals={l:int(rng.integers(-100,101)) for l in sorted({l for ls in plan['inputs'].values() for l in ls})}
 for s in ('s0',f's{4*w}'):vals[s]=-100
 for x,ls in plan['inputs'].items():
  slots=np.zeros(v.N,dtype=np.int64);slots[:len(ls)]=[vals[l] for l in ls];v.encrypt(m,x,slots,secret,rng)
 ref={};expected={}
 for z,o in plan['outputs'].items():
  terms=[v.mult(v.extract(m,a,2),v.extract(m,b,2)) for a,b in o['pairs']]
  if mode!='lazy':terms=[v.relin_reference(m,t) for t in terms]
  s=terms[0]
  for t in terms[1:]:s=v.add(s,t)
  if mode=='lazy':s=v.relin_reference(m,s)
  for k in range(2):
   for j in range(3):v.store(ref,z,k,j,s[k][j])
  want=np.zeros(v.N,dtype=np.int64);want[:len(o['indices'])]=[sum(vals[plan['inputs'][a][i]]*vals[plan['inputs'][b][i]] for a,b in o['pairs'])%v.T for i in range(len(o['indices']))];expected[z]=want
 res,row=run(p,m,tw,itw,ref,f'modeler-seed{seed}');observed={}
 for z,o in plan['outputs'].items():
  got=v.decrypt(res,z,secret);np.testing.assert_array_equal(got,expected[z]);observed.update({str(i):int(got[j]) for j,i in enumerate(o['indices'])})
 row.update(mode=name,seed=seed,width=w,slots_checked=len(expected)*v.N,observed=observed,validation='SUCCESS');return row
if __name__=='__main__':
 results=json.loads(results_file.read_text()) if results_file.exists() else []
 for name,seed in [tuple(a.split(':')) for a in sys.argv[2:]]:
  row=check(name,int(seed));results.append(row);results_file.write_text(json.dumps(results,indent=2)+'\n');print(name,seed,'PASS',row['pisa'],row['execution_ms'],flush=True)
 for a in results:
  for b in results:
   if (a['width'],a['seed'])==(b['width'],b['seed']):assert a['observed']==b['observed']
