#!/usr/bin/env bash
# Usage: ./reproduce.sh MP-SPDZ-root rotation-v1-patched-p-isa_tools configured-build-dir
# To prepare a clean SDK: first apply patches/rotation_v1.patch from p-isa_tools; configure the offline build as in prior release.
set -euo pipefail
D=$(cd "$(dirname "$0")" && pwd); M=$(realpath "$1"); S=$(realpath "$2"); C=$(realpath "$3"); B="$C/bin"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 PYTHONHASHSEED=0
unset PYTHONOPTIMIZE
(cd "$S"; if patch --dry-run --batch --forward -p1 < "$D/patches/hoist_v2.patch" >/dev/null; then patch --batch --forward -p1 < "$D/patches/hoist_v2.patch"; else patch --dry-run --batch -R -p1 < "$D/patches/hoist_v2.patch" >/dev/null; fi)
cmake --build "$C" --target program_mapper functional_modeler -j2 > "$D/results/build.log" 2>&1
(cd "$S/kerngen"; python -m pytest -q tests > "$D/results/kerngen_regression.log" 2>&1)
for f in "$D"/cases/*.mpc; do
 name=$(basename "$f" .mpc); cp "$f" "$M/Programs/Source/bridge_v2_$name.mpc"
 (cd "$M"; python compile.py -D -a "$D/results/${name}_native" "bridge_v2_$name" > "$D/results/${name}_native.log" 2>&1; sha256sum Programs/Bytecode/bridge_v2_$name-0.bc > "$D/results/${name}.sha"; python "$D/tools/mp_probe.py" "$D/results/${name}_graph.json" -D -a "$D/results/${name}_probe" "bridge_v2_$name" > "$D/results/${name}_probe.log" 2>&1; sha256sum -c "$D/results/${name}.sha"; cp Programs/Bytecode/bridge_v2_$name-0.bc Programs/Schedules/bridge_v2_$name.sch "$D/results/")
done
find "$D/results" -type d -name kernel_cache -prune -exec rm -rf {} +
python "$D/tools/compiler.py" matvec8 matvec16 sparse8 chain8
for case in matvec8_naive:1200 matvec8_bsgs:1200 matvec8_joint:1200 matvec8_joint:1204 matvec16_naive:1203 matvec16_bsgs:1203 matvec16_joint:1203 sparse8_naive:1201 sparse8_bsgs:1201 sparse8_joint:1201 chain8_naive:1202 chain8_bsgs:1202 chain8_joint:1202; do
 # A cache-on/off comparison is performed separately in test_extra.py.
 python -u "$D/tools/verify.py" "$B" "$S" "$case"
done
python "$D/tools/test_extra.py" "$B" "$S" basic
python "$D/tools/test_extra.py" "$B" "$S" mixed
(cd "$D/results/arithmetic_regression"; "$B/program_mapper" --kernlib CSV trace.csv "$S/kerngen/kerngen.py" > mapper.log 2>&1; sha256sum -c hashes.txt > regression.log)
python "$D/tools/summarize.py"
