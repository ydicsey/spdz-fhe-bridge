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
from unified_driver import CONTRACT
from compile_mpc import sha

CASES = [
    ('matvec8', 1, 'linear-global', 2414),
    ('chain8', 1, 'linear-global', 2414),
    ('quadratic4', 1, 'quadratic-lazy', 1962),
    ('quadratic4', 2, 'p6-prefix', 2630),
    ('quadratic4_unqualified', 128, 'feature-global', 2912),
    ('quadratic4_branches', 64, 'feature-global', 4136),
]


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
        raise SystemExit('assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    samples = []
    for name, batch, path, count in CASES:
        hashes = []
        for seed in (3101, 3102):
            target = out / (name + '-' + str(batch) + '-' + str(seed))
            command = [sys.executable, ROOT / 'fhecc', ROOT / 'cases' / (name + '.mpc'),
                       '--out', target, '--contract', CONTRACT, '--batch', str(batch),
                       '--seed', str(seed)]
            with (out / (target.name + '.log')).open('w') as log:
                subprocess.run(list(map(str, command)), cwd=ROOT, stdout=log,
                               stderr=subprocess.STDOUT, check=True, timeout=1800)
            manifest = json.loads((target / 'unified_manifest.json').read_text())
            cert = json.loads((target / 'correctness_certificate.json').read_text())
            assert manifest['status'] == cert['status'] == 'PASS'
            assert manifest['selected_path'] == path and manifest['pisa'] == count
            assert manifest['abi']['frontend_options'] == ['-P', '65537', '-F', '15']
            assert manifest['abi']['batch'] == batch
            assert manifest['certificate_sha256'] == sha(target / 'correctness_certificate.json')
            assert all(sha(target / f) == h for f, h in cert['files'].items())
            assert cert['logical_outputs_checked'] == batch * manifest['abi']['width']
            hashes.append(manifest['source_sha256'])
            samples.append(dict(case=name, batch=batch, seed=seed, path=path, pisa=count,
                                coefficients_checked=cert['coefficients_checked'],
                                slots_checked=cert['slots_checked']))
        assert len(set(hashes)) == 1
    negatives = []
    for name in ('unified_cubic', 'unified_owner1', 'unified_fixedpoint', 'unified_multiple_inputs'):
        target = out / ('rejected-' + name)
        before = set(out.glob('.fhecc-*'))
        result = subprocess.run([sys.executable, str(ROOT / 'fhecc'),
                                 str(ROOT / 'cases' / (name + '.mpc')), '--out', str(target),
                                 '--contract', CONTRACT], cwd=ROOT, capture_output=True,
                                text=True, timeout=180)
        (out / (name + '.log')).write_text(result.stdout + result.stderr)
        assert result.returncode != 0 and not target.exists()
        for diagnostic in set(out.glob('.fhecc-*')) - before:
            assert not list(diagnostic.rglob('trace.csv'))
            assert not list(diagnostic.rglob('correctness_certificate.json'))
        negatives.append(name)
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
