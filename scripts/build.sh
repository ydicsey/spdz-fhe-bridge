#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
[[ -f .deps/ready.json ]] || { echo 'Run scripts/bootstrap.py first' >&2; exit 1; }
python - <<'PY'
import hashlib,json,pathlib
m=json.loads(pathlib.Path('.deps/ready.json').read_text());h=lambda x:hashlib.sha256(pathlib.Path(x).read_bytes()).hexdigest()
if m['lock_sha256']!=h('upstreams.lock.json') or any(h('patches/'+f)!=s for f,s in m['patches'].items()):raise SystemExit('Upstream lock or patch changed; prepare a fresh .deps')
PY
mode=${1:-release}
case "$mode" in
 release) flags='-O2 -g0';;
 debug) flags='-O0 -g0';;
 *) echo 'Usage: scripts/build.sh [release|debug]' >&2; exit 1;;
esac
B="$ROOT/build/$mode"
mkdir -p "$B"
cmake -S "$ROOT/.deps/intel_sdk/p-isa_tools" -B "$B" \
 -DCMAKE_BUILD_TYPE=Release "-DCMAKE_CXX_FLAGS_RELEASE=$flags" \
 -DENABLE_DATA_FORMATS=OFF -DENABLE_KERNGEN=OFF -DENABLE_FUNCTIONAL_MODELER=ON -DENABLE_PROGRAM_MAPPER=ON \
 "-DFETCHCONTENT_SOURCE_DIR_JSON_FOR_MODERN_CPP=$ROOT/.deps/json" \
 "-DFETCHCONTENT_SOURCE_DIR_ARGMAP=$ROOT/third_party/argmap" \
 "-DFETCHCONTENT_SOURCE_DIR_SNAP=$ROOT/.deps/snap" \
 -DJSON_BuildTests=OFF 2>&1 | tee "$B/configure.log"
cmake --build "$B" --target program_mapper functional_modeler -j "${BUILD_JOBS:-2}" 2>&1 | tee "$B/build.log"
[[ -x "$B/bin/program_mapper" && -x "$B/bin/functional_modeler" ]]
