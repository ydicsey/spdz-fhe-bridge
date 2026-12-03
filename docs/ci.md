# CI policy

The required pull-request entry point is **CI** (jobs `planner` and `native-correctness`).
A lightweight `changes` job classifies the actual Git diff. Only a nonempty diff limited to approved Markdown documentation skips planner and native validation; unknown paths, executable documentation, mixed changes, missing bases and manual/nightly runs validate normally. A code PR runs the full Python suite once and uses an exact native cache hit or builds once, then runs the existing correctness checks on one runner.
Native binary SHA-256 checks and per-suite evidence are uploaded even on failures
where files are available. The job is not successful if any validation step fails.

| Trigger | Coverage |
| --- | --- |
| Pull request | Native smoke/deterministic instruction, encrypted ABI, Unified Driver explicit-field regression, quadratic IR, semantic layout core/stress, global fusion, both nonlinear batch cases at original batch sizes, P6 hybrid-small/hybrid-large/core/scalable/lifetime/diagonal, terminal modulus, HBM structural regression, CPU online dense128/branches64, P0 width 16 |
| Push to main / standard manual CI | Same, with full native suite |
| Nightly (18:23 UTC) / manual CI with full_performance | All main checks, one warmup and three measured repetitions, full V2 benchmark and P0 scaling at widths 64/128/256 |
| Individual manual workflows | Original specialized regression and benchmark suites, with their full sample counts and separate artifacts |
| Release tag | Existing release candidate verification and packaging |

Correctness runs use one measured repetition and no warmup where the original harness
supports those switches. Assertions, independent verification, fixed instruction counts,
negative cases and the extra correctness seeds in the harnesses are unchanged.
Single samples are not performance acceptance evidence; use nightly or manual benchmarks
for repeated measurements. The P6 core/scalable harnesses retain their fixed two seeds.
The dedicated CPU online workflow retains one warmup and three measured repetitions.
HBM tests remain structural and diagnostic; terminal modulus remains standalone.
Integration evidence and ancestry are tracked in [the integration record](integration-2026-12-03.md).

All Actions are SHA pinned and use Node 24. Dependabot groups GitHub Actions updates.
Native tool setup checks the preinstalled tools first and bounds APT fallback.
The individual manual workflows intentionally retain their own build so they remain
independently reproducible. CI also restores an exact native executable cache keyed by the upstream lock, all patches and third-party files, build/bootstrap/setup scripts, CI definition, requirements, compiler/linker/CMake versions, installed package versions, runner image, OS and architecture. The cached manifest verifies both executables and CMake metadata; dynamic dependencies are checked before reuse. Invalid/missing entries fall back to a clean build. Only successful main push validation saves cache entries; PRs never save them. No prefix fallback. Nightly and full-performance manual runs always build clean. Pinned upstream bootstrap still runs on code changes. Cache hits across runner images are deliberately conservative. Correctness coverage is unchanged.

The Unified Driver regression uses two seeds on six source/batch combinations and explicit rejection cases. Artifacts include its decision, unified manifest, certificate and prime schedule. Hidden generated staging directories are included only through the existing explicit metadata/log patterns so failure diagnostics survive; no fixture/key material or arbitrary hidden repository file is selected.
