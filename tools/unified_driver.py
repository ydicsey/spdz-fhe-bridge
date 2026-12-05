"""Bounded automatic driver over existing independently verified compiler paths.

Only the explicit synthetic BGV field and documented I/O contracts qualify.
Application source is trusted Python executed by the native MP-SPDZ compiler.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import traceback

import numpy as np
import compiler as linear
import quadratic_ir as quadratic
import batch_ir as feature
import layout_search as p6
import lifetime
import validate as bgv
from compile_mpc import frontend_options, sha
from noise import phase_bound

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
CONTRACT = 'bgv-test-65537-logical-v1'
PUBLIC_DOT_CONTRACT = 'bgv-test-65537-public-dot-v1'
CONTRACTS = (CONTRACT, PUBLIC_DOT_CONTRACT)
PREFIX_BUDGET = 4096
RESOURCE_LIMITS = dict(input_ciphertexts=16, output_ciphertexts=16,
                       evaluation_keys=64, peak_live_components=256)
TEST_MODULI = (786432001, 787808257, 788463617, 790364161)
TEST_ROOTS = (7, 5, 3, 14)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def run(args, cwd, log, env=None):
    with log.open('w', encoding='utf-8') as stream:
        subprocess.run(list(map(str, args)), cwd=cwd, stdout=stream,
                       stderr=subprocess.STDOUT, check=True, timeout=1800,
                       env={**os.environ, 'PYTHONHASHSEED': '0',
                            'OMP_NUM_THREADS': '2', 'OPENBLAS_NUM_THREADS': '1',
                            **(env or {})})


def capture(app, mp, out):
    """Keep the native and instrumented compiler bytecode identity gate."""
    out.mkdir()
    data = app.read_bytes()
    tag = 'fhecc_' + sha(app)[:16]
    target = mp / 'Programs/Source' / (tag + '.mpc')
    require(not target.exists() or target.read_bytes() == data, 'source collision')
    target.write_bytes(data)
    (out / 'source.mpc').write_bytes(data)
    flags = frontend_options(65537)
    run([sys.executable, 'compile.py', *flags, '-D', '-a', out / 'native', tag],
        mp, out / 'native.log')
    bytecode = mp / 'Programs/Bytecode' / (tag + '-0.bc')
    native = bytecode.read_bytes()
    run([sys.executable, TOOLS / 'mp_probe.py', out / 'graph.json', *flags,
         '-D', '-a', out / 'probe', tag], mp, out / 'probe.log')
    require(native == bytecode.read_bytes(), 'native/probe bytecode mismatch')
    (out / 'program.bc').write_bytes(native)
    shutil.copyfile(mp / 'Programs/Schedules' / (tag + '.sch'), out / 'program.sch')
    require('p:65537' in (out / 'program.sch').read_text().splitlines(),
            'native frontend did not bind the declared prime')


def physical_abi(kind, plan, proof):
    if kind in ('linear', 'quadratic'):
        abi = dict(encoding='periodic-pow5-orbit', period=plan['n'],
                   input_ciphertexts=1, output_ciphertexts=1,
                   unused_slots='other orbit zero')
        if plan['src'].get('output_width') == 1:
            abi.update(output_encoding='periodic-pow5-scalar', output_period_lanes=[0],
                       unused_slots='other input orbit and all unassigned output slots zero')
        return abi
    if kind == 'feature':
        return dict(encoding='feature-major-natural-slots', tile=plan['tile'],
                    input_ciphertexts=plan['input_ciphertexts'],
                    output_ciphertexts=plan['output_ciphertexts'],
                    unused_slots='zero; exact groups and feature maps in plan.json')
    return dict(encoding='shared-pow5-orbit', period=plan['period'],
                input_family=plan['layouts'][plan['src']['input']['reg']],
                output_family=plan['output_family'],
                input_ciphertexts=proof['input_ciphertexts'],
                output_ciphertexts=proof['output_ciphertexts'],
                unused_slots='other orbit zero; repeated anchor ABI, not natural slots')


def resources(kind, plan):
    if kind == 'feature':
        inputs = [z for group in plan['groups'] for z in group['inputs']]
        outputs = [z for group in plan['groups'] for z in group['outputs']]
        pts = plan['template']['pts']
    elif kind == 'p6':
        inputs, outputs, pts = plan['inputs'], plan['outputs'], plan['pts']
    else:
        inputs, outputs, pts = ['ctin'], [plan['output']], plan['pts']
    rows = plan['rows']
    schedule = dict(inputs=inputs, outputs=outputs, pts=pts, rows=rows)
    metrics = lifetime.metrics(schedule, lifetime.graph(schedule), list(range(len(rows))))
    standard = {int(r[6]) for r in rows if r[0] == 'rotate'}
    hoisted = {int(g) for r in rows if r[0] == 'hoist' for g in r[-1].split(';')}
    result = dict(input_ciphertexts=len(inputs), output_ciphertexts=len(outputs),
                  evaluation_keys=len(standard) + len(hoisted) + int(any(r[0] == 'relin' for r in rows)),
                  **metrics, standard_ge=sorted(standard), inverse_target_hoist_ge=sorted(hoisted),
                  limits=RESOURCE_LIMITS.copy(), memory_scope='HE component proxy; not physical SPAD/HBM allocation')
    require(all(result[k] <= v for k, v in RESOURCE_LIMITS.items()),
            'qualified-path resource proxy budget exceeded')
    return result


def select_path(graph, batch=1, *, contract=CONTRACT):
    require(type(batch) is int and 1 <= batch <= feature.N, 'batch must be 1..16384')
    require(contract in CONTRACTS, 'explicit qualified numeric/ABI contract required')
    public_dot = contract == PUBLIC_DOT_CONTRACT
    rejected = []
    if public_dot:
        require(batch == 1, 'public dot requires batch=1')
        src = linear.source(graph, public_dot=True)
        kind = 'linear'
    else:
        try:
            src = linear.source(graph)
            kind = 'linear'
        except ValueError as exc:
            rejected.append(dict(path='linear-import', reason=str(exc)))
            try:
                src = quadratic.source(graph)
                kind = 'quadratic'
            except ValueError as exc:
                raise ValueError('unsupported source graph: ' + rejected[0]['reason']
                                 + '; quadratic import: ' + str(exc)) from exc
    require(src['input']['party'] == 0, 'contract requires one input owned by party 0')
    if kind == 'linear':
        require(batch == 1, 'linear independent-example batching is not qualified')
    candidates = []

    def consider(name, family, mode, generate):
        try:
            plan, proof, search = generate()
            resource = resources(family, plan)
            if family == 'p6':
                require(all(resource[k] == proof[k] for k in RESOURCE_LIMITS),
                        'P6 resource certificate mismatch')
        except ValueError as exc:
            rejected.append(dict(path=name, reason=str(exc)))
            return
        candidates.append(dict(id=name, kind=family, mode=mode, plan=plan,
                               proof=proof, search=search,
                               resources=resource,
                               estimated_pisa=plan['estimated_pisa'],
                               physical_abi=physical_abi(family, plan, proof)))

    if kind == 'linear':
        modes = linear.PUBLIC_DOT_MODES if public_dot else ('global', *linear.PUBLIC_DOT_MODES)
        prefix = 'public-dot-' if public_dot else 'linear-'
        for mode in modes:
            def generate(mode=mode):
                plan = linear.build(src, mode)
                proof = phase_bound(plan)
                require(proof['qualified'], 'linear phase bound exceeds centered modulus')
                return plan, proof, None
            consider(prefix + mode, 'linear', mode, generate)
    else:
        if batch == 1:
            for mode in ('quadratic-lazy', 'quadratic-immediate'):
                def generate(mode=mode):
                    plan = quadratic.lower(src, mode)
                    return plan, quadratic.certify(plan)['noise'], None
                consider(mode, 'quadratic', mode, generate)
        for mode in ('global', 'immediate'):
            def generate(mode=mode):
                template = feature.select(src, mode)
                plan = feature.expand(src, template, batch, batch)
                return plan, feature.certify(plan), template['search']
            consider('feature-' + mode, 'feature', 'batch-' + mode, generate)
        def generate_p6():
            return p6.select(src, batch, search_order='prefix', node_budget=PREFIX_BUDGET)
        consider('p6-prefix', 'p6', 'prefix', generate_p6)
    require(candidates, 'no qualified path: ' + json.dumps(rejected))
    # Compare whole programs with the same logical source, examples and field.
    # Physical I/O may differ because this ABI owns initial packing and decode.
    selected = min(enumerate(candidates), key=lambda x: (x[1]['estimated_pisa'], x[0]))[1]
    report = dict(policy='qualified-whole-program-pisa-v1',
                  source_kind='public-dot' if public_dot else kind,
                  batch=batch, width=src['input']['n'],
                  output_width=src.get('output_width', src['input']['n']),
                  selected=selected['id'], rejected=rejected,
                  candidates=[{k: v for k, v in x.items() if k != 'plan'} for x in candidates],
                  optimality='minimum among generated qualified paths; not a global/runtime optimum')
    return selected, report


def validate_context():
    require((linear.N, linear.T, linear.ORBIT) == (16384, 65537, 8192)
            and linear.PREFIX == ['BGV', '16384', '4']
            and (bgv.N, bgv.U, bgv.T, bgv.R) == (16384, 8192, 65537, 2**32)
            and tuple(bgv.QS) == TEST_MODULI and tuple(bgv.Q) == TEST_MODULI[:3]
            and tuple(bgv.GS) == TEST_ROOTS and tuple(bgv.G) == TEST_ROOTS[:3]
            and bgv.special == TEST_MODULI[-1], 'unqualified fixed BGV context')


def provenance(build):
    validate_context()
    require(build in ('release', 'debug'), 'unsupported native build')
    lock = json.loads((ROOT / 'upstreams.lock.json').read_text())
    ready_path = ROOT / '.deps/ready.json'
    require(ready_path.is_file(), 'run scripts/bootstrap.py in a clean checkout first')
    ready = json.loads(ready_path.read_text())
    require(ready['lock_sha256'] == sha(ROOT / 'upstreams.lock.json'), 'stale upstream lock')
    require(set(ready['patches']) == {'rotation_v1.patch', 'hoist_v2.patch', 'build_snap.patch'},
            'unexpected bootstrap patch set')
    require(all(sha(ROOT / 'patches' / f) == h for f, h in ready['patches'].items()),
            'stale bootstrap patches')
    for key in ('mp_spdz', 'intel_sdk', 'snap'):
        path = ROOT / '.deps' / key
        if not ready['offline']:
            actual = subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'],
                                             text=True).strip()
            require(actual == lock[key]['commit'], 'wrong upstream revision: ' + key)
    binary = ROOT / 'build' / build / 'bin'
    require(all((binary / x).is_file() for x in ('program_mapper', 'functional_modeler')),
            'build the native tools first with scripts/build.sh')
    versions = {}
    for line in (ROOT / 'requirements.txt').read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        name, expected = line.strip().split('==')
        versions[name] = importlib.metadata.version(name)
        require(versions[name] == expected, 'unqualified dependency version: ' + name)
    return dict(upstreams=lock, bootstrap=ready,
                lock_sha256=sha(ROOT / 'upstreams.lock.json'),
                requirements_sha256=sha(ROOT / 'requirements.txt'),
                python=sys.version, dependencies=versions,
                bridge_sources={str(f.relative_to(ROOT)): sha(f) for f in
                                [ROOT / 'fhecc', *sorted(TOOLS.glob('*.py'))]},
                cmake_flags=[x for x in (binary.parent / 'CMakeCache.txt').read_text().splitlines()
                             if x.startswith(('CMAKE_CXX_COMPILER:', 'CMAKE_CXX_FLAGS_RELEASE:', 'CMAKE_BUILD_TYPE:'))],
                binaries={x: sha(binary / x) for x in ('program_mapper', 'functional_modeler')},
                patches={f.name: sha(f) for f in sorted((ROOT / 'patches').glob('*.patch'))})


def compile_selected(app, out, selected, binary, mp, sdk):
    kind = selected['kind']
    script = 'compile_batch.py' if kind == 'feature' else (
        'compile_layout_search.py' if kind == 'p6' else 'compile_mpc.py')
    args = [sys.executable, TOOLS / script, app, '--mp-root', mp, '--sdk', sdk,
            '--mapper', binary / 'program_mapper', '--out', out, '--frontend-prime', '65537']
    plan = selected['plan']
    if kind == 'p6':
        args += ['--batch', plan['batch'], '--search-order', 'prefix', '--node-budget', PREFIX_BUDGET]
    elif kind == 'feature':
        args += ['--batch', plan['batch'], '--mode', selected['mode']]
    else:
        args += ['--mode', selected['mode']]
        if plan['src'].get('output_width') == 1:
            args += ['--public-dot']
    run(args, ROOT, out.parent / 'compile-selected.log')


def check_compiled(out, frozen, selected):
    manifest = json.loads((out / 'manifest.json').read_text())
    require(manifest.get('native_probe_identical') is True, 'missing native bytecode identity')
    require(manifest.get('frontend_prime') == 65537, 'wrong frontend field')
    require(sha(out / 'source.mpc') == sha(frozen) == manifest['source_sha256'], 'source identity mismatch')
    require(sha(out / 'program.bc') == manifest['bytecode_sha256'], 'bytecode identity mismatch')
    require('p:65537' in (out / 'program.sch').read_text().splitlines(), 'schedule field mismatch')
    plan = selected['plan']
    public_dot = plan['src'].get('output_width') == 1
    source = (linear.source(out / 'graph.json', public_dot=public_dot)
              if selected['kind'] == 'linear' else quadratic.source(out / 'graph.json'))
    require(source == plan['src'], 'selected source graph mismatch')
    if public_dot:
        require(manifest.get('logical_width') == plan['n'] and manifest.get('logical_output_width') == 1
                and manifest.get('output_period_lanes') == [0] and manifest.get('noise') == selected['proof'],
                'public dot scalar ABI or phase mismatch')
    require(json.loads((out / 'plan.json').read_text()) == selected['plan'],
            'selected path did not reproduce the qualified plan')
    require(manifest['pisa'] == selected['estimated_pisa'], 'native cost mismatch')
    expected = {'trace.csv', 'trace_pisa.csv', 'trace_pisa.tw.mem'}
    if selected['kind'] in ('feature', 'p6'):
        expected.add('plan.json')
    if selected['kind'] == 'p6':
        expected.add('search.json')
    require(set(manifest['artifact_hashes']) == expected, 'incomplete backend hash coverage')
    require(sum(1 for _ in (out / 'trace_pisa.csv').open()) == selected['estimated_pisa'],
            'P-ISA instruction coverage mismatch')
    require(all(sha(out / f) == h for f, h in manifest['artifact_hashes'].items()),
            'changed backend artifacts')
    return manifest


def verify_selected(out, selected, binary, sdk, seed):
    if selected['kind'] == 'feature':
        args = [sys.executable, TOOLS / 'verify_batch.py', out,
                '--modeler', binary / 'functional_modeler', '--seed', seed]
    elif selected['kind'] == 'p6':
        args = [sys.executable, TOOLS / 'verify_layout_search.py', binary, sdk, out, seed]
    else:
        args = [sys.executable, TOOLS / 'verify.py', binary, sdk, out.name + ':' + str(seed)]
    run(args, ROOT, out.parent / 'verify-selected.log', {'FHE_RESULTS_DIR': str(out.parent)})
    stats = json.loads((out / ('verified-seed' + str(seed) + '.json')).read_text())
    outputs = selected['physical_abi']['output_ciphertexts']
    require(stats.get('validation') == 'PASS' and stats['pisa'] == selected['estimated_pisa'],
            'independent native verification failed')
    require(stats['coefficients_checked'] == outputs * 2 * 3 * 16384
            and stats['slots_checked'] == outputs * 16384, 'incomplete native output coverage')
    src = selected['plan']['src']
    output_width = src.get('output_width', src['input']['n'])
    if selected['kind'] in ('linear', 'quadratic'):
        logical = np.asarray(stats['output'], dtype='<i8')
        require(logical.shape == (output_width,), 'logical output coverage')
        if output_width == 1:
            require(stats.get('logical_outputs_checked') == 1, 'public dot scalar output coverage')
            if 'bias' in src:
                require(stats.get('affine_origin_checked') is True
                        and stats.get('logical_basis_coefficients') == src['input']['n'] + 1,
                        'public bias requires the affine origin and basis witnesses')
        stats['logical_output_sha256'] = hashlib.sha256(logical.tobytes()).hexdigest()
    else:
        require(stats['logical_outputs_checked'] == selected['plan']['batch'] * output_width,
                'logical example coverage')
    return stats


def compile_application(app, out, contract, batch=1, build='release', seed=3101):
    require(__debug__ and not os.environ.get('PYTHONOPTIMIZE'), 'assertions must remain enabled')
    require(contract in CONTRACTS, 'explicit qualified numeric/ABI contract required: ' + ', '.join(CONTRACTS))
    require(type(batch) is int and 1 <= batch <= feature.N, 'batch must be 1..16384')
    require(type(seed) is int and 0 <= seed < 2**63, 'synthetic seed must be 0..2^63-1')
    app, out = Path(app).resolve(), Path(out).resolve()
    require(app.is_file() and app.suffix == '.mpc', 'trusted .mpc source file required')
    require(not out.exists(), 'output path already exists; use a fresh destination')
    prov = provenance(build)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.fhecc-', dir=out.parent)).resolve()
    require(stage.parent == out.parent and stage.name.startswith('.fhecc-'), 'staging boundary')
    try:
        frozen = stage / 'input.mpc'
        frozen.write_bytes(app.read_bytes())
        mp = ROOT / '.deps/mp_spdz'
        sdk = ROOT / '.deps/intel_sdk/p-isa_tools'
        binary = ROOT / 'build' / build / 'bin'
        front = stage / 'frontend'
        capture(frozen, mp, front)
        selected, decision = select_path(front / 'graph.json', batch, contract=contract)
        write_json(stage / 'decision.json', decision)
        program = stage / 'program'
        compile_selected(frozen, program, selected, binary, mp, sdk)
        check_compiled(program, frozen, selected)
        stats = verify_selected(program, selected, binary, sdk, seed)
        check_compiled(program, frozen, selected)
        require(prov == provenance(build), 'native environment changed during compilation')
        shutil.copytree(front, program / 'frontend')
        for name in ('decision.json', 'compile-selected.log', 'verify-selected.log'):
            shutil.copyfile(stage / name, program / name)
        abi = dict(contract=contract, numeric_domain='Z/65537Z residues; no signed/fixed-point promise',
                   frontend_options=frontend_options(65537), batch=batch, width=decision['width'],
                   output_width=decision['output_width'],
                   context=dict(scheme='BGV', N=16384, t=65537, active_rns=3, key_rns=4,
                                moduli=bgv.QS, endpoint_components=2, plaintext_factor=1,
                                roots=bgv.GS, montgomery_radix=bgv.R,
                                representation='NTT/Montgomery', errors='synthetic ternary only'),
                   input_owner_party=0, key='single synthetic test key', output_policy='declared final reveal',
                   boundary='fresh logical plaintext vectors packed before evaluation; logical residues after decode',
                   physical=selected['physical_abi'], encrypted_input_abi='NOT_SUPPORTED',
                   resources=selected['resources'],
                   runtime='synthetic verification only; no production client/server runtime')
        certificate = dict(status='PASS', scope='fixed-context source/trace qualification and synthetic native verification',
                           phase=selected['proof'], seed=seed,
                           resources=selected['resources'],
                           coefficients_checked=stats['coefficients_checked'], slots_checked=stats['slots_checked'],
                           logical_outputs_checked=batch * decision['output_width'],
                           logical_output_sha256=stats['logical_output_sha256'],
                           files={f: sha(program / f) for f in ('source.mpc', 'program.bc', 'program.sch',
                                  'graph.json', 'plan.json', 'trace.csv', 'trace_pisa.csv',
                                  'trace_pisa.tw.mem', 'manifest.json', 'decision.json',
                                  'frontend/graph.json', 'frontend/program.bc',
                                  'frontend/program.sch', 'frontend/source.mpc',
                                  'verified-seed' + str(seed) + '.json')},
                           hardware_execution='NOT_RUN', security_parameters='NOT_QUALIFIED')
        if 'bias' in selected['plan']['src']:
            certificate['affine_origin_checked'] = stats['affine_origin_checked']
        write_json(program / 'correctness_certificate.json', certificate)
        manifest = dict(version='v4-unified-prototype-1', status='PASS', selected_path=selected['id'],
                        source_sha256=sha(frozen), pisa=selected['estimated_pisa'], abi=abi,
                        provenance=prov, certificate_sha256=sha(program / 'correctness_certificate.json'),
                        decision_sha256=sha(program / 'decision.json'),
                        note='bounded automatic selection; research CLIs and baseline defaults retained')
        write_json(program / 'unified_manifest.json', manifest)
        require(not out.exists(), 'output path was created during compilation')
        program.rename(out)
    except Exception as exc:
        (stage / 'failure.log').write_text(traceback.format_exc(), encoding='utf-8')
        raise RuntimeError(app.name + ': ' + str(exc) +
                           '; no published output; diagnostics: ' + str(stage)) from exc
    # Cleanup cannot invalidate an already published, verified artifact.
    # The resolved boundary was checked before staging was populated.
    try:
        shutil.rmtree(stage)
    except OSError:
        pass
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--contract', required=True, choices=CONTRACTS,
                        help='explicit modular numeric and logical I/O contract (test only)')
    parser.add_argument('--batch', type=int, default=1, help='independent logical examples')
    parser.add_argument('--build', choices=['release', 'debug'], default='release')
    parser.add_argument('--seed', type=int, default=3101, help='synthetic independent verification seed')
    args = parser.parse_args(argv)
    try:
        result = compile_application(args.app, args.out, args.contract, args.batch, args.build, args.seed)
    except (ValueError, RuntimeError, OSError) as exc:
        print('fhecc: ' + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
