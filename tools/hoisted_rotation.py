"""Standalone Kerngen composition experiment, not yet a Mapper pass.
Switch s -> sigma_g^-1(s) first; then apply sigma_g. Share decomposition only.
No new P-ISA opcode, no host-side ciphertext permutation in evaluator.
"""
import sys,json,collections
import numpy as np
import validate as v
from test_native import setup,store,perm,D,B,S,rot,compile,row
from check import run
from check_rotate import ref_switch
sys.path.insert(0,str(S/'kerngen'))
from high_parser import Context,KernelContext,Polys,KeyPolys
from high_parser.config import Config
from pisa_generators.basic import Add,KeyMul,extract_last_part_polys,mixed_to_pisa_ops
from pisa_generators.decomp import DigitDecompExtend
from pisa_generators.mod import Mod
from pisa_generators.ntt import INTT,NTT

def generate(gs):
 Config.legacy_mode=True
 ctx=KernelContext.from_context(Context.from_string('BGV 16384 4 3'),label='14')
 ct=Polys('ctin',2,3);last,digits,template=extract_last_part_polys(ct,ctx.key_rns)
 ops=DigitDecompExtend(ctx,digits,last).to_pisa();decomp_count=sum(not str(x).startswith('#') for x in ops)
 for i,g in enumerate(gs):
  key=KeyPolys(f'gkhg{g}',parts=2,rns=4,digits=3);product=Polys(f'hprod{i}',2,4);switched=Polys(f'hswitched{i}',2,3)
  first=Polys.from_polys(switched);first.parts=1;orig=Polys.from_polys(ct);orig.parts=1
  coeff=Polys(f'hcoeff{i}',2,3);out=Polys(f'ctout{i}',2,3)
  ops+=mixed_to_pisa_ops(KeyMul(ctx,product,template,key,1),Mod(ctx,switched,product,Mod.MOD_P),Add(ctx,first,first,orig),INTT(ctx,coeff,switched,g),NTT(ctx,out,coeff))
 lines=[str(x) for x in ops if not str(x).startswith('#')];return '\n'.join(lines)+'\n',decomp_count

def inverse_keys(m,secret,g,rng):
 inv=pow(g,-1,2*v.N);km={}
 for d in range(3):
  e=v.T*rng.integers(-1,2,v.N)
  for j,(q,root) in enumerate(zip(v.QS,v.GS)):
   a=rng.integers(0,q,v.N);target=secret[j]*(v.special%q)%q if d==j else 0
   b=(v.ntt(e,q,root)+target-a*secret[j][perm(inv)])%q
   for k,z in enumerate((b,a)):v.store(km,f'gk_{k}',d,j,z)
 m.update({k.replace('gk_',f'gkhg{g}_',1):a for k,a in km.items()});return km

def test(gs,seed):
 rng,secret,m,tw,itw,keys=setup(seed,set(gs));slots=rng.integers(-25,26,v.N);v.encrypt(m,'ctin',slots,secret,rng);ct=v.extract(m,'ctin',2);ref={};ref0={}
 for i,g in enumerate(gs):
  km=inverse_keys(m,secret,g,rng);switched=ref_switch(km,ct);refct=[[a[perm(g)] for a in c] for c in switched];store(ref,f'ctout{i}',refct);store(ref0,f'ctout{i}',rot(ct,g,keys))
 p=D/f'hoist{len(gs)}';p.mkdir(exist_ok=True);program,decomp=generate(gs);(p/'trace_pisa.csv').write_text(program)
 native,pstats=run(p,m,tw,itw,ref,'hoisted');baseline=compile(f'hoist{len(gs)}_baseline',[row('rotate',f'ctout{i}','ctin',g=g) for i,g in enumerate(gs)]);normal,bstats=run(baseline,m,tw,itw,ref0,'baseline')
 for i,g in enumerate(gs):
  want=slots[perm(g)]%v.T;np.testing.assert_array_equal(v.decrypt(native,f'ctout{i}',secret),want);np.testing.assert_array_equal(v.decrypt(normal,f'ctout{i}',secret),want)
 return dict(seed=seed,galois=gs,hoisted=pstats,baseline=bstats,shared_decomposition_pisa=decomp,slots_checked=2*len(gs)*v.N,validation='PASS',note='standalone Kerngen composition, baseline uses Mapper; inverse-target keys differ from standard keys')
if __name__=='__main__':
 r=test([3,5,25],1001);(D/'hoist_verification.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
