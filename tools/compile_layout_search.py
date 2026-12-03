#!/usr/bin/env python3
"""P6 experimental compiler for a shared periodic-orbit tile."""
import argparse,csv,json,os,re,sys
from pathlib import Path
from compile_mpc import command,sha,frontend_options
import quadratic_ir as q
import layout_search as p6


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('app',type=Path)
    for name in ('mp-root','sdk','mapper','out'):a.add_argument('--'+name,type=Path,required=True)
    a.add_argument('--batch',type=int,default=1);a.add_argument('--input-family',choices=('auto','P','F'),default='auto');a.add_argument('--output-family',choices=('auto','P','F'),default='auto')
    a.add_argument('--max-inputs',type=int,default=16);a.add_argument('--max-outputs',type=int,default=16);a.add_argument('--max-keys',type=int,default=64);a.add_argument('--max-live-components',type=int,default=256);a.add_argument('--uniform',action='store_true');a.add_argument('--placement',choices=('full','policies'),default='full');a.add_argument('--search-order',choices=('cost','exhaustive','prefix'),default='cost');a.add_argument('--node-budget',type=int,default=10000);a.add_argument('--schedule',choices=('source','lifetime'),default='source');a.add_argument('--backend-decomp',choices=p6.BACKEND_DECOMP,default='native');a.add_argument('--frontend-prime',type=int,choices=[65537],help='explicit test-field frontend; legacy default unchanged');o=a.parse_args();ff=frontend_options(o.frontend_prime)
    app,mp,sdk,mapper,out=[x.resolve() for x in (o.app,o.mp_root,o.sdk,o.mapper,o.out)]
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('output directory must be empty')
    kg=sdk/'kerngen/kerngen.py'
    if o.backend_decomp=='diagonal':
        kg=Path(__file__).with_name('kerngen_diagonal.py').resolve()
        os.environ['FHE_BRIDGE_SDK']=str(sdk)
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',str(kg)):raise ValueError('unsupported SDK path')
    tag='fhe_p6_'+sha(app)[:16];dst=mp/'Programs/Source'/f'{tag}.mpc';data=app.read_bytes()
    if dst.exists() and dst.read_bytes()!=data:raise ValueError('source collision')
    dst.write_bytes(data);(out/'source.mpc').write_bytes(data)
    command([sys.executable,'compile.py',*ff,'-D','-a',out/'native',tag],mp,out/'native.log');bc=mp/'Programs/Bytecode'/f'{tag}-0.bc';h=sha(bc)
    command([sys.executable,Path(__file__).with_name('mp_probe.py').resolve(),out/'graph.json',*ff,'-D','-a',out/'probe',tag],mp,out/'probe.log')
    if sha(bc)!=h:raise RuntimeError('native/probe bytecode mismatch')
    (out/'program.bc').write_bytes(bc.read_bytes());(out/'program.sch').write_bytes((mp/'Programs/Schedules'/f'{tag}.sch').read_bytes())
    p,c,search=p6.select(q.source(out/'graph.json'),o.batch,input_family=o.input_family,output_family=o.output_family,max_inputs=o.max_inputs,max_outputs=o.max_outputs,max_keys=o.max_keys,max_live_components=o.max_live_components,uniform=o.uniform,placement=o.placement,search_order=o.search_order,node_budget=o.node_budget,schedule=o.schedule,backend_decomp=o.backend_decomp)
    (out/'plan.json').write_text(json.dumps(p,indent=2)+'\n');(out/'search.json').write_text(json.dumps(search,indent=2)+'\n')
    with (out/'trace.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['op','scheme','n','key_rns','output','input0','input1']);w.writerows(p['rows'])
    command([mapper,'--kernlib','CSV','trace.csv',kg],out,out/'mapper.log');count=sum(1 for _ in (out/'trace_pisa.csv').open())
    if count!=c['pisa']:raise RuntimeError(f'native cost mismatch {count} vs {c["pisa"]}')
    manifest=dict(version=p['version'],source_sha256=sha(app),bytecode_sha256=h,native_probe_identical=True,batch=p['batch'],period=p['period'],layouts=p['layouts'],output_family=p['output_family'],decisions=p['decisions'],conversions=p['conversions'],certificate=c,qualified_candidates=search['qualified'],candidates=search['assignments'],pisa=count,artifact_hashes={f:sha(out/f) for f in ('plan.json','search.json','trace.csv','trace_pisa.csv','trace_pisa.tw.mem')})
    if 'backend_decomp' in p:
        manifest.update(backend_decomp=p['backend_decomp'],kerngen_wrapper_sha256=sha(kg),native_unoptimized_pisa=count+p6.DECOMP_SAVINGS*sum(row[0] in ('relin','hoist') for row in p['rows']))
    if 'schedule' in p:manifest['schedule']=p['schedule']
    if o.frontend_prime is not None:manifest['frontend_prime']=o.frontend_prime
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
