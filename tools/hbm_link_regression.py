#!/usr/bin/env python3
"""Structural linker regression, never a hardware execution qualification.

Use an isolated copy of the SDK assembler. Preserve all C/X operations and
synchronization; only symbolic HBM addresses may change. Rotation routing
is NOT established by this test and must be rejected by a hardware exporter.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def rows(path):
    return [tuple(t.strip() for t in line.split('#', 1)[0].split(','))
            for line in path.read_text().splitlines() if line.split('#', 1)[0].strip()]


def audit(directory, prefix='linked'):
    """Check preserved-boundary single-kernel remap, not scheduler correctness."""
    source = directory / 'trace_pisa.tw'
    target = directory / prefix
    read = lambda p, ext: rows(p.with_suffix(p.suffix + '.' + ext))
    c = read(source, 'cinst')
    x = read(source, 'xinst')
    m = read(source, 'minst')
    assert c == read(target, 'cinst') and x == read(target, 'xinst')
    linked = read(target, 'minst')
    assert len(m) == len(linked)
    mapping = {}
    for a,b in zip(m, linked):
        assert a[:2] == b[:2]
        if a[1] == 'mload':
            assert a[2] == b[2]
            name, addr = a[3], int(b[3])
        elif a[1] == 'mstore':
            assert a[3] == b[3]
            name, addr = a[2], int(b[2])
        else:
            assert a == b and a[1] == 'msyncc'
            continue
        assert addr >= 0 and mapping.setdefault(name, addr) == addr
    # All explicitly declared addresses must be retained; every dynamically
    # allocated symbol must be distinct within this one preserved kernel.
    assert len(set(mapping.values())) == len(mapping)
    for r in rows(directory / 'trace_pisa.tw.mem'):
        if r[0] == 'dstore': name, addr = r[1], int(r[2])
        elif r[:2] == ('dload','poly'): name, addr = r[3], int(r[2])
        elif r[0] == 'dload' and len(r) == 3: name, addr = f'{r[1]}_{r[2]}', int(r[2])
        else: raise ValueError(f'unsupported memory declaration: {r}')
        assert mapping[name] == addr
    ges = {int(r[8]) for r in rows(directory/'trace_pisa.csv') if r[1]=='intt' and len(r)==9}
    return {'structural_validation':'PASS','hardware_execution':'NOT_RUN',
            'galois_routing':'UNQUALIFIED' if ges-{1} else 'NOT_TESTED',
            'nonidentity_galois': sorted(ges-{1}),
            'streams':{'minst':len(m),'cinst':len(c),'xinst':len(x)},'hbm_symbols':len(mapping),
            'stream_sha256':{ext:hashlib.sha256((directory/f'{prefix}.{ext}').read_bytes()).hexdigest() for ext in ('minst','cinst','xinst')}}


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'): raise SystemExit('assertions required')
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--build',default='release',choices=['debug','release']);a=p.parse_args()
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
    sdk=ROOT/'.deps/intel_sdk';asm=out/'assembler';shutil.copytree(sdk/'assembler_tools/hec-assembler-tools',asm)
    def run(args,log,cwd):
        with log.open('w') as f: subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=240)
    for patch in ('assembler_iterator.patch','linker_preserve_boundaries.patch'):
        run(['patch','--batch','--forward','-p1','-i',ROOT/'patches'/patch],out/f'{patch}.log',asm)
    run([sys.executable,'-m','pytest','-q','tests/integration_tests/test_he_link.py','tests/unit_tests/test_he_link.py'],out/'upstream-tests.log',asm)
    dense=out/'dense8';bin_dir=ROOT/f'build/{a.build}/bin';isa=sdk/'p-isa_tools'
    run([sys.executable,ROOT/'tools/compile_mpc.py',ROOT/'cases/matvec8.mpc','--mp-root',ROOT/'.deps/mp_spdz','--sdk',isa,'--mapper',bin_dir/'program_mapper','--out',dense,'--mode','joint'],out/'compile.log',ROOT)
    control=out/'mul-relin';control.mkdir();(control/'trace.csv').write_text('op,scheme,n,key_rns,output,input0,input1\nmul,BGV,16384,4,ctmid-3-3,ctin-2-3,ctin2-2-3\nrelin,BGV,16384,4,ctout-2-3,ctmid-3-3\n')
    run([bin_dir/'program_mapper','--kernlib','CSV','trace.csv',isa/'kerngen/kerngen.py'],control/'mapper.log',control)
    reports={}
    for d in (dense,control):
        run([sys.executable,asm/'he_prep.py',d/'trace_pisa.csv'],d/'prep.log',asm)
        run([sys.executable,asm/'he_as.py',d/'trace_pisa.tw.csv','--input_mem_file',d/'trace_pisa.tw.mem'],d/'as.log',asm)
        run([sys.executable,asm/'he_link.py','-ip','trace_pisa.tw','-id',d,'-im',d/'trace_pisa.tw.mem','-o','linked','-od',d],d/'link.log',asm)
        reports[d.name]=audit(d)
    assert reports['dense8']['nonidentity_galois'] and not reports['mul-relin']['nonidentity_galois']
    print(json.dumps(reports,indent=2));(out/'summary.json').write_text(json.dumps(reports,indent=2)+'\n')
if __name__=='__main__':main()
