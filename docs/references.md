# Source references

- MP-SPDZ: https://github.com/data61/MP-SPDZ — pinned commit in lock. `Compiler/allocator.py` (`Merger` scope/dependency/DCE), `Compiler/program.py` (`Tape.optimize`), `Compiler/types.py` (`sint.matrix_mul`, `dot_product`).
- Intel Encrypted Computing SDK: https://github.com/IntelLabs/encrypted-computing-sdk — pinned commit in lock. `p-isa_tools/program_mapper/p_isa/pisakernel.cpp`, `trace_parser/program_trace_helper.cpp`, `kerngen/pisa_generators/{basic,decomp,mod,ntt,rotate}.py`, `functional_modeler/data_handlers/json_data_handler.h`.
- HEIR: https://github.com/google/heir/blob/main/lib/Kernel/KernelImplementation.h (inspected blob `697b2a940d4c5bd10048656b218e4f4995df6112`, BSGS/rotate-and-reduce); https://github.com/google/heir/blob/main/lib/Transforms/LayoutOptimization/LayoutOptimization.cpp (inspected blob `eeffeb9c57241598867cfe50ddc3791a28263da7`); `OptimizeRelinearizationAnalysis.cpp` (blob `3f1e1d6343b4a6f8726bd8d058f8c476b3b1edbd`). Algorithm reference, not vendored source.
- Fhelipe: https://github.com/fhelipe-compiler/fhelipe/tree/891b3086bf6a144deebac79290801253b9cc510c/backend/src — `layout_hoisting_pass.cc`, `input_layout_pass.cc`, `targets/compile.cc`. Algorithm design reference only, GPL code not intentionally copied.
- OpenFHE: https://github.com/openfheorg/openfhe-development/blob/main/src/pke/lib/schemebase/base-leveledshe.cpp — `EvalFastRotationPrecompute`, `EvalFastRotation`. Algorithm design reference; exact external source revision for this reference should be pinned in a future audit.
- HECO: https://github.com/MarbleHE/HECO — related automatic batching work, not a runtime dependency.

The public repository owner/author has not yet been specified; add an accurate `CITATION.cff` and authorship information after confirmation. Preserve upstream citations and the University of Bristol usage-monitoring notice in MP-SPDZ's full license text.
