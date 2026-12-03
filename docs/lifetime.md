# HE lifetime scheduling

P6 used the order of source SSA emission to estimate live components. A
multi-branch graph may keep several branch results and temporary ciphertexts
alive while unrelated rows could instead finish an output. This opt-in pass
preserves the complete HE row multiset and all RAW dependencies. Since the
emitter is SSA, there are no overwritten ciphertext names. HOIST is an
atomic multi-output row. For each ready row count output components before
freeing all inputs whose last use occurred. Keep final sinks alive.

Candidates: original order, output-driven dependency DFS in two orders,
and ready-list release/critical-path ordering (for at most 2048 rows).
Select minimum peak live components, then sum of live components after each
row, then stable candidate order. Original order ensures no regression in
the chosen proxy. This is bounded heuristic scheduling, not globally
optimal pebbling, native register allocation or hardware cycles.

The schedule participates in candidate resource qualification and the
existing full certificate. A scheduled artifact must match exact
deterministic re-emission, including original row contents, permutation and
metadata. All nonlinear witnesses, phase bounds, key budget and native
coefficient/all-slot checks remain. The P6 source-order default is unchanged.

```bash
python -m pytest -q tests/test_lifetime.py
python scripts/run_layout_search.py --suite scalable-lifetime --out results/lifetime-NEW
```

Compare source-order and lifetime at identical batch, endpoints, source
bytecode and key constraints. Native counts and outputs must agree; report
proxy, execution and Modeler wall independently. Native SDK scheduling
still occurs later. Source references and design in ADR-015.
