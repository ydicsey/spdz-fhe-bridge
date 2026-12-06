#!/usr/bin/env python3
"""Run the v4.2 public score acceptance on a prepared pinned CPU environment."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from unified_driver import PUBLIC_DOT_CONTRACT, provenance, run, sha, write_json


SCORE_CASES = {
    4: 'public_score4_contrast.mpc',
    16: 'public_score16.mpc',
    32: 'public_score32.mpc',
    64: 'public_score64.mpc',
}


def run_with_diagnostics(command, log):
    try:
        run(command, ROOT, log)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        print(log.read_text()[-4000:], file=sys.stderr)
        raise


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
        raise SystemExit('assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--build', choices=('release', 'debug'), default='release')
    parser.add_argument('--width', type=int, choices=SCORE_CASES, default=16,
                        help='feature count for the matched synthetic contrast score')
    parser.add_argument('--compare-key-reuse', action='store_true',
                        help='interleave fresh-key and reused-key CPU transactions')
    args = parser.parse_args()
    out = args.out.resolve()
    app = ROOT / 'cases' / SCORE_CASES[args.width]
    binary = ROOT / 'build' / args.build / 'bin'
    sdk = ROOT / '.deps/intel_sdk/p-isa_tools'
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    out.mkdir(parents=True, exist_ok=False)

    start = time.monotonic()
    run_with_diagnostics([sys.executable, ROOT / 'fhecc', app, '--contract', PUBLIC_DOT_CONTRACT,
                          '--build', args.build, '--out', out / 'fhecc'], out / 'fhecc.log')
    first_correct_seconds = time.monotonic() - start
    manifest = json.loads((out / 'fhecc/unified_manifest.json').read_text())
    assert manifest['status'] == 'PASS' and manifest['source_sha256'] == sha(app)
    source_lines = sum(bool(line.strip()) and not line.lstrip().startswith('#')
                       for line in app.read_text().splitlines())
    usability = dict(application_nonblank_noncomment_lines=source_lines,
                     compiler_invocations_after_setup=1, manual_fhe_strategy_choices=[],
                     explicit_inputs=['trusted .mpc source', 'numeric and scalar ABI contract', 'fresh output path'],
                     ready_sdk_to_first_verified_artifact_seconds=first_correct_seconds,
                     first_result_scope='fhecc wall time including frontend, planning, Mapper and mandatory native verification')
    cpuinfo = Path('/proc/cpuinfo')
    cpu = next((line.split(':', 1)[1].strip() for line in cpuinfo.read_text().splitlines()
                if line.startswith('model name')), platform.processor()) if cpuinfo.exists() else platform.processor()
    environment = dict(git_commit=commit, source_sha256=sha(app), build=args.build,
                       platform=platform.platform(), cpu=cpu, openmp_threads=2, openblas_threads=1,
                       runner_image=os.environ.get('ImageVersion'),
                       driver_provenance=manifest['provenance'])
    write_json(out / 'environment.json', environment)
    write_json(out / 'usability.json', usability)
    compare = [sys.executable, ROOT / 'tools/verify_score_online.py', binary, sdk, out]
    if args.compare_key_reuse:
        compare.append('--compare-key-reuse')
    run_with_diagnostics(compare, out / 'online.log')
    report = json.loads((out / 'comparison.json').read_text())
    assert report['status'] == 'PASS' and report['verified_trials'] == 8
    assert report['logical_width'] == args.width
    assert report['coefficients_checked'] == 8 * 98304 and report['slots_checked'] == 8 * 16384
    if args.compare_key_reuse:
        reused = report['key_reuse']
        assert reused['verified_trials'] == 8 and reused['distinct_encryption_masks'] == 4 * (args.width + 1)
        assert reused['coefficients_checked'] == 8 * 98304 and reused['slots_checked'] == 8 * 16384
    assert provenance(args.build) == manifest['provenance'], 'native environment changed during the comparison'
    assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip() == commit
    assert sha(app) == manifest['source_sha256']
    report.update(workload=app.name, git_commit=commit, source_sha256=sha(app),
                  baseline='matched linear P0 strategy using one ciphertext per feature',
                  selected_path=manifest['selected_path'], usability=usability)
    write_json(out / 'summary.json', report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
