#!/usr/bin/env python3
"""Fresh source-to-native v4 driver regression and rejection cases."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from unified_driver import CONTRACT, PUBLIC_DOT_CONTRACT
from compile_mpc import sha

CASES = [
    ('matvec8', 1, 'linear-global', 2414, CONTRACT),
    ('chain8', 1, 'linear-global', 2414, CONTRACT),
    ('quadratic4', 1, 'quadratic-lazy', 1962, CONTRACT),
    ('quadratic4', 2, 'p6-prefix', 2630, CONTRACT),
    ('quadratic4_unqualified', 128, 'feature-global', 2912, CONTRACT),
    ('quadratic4_branches', 64, 'feature-global', 4136, CONTRACT),
    ('public_dot4', 1, 'public-dot-joint', 1324, PUBLIC_DOT_CONTRACT),
    ('public_dot8_sparse', 1, 'public-dot-joint', 1228, PUBLIC_DOT_CONTRACT),
    ('public_score4', 1, 'public-dot-joint', 1336, PUBLIC_DOT_CONTRACT),
    ('public_score8_bias_only', 1, 'public-dot-joint', 24, PUBLIC_DOT_CONTRACT),
    ('public_score64', 1, 'public-dot-joint', 9274, PUBLIC_DOT_CONTRACT),
]
AFFINE_CASES = {'public_score4', 'public_score8_bias_only', 'public_score64'}


def reject_source(out, label, name, contract, *, batch=1, reason=None):
    target = out / ('rejected-' + label)
    before = set(out.glob('.fhecc-*'))
    result = subprocess.run([sys.executable, str(ROOT / 'fhecc'),
                             str(ROOT / 'cases' / (name + '.mpc')), '--out', str(target),
                             '--contract', contract, '--batch', str(batch)], cwd=ROOT,
                            capture_output=True, text=True, timeout=180)
    (out / (label + '.log')).write_text(result.stdout + result.stderr)
    assert result.returncode != 0 and not target.exists()
    if reason:
        assert reason in result.stderr, result.stderr
    for diagnostic in set(out.glob('.fhecc-*')) - before:
        assert not list(diagnostic.rglob('trace.csv'))
        assert not list(diagnostic.rglob('correctness_certificate.json'))
    return label


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
        raise SystemExit('assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    samples = []
    for name, batch, path, count, contract in CASES:
        hashes = []
        for seed in (3101, 3102):
            target = out / (name + '-' + str(batch) + '-' + str(seed))
            command = [sys.executable, ROOT / 'fhecc', ROOT / 'cases' / (name + '.mpc'),
                       '--out', target, '--contract', contract, '--batch', str(batch),
                       '--seed', str(seed)]
            with (out / (target.name + '.log')).open('w') as log:
                subprocess.run(list(map(str, command)), cwd=ROOT, stdout=log,
                               stderr=subprocess.STDOUT, check=True, timeout=1800)
            manifest = json.loads((target / 'unified_manifest.json').read_text())
            cert = json.loads((target / 'correctness_certificate.json').read_text())
            assert manifest['status'] == cert['status'] == 'PASS'
            assert manifest['selected_path'] == path and manifest['pisa'] == count
            assert manifest['abi']['frontend_options'] == ['-P', '65537', '-F', '15']
            assert manifest['abi']['contract'] == contract
            assert manifest['abi']['batch'] == batch
            assert manifest['certificate_sha256'] == sha(target / 'correctness_certificate.json')
            assert all(sha(target / f) == h for f, h in cert['files'].items())
            width = manifest['abi']['width']
            output_width = 1 if contract == PUBLIC_DOT_CONTRACT else width
            assert manifest['abi']['output_width'] == output_width
            assert cert['logical_outputs_checked'] == batch * output_width
            affine = name in AFFINE_CASES
            if contract == PUBLIC_DOT_CONTRACT:
                abi = manifest['abi']['physical']
                assert abi['period'] == width and abi['output_period_lanes'] == [0]
                assert abi['input_ciphertexts'] == abi['output_ciphertexts'] == 1
                verified = json.loads((target / ('verified-seed' + str(seed) + '.json')).read_text())
                assert len(verified['output']) == verified['logical_outputs_checked'] == 1
                assert 0 <= verified['output'][0] < 65537
                assert cert.get('affine_origin_checked', False) == affine
                assert verified.get('affine_origin_checked', False) == affine
                witnesses = width + int(affine)
                assert verified['logical_basis_coefficients'] == witnesses
                assert verified['padding_basis_coefficients'] == witnesses * (width - 1)
                if name == 'public_score8_bias_only':
                    assert verified['output'] == [32769]
                if name == 'public_score64':
                    plan = json.loads((target / 'plan.json').read_text())
                    hoist_outputs = [len(row[4:-2]) for row in plan['rows'] if row[0] == 'hoist']
                    assert width == 64 and hoist_outputs == [7]
                assert cert['coefficients_checked'] == 98304 and cert['slots_checked'] == 16384
            hashes.append(manifest['source_sha256'])
            samples.append(dict(case=name, batch=batch, seed=seed, path=path, pisa=count,
                                contract=contract, logical_outputs_checked=cert['logical_outputs_checked'],
                                affine_origin_checked=affine,
                                coefficients_checked=cert['coefficients_checked'],
                                slots_checked=cert['slots_checked']))
        assert len(set(hashes)) == 1
    negatives = []
    for name in ('unified_cubic', 'unified_owner1', 'unified_fixedpoint', 'unified_multiple_inputs'):
        negatives.append(reject_source(out, name, name, CONTRACT))
    for name, reason in (('public_dot_secret_weights', 'not proven public constants'),
                         ('public_dot_rectangular', 'one 1-by-n public row')):
        negatives.append(reject_source(out, name, name, PUBLIC_DOT_CONTRACT, reason=reason))
    negatives.append(reject_source(out, 'public-dot-batch2', 'public_dot4', PUBLIC_DOT_CONTRACT,
                                   batch=2, reason='public dot requires batch=1'))
    negatives.append(reject_source(out, 'public-dot-vector-contract', 'public_dot4', CONTRACT,
                                   reason='square public matrix times vector only'))
    for name, reason in (('public_score_secret_bias', 'unsupported opcode: inputmixed'),
                         ('public_score_computed_bias', 'public bias requires one direct scalar ldi'),
                         ('public_score_two_biases', 'public bias requires one addition after the dot product')):
        negatives.append(reject_source(out, name, name, PUBLIC_DOT_CONTRACT, reason=reason))
    for label, extra in (('implicit-domain', []), ('assertions-disabled', ['-O'])):
        target = out / label
        command = [sys.executable, *extra, str(ROOT / 'fhecc'),
                   str(ROOT / 'cases/matvec8.mpc'), '--out', str(target)]
        if extra:
            command += ['--contract', CONTRACT]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)
        (out / (label + '.log')).write_text(result.stdout + result.stderr)
        assert result.returncode != 0 and not target.exists()
        negatives.append(label)
    report = dict(status='PASS', verified_trials=len(samples), samples=samples,
                  negative_cases=negatives,
                  coefficients_checked=sum(x['coefficients_checked'] for x in samples),
                  slots_checked=sum(x['slots_checked'] for x in samples),
                  scope='fixed test-field source/native Modeler regression; no timing or hardware claim')
    (out / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
