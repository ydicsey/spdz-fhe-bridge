# v4 Unified Driver prototype

The first driver selects existing qualified paths automatically. It does not
replace the research CLIs or introduce a new IR, opcode, parameter planner or
production runtime. Prepare the pinned dependencies/native build once using
the repository setup instructions, then run:

```bash
./fhecc cases/chain8.mpc --contract bgv-test-65537-logical-v1 --out results/unified-NEW
./fhecc cases/quadratic4_unqualified.mpc --contract bgv-test-65537-logical-v1 --batch 128 --out results/dense-NEW
./fhecc cases/public_dot4.mpc --contract bgv-test-65537-public-dot-v1 --out results/dot-NEW
./fhecc cases/public_score4.mpc --contract bgv-test-65537-public-dot-v1 --out results/score-NEW
```

`python fhecc ...` is equivalent. The native SDK/backend path is qualified on
Linux. `--build debug` selects the prepared Debug tools; default is Release.
Only trusted `.mpc` generators may be compiled: MP-SPDZ executes Python.

## Numeric and ownership contract

`--contract` is mandatory. Both contracts use exact polynomial arithmetic in
**Z/65537Z**, a single party-0 logical secret input vector, one synthetic test
key, and the declared final reveal. They do not promise signed
integer, fixed-point, truncation, comparison or default MP-SPDZ field semantics.
No implicit reinterpretation of an unspecified numeric domain is accepted.

Both uninstrumented and post-DCE probe compilations explicitly use native
`-P 65537 -F 15`. The selected research CLI uses the same options through its
optional `--frontend-prime 65537`; its previous default remains unchanged.
The actual schedule must declare `p:65537`, and each native/probe bytecode
pair must be identical. `-F 15` configures the native frontend for this prime;
it is not a new signed 15-bit application ABI. Source-based references:
MP-SPDZ pinned `f5f0cd2433c61d464666cbae19da16ac197d7a75`,
`Compiler/compilerLib.py` (`-P`/`-F` options), `Compiler/program.py`
(`Program.__init__` prime/bit-length checks and schedule serialization).

The existing BGV test context remains N=16384, t=65537, 3 active and 4 key
RNS limbs, NTT/Montgomery representation, two-component endpoints and factor 1.
Validate the exact approved moduli (786432001, 787808257, 788463617, 790364161),
roots (7, 5, 3, 14), Montgomery radix 2^32 and importer/context agreement;
an altered local context is rejected before compilation or output publication.
Noise certificates assume the existing synthetic ternary secret/error model.
No production security, physical hardware or multi-party protocol claim.

## Logical and physical I/O ABI

The caller declares fresh logical vectors and independent-example count.
Initial encryption packing and final decoding belong to the client boundary;
the emitted manifest states the selected physical encoding. The driver does
not accept pre-encrypted inputs with an unspecified or different packing.
There is no free host repacking between encrypted graph operations.

| Family | Initial/final physical contract | Qualified domain |
| --- | --- | --- |
| Linear | Repeated vector in the pow(5,i) orbit, other orbit zero | Existing public square-matrix chain, widths dividing 8192 in 2..64; batch=1 |
| Public dot / affine score | Same input packing, one scalar repeated at lane 0 in each output period, all other output slots zero | Single fixed-width public-row dot product with optional public literal bias and final scalar reveal, widths dividing 8192 in 2..64; batch=1 |
| Quadratic canonical | Same canonical periodic vector | Existing degree-at-most-two DAG, widths dividing the orbit in 2..16; batch=1 |
| Feature-major | One ciphertext per feature, independent examples in natural slots, zero padding | Existing qualified quadratic graph, batch 1..16384; bounded RELIN placement family |
| P6 | Declared shared-orbit P/F endpoints and actual encrypted internal conversions | Existing width/period constraints (n*batch <=128), prefix budget 4096 and original phase/type/key gates |

P6's anchor-separated F encoding is not the natural-slot feature-major ABI.
The driver chooses one complete path with one explicit initial/final packing;
it does not compose standalone natural-slot conversion or terminal Mod into
an arbitrary nonlinear DAG. Exact maps/bindings remain in `plan.json`.

### Public dot product (v4.1)

Use `bgv-test-65537-public-dot-v1` for a single `sint.dot_product(weights, x)`
where `weights` is a compile-time constant `sint` vector and `x` is the single
party-0 input vector. Reveal and print the resulting scalar. Pinned MP-SPDZ
`Compiler/types.py::_secret.dot_product` emits `MATMULS` with dimensions
`(1, n, 1)` for these vector operands. The importer checks one post-DCE
block, the input and public constant dependencies, a fresh scalar register,
and the dependent checked `asm_open` / `print_reg_plain` sink.

The logical result is one residue `sum(weights[i] * x[i]) mod 65537`.
`abi.width` and the physical period remain the input width `n`.
`abi.output_width` is 1, with `output_period_lanes: [0]`. In the physical
output, the scalar occupies indices `(5^j mod (2*N) - 1) / 2` for orbit
positions `j` divisible by `n`. The rest of both output orbits are zero.
This contract requires batch 1, public weights, and a direct reduction of the
original input to one output. Use `bgv-test-65537-logical-v1` for vector paths.

### One public bias (v4.2)

