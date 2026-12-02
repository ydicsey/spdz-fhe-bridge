"""Compile a supported .mpc application with the native tools and a verified FHE bridge.
Usage: python compile_mpc.py app.mpc --mp-root ... --sdk ... --mapper ... --out ...
Only the documented fixed-context, compile-time-public square matrix/vector chain is accepted.
"""
import argparse,csv,hashlib,json,os,re,subprocess,sys
from pathlib import Path
from compiler import source,build,choices

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def command(args,cwd,log):
    with log.open('w') as f: subprocess.run(list(map(str,args)),cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env={**os.environ,'PYTHONHASHSEED':'0'},timeout=180)

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('app',type=Path);a.add_argument('--mp-root',type=Path,required=True);a.add_argument('--sdk',type=Path,required=True,help='patched p-isa_tools root');a.add_argument('--mapper',type=Path,required=True);a.add_argument('--out',type=Path,required=True);a.add_argument('--mode',choices=['joint','bsgs','naive','global'],default='joint');a.add_argument('--cap',type=int,choices=range(1,9),default=8);o=a.parse_args()
    app,m,s,mapper,out=[x.resolve() for x in (o.app,o.mp_root,o.sdk,o.mapper,o.out)];out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('output directory must be empty')
    kg=s/'kerngen/kerngen.py'
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',str(kg)):raise ValueError('SDK path cannot contain shell metacharacters (upstream Mapper shell invocation)')
    tag='fhe_v2_'+sha(app)[:16];dst=m/'Programs/Source'/f'{tag}.mpc';data=app.read_bytes()
    if dst.exists() and dst.read_bytes()!=data:raise ValueError('MP-SPDZ source collision')
    dst.write_bytes(data);(out/'source.mpc').write_bytes(data)
    command([sys.executable,'compile.py','-D','-a',out/'native',tag],m,out/'native.log')
    bc=m/'Programs/Bytecode'/f'{tag}-0.bc';h=sha(bc)
    command([sys.executable,Path(__file__).with_name('mp_probe.py').resolve(),out/'graph.json','-D','-a',out/'probe',tag],m,out/'probe.log')
    if sha(bc)!=h:raise RuntimeError('native/probe bytecode mismatch')
    (out/'program.bc').write_bytes(bc.read_bytes());(out/'program.sch').write_bytes((m/'Programs/Schedules'/f'{tag}.sch').read_bytes())
    src=source(out/'graph.json');p=build(src,o.mode,o.cap)
    (out/'plan.json').write_text(json.dumps(p,indent=2)+'\n');(out/'candidates.json').write_text(json.dumps([choices(x['matrix'],o.cap) for x in src['stages']],indent=2)+'\n')
    with (out/'trace.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['op','scheme','n','key_rns','output','input0','input1']);w.writerows(p['rows'])
    command([mapper,'--kernlib','CSV','trace.csv',kg],out,out/'mapper.log')
    count=sum(1 for _ in (out/'trace_pisa.csv').open())
    if count!=p['estimated_pisa']:raise RuntimeError(f'native kernel count mismatch: {count} vs {p["estimated_pisa"]}')
    standard=sorted({int(row[6]) for row in p['rows'] if row[0]=='rotate'});hoisted=sorted({int(g) for row in p['rows'] if row[0]=='hoist' for g in row[-1].split(';')})
    manifest=dict(version='v3-experimental' if o.mode=='global' else 'v2-experimental',source_sha256=sha(app),bytecode_sha256=h,native_probe_identical=True,context='BGV N=16384 current_rns=3 key_rns=4 T=65537 test only',input_layout='repeat n-vector in pow(5,i) orbit; other orbit zero',logical_width=p['n'],output=p['output'],input_party=src['input']['party'],standard_rotation_keys=standard,inverse_target_hoist_keys=hoisted,key_convention='standard: sigma_g(s)->s; hoist: s->sigma_inv(g)(s)',basis_check='PASS',pisa=count,selected=p['selected'],artifact_hashes={f:sha(out/f) for f in ('trace.csv','trace_pisa.csv','trace_pisa.tw.mem')},note='Compiler artifact only; test fixtures/evaluation keys produced by verify.py. Not production FHE runtime.')
    if 'fusion' in p:
        manifest['fusion']={k:v for k,v in p['fusion'].items() if k not in ('blocks','candidates')}
        manifest['fusion']['intervals']=[[b['start'],b['stop']] for b in p['fusion']['blocks']]
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
