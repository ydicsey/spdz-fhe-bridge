#!/usr/bin/env python3
"""Prepare pinned upstream sources; no third-party checkout is committed."""
import argparse, hashlib, json, shutil, subprocess, tarfile, tempfile, urllib.request, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
LOCK=json.loads((ROOT/'upstreams.lock.json').read_text())
PATCHES=('rotation_v1.patch','hoist_v2.patch','build_snap.patch')
def run(*args, cwd=None): subprocess.run([str(a) for a in args], cwd=cwd, check=True)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def check(p,expected):
    if sha(p)!=expected: raise RuntimeError(f'SHA256 mismatch: {p}')
def unpack_zip(path,dest):
    with tempfile.TemporaryDirectory(dir=dest.parent) as t:
        t=Path(t)
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if not (t/n).resolve().is_relative_to(t): raise ValueError('unsafe ZIP path')
            z.extractall(t)
        roots=list(t.iterdir())
        if len(roots)!=1 or not roots[0].is_dir(): raise ValueError('unexpected archive root')
        shutil.move(roots[0],dest)
def get_repo(key,dest,offline):
    spec=LOCK[key]
    if offline:
        p=offline/spec['offline_file'];check(p,spec['offline_sha256']);unpack_zip(p,dest)
    else:
        dest.mkdir();run('git','init','-q',dest)
        run('git','-C',dest,'fetch','--depth=1',spec['repo'],spec['commit'])
        run('git','-C',dest,'checkout','--detach','FETCH_HEAD')
        actual=subprocess.check_output(['git','-C',str(dest),'rev-parse','HEAD'],text=True).strip()
        if actual!=spec['commit']: raise RuntimeError(f'commit mismatch: {key}')
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--offline-dir',type=Path);args=p.parse_args()
    deps=ROOT/'.deps';deps.mkdir(exist_ok=True)
    if any(deps.iterdir()): raise SystemExit('.deps is not empty; use a fresh checkout or move .deps aside explicitly')
    offline=args.offline_dir.resolve() if args.offline_dir else None
    for k in ('mp_spdz','intel_sdk','snap'): get_repo(k,deps/k,offline)
    spec=LOCK['json'];archive=offline/spec['offline_file'] if offline else deps/'json.tar.xz'
    if not offline: urllib.request.urlretrieve(spec['url'],archive)
    check(archive,spec['offline_sha256'])
    with tarfile.open(archive) as t: t.extractall(deps,filter='data')
    check(ROOT/LOCK['argmap']['local_file'],LOCK['argmap']['sha256'])
    sdk=deps/'intel_sdk'/'p-isa_tools'
    for f in PATCHES: run('patch','--batch','--forward','-p1','-i',ROOT/'patches'/f,cwd=sdk)
    (sdk/'kerngen/kerngen.py').chmod(0o755)
    (deps/'ready.json').write_text(json.dumps({'lock_sha256':sha(ROOT/'upstreams.lock.json'),'patches':{f:sha(ROOT/'patches'/f) for f in PATCHES},'offline':bool(offline)},indent=2)+'\n')
    print('Pinned and patched dependencies prepared:',deps)
if __name__=='__main__':main()
