# BGV terminal output-level planning

Priority 6, ADR-018. This is a constrained test-context planner, not general
BGV parameter selection. Only a two-component terminal 3-to-2 RNS drop
is qualified; no security estimator or reduced-level key switching.

The pinned native Kerngen Mod (p-isa_tools/kerngen/pisa_generators/mod.py,
Mod.to_pisa, MOD_QLAST) implements correction with the last limb. For each
component c_k, delta_k = [-t^-1*c_k] mod q_last in coefficient representation,
and c'_k = (c_k+t*delta_k)/q_last over the remaining RNS product.
The plaintext factor becomes f*q_last^-1 mod t; decrypt must undo it.
For the fixed ternary secret, sufficient coefficient phase bound is
ceil((B+t*(q_last-1)*(1+N))/q_last). Reject if it exceeds Q'/2.
Retain exact integer arithmetic and the original phase qualification.
Do not reset a post-evaluation phase bound to the fresh-input bound.

Enumerate keep-three versus terminal drop-to-two, satisfying extra PISA
and output coefficient byte budgets. Minimize output limbs, then cost.
One native drop adds 140 PISA; 393216 -> 262144 dense u32 coefficient
bytes per two-component ciphertext. This is a 33.33% reduction in payload,
not a measured transport speedup. No change to q/t/N or input security.

The Mapper CSV parser does not register standalone mod (local reproduced
parse failure); the isolated native experiment uses the actual Kerngen
Mod object with explicit Polys input/output levels. Native Functional
Modeler validates all coefficients against an independent full-ring
drop oracle, and all decrypted slots against the original message after
factor correction. Fresh and independently relinearized square inputs,
two seeds each, local Debug: four trials passed, 262144 coefficients,
65536 slots. Four planner tests passed. No native composed graph or
lowered-level keys are claimed.

```bash
python -m pytest -q tests/test_level_modulus.py
python tools/level_native.py build/release/bin .deps/intel_sdk/p-isa_tools results/level-NEW
```

Hosted dedicated regression pending. General in-DAG level scheduling,
scale-alignment before addition, reduced-level key switching, Mapper
registration and production security qualification remain open. See
evidence/v4-level-local.json and ADR-018.
