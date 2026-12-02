# Cost-aware public matrix fusion (experimental v3)

`--mode global` is opt-in; `joint`, `bsgs`, and `naive` remain unchanged.
The existing native MP-SPDZ parser proves a single input, a square public-constant matrix chain, a final-only reveal, and fixed width/layout. It rejects secret matrices, nonlinear operations, branches, and additional outputs. No SDK patch or P-ISA instruction is added.

For a contiguous interval [i,j), compute the product `A[j-1] ... A[i] mod 65537` with int64 arithmetic reduced at every multiplication. The supported width bound (64) makes canonical residue dot products fit in int64. For each interval, reuse the v2 sparse-aware BSGS/hoist planner to estimate P-ISA cost. Dynamic programming minimizes the sum of interval costs; ties favor fewer blocks, then deterministic boundaries. The unfused partition is always feasible. This is an exact minimum **under the existing additive instruction-count model**, not an exact runtime or noise optimum. A chain can densify, so fusion is not mandatory. The 8-wide sparse regression uses two matrices with active diagonals {5,6} and {0,4}; their separate cost is 1,860 vs 1,872 fused, so the optimizer keeps two stages.

The emitted trace is certified against the original, unfused `src` (all basis vectors, modular equality); original MP-SPDZ bytecode is preserved. `verify.py` also computes the expected plaintext independently from the original stages, compares native coefficients and decrypts every slot. This is limited-domain correctness, not a cryptographic parameter/noise proof. No unverified layout conversion or intermediate reveal is allowed.

```bash
python -m pytest -q tests
python benchmarks/run_fusion.py --out results/fusion --repeats 3 --warmups 1
```

Paired benchmarks: existing `chain8` (v2 4,828 → global 2,414 P-ISA), sparse counterexample (1,860 both). Deep 4/8/16/32-stage cases use global-only native correctness and record the estimated unfused P-ISA cost; no unfused runtime ratio is reported because the fixed test context's noise budget for these unfused chains is unproven. Native correctness failures stop the workflow. Future work: level/noise constraints, general graph fanout, layout propagation and measured hardware-aware cost. Do not multiply speedups across workloads.
