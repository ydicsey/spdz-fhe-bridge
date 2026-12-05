# Compiler architecture and pass inventory

Living architecture document. Update this file and the [decision log](decisions.md) in the same PR whenever a pass contract, supported graph domain, cost model, backend interface or verification strategy changes. Distinguish proposed, implemented, locally tested, hosted-tested and merged status. See PRs and the [integration record](integration-2026-12-03.md) for current integration status.

## Research motivation and application-facing direction

The primary goal is to lower the difficulty of developing FHE applications using MP-SPDZ's high-level language. Investigate whether the compilation flow, VM instruction set or selected execution abstractions can be adapted to the Intel FHE Software Model. The current post-DCE import is the implemented bounded route, not a conclusion that every bytecode or VM abstraction is portable. Compare alternatives using pinned source and explicit numeric, ownership, I/O and execution contracts.

The existing eight passes remain the core architecture. The bounded v4 driver is implemented as a prototype; broader frontend, parameter and runtime extensions remain proposed:

| Area | Responsibility |
|---|---|
| Unified compiler driver | `fhecc` / `tools/unified_driver.py` select existing qualified whole-program paths under an explicit test numeric/logical ABI contract; research CLIs retain expert controls. See [driver](unified-driver.md). |
| Frontend legalization | Extend supported types, operations, arrays and static control flow with explicit arithmetic and ownership semantics; track source-to-backend coverage. |
| Parameter planning | Coordinate P1–P7 with noise, level, precision, key and security constraints; reject unqualified configurations. |
| Application runtime | Define client key ownership, input/output ABI, encryption, evaluation and authorized decryption; preserve existing independent verification. |