The scalar contract also accepts `sint.dot_product(weights, x) + bias` with
one compile-time scalar bias. MP-SPDZ emits scalar `addsi` for a Python
integer, or scalar `addm` fed directly by a scalar `ldi` for a
`cint(literal)`. The importer proves the dot producer, direct literal
definition when present, fresh result, and final reveal of the score.
Additional bias operations, secret biases and clear-register computations
outside the direct literal form are rejected.

The score is `(sum(weights[i] * x[i]) + bias) mod 65537` with the same input,
scalar lane and zero padding. Pack the public bias as `[bias, 0, ..., 0]` in
the output period. The pinned Intel mixed `ADD` adds its centered plaintext
lift to ciphertext component `c0` and copies `c1` under the factor-1 BGV
context. Each of three active limbs and two units emits an ADD and a COPY,
for 12 P-ISA instructions. The sufficient coefficient-phase bound increases
by the maximum absolute coefficient of that centered lift.

For affine scores the certificate checks the origin in addition to all input
basis vectors. The origin detects a wrong constant even when every basis
vector agrees. Each witness checks the scalar and all period padding.
Native verification compares the actual mixed ADD coefficients and all slots
against the original row and bias. See ADR-023.

## Automatic decisions and qualification

For a supported linear source, consider global fusion, joint BSGS/HOIST,
ordinary BSGS and naive controls; qualify the **actual** emitted linear phase
bound as well as the existing basis certificate. For quadratic sources,
consider canonical lazy/immediate (one example), feature-major global/immediate,
and bounded P6 prefix search. Record rejected candidates and their diagnostics.
Choose minimum whole-program P-ISA among generated qualified candidates, with
a deterministic tie order. This is not a runtime or unrestricted global optimum.
P6 search completeness/optimality is reported exactly as by its existing solver.

The scalar path keeps the original unpadded public row in the logical plan.
For emission only, place it in the first row of a square matrix with other
rows zero and compare joint BSGS/HOIST, BSGS and naive. The basis certificate
evaluates the original row and checks every padding lane. Independent native
verification reimports the scalar source, verifies every coefficient and
decrypts all slots against the one logical value and its zero padding.
The research compiler exposes this as `--public-dot --frontend-prime 65537`.

Every candidate also checks 16 input ciphertexts, 16 output ciphertexts,
64 evaluation keys and 256 peak live ciphertext components. The component
metric reuses the HE-row lifetime analysis without rescheduling; it is not
physical SPAD/HBM allocation. Normal and inverse-target hoist keys are distinct.
Source-order scheduling and the native decomposition backend remain defaults.
The research lifetime/diagonal opt-ins are not silently enabled by this driver.

The frontend is captured for preflight planning, then the selected existing CLI
repeats its native/probe pair. The selected plan must reproduce the preflight
plan exactly. Sharing this capture in a future implementation can reduce compile
work; this version makes no compile-time or developer-productivity speed claim.

## Publication and independent verification

Require a fresh output path. Freeze source bytes, validate the bootstrap lock,
patches and dependency versions, and record bridge source/native binary hashes.
After mapping, check source/bytecode/plan/field/cost and exact artifact hashes.
Run the selected existing independent verifier with native Modeler, every output
coefficient, every slot (including padding), exact sinks and logical coverage.
Recheck artifacts and provenance afterward. Publish only after all gates pass.

Output includes ordinary backend artifacts and research-compatible `manifest.json`,
plus `unified_manifest.json`, `decision.json`, `correctness_certificate.json`,
the frontend capture and verification logs. The certificate binds actual artifact
hashes, qualification, seed and checked counts; it is a reproducible validation
record, not a signed attestation or cryptographic security proof.

Rejected programs and backend/verifier failures produce no published output or
success certificate. Preserve the generated `.fhecc-*` diagnostics directory;
inspect its `failure.log` and native logs. Existing outputs are never reused.
Assertions must remain enabled. No key/private input is committed to Git.

## Regression scope

```bash
python -m pytest -q tests
python scripts/run_unified.py --out results/unified-regression-NEW
```

The native harness runs ten source/batch variants with two seeds each:
matvec8, fused chain8, canonical quadratic4, P6 quadratic4 batch2, dense128 and
branches64, dense dot4 and sparse dot8 with modular boundary weights, dense
score4 with a negative immediate, and an eight-lane all-zero row with a
nonzero literal bias.
It checks actual paths, P-ISA, field schedule, bytecode identity,
artifact binding and independent coefficient/all-slot coverage. Negative cases
include cubic degree, another owner, fixed point/multiple blocks, multiple inputs,
missing contract and disabled assertions. Unit tests also reject all-unqualified
plans, resource excess, bad batch, altered field/bytecode/plan/trace/hash coverage,
existing output and failed independent verification before publication.
The scalar cases check one logical output and every physical slot. Negative
cases cover secret weights, a multi-row result, batch 2 and the vector
contract. Unit tests corrupt an otherwise unused output lane and check that
the basis certificate rejects it.
The affine cases also check the origin and exercise two source forms for a
public literal. Secret, computed-clear and repeated bias additions fail
before publishing an artifact.
Hosted status and exact SHAs are recorded in the PR checks; historical evidence
is not treated as a new PASS. This extends the [coverage map](frontend-coverage.md),
not general VM coverage or physical end-to-end acceptance.
