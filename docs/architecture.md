# Compiler architecture and pass inventory

Living architecture document. Update this file and the [decision log](decisions.md) in the same PR whenever a pass contract, supported graph domain, cost model, backend interface or verification strategy changes. Distinguish proposed, implemented, locally tested, hosted-tested and merged status. The experimental branch is ahead of main; see PRs for integration status.

## Boundaries and ownership

| Component | Role | What is actually used |
|---|---|---|
| MP-SPDZ (pinned) | Frontend, typed source execution, native dependency graph and DCE | Native Python compiler; post-DCE graph capture before MPC merge, bytecode hash equality. No claim that arbitrary MPC protocols translate to FHE. |
| SPDZ-FHE Bridge | FHE semantic import, legality, algorithm selection, packing, cost planning, verification | Project Python code, restricted BGV linear chains, quadratic DAG path, and separate P0 vector harness. |
| Intel Encrypted Computing SDK (pinned) | Backend lowering | Native Program Mapper, Kerngen, NTT/INTT, RNS and key switching, Functional Modeler. Small rotation/HOIST patches; no new P-ISA opcode. Assembler/HBM linker remains experimental. |
| HEIR | Algorithm design | BSGS, binary reduction, conversion cost and layout/relinearization research; no linked HEIR dependency. |
| Fhelipe | Algorithm design | Layout and translation masks; independently adapted destination masks. No GPL source copied. Multi-chunk decomposer and global layout hoisting remain research. |
| OpenFHE | Algorithm design | Same-source rotation hoisting and inverse-target key convention; not linked. |
| HECO | Related work | SIMD/vectorization research, not integrated. |

Upstream versions and license boundaries: [upstreams.lock.json](../upstreams.lock.json), [references](references.md), [third-party notices](../THIRD_PARTY_NOTICES.md). The bridge's proposed license is not yet adopted. No production FHE security claim.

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

These are architectural pass boundaries, not eight already implemented standalone executables. The original linear fusion and BSGS/HOIST remain cross-cutting transformations/lowering below. Status includes the PR #9 repair (hosted passed) and new local quadratic extension as of 2026-12-02.

| Pass | Input -> output | Invariant / current implementation | Status |
|---|---|---|---|
| P1 FHE Type Inference | Original post-DCE graph -> typed semantic SSA | `semantic_ir.CipherType` validates BGV N=16384, t=65537, 3 active/4 key RNS, 2 components, NTT/Montgomery, symbolic key, fixed logical vector shape. Quadratic path separately validates 2/3-component SSA and logical degree <=2. | Restricted linear/quadratic import implemented |
| P2 Layout Candidate Generation | Logical shape + constraints -> legal layouts | `Layout` verifies injective logical-to-slot map, period divides 8192 and 2..64; explicit profile. No automatic enumeration of global candidates. | Validation implemented; search planned |
| P3 Layout Propagation | Typed graph + layout candidates -> compatible edge layouts | `make_ir` inserts conversions between requested layouts. Quadratic DAG uses one fixed canonical layout. No automatic propagation across arbitrary DAG. | Explicit chain / fixed DAG only |
| P4 Conversion Lowering | Convert + source/destination layouts -> rotations/masks/adds | Identity/uniform shift, destination masks with same-source HOIST, sparse BSGS. Padding and other orbit zero. | Implemented, repair core/stress hosted passed |
| P5 Conversion Hoisting / Absorption | Layout-changing graph -> equivalent cheaper/legal graph | Opt-in fallback absorbs conversion into adjacent public matvec (physical row/column positions differ), preserving original logical graph and input/output layout. No general conversion-hoist pass. | Restricted absorption implemented; core/stress hosted passed |
| P6 Global Layout Search | Candidates + kernel/edge costs -> plan | Existing global matrix-fusion DP minimizes additive P-ISA cost; local layout conversion selection; no general graph layout solver. Test phase bound filters typed plans. | Partial; global layout search planned |
| P7 Global RELIN Placement | Typed CT graph -> degree/legalization plan | Quadratic SSA has immediate/lazy legalization, equal-component ADD and mandatory 2-component inputs to matvec/reveal, shared RELIN at fanout. HEIR global ILP remains future work. | Restricted legalization implemented; hosted pending |
| P8 Correctness Certification | Original graph + emitted trace -> validated artifacts | Basis equality at materialized typed boundaries for linear maps, phase bound (test-only), exact sink set, native coefficient and all-slot comparisons. Quadratic structural degree/type check plus complete degree-two witness set at source boundaries, independent ring and all-slot validation. | Restricted linear/quadratic verification implemented; hosted quadratic pending |

### Existing optimization order

Original graph/DCE and public-constant proof precede fusion. `--mode global` chooses contiguous public matrix blocks via DP with `BA mod t`; it is separate from `--layout-profile` (joint mode only). BSGS and hoist grouping are selected together from actual Intel instruction-count constants (620 ordinary rotation, 276 shared decomposition, 446 per hoisted branch, 12 CT-PT multiply/add). Sparse diagonals omitted. Native program mapping reuses upstream cache/namespace and arithmetic. The typed path first certifies explicit layout lowering and its phase bound; only if unqualified and opt-in is given, try absorption, re-certify and re-check bound. Do not claim a fully global solver or a runtime/noise optimum.

## Correctness and resources

- Semantic contracts: one input, public square matrices, fixed width/layout period, final-only reveal; unsupported source fails closed. Quadratic mode adds one-input degree-two DAG at fixed width 2..16, without variable layouts; no secret matrices, higher-degree DAG, multikey, cross-period or multi-ciphertext conversion. At explicit layout boundaries, logical-to-physical mapping and zero padding are certified.
- Distinguish normal key `sigma_g(s)->s` and hoist key `s->sigma_(g^-1)(s)`; no interchange. No host permutation, decrypt/re-encrypt or new P-ISA opcode.
- The fixed test BGV context's centered phase bound is a separate legality check, not a security parameter selection. Preserve rejected plans/diagnostics and require independent output verification. Details in [semantic-layout](semantic-layout.md). The quadratic extension uses N*B_a*B_b for CT-CT MUL and B+SWITCH_BOUND for RELIN, with the same fixed parameters. Other modes/higher-degree extensions still need qualification. See [quadratic IR](quadratic-ir.md).
- Cost metrics: emitted P-ISA counts, Modeler execution, Modeler wall, full client/transfer/hardware time are different. No ratios across different workloads/hosts. Preserve original P0 and v2 controls. 256-lane P0 observed 427.08x execution / 252.31x Modeler wall ([run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46871592649)); full end-to-end and complex nonlinear 100x remain unmeasured.

## Next milestones

1. PR #9 repair passed hosted CI, Global Fusion and all 10 typed layout trials ([run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46879317752)). Confirm license/review and integrate prerequisite stack preserving ancestry.
2. Quadratic import/legalization and exact polynomial certificate implemented; qualify hosted native and paired measurements. Extend P7 from two placement policies to global decision search.
3. Dense `B((Ax)^2)` is currently unqualified by the fixed conservative phase bound. Study legal presquare layouts / sound tighter bounds / justified parameter and level planning (HEIR/OpenFHE source), then run matched P0 and automatic layout comparison; do not weaken the gate.
4. Extend general DAG/level planning and calibrated memory/key costs; repair HBM linker; measure complete end-to-end costs on matched complex workloads.

All pass additions require source references, algebra/legality preconditions, failure behavior, native and negative tests, and reviewable benchmark evidence. Keep architecture accurate rather than silently marking proposed passes as done.
