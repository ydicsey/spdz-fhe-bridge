# AGENTS.md — SPDZ-FHE Bridge

## Mission

Build a high-level, correctness-first FHE optimizing compiler by adapting MP-SPDZ compilation infrastructure to the Intel Fully Homomorphic Encryption Software Model.

The primary goal is to reduce FHE application development complexity: developers should express secure computations using MP-SPDZ's high-level programming model without needing extensive knowledge of ciphertext representation, packing, rotation, key switching, relinearization, modulus management or low-level P-ISA programming.

Systematically investigate the pinned MP-SPDZ compilation flow, VM instruction set, intermediate representations, type system and optimization passes against the pinned Intel SDK source. Reuse or adapt existing infrastructure wherever semantically appropriate; do not assume MPC instructions or protocols have direct FHE equivalents. Preserve declared source semantics, ownership and execution boundaries; reject unsupported or unqualified programs.

Automatically legalize, optimize, verify and lower supported applications through the native Intel backend. Progressively expand frontend coverage and automate FHE-specific decisions. Target ≥100× measured runtime versus the first scalar-immediate P0 prototype on matched workloads; keep packed and BSGS controls. Evaluate programmability, correctness, performance, frontend coverage and reproducibility. Do not manufacture results or multiply speedups from different workloads. Correctness is a hard gate; preserve minimal upstream patches and reproducible evidence.

## Programmability priorities

