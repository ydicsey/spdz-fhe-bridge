import json,sys,subprocess,os,hashlib,csv, pathlib,collections
import numpy as np
import validate as v
from check import run,D,B
from check_rotate import perm,keygen,ref_switch
S=pathlib.Path(sys.argv[2]); HEADER='op,scheme,n,key_rns,output,input0,input1,galois_elt,alpha,qsize,dnum'
# CSV parser expects position-based columns for rotation; see original rotate trace.
def row(op,z,a,b=None,g=None,parts=2):
 fmt=lambda x,k:f'{x}-{k}-3'
 prefix=f'{op},BGV,16384,4,{fmt(z,parts)},{fmt(a,3 if op=="relin" else 2)}'
 if op=='rotate':return prefix+f',{g},1,3,3'
 if b:return prefix+','+fmt(b,2)
 return prefix

def compile(name,rows):
 p=D/name;p.mkdir(exist_ok=True);(p/'trace.csv').write_text('op,scheme,n,key_rns,output,input0,input1\n'+'\n'.join(rows)+'\n')
 r=subprocess.run([str(B/'program_mapper'),'--kernlib','CSV','trace.csv',str(S/'kerngen/kerngen.py')],cwd=p,capture_output=True,text=True,timeout=60);(p/'mapper.log').write_text(r.stdout+r.stderr);assert r.returncode==0,r.stdout+r.stderr
 return p

def setup(seed,ge,*,normal_ge=None):
 rng=np.random.default_rng(seed);sk=rng.integers(-1,2,v.N);secret=[v.ntt(sk,q,g) for q,g in zip(v.QS,v.GS)];m,tw,itw=v.metadata();tables={'1':itw};keys={}
 for g in ge:
  if normal_ge is None or g in normal_ge:
   km={};keygen(km,secret,g,rng);keys[g]=km
   m.update({k.replace('gk_',f'gkg{g}_',1) if g!=1 else k:a for k,a in km.items()})
  if g==1:continue
  inv=pow(g,-1,2*v.N);tables[str(g)]=[]
  for j,(q,root) in enumerate(zip(v.QS,v.GS)):
   psi=pow(root,(q-1)//(2*v.N),q);v.store(m,f'ipsig{g}',0,j,np.array([pow(psi,-inv*k,q) for k in range(v.N)],dtype=np.int64),coeff=True)
   tables[str(g)].append(v.mont(np.array([pow(psi,-2*inv*k,q) for k in range(v.U)],dtype=np.int64),q))
 return rng,secret,m,tw,tables,keys

def rot(ct,g,keys):return ref_switch(keys[g],[[a[perm(g)] for a in c] for c in ct])
def store(m,n,ct):
 for k,c in enumerate(ct):
  for j,a in enumerate(c):v.store(m,n,k,j,a)
def test(name,seed,gs,chain=False):
 rng,secret,m,tw,itw,keys=setup(seed,set(gs)); slots=rng.integers(-20,21,v.N);v.encrypt(m,'ctin',slots,secret,rng);ct=v.extract(m,'ctin',2)
 rows=[];ref={};wants={}
 if chain:
  rows=[row('rotate','ctmid','ctin',g=gs[0]),row('rotate','ctout','ctmid',g=gs[1])];store(ref,'ctout',rot(rot(ct,gs[0],keys),gs[1],keys));wants['ctout']=slots[perm(gs[0])][perm(gs[1])]%v.T
 else:
  for i,g in enumerate(gs):
   z=f'ctout{i}';rows.append(row('rotate',z,'ctin',g=g));store(ref,z,rot(ct,g,keys));wants[z]=slots[perm(g)]%v.T
 p=compile(name,rows);res,r=run(p,m,tw,itw,ref,f'seed{seed}');
 for z,w in wants.items():np.testing.assert_array_equal(v.decrypt(res,z,secret),w)
 r.update(case=name,seed=seed,galois=gs,slots_checked=len(wants)*v.N,validation='PASS');return r
if __name__=='__main__':
 results=[]
 for name,seed,gs,chain in [('rotate3',800, [3],False),('multi',801,[3,5,25],False),('chain',802,[5,25],True)]:
  try:
   r=test(name,seed,gs,chain);results.append(r);print(r,flush=True)
  except Exception as e:
   import traceback;traceback.print_exc();results.append(dict(case=name,status='FAIL',error=str(e)[:2000]));break
  finally:(D/'rotation_verification.json').write_text(json.dumps(results,indent=2)+'\n')

 if len(results)!=3 or any(r.get("validation")!="PASS" for r in results):raise SystemExit(1)
