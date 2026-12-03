#!/usr/bin/env python3
"""Native MP-SPDZ quadratic import -> feature-major native Intel trace.
Batch contract: evaluate the *same* application independently for each example.
No private input is evaluated by the client except encryption/packing.
"""
import argparse,csv,hashlib,json,subprocess,sys,os,re
from pathlib import Path
from compile_mpc import command,sha,frontend_options
import quadratic_ir as quadratic
import batch_ir as batch


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('app',type=Path);a.add_argument('--mp-root',type=Path,required=True);a.add_argument('--sdk',type=Path,required=True);a.add_argument('--mapper',type=Path,required=True);a.add_argument('--out',type=Path,required=True);a.add_argument('--batch',type=int,required=True);a.add_argument('--mode',choices=('scalar-immediate','batch-immediate','batch-global'),required=True);a.add_argument('--max-tile',type=int,default=batch.N);a.add_argument('--frontend-prime',type=int,choices=[65537],help='explicit test-field frontend; legacy default unchanged');o=a.parse_args();ff=frontend_options(o.frontend_prime)
    if not 1<=o.batch<=batch.N or not 1<=o.max_tile<=batch.N:raise ValueError('batch or tile capacity')
    app,m,s,mapper,out=[x.resolve() for x in (o.app,o.mp_root,o.sdk,o.mapper,o.out)]
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('output directory must be empty')
    kg=s/'kerngen/kerngen.py'
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',str(kg)):raise ValueError('unsupported SDK path')
    tag='fhe_batch_'+sha(app)[:16];dst=m/'Programs/Source'/f'{tag}.mpc';data=app.read_bytes()
    if dst.exists() and dst.read_bytes()!=data:raise ValueError('source collision')
    dst.write_bytes(data);(out/'source.mpc').write_bytes(data)
    command([sys.executable,'compile.py',*ff,'-D','-a',out/'native',tag],m,out/'native.log')
    bc=m/'Programs/Bytecode'/f'{tag}-0.bc';h=sha(bc)
    command([sys.executable,Path(__file__).with_name('mp_probe.py').resolve(),out/'graph.json',*ff,'-D','-a',out/'probe',tag],m,out/'probe.log')
    if sha(bc)!=h:raise RuntimeError('native/probe bytecode mismatch')
    (out/'program.bc').write_bytes(bc.read_bytes());(out/'program.sch').write_bytes((m/'Programs/Schedules'/f'{tag}.sch').read_bytes())
    src=quadratic.source(out/'graph.json');t=batch.select(src,'global' if o.mode=='batch-global' else 'immediate')
    # Every tile incurs the same whole-template cost, so the largest allowed
    # tile is optimal under this explicitly bounded family, not all layouts.
    tile=1 if o.mode=='scalar-immediate' else min(o.max_tile,o.batch)
    p=batch.expand(src,t,o.batch,tile);batch.certify(p)
    (out/'plan.json').write_text(json.dumps(p,indent=2)+'\n')
    with (out/'trace.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['op','scheme','n','key_rns','output','input0','input1']);w.writerows(p['rows'])
    command([mapper,'--kernlib','CSV','trace.csv',kg],out,out/'mapper.log')
    count=sum(1 for _ in (out/'trace_pisa.csv').open());assert count==p['estimated_pisa'],(count,p['estimated_pisa'])
    manifest=dict(version=p['version'],mode=o.mode,source_sha256=sha(app),bytecode_sha256=h,native_probe_identical=True,layout='feature-major, natural slots, independent examples, zero unused slots',batch=p['batch'],tile=p['tile'],logical_width=src['input']['n'],input_ciphertexts=p['input_ciphertexts'],output_ciphertexts=p['output_ciphertexts'],counts={k:v*len(p['groups']) for k,v in t['counts'].items()},pisa=count,polynomial_check='PASS',phase=t['certificate'],placement=t['search'],decisions=t['decisions'],rotation_keys=0,artifact_hashes={f:sha(out/f) for f in ('plan.json','trace.csv','trace_pisa.csv','trace_pisa.tw.mem')})
    if o.frontend_prime is not None:manifest['frontend_prime']=o.frontend_prime
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
