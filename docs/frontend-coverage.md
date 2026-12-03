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
| Native symbolic execution, dependency graph, DCE | Reused | Preserve native compiler behavior and bytecode identity checks. |
| `sint` secret input vector | Restricted | One logical input in documented application paths; fixed single test key/context. Not arbitrary party semantics. |
| Compile-time public constants / square MATMULS | Restricted, validated | Public matrix × secret vector, compatible linear chains; BSGS, HOIST, fusion and packing. |
| ADD / MUL | Restricted, validated | Bounded degree-two graph and documented component/phase rules; not general integer arithmetic. |
| Final reveal / print | Restricted | Declared output sink only; synthetic verification, not production authorization or runtime. |
| SIMD / feature-major / P/F layout | Restricted, validated | Bounded layout and RELIN search; standalone natural-slot ABI conversion is distinct from integrated arbitrary-DAG conversion. |
| Dot products / reductions | Research for general frontend lowering | Inspect high-level instructions and distinguish frozen P0 harness from application support. |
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
- Build a unified compiler driver that selects qualified strategies automatically; retain current research CLIs and expert controls. A command such as `fhecc model.mpc` is a desired interface, not an implemented executable.
- Expand common arithmetic, arrays, reductions and static loops; provide actionable source-context diagnostics.
- Qualify fixed-point semantics, parameter/level/noise planning and client/server runtime contracts.
- Continue hardware-aware optimizations and measure [developer experience](benchmarking.md#programmability-acceptance-proposed) independently of speed.

The desired default is unchanged application source across legal strategy choices, no mandatory manual packing/rotation/RELIN/kernel decisions, and explicit rejection rather than silent semantic substitution.
