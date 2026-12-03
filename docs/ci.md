# CI policy

The required pull-request entry point is **CI** (jobs `planner` and `native-correctness`).
A PR runs the full Python unit test suite once, bootstraps and builds the pinned native
tools once, and runs the native correctness checks sequentially in isolated result
directories on the same runner. This avoids reusing compiled binaries across machines.
Native binary SHA-256 checks and per-suite evidence are uploaded even on failures
where files are available. The job is not successful if any validation step fails.

| Trigger | Coverage |
| --- | --- |
| Pull request | Native smoke/deterministic instruction, encrypted ABI, quadratic IR, semantic layout core, global fusion, both nonlinear batch cases at original batch sizes, P6 hybrid-small/core/scalable, P0 width 16 |
| Push to main / standard manual CI | Same, with full native suite, semantic layout stress and P6 hybrid-large |
| Nightly (18:23 UTC) / manual CI with full_performance | All main checks, one warmup and three measured repetitions, full V2 benchmark and P0 scaling at widths 64/128/256 |
| Individual manual workflows | Original specialized regression and benchmark suites, with their full sample counts and separate artifacts |
| Release tag | Existing release candidate verification and packaging |

Correctness runs use one measured repetition and no warmup where the original harness
supports those switches. Assertions, independent verification, fixed instruction counts,
negative cases and the extra correctness seeds in the harnesses are unchanged.
Single samples are not performance acceptance evidence; use nightly or manual benchmarks
for repeated measurements. The P6 core/scalable harnesses retain their fixed two seeds.

All Actions are SHA pinned and use Node 24. Dependabot groups GitHub Actions updates.
Native tool setup checks the preinstalled tools first and bounds APT fallback.
The individual manual workflows intentionally retain their own build so they remain
independently reproducible. CI's shared build is scoped to one run, not a cross-commit cache.
