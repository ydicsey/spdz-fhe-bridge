# Typed quadratic DAG and RELIN legalization (experimental)

## Scope and source provenance

The opt-in `quadratic-immediate` and `quadratic-lazy` modes add a restricted nonlinear DAG path to the same MP-SPDZ / Intel bridge. The importer consumes the actual native post-DCE graph, requires exact native/probe bytecode equality, one input, non-overlapping secret SSA vector registers, proven public square constant matrices, `vadds`, single-vector `muls`, and one final reveal. Logical width 2..16 must divide 8192. One canonical periodic ciphertext layout, BGV N=16384, t=65537, three active RNS, four key RNS, one symbolic test key, NTT/Montgomery and zero other orbit. No explicit profile on this path yet. Matrix/ADD fanout is allowed. The logical polynomial degree is at most two even after relinearization; cubic/higher-degree operations, secret matrices, unsupported opcodes, additional inputs/outputs and type mismatches fail closed. It is not a full neural-network compiler.

Source analysis: HEIR [`OptimizeRelinearizationAnalysis.cpp`](https://github.com/google/heir/blob/main/lib/Analysis/OptimizeRelinearizationAnalysis/OptimizeRelinearizationAnalysis.cpp), inspected Git blob `3f1e1d6343b4a6f8726bd8d058f8c476b3b1edbd`, `OptimizeRelinearizationAnalysis::solve`: distinguishes key-basis degree before/after RELIN, bounds degree at two (three components), supports equal-degree operand constraints, and requires degree-one inputs for selected ops. We independently implement immediate and constrained lazy legalization, not HEIR's complete ILP. The pinned Intel native `kerngen/pisa_generators/{basic,relin}.py` implements CT-CT convolution and CRT digit-decompose/key-multiply/mod-P/ADD. Native Mapper inserts a COPY per repeated input polynomial; the cost model includes 12 extra instructions for a repeated two-component operand (e.g. `x*x`, `x+x`). No new opcode or SDK patch. Existing HEIR-inspired BSGS and HOIST are reused for public matvecs. No new OpenFHE noise algorithm imported; use the project's existing fixed ternary bound assumptions.

## Components, degree and legalization

Logical polynomial degree in the original input is distinct from the degree in the ciphertext secret key. A two-component CT has key basis (1,s); multiplying two such values creates three components (1,s,s^2), irrespective of the logical polynomial's degree. RELIN reduces components 3 -> 2 without changing logical degree. The emitted HE trace explicitly records the RELIN; `quadratic_ir.json` annotates source SSA nodes with physical bindings, logical degree and component counts. The certificate checks the bindings and metadata independently of the emitter.

- Immediate: RELIN after every CT-CT MUL.
- Lazy: keep three components through equal-component ADD; memoize a RELIN for any value needing two components. Mixed-component ADD, a public matvec/rotation and final output require two components. No padding of the shorter component vector because the existing native Cartesian ADD path is not qualified for mixed components.
- Neither strategy is a global optimal RELIN placement proof. A future P7 solver should enumerate/optimize per-SSA decision variables with fanout, phase legality and exact kernel costs, including duplicated operands and lifetime.

## Fixed test-context phase legality

Extend the prior phase bound by `B_mul = N * B_a * B_b` for CT-CT multiplication, from the negacyclic convolution triangle inequality, and `B_relin = B_in + SWITCH_BOUND` for the existing CRT-selector key-switch convention. For RELIN the target secret is the same ternary s; the evaluation key encrypts the s^2 term under s. ADD uses sum of bounds, CT-PT MUL uses the centered plaintext polynomial L1 norm, rotation/HOIST add the switch bound. All propagation uses Python integers; every output must remain <= floor(Q/2), including the three-component intermediate. The test secret and errors are bounded ternary polynomials as in the existing test fixtures. No modulus, error distribution, key convention or decryption assertion is changed. This sufficient bound is conservative and does not select security parameters, model bootstrapping or prove production BGV security. Failure to qualify is not a claim of actual decryption failure.

`quadratic4_unqualified.mpc` is the desired dense `B((Ax)^2)` topology. Both current strategies are rejected before native trace emission under this bound. This is an explicit blocker, not a skipped positive case. Next research: feasible layouts/linear maps before multiplication, stronger *sound* bounds or independently justified modulus/level planning with security review. Do not relax the check to pass the example.

## Exact bounded-degree certificate

Basis-only testing misses squares and cross terms. For width n, check `0`, every `e_i`, `2 e_i`, and `e_i+e_j` (i<j), a total of `(n+1)(n+2)/2` evaluations. Over odd prime t these uniquely determine every coefficient of a polynomial of total degree <=2: constant from 0, square coefficient from `(f(2e_i)-2f(e_i)+f(0))/2`, linear from `f(e_i)-f(0)-square`, mixed coefficient from `f(e_i+e_j)-f(e_i)-f(e_j)+f(0)`. This is complete equality on the declared logical subspace only after structural degree/type checks. The original imported graph is evaluated independently at each typed boundary; the certificate interprets actual emitted CSV operations and validates components, keys/context, rotation exponents, canonical masks, SSA, exact sink and cost. Native verifier rereads original graph and certificate artifact, uses an independent ring/key-switch oracle and checks every output coefficient and all 16384 decrypted slots including the zero other orbit. It also rejects altered certificates, masks, extra sinks, mixed components and cubic graphs in tests. No intermediate cleartext conversion.

## Evidence and reproduction

`quadratic4.mpc`: `h=x+x; z=x*x+h*h; y=Bz`. This deliberately exercises two three-component products, deferred RELIN and dense public matvec. Algebraically reducible to `5*x*x` before B, so it is a **legalization milestone**, not a representative complex-network 100x result. `quadratic4_mixed.mpc`: `y=B(x*(x+x)+x)` forces relinearization before a mixed-degree ADD and uses distinct CT operands. The dense presquare negative case stays in the suite.

```bash
python -m pytest -q tests
python tools/compile_mpc.py cases/quadratic4.mpc \
  --mp-root .deps/mp_spdz --sdk .deps/intel_sdk/p-isa_tools \
  --mapper build/release/bin/program_mapper --out results/quad-demo --mode quadratic-lazy
python scripts/run_quadratic.py --out results/quadratic --warmups 1 --repeats 3
```

Local Debug runs: immediate 2480 P-ISA, 2 RELIN; lazy 1962 P-ISA, 1 RELIN; mixed lazy 1908 P-ISA. Three native runs passed (294912 coefficient checks, 49152 slot checks). The cost difference is 518 (one 524-instruction RELIN removed, 6 more ADD instructions); repeated-operand copies appear in both plans. Local single-seed timings are diagnostic, not release benchmarks. The new hosted workflow runs paired immediate/lazy with one warmup/three measured repetitions, a second seed, mixed case two seeds, and both dense-presquare rejection checks. P0 matched scalar and full end-to-end complex workload comparisons remain open. See `evidence/v3-quadratic-local.json`.
