"""Paired, independently verified CPU transactions for one v4.2 score."""
import argparse
from dataclasses import dataclass
import csv
import gc
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

import numpy as np

import compiler as linear
from noise import INPUT_BOUND, LIMIT, encode_period, pack_period, phase_bound
from p0_fixture import file_sha256, grouped, write_fixture
import validate as v
from verify_batch_online import execution_ms

HEADER = ['op', 'scheme', 'n', 'key_rns', 'output', 'input0', 'input1']
RAW_ARTIFACTS = ('plan.json', 'trace.csv', 'trace_pisa.csv', 'trace_pisa.tw.mem')


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def score_parameters(src):
    n = src['input']['n']
    assert src['input']['party'] == 0 and src['output_width'] == 1 and len(src['stages']) == 1
    assert 2 <= n <= 64 and linear.ORBIT % n == 0
    row, = src['stages'][0]['matrix']
    bias = src['bias']['value']
    assert len(row) == n and all(type(w) is int and 0 <= w < v.T for w in [*row, bias])
    return row, bias


def scalar_plan(src):
    """A packed-ABI-compatible scalar P0 control, one CT per feature."""
    weights, bias = score_parameters(src)
    inputs = [f'feature{i}' for i in range(len(weights))]
    pts = {f'weight{w}': w for w in weights}
    rows = []

    def emit(op, left, right, right_parts, output=None):
        name = output or f'tmp{len(rows)}'
        rows.append([op, *linear.PREFIX, f'{name}-2-3', f'{left}-2-3', f'{right}-{right_parts}-3'])
        return name

    terms = [emit('mul', x, f'weight{w}', 1) for x, w in zip(inputs, weights)]
    while len(terms) > 1:
        terms = [emit('add', a, b, 2) for a, b in zip(terms[::2], terms[1::2])]
    result = emit('add', terms[0], 'biaspt', 1, 'score')
    return dict(n=len(inputs), src=src, inputs=inputs, scalar_plaintexts=pts,
                pts={'biaspt': [bias] + [0] * (len(inputs) - 1)}, output=result,
                rows=rows, estimated_pisa=12 * len(rows))


def scalar_phase(src):
    """Bound every partial sum of fresh CTs scaled by centered constants."""
    weights, bias = score_parameters(src)
    weight_norm = sum(min(w, v.T - w) for w in weights)
    lift = encode_period([bias] + [0] * (len(weights) - 1))
    bound = INPUT_BOUND * weight_norm + int(np.abs(lift).max())
    return dict(model='fixed-ternary-scalar-score-v1', output_bound=str(bound),
                max_bound=str(max(INPUT_BOUND, bound)), limit=str(LIMIT),
                qualified=max(INPUT_BOUND, bound) <= LIMIT)


def scalar_reference(plan, memory):
    """Oracle from the original weight row, independent of the baseline CSV."""
    weights, bias = score_parameters(plan['src'])
    wanted = [[np.zeros(v.N, dtype=np.int64) for _ in v.Q] for _ in range(2)]
    for name, weight in zip(plan['inputs'], weights):
        ct = v.extract(memory, name, 2)
        centered = weight if weight <= v.T // 2 else weight - v.T
        wanted = [[(acc + centered * lane) % q for acc, lane, q in zip(part, ct_part, v.Q)]
                  for part, ct_part in zip(wanted, ct)]
    lifted = encode_period([bias] + [0] * (plan['n'] - 1))
    output = {}
    for k, part in enumerate(wanted):
        for j, (q, g) in enumerate(zip(v.Q, v.G)):
            coeff = (part[j] + v.ntt(lifted, q, g)) % q if k == 0 else part[j]
            v.store(output, plan['output'], k, j, coeff)
    return output


@dataclass(frozen=True)
class Program:
    mode: str
    directory: Path
    plan: dict
    phase: dict
    loads: set[str]
    stores: set[str]
    hashes: dict[str, str]


