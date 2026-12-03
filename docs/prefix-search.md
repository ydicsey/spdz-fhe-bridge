# P6 prefix branch-and-bound

The v3 exact solver enumerates full assignments before certification. This
opt-in solver extends real SSA prefixes, including encrypted edge conversions,
and shares the original emitter and full certificate. It does not change
the supported degree-two source, cryptographic parameters, or shared-orbit ABI.

```bash
python tools/compile_layout_search.py cases/quadratic4_scalable.mpc \
  --mp-root .deps/mp_spdz --sdk .deps/intel_sdk/p-isa_tools \
  --mapper build/release/bin/program_mapper --out results/scalable \
  --batch 2 --input-family F --output-family F --max-keys 1 \
  --search-order prefix --node-budget 4096
python tools/verify_layout_search.py build/release/bin \
  .deps/intel_sdk/p-isa_tools results/scalable 2101
python scripts/run_layout_search.py --suite scalable --out results/scalable-suite
```

Each child adds one source SSA node, respecting fixed/auto endpoint constraints.
Shared cached conversions and RELIN are preserved. All cost is nonnegative.
A lower bound is emitted cost plus minimum future binary costs (12 ADD,
24 MUL; 0 matvec). Only strictly more expensive subtrees are cost-pruned.
Phase and key sets are propagated from actual emitted operations; an already
unqualified intermediate cannot become qualified by adding later operations.
Full certification at a leaf checks the original source, every typed boundary,
polynomial witnesses, exact sinks, component types, phase, keys and liveness.
The original certificate independently reconstructs the complete trace.
No pruning based on provisional liveness or assumed future noise.

DFS visits low-cost children first. Uniform/input-transition seeds may
supply an incumbent; each is checked like other leaves. Node budget measures
attempted prefix extensions, excluding seed trials. The search report
distinguishes unique complete plans in `assignments` from
`expanded_prefixes` and `pruned_prefixes` (subtrees, not leaf counts).
A complete search reports `finite-model-optimal`; otherwise it returns
`budget-limited-incumbent` only with a certified feasible plan. If no plan
is found before exhaustion it rejects with a distinct error. The previous
cost/exhaustive modes remain the small-graph ground truth. This is bounded
DFS, not polynomial-time graph optimization or a proven runtime optimum.

References: HEIR `lib/Transforms/LayoutOptimization/LayoutOptimization.cpp`,
blob [eeffeb9c57241598867cfe50ddc3791a28263da7](https://github.com/google/heir/blob/main/lib/Transforms/LayoutOptimization/LayoutOptimization.cpp),
functions `computeHoistingOptions` and `hoistOp`: explicit kernel/edge cost
comparison. Independent implementation. See ADR-013.

Validation submitted: exact small control agreement, deterministic exhaustion,
no-incumbent rejection, invalid budgets, larger synthetic DAG and native
three-branch graph with one evaluation key. Local execution unavailable;
hosted acceptance pending. No speedup claim until measured.
