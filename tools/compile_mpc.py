"""Compile a supported .mpc application with the native tools and a verified FHE bridge.
Usage: python compile_mpc.py app.mpc --mp-root ... --sdk ... --mapper ... --out ...
Compile a documented fixed-context square matrix/vector chain, quadratic
graph or explicit-field public dot product.
"""
import argparse,csv,hashlib,json,os,re,subprocess,sys
from pathlib import Path
from compiler import PUBLIC_DOT_MODES, T, source, build, choices, periodic_matrix
from noise import phase_bound
from semantic_ir import lower as lower_layout
import quadratic_ir as quadratic

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def frontend_options(prime):
    """An explicit test-field opt-in; preserve legacy CLI defaults."""
    if prime is None:return []
    if type(prime) is not int or prime!=65537:raise ValueError('only the fixed 65537 test frontend prime is qualified')
    return ['-P','65537','-F','15']

def command(args,cwd,log):
    with log.open('w') as f: subprocess.run(list(map(str,args)),cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env={**os.environ,'PYTHONHASHSEED':'0'},timeout=180)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('app',type=Path)
    a.add_argument('--mp-root',type=Path,required=True)
    a.add_argument('--sdk',type=Path,required=True,help='patched p-isa_tools root')
    a.add_argument('--mapper',type=Path,required=True)
    a.add_argument('--out',type=Path,required=True)
    a.add_argument('--mode',choices=(*PUBLIC_DOT_MODES,'global','quadratic-immediate','quadratic-lazy'),default='joint')
    a.add_argument('--cap',type=int,choices=range(1,9),default=8)
    a.add_argument('--layout-profile',type=Path,help='explicit periodic layouts for typed IR; joint mode only')
    a.add_argument('--allow-absorb-conversions',action='store_true',
                   help='eliminate internal layout materialization if the explicit plan exceeds the test phase bound')
    a.add_argument('--frontend-prime',type=int,choices=[65537],help='explicit test-field frontend; legacy default unchanged')
    a.add_argument('--public-dot',action='store_true',help='use the explicit-field public dot scalar ABI')
    o=a.parse_args()
    ff=frontend_options(o.frontend_prime)
    if o.public_dot:
        if o.frontend_prime != T or o.mode not in PUBLIC_DOT_MODES or o.layout_profile:
            a.error('--public-dot requires --frontend-prime 65537, a linear mode and no layout profile')
        if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
            a.error('assertions must remain enabled')
    if o.layout_profile and o.mode!='joint':raise ValueError('layout profile requires joint mode')
    if o.allow_absorb_conversions and not o.layout_profile:raise ValueError('conversion absorption requires layout profile')
    app,m,s,mapper,out=[x.resolve() for x in (o.app,o.mp_root,o.sdk,o.mapper,o.out)];out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('output directory must be empty')
    kg=s/'kerngen/kerngen.py'
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',str(kg)):raise ValueError('SDK path cannot contain shell metacharacters (upstream Mapper shell invocation)')
    tag='fhe_v2_'+sha(app)[:16];dst=m/'Programs/Source'/f'{tag}.mpc';data=app.read_bytes()
    if dst.exists() and dst.read_bytes()!=data:raise ValueError('MP-SPDZ source collision')
    dst.write_bytes(data);(out/'source.mpc').write_bytes(data)
    command([sys.executable,'compile.py',*ff,'-D','-a',out/'native',tag],m,out/'native.log')
    bc=m/'Programs/Bytecode'/f'{tag}-0.bc';h=sha(bc)
    command([sys.executable,Path(__file__).with_name('mp_probe.py').resolve(),out/'graph.json',*ff,'-D','-a',out/'probe',tag],m,out/'probe.log')
    if sha(bc)!=h:raise RuntimeError('native/probe bytecode mismatch')
    (out/'program.bc').write_bytes(bc.read_bytes());(out/'program.sch').write_bytes((m/'Programs/Schedules'/f'{tag}.sch').read_bytes())
    is_quadratic=o.mode.startswith('quadratic-')
    src=quadratic.source(out/'graph.json') if is_quadratic else source(out/'graph.json',public_dot=o.public_dot)
    p=quadratic.lower(src,o.mode,o.cap) if is_quadratic else lower_layout(src,json.loads(o.layout_profile.read_text()),o.cap,allow_absorb=o.allow_absorb_conversions) if o.layout_profile else build(src,o.mode,o.cap)
    if o.public_dot:
        if 'p:65537' not in (out/'program.sch').read_text().splitlines():
            raise ValueError('public dot schedule field mismatch')
        dot_phase = phase_bound(p)
        if not dot_phase['qualified']:
            raise ValueError('public dot phase bound exceeds centered modulus')
    if o.layout_profile:(out/'semantic_ir.json').write_text(json.dumps(p['semantic_ir'],indent=2)+'\n')
    (out/'plan.json').write_text(json.dumps(p,indent=2)+'\n')
    if is_quadratic:(out/'quadratic_ir.json').write_text(json.dumps(p['typed_nodes'],indent=2)+'\n')
    else:
        candidates = [choices(periodic_matrix(stage['matrix'], src['input']['n']), o.cap)
                      for stage in src['stages']]
        (out/'candidates.json').write_text(json.dumps(candidates,indent=2)+'\n')
    with (out/'trace.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['op','scheme','n','key_rns','output','input0','input1']);w.writerows(p['rows'])
    command([mapper,'--kernlib','CSV','trace.csv',kg],out,out/'mapper.log')
    count=sum(1 for _ in (out/'trace_pisa.csv').open())
    if count!=p['estimated_pisa']:raise RuntimeError(f'native kernel count mismatch: {count} vs {p["estimated_pisa"]}')
    standard=sorted({int(row[6]) for row in p['rows'] if row[0]=='rotate'});hoisted=sorted({int(g) for row in p['rows'] if row[0]=='hoist' for g in row[-1].split(';')})
    manifest=dict(version='v3-experimental' if o.mode=='global' else 'v2-experimental',source_sha256=sha(app),bytecode_sha256=h,native_probe_identical=True,context='BGV N=16384 current_rns=3 key_rns=4 T=65537 test only',input_layout='repeat n-vector in pow(5,i) orbit; other orbit zero',logical_width=p['n'],output=p['output'],input_party=src['input']['party'],standard_rotation_keys=standard,inverse_target_hoist_keys=hoisted,key_convention='standard: sigma_g(s)->s; hoist: s->sigma_inv(g)(s)',basis_check='PASS',pisa=count,selected=p.get('selected',[]),artifact_hashes={f:sha(out/f) for f in ('trace.csv','trace_pisa.csv','trace_pisa.tw.mem')},note='Compiler artifact only; test fixtures/evaluation keys produced by verify.py. Not production FHE runtime.')
    if is_quadratic:
        certificate=quadratic.certify(p)
        manifest.pop('basis_check');manifest.update(version='v3-quadratic-experimental',polynomial_check='PASS',witnesses=certificate['witnesses'],noise=p['noise'],counts=p['counts'])
    if o.layout_profile:
        manifest.update(version='v3-semantic-layout-experimental',logical_width=src['input']['n'],physical_period=p['n'],input_layout=p['layout_profile']['input'],output_layout=p['layout_profile']['output'],layout_profile=p['layout_profile'],conversions=p['conversions'],noise=p['noise'],lowering=p['semantic_ir'].get('lowering','explicit'))
        if 'rejected_explicit' in p:manifest['rejected_explicit']=p['rejected_explicit']
    if 'fusion' in p:
        manifest['fusion']={k:v for k,v in p['fusion'].items() if k not in ('blocks','candidates')}
        manifest['fusion']['intervals']=[[b['start'],b['stop']] for b in p['fusion']['blocks']]
    if o.public_dot:
        manifest.update(version='v4-public-dot-experimental', logical_output_width=1,
                        output_period_lanes=[0], noise=dot_phase)
    if o.frontend_prime is not None:manifest['frontend_prime']=o.frontend_prime
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