def inspect_program(mode, path, plan, phase):
    assert phase['qualified']
    with (path / 'trace.csv').open(newline='') as f:
        rows = list(csv.reader(f))
    assert rows == [HEADER, *plan['rows']], 'native trace no longer matches the plan'
    with (path / 'trace_pisa.csv').open() as f:
        assert sum(1 for _ in f) == plan['estimated_pisa']
    with (path / 'trace_pisa.tw.mem').open(newline='') as f:
        memory = [list(map(str.strip, row)) for row in csv.reader(f)]
    loads = {r[3] for r in memory if r[:2] == ['dload', 'poly']}
    stores = [r[1] for r in memory if r[0] == 'dstore']
    assert sorted(stores) == sorted(v.names(plan['output'], 2)), 'unexpected native sinks'
    hashes = {name: file_sha256(path / name) for name in RAW_ARTIFACTS}
    return Program(mode, path, plan, phase, loads, set(stores), hashes)


def prepare_comparison(out):
    from verify import compile_native

    packed_path = out / 'fhecc'
    manifest = json.loads((packed_path / 'unified_manifest.json').read_text())
    certificate_path = packed_path / 'correctness_certificate.json'
    certificate = json.loads(certificate_path.read_text())
    assert manifest['status'] == certificate['status'] == 'PASS'
    assert manifest['certificate_sha256'] == file_sha256(certificate_path)
    files = certificate['files']
    assert set(RAW_ARTIFACTS) | {'source.mpc', 'graph.json', 'program.bc', 'program.sch'} <= set(files)
    assert all(file_sha256(packed_path / name) == digest for name, digest in files.items())
    plan = json.loads((packed_path / 'plan.json').read_text())
    src = linear.source(packed_path / 'graph.json', public_dot=True)
    assert src == plan['src'] and plan['n'] == src['input']['n']
    assert 'p:65537' in (packed_path / 'program.sch').read_text().splitlines()
    assert linear.certify(plan) == plan['n'] * (plan['n'] + 1)
    phase = phase_bound(plan)
    assert phase == certificate['phase'] and certificate['affine_origin_checked'] is True
    abi = manifest['abi']
    assert abi['contract'] == 'bgv-test-65537-public-dot-v1' and abi['batch'] == abi['output_width'] == 1
    assert abi['physical']['period'] == plan['n'] and abi['physical']['output_period_lanes'] == [0]
    assert abi['physical']['input_ciphertexts'] == abi['physical']['output_ciphertexts'] == 1
    packed = inspect_program('fhecc', packed_path, plan, phase)

    scalar_path = out / 'scalar-p0'
    scalar_path.mkdir()
    start = time.monotonic()
    control = scalar_plan(src)
    control_phase = scalar_phase(src)
    assert control_phase['qualified']
    write_json(scalar_path / 'plan.json', control)
    with (scalar_path / 'trace.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(HEADER)
        writer.writerows(control['rows'])
    mapper_seconds = compile_native(scalar_path)
    scalar_seconds = time.monotonic() - start
    scalar = inspect_program('scalar-p0', scalar_path, control, control_phase)
    write_json(scalar_path / 'manifest.json', dict(
        source_sha256=manifest['source_sha256'], bytecode_sha256=files['program.bc'],
        pisa=control['estimated_pisa'], input_ciphertexts=len(control['inputs']),
        output_ciphertexts=1, phase=control_phase, artifact_hashes=scalar.hashes))
    return [scalar, packed], dict(lower_and_map_seconds=scalar_seconds, mapper_seconds=mapper_seconds)


def make_fixture(program, seed, x, standard, hoisted):
    from verify import rotation_fixture, store_periodic_plaintexts

    p = program.plan
    rng, secret, memory, tw, itw, keys, hkeys = rotation_fixture(
        seed, standard, hoisted, required_only=True)
    store_periodic_plaintexts(p, memory)
    for name, residue in p.get('scalar_plaintexts', {}).items():
        weight = residue if residue <= v.T // 2 else residue - v.T
        for j, q in enumerate(v.Q):
            # The NTT of a ring constant is constant at every evaluation point.
            v.store(memory, name, 0, j, np.full(v.N, weight % q, dtype=np.int64))
    setup_end = time.monotonic()
    if program.mode == 'fhecc':
        v.encrypt(memory, 'ctin', pack_period(x), secret, rng)
    else:
        for tag, value in zip(p['inputs'], x):
            v.encrypt(memory, tag, pack_period([value] + [0] * (p['n'] - 1)), secret, rng)
    return secret, memory, tw, itw, keys, hkeys, setup_end


def encode_fixture(path, memory, tw, itw):
    polys, imm = grouped(memory)
    metadata = dict(RNS_modulus=v.QS, immediate=imm, twiddle=dict(
        ntt=[a.tolist() for a in tw], intt={k: [a.tolist() for a in arrays] for k, arrays in itw.items()}))
    return write_fixture(path, metadata, polys, {})


def read_output(path, stores):
    values = {}
    with path.open() as stream:
        for line in stream:
            tag, name, rest = line.rstrip().split(',', 2)
            assert tag == 'memory' and name not in values
            values[name] = np.fromstring(rest, dtype=np.uint64, sep=',')
    assert set(values) == stores and all(a.shape == (v.U,) for a in values.values())
    return values


def trial(program, binary, seed, x, round_index, warmup):
    from verify import periodic_ring_reference, rotation_sets

    plan = program.plan
    standard, hoisted = rotation_sets(plan)
    with tempfile.TemporaryDirectory(prefix='score-fixture-') as temp:
        fixture, output = Path(temp) / 'input.json', Path(temp) / 'output.csv'
        log = program.directory / f'modeler-round{round_index}.log'
        begin = time.monotonic()
        secret, memory, tw, itw, keys, hkeys, setup_end = make_fixture(program, seed, x, standard, hoisted)
        encrypt_end = time.monotonic()
        assert program.loads <= memory.keys()
        fixture_sha = encode_fixture(fixture, memory, tw, itw)
        fixture_bytes = fixture.stat().st_size
        del memory, tw, itw, keys, hkeys
        gc.collect()
        modeler_start = time.monotonic()
        try:
            proc = subprocess.run([str(binary), str(program.directory / 'trace_pisa.csv'),
                                   '--json', str(fixture), '--pof', str(output)],
                                  capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired as exc:
            stream = exc.stdout or b''
            log.write_text(stream.decode(errors='replace') if isinstance(stream, bytes) else stream)
            raise
        modeler_end = time.monotonic()
        if proc.returncode or 'FAILURE' in proc.stdout + proc.stderr:
            log.write_text(proc.stdout + proc.stderr)
            raise RuntimeError(f'{program.mode} native Modeler failed: {log}')
        observed = read_output(output, program.stores)
        read_end = time.monotonic()
        slots = v.decrypt(observed, plan['output'], secret)
        score = int(slots[0])
        end = time.monotonic()
        log.write_text(proc.stdout + proc.stderr)

        # Recreate the input-only transport and check native results after timing.
        other_secret, memory, tw, itw, keys, hkeys, _ = make_fixture(program, seed, x, standard, hoisted)
        assert all(np.array_equal(a, b) for a, b in zip(secret, other_secret))
        assert encode_fixture(Path(temp) / 'replay.json', memory, tw, itw) == fixture_sha
        if program.mode == 'fhecc':
            expected = periodic_ring_reference(plan, memory, keys, hkeys)
        else:
            expected = scalar_reference(plan, memory)
        assert set(expected) == program.stores
        for name, coefficients in expected.items():
            np.testing.assert_array_equal(observed[name], coefficients, err_msg=name)
        weights, bias = score_parameters(plan['src'])
        correct = (sum(int(a) * int(b) for a, b in zip(weights, x)) + bias) % v.T
        np.testing.assert_array_equal(slots, pack_period([correct] + [0] * (plan['n'] - 1)))
        assert score == correct
        output_sha = file_sha256(output)
        validation_end = time.monotonic()
    return dict(validation='PASS', mode=program.mode, round=round_index, warmup=warmup, seed=seed,
                input_sha256=hashlib.sha256(x.astype('<i8').tobytes()).hexdigest(),
                score=score, pisa=plan['estimated_pisa'], fixture_bytes=fixture_bytes,
                fixture_sha256=fixture_sha, output_sha256=output_sha, server_expected_outputs=0,
                logical_outputs_checked=1, coefficients_checked=sum(len(a) for a in expected.values()),
                slots_checked=len(slots), input_ciphertexts=len(plan.get('inputs', ['ctin'])),
                ordinary_rotation_keys=len(standard), inverse_hoist_keys=len(hoisted),
                cpu_online_seconds=end-begin, key_and_public_setup_seconds=setup_end-begin,
                encryption_seconds=encrypt_end-setup_end, serialization_seconds=modeler_start-encrypt_end,
                modeler_wall_seconds=modeler_end-modeler_start, modeler_execution_ms=execution_ms(proc.stdout),
                output_read_seconds=read_end-modeler_end, decode_seconds=end-read_end,
                independent_validation_seconds=validation_end-end)


def check_pair(samples):
    assert len(samples) == 2 and {s['mode'] for s in samples} == {'scalar-p0', 'fhecc'}
    a, b = samples
    for name in ('seed', 'input_sha256', 'score'):
        assert a[name] == b[name], f'paired evaluation differs in {name}'
    assert all(s['validation'] == 'PASS' and s['coefficients_checked'] == 98304
               and s['slots_checked'] == 16384 and s['server_expected_outputs'] == 0 for s in samples)


def summarize(samples):
    modes = {}
    for mode in ('scalar-p0', 'fhecc'):
        measured = [s for s in samples if s['mode'] == mode and not s['warmup']]
        stats = {key: measured[0][key] for key in (
            'pisa', 'input_ciphertexts', 'ordinary_rotation_keys', 'inverse_hoist_keys')}
        for name in ('cpu_online_seconds', 'key_and_public_setup_seconds', 'encryption_seconds',
                     'serialization_seconds', 'modeler_wall_seconds', 'modeler_execution_ms',
                     'output_read_seconds', 'decode_seconds', 'independent_validation_seconds', 'fixture_bytes'):
            values = [s[name] for s in measured]
            stats[name] = dict(median=statistics.median(values), min=min(values), max=max(values))
        modes[mode] = stats
    ratio = modes['scalar-p0']['cpu_online_seconds']['median'] / modes['fhecc']['cpu_online_seconds']['median']
    return modes, ratio


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
        raise SystemExit('assertions required')
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('native_bin', type=Path)
    a.add_argument('sdk_tools', type=Path)
    a.add_argument('out', type=Path)
    args = a.parse_args()
    out = args.out.resolve()
    programs, compile_times = prepare_comparison(out)
    width = programs[0].plan['n']
    samples = []
    for round_index in range(4):
        seed = 9400 + round_index
        x = np.random.default_rng(seed + 9900).integers(-128, 128, width)
        order = programs if round_index % 2 == 0 else programs[::-1]
        pair = [trial(p, args.native_bin.resolve() / 'functional_modeler', seed, x, round_index,
                      warmup=round_index == 0) for p in order]
        check_pair(pair)
        samples.extend(pair)
        write_json(out / 'samples.json', samples)
        print(f'round {round_index} seed {seed} passed', flush=True)
    for p in programs:
        assert all(file_sha256(p.directory / f) == h for f, h in p.hashes.items())
    modes, ratio = summarize(samples)
    summary = dict(status='PASS', batch=1, logical_width=width, measured_per_mode=3, warmups_per_mode=1,
                   verified_trials=len(samples), coefficients_checked=sum(s['coefficients_checked'] for s in samples),
                   slots_checked=sum(s['slots_checked'] for s in samples), modes=modes, scalar_compile=compile_times,
                   scalar_p0_over_fhecc_cpu_online=ratio, cpu_online_100x_observed=ratio >= 100,
                   scope='CPU local-file score transaction; compile and independent checks measured separately')
    write_json(out / 'comparison.json', summary)


if __name__ == '__main__':
    main()