The prototype application-facing entry is `./fhecc model.mpc --contract bgv-test-65537-logical-v1 --out results/model-NEW`, without mandatory FHE strategy flags. An explicit numeric/ABI choice is required; research CLIs remain controls. Evaluate usability separately from execution speed. See [frontend coverage](frontend-coverage.md) and [programmability acceptance](benchmarking.md#programmability-acceptance-proposed).

## Boundaries and ownership

| Component | Role | What is actually used |
|---|---|---|
| MP-SPDZ (pinned) | Frontend, typed source execution, native dependency graph and DCE | Native Python compiler; post-DCE graph capture before MPC merge, bytecode hash equality. No claim that arbitrary MPC protocols translate to FHE. |
| SPDZ-FHE Bridge | FHE semantic import, legality, algorithm selection, packing, cost planning, verification | Project Python code, restricted BGV linear chains, quadratic DAG path, feature-major batched quadratic path, P6 shared-orbit search, and separate P0 vector harness. |
| Intel Encrypted Computing SDK (pinned) | Backend lowering | Native Program Mapper, Kerngen, NTT/INTT, RNS and key switching, Functional Modeler. Small rotation/HOIST patches; no new P-ISA opcode. Assembler/HBM linker remains experimental. |
| HEIR | Algorithm design | BSGS, binary reduction, conversion cost and layout/relinearization research; no linked HEIR dependency. |
| Fhelipe | Algorithm design | Layout and translation masks; independently adapted destination masks. No GPL source copied. Multi-chunk decomposer and global layout hoisting remain research. |
| OpenFHE | Algorithm design | Same-source rotation hoisting and inverse-target key convention; not linked. |
| HECO | Related work | SIMD/vectorization research, not integrated. |

Upstream versions and license boundaries: [upstreams.lock.json](../upstreams.lock.json), [references](references.md), [third-party notices](../THIRD_PARTY_NOTICES.md). The owner approved Apache-2.0 for independently developed Bridge code (2026-12-02, ADR-012); third-party terms are unchanged. No production FHE security claim.

## Pipeline and artifacts

```mermaid
flowchart TD
  A[Trusted .mpc source] --> B[Native MP-SPDZ compiler / DCE]
  B --> C[Original graph + native bytecode equality]
  C --> D[Restricted semantic import + typed SSA]
  D --> E[Public matrix fusion / explicit layout planning]
  E --> F[Lower to native HE CSV with BSGS / HOIST / MUL / RELIN]
  F --> G[Trace semantics + phase-bound legality for typed linear/quadratic paths]
  G -->|qualified| H[Intel Mapper / Kerngen]
  G -->|unqualified| X[Reject or explicitly permitted absorption; recheck]
  H --> I[P-ISA + memory manifest]
  I --> J[Native Functional Modeler]
  C --> K[Independent logical reference]
  K --> L[Coefficient and all-slot checks]
  J --> L
  L -->|all pass| M[Benchmark evidence]
```

`tools/mp_probe.py` captures native graph; `tools/compiler.py` imports verified public constants and matrix chain, selects BSGS and hoist groups, and implements cost-aware contiguous matrix fusion. `tools/semantic_ir.py` is opt-in typed path: `input`, `matvec`, `convert`, fixed context and periodic layout. `tools/noise.py` qualifies emitted typed linear traces before native mapping. `tools/quadratic_ir.py` adds opt-in quadratic SSA import, immediate/lazy RELIN legalization and the degree-two phase/witness certificate. `tools/compile_mpc.py` emits `graph.json`, `program.bc`, `semantic_ir.json` (typed linear mode), `quadratic_ir.json` (typed quadratic mode), `plan.json` (including requested IR and noise qualification where applicable), `trace.csv`, `trace_pisa.csv`, `trace_pisa.tw.mem`, `manifest.json`. `tools/verify.py` recomputes certificates, independently executes ring operations, checks native coefficients, exact sinks and every decrypted slot. Historical P0 path `vector_validation.py`/`verify_p0.py` is separate; the new quadratic path independently legalizes RELIN but is not a general/global placement solver.

## Eight-pass design (stable identifiers)

These are architectural pass boundaries, not eight already implemented standalone executables. The original linear fusion and BSGS/HOIST remain cross-cutting transformations/lowering below. Status includes hosted PR #9 and #11 acceptance and PR #13 hosted feature-major acceptance; P6 shared-orbit core and paired Release tests passed as of 2026-12-02.

| Pass | Input -> output | Invariant / current implementation | Status |
|---|---|---|---|
| P1 FHE Type Inference | Original post-DCE graph -> typed semantic SSA | `semantic_ir.CipherType` validates BGV N=16384, t=65537, 3 active/4 key RNS, 2 components, NTT/Montgomery, symbolic key, fixed logical vector shape. Quadratic path separately validates 2/3-component SSA and logical degree <=2. | Restricted linear/quadratic import implemented |
| P2 Layout Candidate Generation | Logical shape + constraints -> legal layouts | `Layout` verifies injective logical-to-slot map, period divides 8192 and 2..64; explicit profile. Feature-major natural-slot tiling remains separate; P6 enumerates shared-orbit P/F families with explicit endpoints. | Validation and bounded P/F enumeration implemented |
| P3 Layout Propagation | Typed graph + layout candidates -> compatible edge layouts | `make_ir` inserts conversions between requested layouts. Quadratic DAG uses one fixed canonical layout. Feature-major path propagates one feature per ciphertext and independent samples per natural slot across a quadratic DAG; P6 now searches layouts per SSA, with explicit conversions on incompatible edges. | Bounded shared-orbit DAG search |
| P4 Conversion Lowering | Convert + source/destination layouts -> rotations/masks/adds | Identity/uniform shift, destination masks with same-source HOIST, sparse BSGS. Padding and other orbit zero. P6 also implements encrypted P<->F split/merge. | Single-CT and bounded cross-CT hosted passed |
| P5 Conversion Hoisting / Absorption | Layout-changing graph -> equivalent cheaper/legal graph | Opt-in fallback absorbs conversion into adjacent public matvec (physical row/column positions differ), preserving original logical graph and input/output layout. No general conversion-hoist pass. | Restricted absorption implemented; core/stress hosted passed |
| P6 Global Layout Search | Candidates + kernel/edge costs -> plan | Existing global matrix-fusion DP minimizes additive P-ISA cost; local conversion selection; P6 finite per-SSA layout/RELIN search, cost-ordered exact pruning, endpoint/key/live-component/phase budgets. Exact enumerator: at most 8 source values, 13 joint bits and period 128. New opt-in prefix search supports up to 64 SSA values, a deterministic expansion budget and explicitly reports whether the finite optimum was proven. | Bounded global solver hosted passed; general DAG/ABI search open |
| P7 Global RELIN Placement | Typed CT graph -> degree/legalization plan | Quadratic SSA has immediate/lazy legalization, equal-component ADD and mandatory 2-component inputs to matvec/reveal, shared RELIN at fanout. Feature-major path enumerates up to 10 quadratic source SSA materialization decisions, supports 3-component CT-PT MUL and equal-component ADD across public matvecs, rechecks phase and cost. P6 jointly enumerates placement and layout decisions. HEIR global ILP remains future work. | Quadratic/feature-major and bounded P6 hosted passed |
| P8 Correctness Certification | Original graph + emitted trace -> validated artifacts | Basis equality at materialized typed boundaries for linear maps, phase bound (test-only), exact sink set, native coefficient and all-slot comparisons. Quadratic structural degree/type check plus complete degree-two witness set at source boundaries, independent ring and all-slot validation. | Linear/quadratic/feature-major hosted passed; P6 full or translation-reduced multi-sample witnesses/native checks hosted passed |

### Existing optimization order

Original graph/DCE and public-constant proof precede fusion. `--mode global` chooses contiguous public matrix blocks via DP with `BA mod t`; it is separate from `--layout-profile` (joint mode only). BSGS and hoist grouping are selected together from actual Intel instruction-count constants (620 ordinary rotation, 276 shared decomposition, 446 per hoisted branch, 12 CT-PT multiply/add). Sparse diagonals omitted. Native program mapping reuses upstream cache/namespace and arithmetic. The typed path first certifies explicit layout lowering and its phase bound; only if unqualified and opt-in is given, try absorption, re-certify and re-check bound. Do not claim a fully global solver or a runtime/noise optimum.

The Mapper binds the HOIST trace's single ciphertext operand to the generated kernel's explicit `input0` root. Evaluation-key and twiddle roots keep their kernel names. The native regression uses one seven-output HOIST in the original 64-feature affine score. See [ADR-004 follow-up](decisions.md#adr-004-follow-up-bind-the-hoist-ciphertext-operand).

## Correctness and resources

- Semantic contracts: one input, public square matrices, fixed width/layout period, final-only reveal; unsupported source fails closed. Quadratic mode adds one-input degree-two DAG at fixed width 2..16, without variable layouts; no secret matrices, higher-degree DAG, multikey or cross-period conversion. P6 supports bounded shared-orbit P/F multi-ciphertext split/merge only. At explicit layout boundaries, logical-to-physical mapping and zero padding are certified.
- Distinguish normal key `sigma_g(s)->s` and hoist key `s->sigma_(g^-1)(s)`; no interchange. No host permutation, decrypt/re-encrypt or new P-ISA opcode.
- The fixed test BGV context's centered phase bound is a separate legality check, not a security parameter selection. Preserve rejected plans/diagnostics and require independent output verification. Details in [semantic-layout](semantic-layout.md). The quadratic extension uses N*B_a*B_b for CT-CT MUL and B+SWITCH_BOUND for RELIN, with the same fixed parameters. Other modes/higher-degree extensions still need qualification. See [quadratic IR](quadratic-ir.md).
- Cost metrics: emitted P-ISA counts, Modeler execution, Modeler wall, full client/transfer/hardware time are different. No ratios across different workloads/hosts. Preserve original P0 and v2 controls. 256-lane P0 observed 427.08x execution / 252.31x Modeler wall ([run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46871592649)); full end-to-end remains unmeasured. PR #13 observed matched dense128 131.80x execution / 303.09x Modeler wall and branching64 102.72x execution / 148.00x Modeler wall ([run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46889317000)); these measure batch throughput, not single-sample latency.

## Feature-major batch branch (ADR-010)

`tools/batch_ir.py` reuses the original quadratic source import and logical reference. One ciphertext per feature per tile contains independent examples in natural slots, with unused slots zero. Constant plaintext weights are encoded as constant ring polynomials, not slot masks. Matvec lowers to componentwise CT-PT MUL/ADD; no rotation keys. 3-component linear operations allow postponing RELIN across branch joins. Enumerate bounded source-vector materialization assignments; certify each candidate and filter unqualified phase bounds before selecting minimum estimated P-ISA. This is exact only within the finite enumerated family, not an unrestricted global solver. `compile_batch.py` maps a full tiled program natively; `verify_batch.py` checks the original graph, complete degree-two witnesses, independent ring coefficients and all slots for every sample/feature, and the exact output sink set. `p0_fixture.py` is the byte-identical streaming serializer from PR #7 (reuse rather than duplicate). `scripts/run_batch.py` compares complete scalar-immediate, feature-major immediate and feature-major global on a matched independent-example batch. No intra-network switch to or from the natural-slot ABI; P6 supplies a separate shared-orbit hybrid ABI. See [feature-major batch](feature-batch.md).

## P6 shared-orbit layout search (ADR-011)

`tools/layout_search.py` adds bounded per-SSA P/F assignment with real encrypted conversion, phase and endpoint/key/live-component constraints, and joint source-vector RELIN decisions. Both layouts share period `n*batch <= 128`, one orbit, zero padding. Use cost-order pruning after finding a feasible incumbent, check all equal-cost ties; retain exhaustive mode for comparison. Every candidate that can win is certified against original graph; greater-cost candidates are explicitly marked unclassified/pruned. For larger periods prove sample-block translation symmetry before reducing the degree-two witness set, including cross-example mixed terms. `compile_layout_search.py`, `verify_layout_search.py`, `scripts/run_layout_search.py` produce native trace/search artifacts and full output checks. See [global layout](global-layout.md). Five extended local native trials and 22 hosted Release native trials passed ([P6 evidence](../evidence/release-p6/README.md)). Integrated candidate checks remain separate. No claim of unrestricted global optimum, natural-slot ABI conversion or hardware memory optimum.

## Next milestones

1. PR #9 repair passed hosted CI, Global Fusion and all 10 typed layout trials ([run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46879317752)). The owner approved the initial Bridge license; complete review and integrated checks preserving ancestry.
2. Quadratic import/legalization hosted passed ([run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46880863623)); 12 native trials. Feature-major finite placement and full matched dense128/branches64 hosted benchmarks passed (24 native trials).
3. Dense `B((Ax)^2)` remains unqualified in the canonical periodic path; feature-major layout qualified in hosted Release with unchanged parameters. P6 bounded shared-orbit hybrid search passed paired Release and core. Extend to larger DAGs, natural-slot ABI and calibrated costs without weakening phase gates.
4. Extend general DAG/level planning and calibrated memory/key costs; repair HBM linker; measure complete end-to-end costs on matched complex workloads.

All pass additions require source references, algebra/legality preconditions, failure behavior, native and negative tests, and reviewable benchmark evidence. Keep architecture accurate rather than silently marking proposed passes as done.

## Standalone natural-slot / anchor ABI conversion (ADR-014)

`tools/abi_conversion.py` lowers per-feature natural-slot ↔ repeated anchor layouts with actual odd Galois elements, destination masks and logarithmic replication. Shared key/mask metadata, disjoint feature ciphertexts; full basis over sample coordinates checks all N slots, with fixed-context phase propagation through every emitted row. `tools/abi_native.py` maps and verifies both directions on fresh ciphertexts. New bounded standalone conversion, not integrated into P6 or a composed quadratic graph yet. Validation submitted to CI; no local/native pass claimed. Natural-slot ↔ P through F requires composing bounds and real encrypted conversions, not free host repacking. See `docs/abi-conversion.md`.

## Preserved-boundary HBM linker (ADR-017)

The experimental isolated assembler path now repairs the reproduced SPAD-only CStore/HBM association failure under both preserved boundaries. `tools/hbm_link_regression.py` checks unmodified C/X operations and consistent HBM address remapping against native assembly. This is not a hardware code export contract: Galois routing remains unqualified, and general trace-mode pruning is unchanged. See `docs/hbm-link.md`.

## BGV terminal output-level planning (ADR-018)

`tools/level_modulus.py` qualifies explicit level and plaintext-factor states, enumerates keep/drop terminal output choices under operation and byte budgets, and carries conservative rounding-correction phase bounds. `tools/level_native.py` verifies native Mod with explicit typed Polys, independent ring oracle and all-slot factor-corrected decoding. This is a standalone 3-to-2 test-context primitive; no general in-DAG levels or Mapper CSV integration yet. See `docs/level-modulus.md`.

## Scalable P6 prefix search (ADR-013)

`tools/prefix_search.py` shares `emit_step` with the original P6 emitter. It seeds certified uniform/input-transition plans, extends actual SSA prefixes and prunes only for monotone emitted cost (plus a conservative suffix bound), fixed-context phase violations, or excessive distinct rotation/RELIN keys. It checks all remaining complete candidates using the unchanged full certificate and budgets, including liveness. A deterministic node cap may return a qualified incumbent, explicitly not an optimum. Existing exact modes remain unchanged. CLI `--search-order prefix --node-budget 10000`; cap 64 source values, maximum 50000 expansions. PR #24 is merged; subsequent integration checks remain required. Cross-ABI, general levels, physical backend and end-to-end work remain open.

## HE ciphertext lifetime scheduling (ADR-015)

Opt-in `--schedule lifetime` reorders independent HE rows after emission of each candidate but before its complete certificate and resource filter. The deterministic scheduler compares source order, output-driven DFS in both directions, and a release/critical-path ready list (bounded scan for <=2048 rows). Choose minimum peak live ciphertext components, then summed live-component area. Atomic HOIST, all dependencies, exact emitted row multiset, source semantics and phase bounds remain mandatory. `certify` independently rebuilds the original plan and deterministic permutation; native Mapper still performs its own hardware-oriented lowering. This can change feasibility under the HE live-component limit but is not actual SPAD/HBM allocation or runtime scheduling. The historical PR #28 head passed the [paired hosted tests](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46909769849); retargeted integration requires fresh CI.

## Native diagonal decomposition NTT elimination (ADR-016)

The opt-in `--backend-decomp diagonal` selects the native Kerngen wrapper `kerngen_diagonal.py` for fixed identity-automorphism BGV decomposition. For matching digit/target modulus, copy the original NTT/Montgomery limb; retain full base extension elsewhere. Native parser, arithmetic, KeyMul, Mod and scheduling remain unchanged; nonidentity ROTATE falls back byte-identically. Cost model subtracts 48 P-ISA per RELIN or HOIST decomposition, including 42 NTT butterfly instructions removed; the existing BSGS/group candidate family remains fixed. Source default unchanged, fresh caches required. Native standalone Debug RELIN and three-output HOIST passed exact coefficients/all slots on both variants; integrated P6 hosted acceptance pending. See `docs/diagonal-decomp.md`.

## CPU online transaction measurement (ADR-019)

`verify_batch_online.py` adds input-only native execution and contiguous key-setup-to-decode CPU timing, with independent complete coefficient/slot verification after the timer. Existing matched batch cases and normal validation path are preserved; `run_batch.py --online` reports the new scope independently. Compilation, physical transport, hardware execution and security remain separate. See `docs/cpu-online.md`.

## Qualified-path integration candidate (ADR-020)

The integration candidate preserves the existing branch heads and #28 -> #30 ancestry. It retains the restricted scopes described above and adds current-tree native regression coverage for stress, HBM structural linking, standalone terminal modulus, lifetime, diagonal decomposition and CPU online. The online timing parser repair rejects missing/invalid/ambiguous measurements and retains independent full coefficient/all-slot checks. This is preparation for v4, not a unified driver implementation or a hardware/runtime qualification. See [integration evidence](integration-2026-12-03.md).

## v4 automatic driver (ADR-021)

The driver captures the native frontend with `-P 65537 -F 15`, verifies the declared prime schedule and native/probe identity, imports the existing bounded source domain and selects qualified linear/global fusion, canonical quadratic, feature-major or P6 paths by whole-program P-ISA. Each path retains its own physical packing; the logical client boundary owns initial encryption and final decode. No encrypted input ABI substitution or free internal conversion is allowed. Existing phase/polynomial/native coefficient/all-slot gates remain mandatory; common ciphertext/key/component-proxy caps are checked without applying a new schedule. Native/lifetime/diagonal research controls remain available through the previous CLIs.

The selected existing CLI must reproduce the qualified plan under the same explicit frontend prime. Source, schedule, bytecode, trace, native cost, hashes and environment are checked around independent verification. Only then publish the fresh output with unified manifest, decision record and certificate; failed candidates preserve diagnostics and never publish success. General numeric/VM coverage, parameter selection, production runtime, composed ABI/terminal-level planning and hardware acceptance remain open. See [contract and regression](unified-driver.md).

The v4.1 [public dot contract](unified-driver.md#public-dot-product-v41) imports one native public-row `MATMULS(1,n,1)` and the checked scalar reveal. Keep the original row for certification. The emitter zero-pads the remaining rows and uses the existing joint BSGS/HOIST, BSGS and naive plans. The input width determines the physical period, and only lane zero of each output period holds the scalar. The basis certificate and independent Modeler verification cover the padding as well as the scalar. See ADR-022.

The v4.2 [public bias extension](unified-driver.md#one-public-bias-v42) accepts one scalar immediate or an addition fed directly by a public literal register. Lower the score's final addition as mixed CT-PT `ADD` with a public bias at lane zero and zeros elsewhere. The scalar ABI, factor-1 context and one-input shape remain compatible. Qualify the added coefficient-phase bound, certify zero and the basis vectors against the original affine map, and verify every coefficient and slot. See ADR-023.
