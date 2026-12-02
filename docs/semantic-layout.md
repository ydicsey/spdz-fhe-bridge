# Typed FHE semantic IR v3 and encrypted layout conversion (experimental)

## Source boundaries

The project **runs** native MP-SPDZ and the patched Intel Encrypted Computing SDK. HEIR, Fhelipe and OpenFHE are algorithm references, not linked compiler dependencies. HECO is related-work only. No upstream SDK patch or P-ISA opcode is added in this change.

Source analysis for this implementation:

- Fhelipe commit [`891b3086bf6a144deebac79290801253b9cc510c`](https://github.com/fhelipe-compiler/fhelipe/tree/891b3086bf6a144deebac79290801253b9cc510c/backend/src): [`t_layout_conversion_c.cc`](https://github.com/fhelipe-compiler/fhelipe/blob/891b3086bf6a144deebac79290801253b9cc510c/backend/src/t_layout_conversion_c.cc), blob `b13e100691eba0b0e1ac411ead11276bee1c3c30`, `AmendCtProgram`; [`translation_mask_generator.cc`](https://github.com/fhelipe-compiler/fhelipe/blob/891b3086bf6a144deebac79290801253b9cc510c/backend/src/translation_mask_generator.cc), blob `6f44c082e2b471423e10b39c75233deb866754b1`, grouping translations; [`translation_mask_utils.cc`](https://github.com/fhelipe-compiler/fhelipe/blob/891b3086bf6a144deebac79290801253b9cc510c/backend/src/translation_mask_utils.cc), blob `ba225115ecb46097c75ef4dc80ff039472d4893c`, `MakeTranslationMasks` and `ApplyTranslationMasks`. Fhelipe masks source slots, permutes chunks and rotates; our independently implemented, single-ciphertext BGV version uses destination masks so rotations of the same source can share hoisted decomposition. No GPL source copied. `conversion_decomposer_pass.cc` (blob `5c7c810f6a51a79e556638696a1fae0bedc77d03`) is a future reference for splitting expensive multi-chunk conversions, not ported here.
- HEIR [`LayoutOptimization.cpp`](https://github.com/google/heir/blob/main/lib/Transforms/LayoutOptimization/LayoutOptimization.cpp), inspected blob `eeffeb9c57241598867cfe50ddc3791a28263da7`: `computeHoistingOptions`, conversion-cost delta, kernel cost, selection of minimum non-increasing cost. This change compares *local* conversion candidates; it does not implement HEIR's global layout propagation or conversion-hoisting pass. Existing HEIR-inspired BSGS in `tools/compiler.py` is reused; `KernelImplementation.h` inspected blob `697b2a940d4c5bd10048656b218e4f4995df6112`.
- OpenFHE-inspired same-source rotation hoisting is reused through the existing Intel multi-output HOIST path; standard and inverse-target keys remain separate.

## IR and scope

`tools/semantic_ir.py` imports the existing MP-SPDZ post-DCE single-public-matrix-chain subset via `source()`. A layout is `(period, positions)`, an injective logical-index-to-slot map in the `<5>` Galois orbit. The logical width is fixed; period is a divisor of 8192 between 2 and 64. Layouts within one program share this period. Logical values are repeated periodically in that orbit, unused period slots and the other orbit are zero. Layouts can be contiguous, strided, reversed or arbitrary injective permutations with padding. This does not yet support arbitrary tensor shapes, multiple ciphertexts, replication within one period or changing periods at runtime.

The typed SSA nodes are `input`, `matvec` and `convert`, with explicit operands, source-stage provenance, final output, and `CipherType`: fixed BGV parameters N=16384, t=65537, 3 active / 4 key RNS, 2 ciphertext components, NTT/Montgomery representation, one symbolic test-key identity, and padding contract. The original public matrix graph, not the lowered plan, defines logical semantics. No secret matrices, CT-CT multiplication, nonlinear nodes, general fanout, cross-key conversion or level changes are supported. Unsupported input is rejected. No claim of production security or a formal noise bound.

The opt-in CLI requires a public JSON profile declaring input, per-stage, and output layouts. `--mode joint` (default) reuses existing BSGS/hoist planning on physical matrices, with coefficients placed at `(layout(i), layout(j))`. Existing `joint`, `bsgs`, `naive`, and `global` modes without a profile remain unchanged. The profile is an explicit constraint, not automatically chosen by a global layout solver. Global fusion with differing layouts is intentionally not enabled yet.

```bash
python tools/compile_mpc.py cases/layout4_chain.mpc \
  --mp-root .deps/mp_spdz --sdk .deps/intel_sdk/p-isa_tools \
  --mapper build/release/bin/program_mapper --out results/layout-demo \
  --layout-profile cases/layouts/layout4-chain.json
python scripts/run_layout.py --suite core --out results/layout-core --seeds 2
python scripts/run_layout.py --suite stress --out results/layout-stress --seeds 2
```

`semantic_ir.json`, `plan.json`, `manifest.json`, `trace.csv` and native P-ISA record the actual typed and lowered computation. Input layout is applied at the encryption boundary only; conversion between stages is a native encrypted operation. The evaluator must obey the declared input packing/zero-padding contract, and the output must be decoded using the declared output layout.

## Translation-mask lowering and legality

For layouts `a` and `b`, logical element i moves from source `a[i]` to destination `b[i]`. With rotation `R_k(x)[j] = x[(j+k) mod p]`, assign i to `k=(a[i]-b[i]) mod p`. Destination mask `M_k[j]` is 1 exactly when that translation writes j, otherwise 0. Thus

`convert(x) = sum_k M_k * R_k(x)`.

Each destination has exactly one source; disjoint masks guarantee correct placement and zero padding. Only public masks are used; all rotations, multiplications and additions execute on ciphertext using existing Intel kernels. No host-side ciphertext permutation, decryption or encryption between stages. The group exponent is `5^k mod 2N`, matching the existing periodic orbit convention. Uniform shifts need only one rotation, identity no instruction. These shortcuts rely on the input padding invariant.

For nonuniform conversion, compare two lowering strategies using the existing static P-ISA model:

- translation masks: share same-source rotations through existing `partition`/HOIST; 12 instructions per plaintext mask multiply and per add, normal rotation 620, hoisted group 276+446*m;
- conversion as a sparse linear map: reuse existing BSGS + hoisting search and namespace its emitted trace.

Choose the smaller cost; ties favor direct masks. Example 4 logical elements in an 8-slot period, even positions to contiguous: displacements 0,1,2,3; direct+hoist estimate 1698, BSGS 1324, selected BSGS. Cost is an instruction count, not a calibrated runtime, memory or noise metric. This is a local optimization; adding a required conversion can cost more than leaving a layout unchanged.

## Correctness and evidence

The verifier reconstructs typed IR from the original graph and profile, checks strict context and SSA, valid layouts, canonical public masks and exact final sink set. For each typed boundary it interprets the emitted Intel trace on all logical basis vectors and compares every physical period slot with the independently evaluated original logical prefix embedded in its declared layout. This proves linear equivalence on the declared logical subspace. The native verifier also reparses the original graph, checks the typed artifact and CSV, checks actual P-ISA count and dstore set, compares independent reference ciphertext coefficients, decrypts all 16384 slots including padding, and uses original logical matrices for expected results. Tests reject corrupted layouts, masks, key identity, representation, components, level, operands, profile and extra output sinks. Nonlinear verification needs a different method.

Core local Debug cases (one seed each): uniform shift, padded translation masks with HOIST, BSGS conversion after matvec, and conversion between two encrypted matvecs. See `evidence/v3-local-semantic-layout.json`. A heavier 8-wide two-layer padded chain compiled to 12304 P-ISA, but local execution hit the tool timeout; it is included in a separate hosted stress job, not recorded as a successful local native run. The release workflow runs two seeds per case, retains evidence and fails on any mismatch. Timings are correctness diagnostics, not paired benchmark speedups.

Next: typed CT-CT MUL/RELIN and noise/legalization, small nonlinear polynomial graph, automatic layout candidate propagation and encrypted conversion cost search across a DAG. Multi-ciphertext conversion and full security/physical hardware validation remain open.
