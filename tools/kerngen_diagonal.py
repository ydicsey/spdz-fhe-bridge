#!/usr/bin/env python3
"""Opt-in native Kerngen diagonal base-extension NTT elimination.

Reuse native API, parser and operations. Only fixed BGV N=16384, Q3/P1,
identity automorphism, one source component. All other calls fall back.
"""
import os,sys
from pathlib import Path


def install(sdk):
    sys.path.insert(0,str(Path(sdk).resolve()/'kerngen'))
    from high_parser import Polys,Immediate
    from high_parser import pisa_operations as op
    from pisa_generators.basic import Muli,mixed_to_pisa_ops
    from pisa_generators.ntt import INTT,NTT
    from pisa_generators.decomp import DigitDecompExtend
    original=DigitDecompExtend.to_pisa

    def optimized(self):
        c,a,z=self.context,self.input0,self.output
        if not (c.scheme=='BGV' and c.poly_order==16384 and c.current_rns==c.max_rns==3 and c.key_rns==4
                and self.galois_element==1 and a.start_rns==z.start_rns==0 and a.rns==3 and z.rns==4
                and a.parts-a.start_parts==1 and (a.start_parts,a.parts)==(z.start_parts,z.parts)):
            return original(self)
        coeff=Polys.from_polys(a);coeff.name='ct'
        one=Immediate(name='one');r2=Immediate(name='R2',rns=c.key_rns)
        rows=mixed_to_pisa_ops(INTT(c,coeff,a,1),Muli(c,coeff,coeff,one))
        # Across different RNS moduli the canonical coefficient lift is
        # necessary. On the diagonal it is the identity in the original
        # NTT/Montgomery representation; copy the original unit directly.
        part=a.start_parts
        for digit in range(3):
            for q in range(4):
                dst=Polys.from_polys(z);dst.start_rns=q;dst.rns=q+1
                transformed=Polys.from_polys(dst);transformed.name+=f'_tmp{digit}'
                if q==digit:
                    rows.extend(op.Copy(c.label,transformed(part,q,u),a(part,q,u)) for u in range(c.units))
                else:
                    rows.extend(op.Muli(c.label,dst(part,q,u),coeff(part,digit,u),r2(part,q,u),q) for u in range(c.units))
                    rows.extend(NTT(c,transformed,dst).to_pisa())
        return rows
    DigitDecompExtend.to_pisa=optimized
    return original


def main():
    sdk=os.environ.get('FHE_BRIDGE_SDK')
    if not sdk:raise SystemExit('FHE_BRIDGE_SDK must name the pinned p-isa_tools directory')
    install(sdk)
    import kerngen
    kerngen.main(kerngen.parse_args())

if __name__=='__main__':main()
