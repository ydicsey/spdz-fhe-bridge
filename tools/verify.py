"""Execute generated trace through native Mapper and Modeler; independent ring and plaintext checks."""
import json,sys,os,subprocess,csv,hashlib,collections,time
from pathlib import Path
import numpy as np
import validate as v
from test_native import setup,store,rot,perm
from check_rotate import ref_switch
from hoisted_rotation import inverse_keys
from check import run
from compiler import D,ORBIT,T,certify,interpret,source
from semantic_ir import certify_layout,endpoints
from noise import encode_period, phase_bound
import quadratic_ir as quadratic
B=Path(sys.argv[1]); S=Path(sys.argv[2]); orbit=np.array([(pow(5,i,2*v.N)-1)//2 for i in range(ORBIT)])

def pack(x):
    a=np.zeros(v.N,dtype=np.int64); a[orbit]=np.tile(x,ORBIT//len(x));return a

def compile_native(path,disable=False):
    args=[str(B/'program_mapper'),'--kernlib','CSV']+(['--disable_cache'] if disable else [])+['trace.csv',str(S/'kerngen/kerngen.py')]
    t=time.monotonic();r=subprocess.run(args,cwd=path,capture_output=True,text=True,timeout=90);elapsed=time.monotonic()-t
    (path/('mapper-nocache.log' if disable else 'mapper.log')).write_text(r.stdout+r.stderr)
    if r.returncode:raise RuntimeError(r.stdout[-2000:]+r.stderr[-2000:])
    return elapsed


def rotation_sets(plan):
    standard = {int(row[6]) for row in plan['rows'] if row[0] == 'rotate'}
    hoisted = {int(g) for row in plan['rows'] if row[0] == 'hoist' for g in row[-1].split(';')}
    return standard, hoisted


def rotation_fixture(seed, standard, hoisted, *, required_only=False):
    """Build synthetic rotation material in the two key conventions."""
    rng, secret, m, tw, itw, keys = setup(
        seed, standard | hoisted, normal_ge=standard if required_only else None)
    hkeys = {g: inverse_keys(m, secret, g, rng) for g in sorted(hoisted)}
    for g in hoisted - standard:
        for key in list(m):
            if key.startswith(f'gkg{g}_'):
                del m[key]
    return rng, secret, m, tw, itw, keys, hkeys


def store_periodic_plaintexts(plan, memory):
    for name, period in plan['pts'].items():
        coef = encode_period(period)
        store(memory, name, [[v.ntt(coef, q, g) for q, g in zip(v.Q, v.G)]])


def periodic_ring_reference(plan, memory, keys, hkeys):
    """Independent whole-polynomial replay of a certified HE trace."""
    val = {'ctin': v.extract(memory, 'ctin', 2)}
    val.update({name: v.extract(memory, name, 1) for name in plan['pts']})

    def symbol(field):
        return field.split('-')[0]

    for row in plan['rows']:
        op = row[0]
        z, a = map(symbol, row[4:6])
        if op == 'hoist':
            source = val[symbol(row[-2])]
            for target, g in zip(row[4:-2], map(int, row[-1].split(';'))):
                switched = ref_switch(hkeys[g], source)
                val[symbol(target)] = [[r[perm(g)] for r in c] for c in switched]
        elif op == 'rotate':
            val[z] = rot(val[a], int(row[6]), keys)
        elif op == 'relin':
            val[z] = v.relin_reference(memory, val[a])
        elif op == 'add':
            right = val[symbol(row[6])]
            if len(right) == 1:
                # The public lift acts on c0 under each active modulus.
                c0 = [(left + plain) % q for left, plain, q in zip(val[a][0], right[0], v.Q)]
                val[z] = [c0, val[a][1]]
            else:
                val[z] = v.add(val[a], right)
        elif op == 'mul':
            val[z] = v.mult(val[a], val[symbol(row[6])])
        else:
            raise ValueError(op)
    ref = {}
    store(ref, plan['output'], val[plan['output']])
    return ref

def trial(name,seed,cache_check=False):
    path=D/name; p=json.loads((path/'plan.json').read_text()); typed='semantic_ir' in p; nonlinear='typed_nodes' in p
    public_dot = p['src'].get('output_width') == 1
    if public_dot and (not __debug__ or os.environ.get('PYTHONOPTIMIZE')):
        raise ValueError('public dot verification requires assertions')
    if typed:
        assert p['src']==source(path/'graph.json'), 'typed source graph mismatch'
        assert p['semantic_ir']==json.loads((path/'semantic_ir.json').read_text()), 'typed IR artifact mismatch'
        basis_count=certify_layout(p); in_layout,out_layout=endpoints(p)
    elif nonlinear:
        assert p['src']==quadratic.source(path/'graph.json') and p['typed_nodes']==json.loads((path/'quadratic_ir.json').read_text())
        certificate=quadratic.certify(p);basis_count=0
    else:
        if public_dot:
            assert p['src'] == source(path/'graph.json', public_dot=True), 'public dot source graph mismatch'
            assert 'p:65537' in (path/'program.sch').read_text().splitlines(), 'public dot schedule field mismatch'
        basis_count=certify(p)
        if public_dot:
            assert phase_bound(p)['qualified'], 'public dot phase bound exceeds centered modulus'
    # Check that the artifact is exactly the trace independently interpreted by certificate.
    with (path/'trace.csv').open() as f: assert list(csv.reader(f))[1:]==p['rows']
    t=compile_native(path); pisa=path/'trace_pisa.csv'; memfile=path/'trace_pisa.tw.mem'
    count=collections.Counter(l.split(',')[1].strip() for l in pisa.open());assert sum(count.values())==p['estimated_pisa'],(count,p['estimated_pisa'])
    hashes={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in (pisa,memfile)}
    if cache_check:
        compile_native(path,True); assert hashes=={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in (pisa,memfile)}
    standard,hoisted=rotation_sets(p)
    rng,secret,m,tw,itw,keys,hkeys=rotation_fixture(seed,standard,hoisted)
    if nonlinear:v.keygen(m,secret,rng)
    x=np.random.default_rng(seed+9900).integers(-20,21,p['src']['input']['n'] if typed else p['n']);physical_input=in_layout.embed(x) if typed else x;v.encrypt(m,'ctin',pack(physical_input),secret,rng)
    store_periodic_plaintexts(p,m)
    ref=periodic_ring_reference(p,m,keys,hkeys);want=x
    if nonlinear:want=quadratic.reference(p['src'],x)[p['src']['output']]
    else:
        for stage in p['src']['stages']:want=(np.asarray(stage['matrix'])@want)%T
        if 'bias' in p['src']:
            want = (want + p['src']['bias']['value']) % T
    physical_output=out_layout.embed(want) if typed else want
    if public_dot:
        assert want.shape == (1,), 'public dot must have exactly one logical output'
        physical_output = np.zeros(p['n'], dtype=np.int64)
        physical_output[0] = want[0]
    if not nonlinear:np.testing.assert_array_equal(interpret(p,physical_input),physical_output)
    got,stats=run(path,m,tw,itw,ref,f'modeler-seed{seed}');np.testing.assert_array_equal(v.decrypt(got,p['output'],secret),pack(physical_output))
    if typed or nonlinear:stats['noise']=p['noise']
    if nonlinear:stats['quadratic_certificate']=certificate
    stats.update(case=name,seed=seed,mapper_seconds=t,slots_checked=v.N,logical_basis_coefficients=basis_count,opcodes=dict(count),output=want.tolist(),selected=p.get('selected',[]),standard_ge=sorted(standard),hoist_ge=sorted(hoisted),hashes=hashes,cache_on_off_identical=cache_check,validation='PASS')
    if public_dot:
        witnesses = p['n'] + int('bias' in p['src'])
        stats.update(logical_outputs_checked=1, logical_basis_coefficients=witnesses,
                     padding_basis_coefficients=basis_count-witnesses)
        if 'bias' in p['src']:
            stats['affine_origin_checked'] = True
    out=path/f'verified-seed{seed}.json';out.write_text(json.dumps(stats,indent=2)+'\n'); print(name,seed,'PASS',stats['pisa'],stats['execution_ms'],flush=True)
    return stats

if __name__=='__main__':
    for arg in sys.argv[3:]:
        name,seed=arg.split(':'); trial(name,int(seed),cache_check=False)
