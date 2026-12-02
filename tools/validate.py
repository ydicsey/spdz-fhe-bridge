"""Test-only BGV evaluation keys and independent ring oracle; no production security claim."""
import pathlib,sys,subprocess,struct,tempfile,json,collections,statistics,time
import numpy as np
import prototype as base
P=pathlib.Path(__file__).resolve().parents[1]; OUT=P/'results'
N,U,T,R=base.N,base.U,base.T,base.R
Q=base.Q; G=base.G; QS=Q+[790364161]; GS=G+[14]; special=QS[-1]
REV=base.REV
ntt=base.ntt; mont=base.mont; demont=base.demont

def write(m,x,k,j,a): base.write(m,x,k,j,a)
def read(m,x,k,j): return base.read(m,x,k,j)
def residue(a,q,g): return ntt(a,q,g)
def store(m,x,k,j,a,coeff=False): write(m,x,k,j,mont(a[REV] if coeff else a,QS[j]))
def load(m,x,k,j,coeff=False):
 a=demont(read(m,x,k,j),QS[j]);return a[REV] if coeff else a
def imm(m,x,v): m[x]=np.full(U,v,dtype=np.uint64)
def metadata():
 m={}; tw=[]; itw=[]
 for j,(q,g) in enumerate(zip(QS,GS)):
  psi=pow(g,(q-1)//(2*N),q); assert pow(psi,N,q)==q-1
  for s,p in [('psi',psi),('ipsi',pow(psi,-1,q))]: store(m,s,0,j,np.array([pow(p,k,q) for k in range(N)],dtype=np.int64),coeff=True)
  tw.append(mont(np.array([pow(psi,2*k,q) for k in range(U)]),q)); itw.append(mont(np.array([pow(psi,-2*k,q) for k in range(U)]),q))
  imm(m,f'R2_{j}',R*R%q);imm(m,f't_{j}',T*R%q)
  if j<3:imm(m,f'iq_mod_p_3_{j}',pow(special,-1,q)*R%q)
 imm(m,'one',1);imm(m,'iN',R//N);imm(m,'it_mod_p_3',-pow(T,-1,special)*R%special)
 return m,tw,itw

def native(exe,csv,mem,tw,itw,outs,repeats=1):
 def wstr(f,s): b=s.encode();f.write(struct.pack('<I',len(b))+b)
 with tempfile.TemporaryDirectory() as d:
  inp=pathlib.Path(d)/'input';out=pathlib.Path(d)/'output'
  with inp.open('wb') as f:
   f.write(struct.pack('<I',len(QS))+struct.pack('<4I',*QS))
   for a,b in zip(tw,itw):f.write(a.astype('<u4').tobytes()+b.astype('<u4').tobytes())
   f.write(struct.pack('<I',len(mem)))
   for k,v in mem.items():wstr(f,k);f.write(v.astype('<u4').tobytes())
   f.write(struct.pack('<I',len(outs)))
   for x in outs:wstr(f,x)
  p=subprocess.run([str(exe),str(csv),str(inp),str(out),str(repeats)],capture_output=True,text=True)
  if p.returncode:raise RuntimeError((p.returncode,p.stdout,p.stderr))
  with out.open('rb') as f:
   num=struct.unpack('<I',f.read(4))[0];assert num==len(outs);res={}
   for _ in outs:
    k=f.read(struct.unpack('<I',f.read(4))[0]).decode();res[k]=np.frombuffer(f.read(U*4),dtype='<u4').astype(np.uint64)
   assert not f.read() and set(res)==set(outs)
 return res,json.loads(p.stdout)

def gen(kg,label,ker):
 d=OUT/label;d.mkdir(exist_ok=True);(d/'program.ker').write_text(ker)
 p=subprocess.run([sys.executable,str(kg),'-q','-l'],input=ker,text=True,capture_output=True,check=True)
 (d/'kerngen.csv').write_text(p.stdout); (d/'kerngen.stderr').write_text(p.stderr)
 # Native legacy generator already supplies the PMD (14), packed w parameter.
 # Validate the contract, do not rewrite the generated instruction stream.
 rows=p.stdout.strip().splitlines()
 assert all(line.split(', ')[0]=='14' for line in rows)
 path=d/'native.csv';path.write_text('\n'.join(rows)+'\n');return path,collections.Counter(x.split(', ')[1] for x in rows)

def names(x,parts,limbs=3):return [base.name(x,k,j,u) for k in range(parts) for j in range(limbs) for u in range(2)]

def transform_test(kg,exe):
 m,tw,itw=metadata();rng=np.random.default_rng(12);expected={}
 for j,(q,g) in enumerate(zip(Q,G)):
  x=rng.integers(0,q,N);store(m,'a',0,j,x,coeff=True);expected[j]=x
 path,c=gen(kg,'ntt_roundtrip','CONTEXT BGV 16384 4 3\nDATA a 1\nDATA b 1\nDATA c 1\nNTT b a\nINTT c b\n')
 v,_=native(exe,path,m,tw,itw,names('b',1)+names('c',1))
 for j,(q,g) in enumerate(zip(Q,G)):
  np.testing.assert_array_equal(load(v,'b',0,j),ntt(expected[j],q,g));np.testing.assert_array_equal(load(v,'c',0,j,coeff=True),expected[j])
 print('NTT roundtrip PASS',c,flush=True)

def encrypt(m,x,slots,secret,rng):
 coeff=ntt(slots,T,3,True);coeff=np.where(coeff>T//2,coeff-T,coeff)+T*rng.integers(-1,2,N)
 for j,(q,g) in enumerate(zip(Q,G)):
  a=rng.integers(0,q,N);b=(ntt(coeff,q,g)-a*secret[j])%q
  store(m,x,0,j,b);store(m,x,1,j,a)

def keygen(m,secret,rng):
 # One CRT-selector digit per active qi; P*s^2 only on that digit's qi.
 # Each digit is a test RLWE encryption over QP, with one shared error polynomial.
 for d in range(3):
  e=T*rng.integers(-1,2,N)
  for j,(q,g) in enumerate(zip(QS,GS)):
   a=rng.integers(0,q,N);target=(secret[j]*secret[j]%q)*(special%q)%q if d==j else 0
   b=(ntt(e,q,g)+target-a*secret[j])%q
   for k,val in enumerate((b,a)):
    store(m,f'rlk_{k}',d,j,val)

def mult(a,b):
 return [[sum(a[l][j]*b[k-l][j]%q for l in range(len(a)) if 0<=k-l<len(b))%q for j,q in enumerate(Q)] for k in range(len(a)+len(b)-1)]
def add(a,b):return [[(a[k][j]+b[k][j])%q for j,q in enumerate(Q)] for k in range(len(a))]
def extract(m,x,k):return [[load(m,x,l,j) for j in range(3)] for l in range(k)]

def relin_reference(m,c):
 # Independent whole-polynomial oracle, not an interpreter of the P-ISA schedule.
 digits=[ntt(c[2][d],Q[d],G[d],True) for d in range(3)]
 accum=[[sum(ntt(digits[d]%q,q,g)*load(m,f'rlk_{k}',d,j)%q for d in range(3))%q for j,(q,g) in enumerate(zip(QS,GS))] for k in range(2)]
 result=[]
 for k in range(2):
  delta=ntt(accum[k][3],special,GS[3],True)*(-pow(T,-1,special)%special)%special
  result.append([((accum[k][j]+T*ntt(delta%q,q,g))%q*pow(special,-1,q)%q+c[k][j])%q for j,(q,g) in enumerate(zip(Q,G))])
 return result

def decrypt(v,x,secret):
 # SDK NTT-domain storage is natural-order for this fixture.
 m={}
 for k in range(2):
  for j,q in enumerate(Q):write(m,x,k,j,mont(load(v,x,k,j),q))
 return base.decrypt(m,dict(name=x,parts=2),secret[:3])

def main():
 kg=pathlib.Path(sys.argv[1]);exe=pathlib.Path(sys.argv[2]);transform_test(kg,exe)
 # Graph from previous original compiler probe, not hand-picked operands.
 nodes=base.graph(OUT/'mp_graph.json');ker,plan=base.lower(nodes,False)
 assert [r['op'] for r in plan['ref']]==['input']*4+['MUL','MUL','ADD']
 ins=list(plan['inputs']);a,b,c,d=ins
 immediate=f'CONTEXT BGV 16384 4 3\n'+''.join(f'DATA {x} 2\n' for x in ins)+'DATA m0 3\nDATA m1 3\nDATA relout0 2\nDATA relout1 2\nDATA z 2\n'+f'MUL m0 {a} {b}\nRELIN relout0 m0\nMUL m1 {c} {d}\nRELIN relout1 m1\nADD z relout0 relout1\n'
 lazy=f'CONTEXT BGV 16384 4 3\n'+''.join(f'DATA {x} 2\n' for x in ins)+'DATA m0 3\nDATA m1 3\nDATA s 3\nDATA z 2\n'+f'MUL m0 {a} {b}\nMUL m1 {c} {d}\nADD s m0 m1\nRELIN z s\n'
 programs={mode:gen(kg,mode,src) for mode,src in [('immediate',immediate),('lazy',lazy)]};results=[]
 for seed in range(3):
  rng=np.random.default_rng(seed+800);sk=rng.integers(-1,2,N);secret=[ntt(sk,q,g) for q,g in zip(QS,GS)];mem,tw,itw=metadata();keygen(mem,secret,rng);values=[]
  for x in ins:
   slots=np.zeros(N,dtype=np.int64);slots[:16]=rng.integers(0,T,16);values.append(slots);encrypt(mem,x,slots,secret,rng)
  v0=mult(extract(mem,a,2),extract(mem,b,2));v1=mult(extract(mem,c,2),extract(mem,d,2));want=(values[0]*values[1]+values[2]*values[3])%T
  ref={'immediate':add(relin_reference(mem,v0),relin_reference(mem,v1)), 'lazy':relin_reference(mem,add(v0,v1))}
  observed={}
  for mode,(path,counts) in programs.items():
   v,bench=native(exe,path,mem,tw,itw,names('z',2),7)
   for k in range(2):
    for j,q in enumerate(Q):np.testing.assert_array_equal(load(v,'z',k,j),ref[mode][k][j],err_msg=f'{mode} seed {seed}, part {k}, q{j}')
   got=decrypt(v,'z',secret);np.testing.assert_array_equal(got,want,err_msg=f'{mode} seed {seed} decrypt');observed[mode]=got
   results.append(dict(mode=mode,seed=seed,pisa=sum(counts.values()),opcodes=dict(counts),coefficient_matches=2*len(Q)*N,slot_matches=N,bench=bench,first16=got[:16].tolist()))
   print(mode,seed,'PASS',sum(counts.values()),flush=True)
  np.testing.assert_array_equal(observed['immediate'],observed['lazy'])
 (OUT/'verification.json').write_text(json.dumps(results,indent=2)+'\n')
 for mode in programs:
  print(mode,'median ms',statistics.median(t for r in results if r['mode']==mode for t in r['bench']['execution_ms']))
if __name__=='__main__':main()