- Make the ordinary application source independent of packing, layout, rotation, RELIN and kernel-selection strategy wherever possible. Keep expert controls for reproducible research, not mandatory application knowledge.
- Maintain the [frontend coverage map](docs/frontend-coverage.md) from actual pinned source, including VM/instruction-set adaptation alternatives and negative cases.
- Prioritize a unified compiler driver, general supported arithmetic/arrays/static loops, explicit numeric and I/O contracts, and actionable diagnostics; then progressively qualify fixed-point, level/noise/security planning and runtime integration.
- Measure [developer experience](docs/benchmarking.md#programmability-acceptance-proposed) alongside execution performance. Do not claim usability improvement from instruction counts alone.
- Preserve all existing correctness and merge gates. See [architecture](docs/architecture.md) and [programmability decision](docs/decisions.md#adr-programmability).

## Ownership / source boundaries

- `upstreams.lock.json` is the source of truth. `.deps/` is disposable and ignored. Do not edit the upstream ZIPs or commit a full copied SDK/MP-SPDZ tree. Represent any necessary upstream change as a small reviewed patch and update tests/provenance. Apply `rotation_v1.patch` → `hoist_v2.patch` → `build_snap.patch`. `assembler_iterator.patch` is experimental and is not auto-applied.
- Reuse MP-SPDZ native symbolic execution, type selection, graph, scope and DCE. Capture post-DCE before MPC merging. Confirm uninstrumented and instrumented bytecode equality. Do not interpret MPC round count as FHE cost. Do not reinterpret shares or MPC OPEN as FHE decryption without a defined ownership contract.
- Reuse Intel Mapper, namespace, cache, polynomial expansion, NTT/INTT, key switching and native scheduling. No new P-ISA opcode unless the user explicitly approves a hardware extension. Prefer high-level kernels and existing primitives.
- HEIR/Fhelipe/OpenFHE are algorithm references, not automatically imported libraries. Consult actual source and pin commit/blob and function. Do not copy GPL Fhelipe source into new bridge code. Preserve copyright notices and license obligations. Do not silently change the license or publish a release.

## Where to work

`tools/compiler.py`: restricted graph parser, cost search, emitted-trace interpreter/certificate. `tools/compile_mpc.py`: CLI. `tools/mp_probe.py`: instrumentation. `tools/verify.py`, `check.py`, `validate.py`, `test_native.py`, `check_rotate.py`, `hoisted_rotation.py`: independent and native correctness harness. `tools/generate_p0_traces.py`, `vector_validation.py`, `verify_p0.py`: frozen P0 workload path. `scripts/run_suite.py`: v2 native suite, benchmark. `benchmarks/run_p0.py`: P0 comparison. `tests/`: fast regression fixtures. `evidence/`: historical observations, not a source for new PASS claims.

## Correctness contract (v2)

Fixed BGV-style test context N=16384, t=65537, 3 active RNS, 4 key RNS, 2-component CT, NTT/Montgomery, one test secret key; repeat logical vector in <5> orbit, zero other orbit. Supported CLI: one input, public constant square matvec chain, final reveal, widths dividing 8192 from 2 to 64. Any broadened context needs explicit legalizer changes and tests. Verify secret/public ownership, dimensions, slots/padding, level, components, representation, key basis, output policy and SSA; reject unsupported shapes or graph edges. Never weaken a verifier to obtain a speedup.

Normal rotation key convention σ_g(s)→s; hoisted key s→σ_(g^-1)(s). Distinct key namespaces even when g matches. Share decomposition only for the same source SSA, compatible context and representation; don't group dependent giant steps. Reject duplicate/invalid Galois elements, invalid arity and aliasing. Cache identity includes ordered Galois list, input/output shapes and context; cache on/off must agree. Do not assume all cache collisions have been eliminated.

For each new transformation: document algebra and preconditions; certify the **emitted** HE trace against original logical semantics; test nontrivial random/basis and boundary inputs, sparse/zero, wrong shapes/keys/diagonal/alias; execute native Mapper and Modeler with validation enabled; compare every output coefficient with independent reference and decrypt every slot including padding. Verify output sink set exactly. Track test failure separately from compile failure. For nonlinear extensions, basis tests alone are insufficient. Test fixtures use deterministic, test-only keys; never use real keys or private inputs.

## Local commands / Definition of Done

```bash
python -m pytest -q tests
python scripts/bootstrap.py              # once on clean workspace
scripts/build.sh release
python scripts/run_suite.py --suite smoke --out results/smoke-NEW
./reproduce.sh results/full-NEW
python scripts/run_suite.py --suite benchmark --out results/bench-NEW --repeats 3 --warmups 1
python benchmarks/run_p0.py --out results/p0-NEW --repeats 3 --warmups 1
```

Never run with `-O` or `PYTHONOPTIMIZE`. New output directory per run. Only trusted `.mpc` source: compiler executes Python. Record upstream commits, patch hashes, actual C++ flags, Python/dependencies, host/threads, seed, workload, plan, P-ISA count and raw measured times. Run assertions and negative tests. If unable to run a step, mark NOT_RUN and explain. Keep native logs on failures. Do not infer hardware correctness from Modeler, assembler output, or return code alone. HBM failure is currently an open issue.

## Performance protocol

Primary baseline P0 = original scalar CT + immediate RELIN strategy; for any new workload implement a matched correct scalar version. Secondary controls = packed immediate, naive diagonal, BSGS without hoisting. Compare only same workload/input semantics/context/precision/build flags/threads on same machine. Warm up, interleave strategy order, measure ≥3 samples, report median and spread; distinguish static P-ISA, predicted cycles, Modeler execution, subprocess wall, compile time, client time and actual hardware time. Report memory, keys, transfers where available. No timing threshold on shared GitHub CI; gate correctness and deterministic instruction regressions. ≥100× full end-to-end remains unverified until measured with all agreed costs included. A benchmark must stop on a failed correctness check.

## Git / publication rules

Use branches and PRs; run CI before merge. Keep generated `results/`, `.deps/`, binaries, caches, test fixtures containing key material and credentials out of Git. Do not upload real ciphertexts or private data; only synthetic fixtures, public trace metadata and sanitized logs. Workflow tokens read-only; no `pull_request_target` executing untrusted code; no self-hosted runner for public untrusted PRs. Never publish a release, modify license, create a tag, push to main or change repo visibility without owner authorization. Owner approved Apache-2.0 for independently developed Bridge code on 2026-12-02 (ADR-012). Any later licensing change requires explicit owner authorization. Preserve the applicable terms of third-party material; do not claim ownership or invent contributor/copyright information. `LICENSES/` and THIRD_PARTY_NOTICES remain intact. CD prepares source-only release candidates on user-created tags. Current repo is independent research, not affiliated with Intel or MP-SPDZ.

## Next research priority

Fix/reproduce HBM linker and Galois metadata; global layout/graph optimization including public matrix fusion; general fanout hoisting; level/noise and memory-aware cost model; representative matched 100× benchmarks. Do not change scope or mark unsupported operations as passing to make progress appear larger.

## Commit and pull request conventions

- Use a focused branch per change. Make small, coherent, reviewable commits; avoid mixing unrelated formatting, generated artifacts, and behavior changes.
- Write clear English imperative subjects (for example, `fix(kerngen): propagate Galois elements`). Use the body to explain why, relevant preconditions, tests actually run, and remaining limitations. Reference real issues or PRs when applicable; do not invent references.
- Check the staged diff, upstream licensing and attribution, and secret/artifact exclusions before committing. Keep authorship accurate; do not fabricate `Signed-off-by`, co-author trailers, or test results. Add a DCO sign-off only when required and authorized.
- Open a PR with scope, verification evidence, and known limitations. Request review; do not self-approve, bypass failing checks, force-push, rewrite shared history, or merge without maintainer authorization. Prefer a follow-up commit for review fixes.

## Typed semantic layout extension (v3)

The opt-in `--layout-profile` path accepts only the existing verified public-constant linear chain. `tools/semantic_ir.py` declares a fixed-context two-component ciphertext type and injective logical-to-periodic-slot layouts. Keep the period fixed within a program, unused period slots and the other orbit zero. Never assume that an encrypted value can be repacked by the host. Lower conversions using native rotation/HOIST and public masks; compare direct translation masks against BSGS. Preserve original source semantics, typed boundary basis certificates, exact final sink, full native coefficient/all-slot checks. See `docs/semantic-layout.md`. Run `python scripts/run_layout.py --suite core --out results/layout-core-NEW --seeds 2` and the separate stress suite. General DAG, nonlinear CT-CT operations, cross-period/multi-ciphertext layout conversion, automatic layout search and level/noise qualification are not supported by this path yet. Do not enable them without explicit legalization and negative tests.

## Living architecture, decisions and phase-bound legalization

Read `docs/architecture.md` and `docs/decisions.md` before changing the compiler. Update both in the same PR when architecture, pass contracts, legality, cost model or verification change. Record alternatives, failed experiments, actual test evidence, implementation status and limitations. The eight passes are architectural boundaries, not all implemented passes.

Typed layout lowering must qualify the fixed ternary test-context coefficient-phase bound in `tools/noise.py`; never treat a successful Modeler coefficient comparison as a decryption proof. A default explicit profile remains a hard materialization contract. Only `--allow-absorb-conversions` permits eliminating internal layout materialization if unqualified, preserving endpoint layouts and original logical stages. Certify and bound-check the alternative, or reject. This is not a general noise/security proof or CT-CT legalization. Keep original stress seed 1401 and exact-lift diagnostics; do not weaken checks or change moduli to hide failure.

CI success is necessary, not sufficient for merging. Owner requested repair before merging and allows assistance with qualified merges. Follow ADR-008: current head/merge candidate, all relevant checks including stress, code and license review, no known blocking correctness defects, no self-approval or bypass, preserve stacked ancestry. The initial Apache-2.0 adoption is approved; future licensing changes and publishing still require explicit owner approval. Do not auto-merge a green smoke run or a stale SHA.

## Restricted quadratic DAG extension (ADR-009)

`tools/quadratic_ir.py` is a separate opt-in path (`--mode quadratic-immediate` or `quadratic-lazy`) for one-input, fixed canonical periodic, degree-at-most-two SSA, widths 2..16. Do not conflate logical degree and component count; RELIN reduces 3 -> 2 components, not logical degree. Require equal-component ADD, two-component matvec/rotation/output and complete quadratic witnesses, not just basis vectors. Include native duplicate-operand COPY costs. Bound CT-CT multiplication by N*B_a*B_b and RELIN by B+SWITCH_BOUND only under the existing fixed ternary test context. Re-read original graph, verify native coefficients and every slot. The dense presquare network is an explicit negative regression; reject unqualified plans before native trace emission. Run `python scripts/run_quadratic.py --out results/quadratic-NEW --warmups 1 --repeats 3`. Do not call the current immediate/lazy policies globally optimal; global placement, nonlinear layout propagation, higher degree, security parameter/level selection and complex matched P0 benchmarking remain open. Keep architecture and ADR-009 current.

## Feature-major nonlinear batching (ADR-010)

`tools/batch_ir.py`, `compile_batch.py`, and `verify_batch.py` are a separate opt-in independent-example batch path. Reuse the native quadratic source graph; one feature ciphertext per tile, natural slots are independent examples, zero unused slots. Public weights are centered constant ring polynomials, so phase multiplication bound is |w| times input bound. Allow only qualified 2/3-component CT-PT operations and equal-component ADD; require two components at CT-CT multiplication and reveal. Enumerate at most 10 source-vector placement decisions, certify actual trace, exact sinks and sample coverage; no client-side evaluation or free inter-layer repacking. Preserve canonical dense-presquare rejection. Match scalar/immediate/global whole-program comparisons and retain coefficient/all-slot verification. Use the byte-identical `p0_fixture.py` shared with PR #7. Run `python scripts/run_batch.py --case dense --out results/dense-NEW --warmups 1 --repeats 3` and branches separately. See `docs/feature-batch.md` and ADR-010. Do not equate throughput with single-sample latency or claim general cross-family layout optimization, security or end-to-end acceptance. Update architecture/decisions when adding these capabilities.

## P6 bounded global layout search (ADR-011)

`layout_search.py` / `compile_layout_search.py` / `verify_layout_search.py` use the verified quadratic graph and shared periodic orbit P/F families (period n*batch <=128, 8 source SSA values, 13 full joint layout/placement bits). F anchor-separated layout is not the natural-slot ABI. Every cross-family conversion must lower to ciphertext operations; require 2-component conversions, exact endpoint/sink and phase/resource gates. Preserve original graph, complete degree-two witness checks across all independent sample variables; at period >32 prove each periodic mask repeats by feature width before using block-translation representatives. Cost-order pruning skips only strictly larger emitted model cost after a qualified incumbent; evaluate ties and label skipped feasibility unknown; retain exhaustive comparison. Never present HE live-component proxy as actual hardware memory. Run `python scripts/run_layout_search.py --suite hybrid-small --out results/p6-small-NEW`, `hybrid-large` and `core` separately, with fresh artifact directories. Do not reuse interrupted mapper caches. Natural-slot ABI conversion, larger general graph/tiling search, security/level qualification remain open. Update architecture and ADR-011 with actual evidence.

## Natural-slot / shared-orbit ABI conversion (ADR-014)

`abi_conversion.py` uses full odd Galois elements and full-slot destination masks, not periodic-only rotation indices. Natural layout prefix may span both orbits. The anchor layout repeats each sample at its own residue in <5>; replicate by disjoint doubling. Prove all sample basis vectors/all slots, propagate actual input phase bounds and verify native counts/coefficients/slots. `python tools/abi_native.py build/release/bin .deps/intel_sdk/p-isa_tools results/abi-NEW` uses fresh synthetic input CTs. Do not insert this converter into a nonlinear graph until composition is independently certified and phase-qualified. No free host repacking, no reset of incoming phase bounds. Keep GPL source independent and upstream terms intact.

## Experimental HBM structural linker repair (ADR-017)

Run `python tools/hbm_link_regression.py --out results/hbm-NEW` in a fresh result directory. Use isolated SDK assembler with explicit iterator/boundary patches; do not apply to default SDK build or change device streams to pass a test. Preserve C/X tokens, sync/SPAD operands, declared HBM addresses. The known nonidentity Galois parameter is not consumed by the upstream hardware parser, so linked streams are diagnostic, NOT hardware-qualified. General optimized trace-mode linking remains open. Keep exact structural and device-correctness scopes separate.

## BGV terminal level planning (ADR-018)

Keep explicit active-limb and plaintext-factor state, conservative rounding correction and centered modulus checks. Current qualified scope is standalone native Kerngen 3->2 terminal two-component drop; do not claim Mapper/general level scheduling or lower-level key switching. Run `python tools/level_native.py build/release/bin .deps/intel_sdk/p-isa_tools results/level-NEW` with fresh output. Compare all coefficients, decode with factor inverse, check every slot and preserve input phase bound. Output coefficient payload is not a measured transport speedup.

## Scalable P6 prefix search (ADR-013)

Use opt-in `--search-order prefix --node-budget N` for larger quadratic DAGs (64 source values max). Keep legacy exact modes and full certificate. Prune only sound monotone prefix costs/phase/key bounds; do not treat a budget-limited incumbent as a proven optimum or a failed bounded search as infeasibility. Seed attempts are separate from expansion count. Verify search replay with the recorded budget and original graph; use `scripts/run_layout_search.py --suite scalable --out results/p6-scalable-NEW` for native three-branch regression. Preserve all existing tests. Update architecture and ADR with actual observed results.

## HE lifetime scheduling (ADR-015)

Use `--schedule lifetime` only as a dependency-preserving exact row permutation. HOIST outputs are atomic; don't introduce free recomputation or reorder a use before its producer. Compare with source-order fallback; recompute liveness in the full certificate, replay exact schedule in verification, and enforce all previous phase/key/sink constraints. The proxy excludes plaintext/key/SPAD/HBM allocation, so report it as live ciphertext components and area, not hardware memory. Run `python scripts/run_layout_search.py --suite scalable-lifetime --out results/lifetime-NEW`; preserve matched endpoints and full native checks. Do not claim runtime or physical-memory improvement from proxy alone.

## Diagonal base-extension lowering (ADR-016)

`--backend-decomp diagonal` is opt-in, fixed N=16384 BGV Q3/P1 and identity automorphism, one source component. Copy the original NTT/Montgomery matching limb, preserve every cross-modulus conversion, fall back for g!=1 or other contexts. Native wrapper hash in manifest, fresh Mapper cache mandatory, exact cost delta 48 per RELIN/HOIST decomposition; compare actual emitted counts and independent coefficients/all slots. No new ISA or upstream patch. `python scripts/run_layout_search.py --suite diagonal --out results/diagonal-NEW`. Keep baseline native policy and don't call this general NTT/INTT elimination or hardware speedup.

## CPU online transaction benchmark (ADR-019)

Use `scripts/run_batch.py --online --case dense|branches --out results/online-NEW` only with exact source/phase/artifact gates. Timed fixture has zero expected outputs; never treat native empty comparison as proof. Regenerate identical fixture, compare all ciphertext coefficients and all slots after timing. Report contiguous CPU key-setup-to-decode transaction, compile separately; no physical E2E claim or selective reporting below 100x. Preserve normal validation baseline.

## v4 Unified Driver (ADR-021)

`fhecc` / `tools/unified_driver.py` automatically select existing qualified paths under mandatory `bgv-test-65537-logical-v1`. Bind native MP-SPDZ and probe to `-P 65537 -F 15`, inspect `p:65537` in the schedule, preserve native/probe bytecode identity and original research CLI defaults. Do not silently reinterpret general integer/fixed-point or MPC protocol semantics. The logical ABI owns fresh-input packing and final decode; emit the selected physical ABI and reject pre-encrypted ABI substitution, multiple owners/inputs, unsupported graphs and unqualified phase/resource bounds. Native/source scheduling and decomposition remain defaults.

Run `python scripts/run_unified.py --out results/unified-NEW` for all automatic families, two seeds and rejection cases. Publish a fresh destination only after exact plan/artifact/environment binding and independent native all-coefficient/all-slot/sink verification. Preserve failed staging logs and do not create a success certificate for failures. The certificate is a validation record, not production security or hardware qualification. Any numeric/ABI extension must update architecture, ADR-021 and coverage with source references, legalization and negative tests.
