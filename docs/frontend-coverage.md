# MP-SPDZ frontend coverage and adaptation roadmap

## Mission and scope

Reduce the difficulty of writing FHE applications by adapting the MP-SPDZ compilation infrastructure to the Intel FHE Software Model. Preserve the existing eight-pass design and correctness gates. This is an initial coverage inventory and research plan, not a claim of complete VM compatibility.

Use the exact upstream revisions in [upstreams.lock.json](../upstreams.lock.json). Review actual compiler and VM source, not only papers or instruction names. Record source path, function/opcode, revision, semantics, preconditions, lowering, tests and status for each future coverage entry.

## Adaptation routes

| Route | Current status / research question |
|---|---|
| Native high-level source and symbolic compilation | Reused for supported programs; see `tools/mp_probe.py`. |
| Post-DCE graph before MPC instruction merging | Current implemented route; native/probe bytecode equality is checked. |
| Selected high-level and arithmetic instructions | Import only with a defined semantic contract and qualified lowering. |
| Bytecode or VM-compatible execution layer | Research alternative; inspect register, memory, tape, control flow and protocol semantics before choosing. Not implemented as a general VM. |
| MPC protocol translation | No blanket equivalence; secret shares, OPEN, preprocessing and interactive rounds cannot be treated as ciphertext operations without a defined cryptographic contract. |

## Initial coverage map

Status is bounded to the documented paths on main at the time of writing. “Research” means not qualified as a general operation, even if a benchmark or upstream compiler supports a related case.

| Source capability | Status | FHE adaptation / constraint |
|---|---|---|
| Unified qualified-path driver | Implemented bounded prototype | `fhecc`, explicit test-field/logical ABI, automatic path filtering/selection, mandatory independent native validation; see [contract](unified-driver.md). |
| Native symbolic execution, dependency graph, DCE | Reused | Preserve native compiler behavior and bytecode identity checks. |
| `sint` secret input vector | Restricted | One logical input in documented application paths; fixed single test key/context. Not arbitrary party semantics. |
| Compile-time public constants / square MATMULS | Restricted, validated | Public matrix × secret vector, compatible linear chains; BSGS, HOIST, fusion and packing. |
| ADD / MUL | Restricted, validated | Bounded degree-two graph and documented component/phase rules; not general integer arithmetic. |
| Final reveal / print | Restricted | Declared output sink only; synthetic verification, not production authorization or runtime. |
| SIMD / feature-major / P/F layout | Restricted, validated | Bounded layout and RELIN search; standalone natural-slot ABI conversion is distinct from integrated arbitrary-DAG conversion. |
| Public-weight dot product | Restricted, v4.1 | Pinned `_secret.dot_product` vector overload emits `MATMULS(1,n,1)`. One direct input, static public weights, one scalar reveal, widths dividing 8192 in 2..64, batch 1. See ADR-022 and the [scalar ABI](unified-driver.md#public-dot-product-v41). |
| Public bias on a scalar dot | Restricted, v4.2 | One scalar `addsi` or `addm` with a direct scalar `ldi`. Same public-dot ABI. Qualify mixed CT-PT ADD, an origin witness and zero padding. See ADR-023 and [affine score](unified-driver.md#one-public-bias-v42). |
| General dot products / reductions | Research | Secret weights, nonlinear or composed reductions and general rectangular results require independent legalization and qualification. |
| Arrays, tensors, memory instructions | Research | Static shape/indexing, aliasing, lifetime and encrypted memory semantics. |
| Fixed-bound loops / tapes | Research | Investigate static expansion and graph lowering; reject unsupported control flow. |
| Secret-dependent select / branch | Research | Arithmetic circuit only with qualified predicate and ownership semantics; no secret-dependent host branch. |
| Comparison, division, truncation, bit operations | Research | Define range, representation, exact/approximate semantics and supported scheme. |
| `sfix` / fixed-point and other types | Research | Define scale, rounding, overflow and precision; do not assume modular arithmetic implements MP-SPDZ integer semantics. |
| General level / noise / security planning | Research | Existing phase checks use fixed synthetic BGV context; no production parameter/security guarantee. |
| Key ownership, multi-party / multi-key and general runtime | Research | Define explicit client/server and output authorization contract; no implicit MPC equivalence. |

See [architecture](architecture.md), [quadratic IR](quadratic-ir.md), [global layout](global-layout.md) and [ABI conversion](abi-conversion.md) for exact existing bounds and evidence.

## Source-driven inventory procedure

1. Inventory pinned MP-SPDZ compiler types, high-level instructions, opcode definitions, dependency/DCE/merge passes, bytecode serialization and VM handlers. Inspect pinned Intel Mapper, Kerngen, P-ISA, Modeler and memory/linker interfaces. Start with actual source anchors referenced by the existing probe and architecture; do not infer semantics from opcode spelling.
2. Classify each operation as reusable frontend machinery, directly legalizable, requiring a semantic adaptation, protocol-specific, or unsupported. Compare post-DCE, high-level instruction and VM routes on representative applications.
3. Define numeric domain, shape, public/secret classification, key ownership, I/O authorization, layout/level/component invariants, and failure conditions before implementing.
4. Implement the smallest qualified lowering using existing backend primitives; verify original graph semantics, negative cases, native coefficients, all slots and exact sinks. Keep all existing phase and review gates.
5. Update this map with exact source anchors and evidence, distinguishing proposed, implemented, locally tested, hosted-tested and merged. Measure coverage against a versioned inventory; do not invent a percentage before enumerating its denominator.

## Development order (proposed)

- Maintain correctness and fix existing blockers.
- Validate and extend the implemented [v4 driver](unified-driver.md): one explicit modular numeric/logical ABI contract, automatic existing-path selection and fail-closed publication. Retain research CLIs; broader numeric/ABI contracts and shared frontend capture remain future work.
- Expand common arithmetic, arrays, reductions and static loops; provide actionable source-context diagnostics.
- Qualify fixed-point semantics, parameter/level/noise planning and client/server runtime contracts.
- Continue hardware-aware optimizations and measure [developer experience](benchmarking.md#programmability-acceptance-proposed) independently of speed.

The desired default is unchanged application source across legal strategy choices, no mandatory manual packing/rotation/RELIN/kernel decisions, and explicit rejection rather than silent semantic substitution.

## v4 contract boundary

Native MP-SPDZ uses the declared prime 65537 on both sides of each bytecode-identity check (`-P 65537 -F 15`); this does not assert default MP-SPDZ integer/fixed-point or protocol equivalence. One party-0 input vector, final reveal, fixed ternary BGV test context. The driver selects one initial/final encoding from the existing families; pre-encrypted input ABI, arbitrary cross-family composition and terminal-level integration remain unsupported. Linear batches beyond one, cubic/unsupported graphs, another owner, fixed point/multiple blocks, multiple inputs, unqualified phase/resource candidates and disabled assertions fail closed. The scalar contract also requires a compile-time public weight row and the declared scalar sink. Regression locations: `tests/test_unified_driver.py`, `tests/test_public_dot.py`, `scripts/run_unified.py`, `cases/unified_*.mpc` and `cases/public_dot*.mpc`. Hosted status is in current PR checks; no coverage percentage is claimed.
