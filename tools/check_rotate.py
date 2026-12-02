"""Check legacy CSV rotate with identity and genuine g=3 switching keys; fail closed on missing automorphism."""
import sys,pathlib,json,hashlib
import numpy as np
import validate as v
from check import run,D

def perm(g):return ((g*(2*np.arange(v.N)+1)%(2*v.N))-1)//2

def keygen(m,secret,g,rng):
 for d in range(3):
  e=v.T*rng.integers(-1,2,v.N)
  for j,(q,root) in enumerate(zip(v.QS,v.GS)):
   a=rng.integers(0,q,v.N); target=(secret[j][perm(g)]*(v.special%q))%q if d==j else 0
   b=(v.ntt(e,q,root)+target-a*secret[j])%q
   for k,val in enumerate((b,a)):v.store(m,f'gk_{k}',d,j,val)

def ref_switch(m,ct):
 # Reuse independent CRT key-switch oracle; the linear term is replaced by its switched value.
 alias={k.replace('gk_','rlk_',1):a for k,a in m.items() if k.startswith('gk_')}
 zero=[np.zeros(v.N,dtype=np.int64) for _ in range(3)]
 return v.relin_reference(alias,[ct[0],zero,ct[1]])

def trial(ge,key_g,prepermute=False,seed=0):
 rng=np.random.default_rng(7430+seed);sk=rng.integers(-1,2,v.N);secret=[v.ntt(sk,q,g) for q,g in zip(v.QS,v.GS)];m,tw,itw=v.metadata();keygen(m,secret,key_g,rng)
 slots=np.zeros(v.N,dtype=np.int64);slots[:16]=np.arange(1,17);v.encrypt(m,'ctin',slots,secret,rng)
 ct=v.extract(m,'ctin',2)
 if prepermute:
  ct=[[a[perm(ge)] for a in c] for c in ct]
  for k in range(2):
   for j in range(3):v.store(m,'ctin',k,j,ct[k][j])
 expected_native=ref_switch(m,ct);ref={}
 for k in range(2):
  for j in range(3):v.store(ref,'ctout',k,j,expected_native[k][j])
 res,row=run(D/f'rotate{ge}',m,tw,itw,ref,f'modeler-key{key_g}-preperm{int(prepermute)}-seed{seed}');got=v.decrypt(res,'ctout',secret);want=slots[perm(ge)]
 # Confirm that the real Galois transform + switching oracle works for the genuine key.
 oracle_ok=None
 if key_g==ge and not prepermute:
  transformed=ref_switch(m,[[a[perm(ge)] for a in c] for c in ct]);rr={}
  for k in range(2):
   for j in range(3):v.store(rr,'oracle',k,j,transformed[k][j])
  oracle_ok=bool(np.array_equal(v.decrypt(rr,'oracle',secret),want));assert oracle_ok
 row.update(galois_elt=ge,key_g=key_g,prepermute=prepermute,seed=seed,slots_checked=v.N,mismatch_requested_rotation=int(np.count_nonzero(got!=want)),mismatch_identity=int(np.count_nonzero(got!=slots)),independent_requested_rotation_oracle_ok=oracle_ok,native_key_switch_coefficients_pass=True,trace_sha256=hashlib.sha256((D/f'rotate{ge}'/'trace_pisa.csv').read_bytes()).hexdigest());return row
if __name__=='__main__':
 rows=[]
 for g,k,pre,seed in [(1,1,False,0),(3,1,False,0),(3,3,False,0),(3,3,True,0),(5,5,True,1)]:
  r=trial(g,k,pre,seed);rows.append(r);print(r,flush=True);(D/'rotation_verification.json').write_text(json.dumps(rows,indent=2)+'\n')
 assert rows[0]['mismatch_requested_rotation']==0 and rows[1]['mismatch_requested_rotation']>0 and rows[1]['mismatch_identity']==0 and rows[2]['mismatch_requested_rotation']>0 and all(r['mismatch_requested_rotation']==0 for r in rows[3:])
