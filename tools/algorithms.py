"""Independent implementations of reduction and diagonal BSGS identities.
Reference: HEIR lib/Kernel/KernelImplementation.h (blob 697b2a940d4c5bd10048656b218e4f4995df6112).
No MLIR dependency, no claim of HEIR pass reuse. Rotation is left shift on a legal cyclic orbit.
"""
import math,collections,json,pathlib
import numpy as np
T=65537

def reduction(x,steps,period,rot,add):
 if steps<1 or period<1:raise ValueError('invalid steps/period')
 # Decompose the window into power-of-two blocks, using the block accumulator
 # as a reusable partial reduction. The offset is the length already covered.
 block=x;acc=None;offset=0;shift=1
 while shift<=steps:
  if steps&shift:
   part=block if offset==0 else rot(block,offset*period)
   acc=part if acc is None else add(acc,part);offset+=shift
   if offset==steps:break
  block=add(block,rot(block,shift*period));shift*=2
 return acc

def bsgs(x,diags,steps,period,rot,add,mul,zero,b=None):
 if steps<1 or period<1:raise ValueError('invalid steps/period')
 b=math.isqrt(steps-1)+1 if b is None else b
 if not 1<=b<=steps:raise ValueError('invalid split')
 # Pre-shift diagonal by negative giant offset on the client. This is not a
 # free server-side ciphertext rotation; diags must be plaintext/client data.
 active={i for i,d in diags.items() if i<steps and i>=0 and np.any(d)}
 babies={i:rot(x,i*period) if i else x for i in sorted({t%b for t in active})}
 res=None
 for j in sorted({t//b for t in active}):
  inner=None
  for t in sorted(t for t in active if t//b==j):
   a=mul(babies[t%b],np.roll(diags[t],j*b*period));inner=a if inner is None else add(inner,a)
  a=rot(inner,j*b*period) if j else inner;res=a if res is None else add(res,a)
 return zero if res is None else res

def test():
 rng=np.random.default_rng(171);counts=collections.Counter();samples=[]
 for L in (8,16,32,64):
  for steps in range(1,L+1):
   for period in (1,2,3):
    # Only reductions over a cyclic orbit; repeated indices are legal when
    # steps*period exceeds L, and reference preserves multiplicity.
    x=rng.integers(0,T,L);calls=[]
    def rot(a,k):calls.append(k);return np.roll(a,-k)
    add=lambda a,b:(a+b)%T
    want=sum(np.roll(x,-i*period) for i in range(steps))%T
    np.testing.assert_array_equal(reduction(x,steps,period,rot,add),want)
    assert len(calls)==steps.bit_length()-1+steps.bit_count()-1
    counts['reduction_random']+=1
    # Basis vectors certify all linear coefficients for this configuration.
    eye=np.eye(L,dtype=np.int64);rot2=lambda a,k:np.roll(a,-k,axis=1)
    np.testing.assert_array_equal(reduction(eye,steps,period,rot2,add),sum(rot2(eye,i*period) for i in range(steps))%T);counts['reduction_basis']+=L
    for sparse in (False,True):
     diags={i:rng.integers(0,T,L) for i in range(steps) if not sparse or i%3==0};mul=lambda a,b:(a*b)%T;want=sum((d*np.roll(x,-i*period))%T for i,d in diags.items())%T
     for b in {1,math.isqrt(steps-1)+1,steps}:
      calls.clear();np.testing.assert_array_equal(bsgs(x,diags,steps,period,rot,add,mul,np.zeros(L,dtype=np.int64),b),want);counts['bsgs_random']+=1
      # Test linear operator on all basis vectors simultaneously, diagonal
      # broadcasting works row-wise; independent naive expression.
      expect=sum((d*rot2(eye,i*period))%T for i,d in diags.items())%T
      np.testing.assert_array_equal(bsgs(eye,diags,steps,period,rot2,add,mul,np.zeros_like(eye),b),expect);counts['bsgs_basis']+=L
    if period==1 and steps in (8,16,32,64):
     diags={i:np.ones(L,dtype=np.int64) for i in range(steps)};calls.clear();bsgs(x,diags,steps,period,rot,add,mul,np.zeros(L,dtype=np.int64));samples.append(dict(slots=L,steps=steps,naive=steps-1,bsgs=len(calls)))
 # explicit all-zero diagonal edge case
 np.testing.assert_array_equal(bsgs(np.ones(8,dtype=np.int64),{},8,1,lambda a,k:np.roll(a,-k),lambda a,b:(a+b)%T,lambda a,b:a*b%T,np.zeros(8,dtype=np.int64)),np.zeros(8,dtype=np.int64));counts['all_zero']+=1
 return dict(counts=counts,dense_examples=samples)
if __name__=='__main__':
 d=test();p=pathlib.Path(__file__).resolve().parents[1]/'results'/'algorithm_verification.json';p.write_text(json.dumps(d,indent=2)+'\n');print(json.dumps(d,indent=2))
