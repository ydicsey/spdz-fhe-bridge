# SPDZ-FHE Bridge

**Making fully homomorphic encryption easier to program through MP-SPDZ's high-level programming model and an optimizing compiler targeting Intel HERACLES P-ISA.**

Our primary goal is to reduce application development complexity by reusing MP-SPDZ's compilation infrastructure and automating FHE-specific decisions in the Intel backend flow. We investigate the native compilation flow, VM instructions, types and optimization passes for semantically valid reuse or adaptation. Correctness is mandatory; arbitrary MPC protocol translation is not assumed. See the [frontend coverage roadmap](docs/frontend-coverage.md) and [programmability evaluation plan](docs/benchmarking.md#programmability-acceptance-proposed).

[繁體中文說明](README_zh-TW.md) · [Compiler v2 research report](docs/v2-research-report.zh-TW.md) · [Benchmark protocol](docs/benchmarking.md) · [Agent instructions](AGENTS.md)

This is an independent research project, not an official MP-SPDZ or Intel product. Experimental alpha; no production cryptographic security guarantee. The research target is **≥100× measured runtime improvement over the original scalar-immediate prototype** on matched workloads. CPU Functional Modeler batch-throughput experiments have exceeded 100× on matched scalar-immediate comparisons; the full client-to-hardware end-to-end target remains unmeasured. Neither static instruction ratios nor predicted hardware cycles are runtime measurements.

## Current v3 development and measured evidence

See the living [architecture and eight-pass inventory](docs/architecture.md), [decision log](docs/decisions.md), and [P6 global layout](docs/global-layout.md). The sections below describe the original v2 CLI and historical experiments; opt-in v3 paths add typed layout conversion, bounded quadratic graphs, feature-major batching and bounded joint layout/RELIN search. On hosted Release runs, the matched dense128 and branches64 nonlinear workloads observed 131.80× and 102.72× Modeler execution speedups respectively ([historical summaries](evidence/release-nonlinear/README.md)). P6's matched fixed-endpoint 32-example hybrid case observed 1.75× over the uniform layout ([P6 summaries](evidence/release-p6/README.md)). These results are batch throughput, not single-example latency, full end-to-end acceptance or physical hardware validation. The integration candidate must independently pass its own checks.

## v4 Unified Driver prototype

After the pinned setup/native build, compile a trusted supported application without choosing an optimization mode:

```bash
./fhecc cases/chain8.mpc --contract bgv-test-65537-logical-v1 --out results/unified-NEW
./fhecc cases/public_dot4.mpc --contract bgv-test-65537-public-dot-v1 --out results/dot-NEW
./fhecc cases/public_score4.mpc --contract bgv-test-65537-public-dot-v1 --out results/score-NEW
```

The explicit contract binds native/frontend arithmetic to Z/65537Z and one party-0 logical input vector; it does not assume general integer/fixed-point or production runtime semantics. The driver selects qualified linear/fusion, quadratic, feature-major or P6 paths, verifies them natively and publishes a manifest/certificate only on success. Existing research CLIs remain. See [contract, ABI, limits and regression](docs/unified-driver.md) and the [completed integration evidence](docs/integration-2026-12-03.md).

The public dot contract accepts a compile-time weight row, an optional public scalar bias and one final residue. The manifest gives the scalar's output lane and period.

## Architecture (original v2 path)

```mermaid
flowchart TD
    A[Trusted MP-SPDZ .mpc] --> B[Native MP-SPDZ compiler: scope, DAG, DCE, MATMULS]
    B --> C[Post-DCE graph and bytecode identity check]
    C --> D[Bridge: public constant analysis and fixed BGV layout]
    D --> E[Joint BSGS / sparse diagonals / same-source hoisting search]
    E --> F[Type and basis-equivalence certificate]
    F --> G[HE trace CSV + key/layout manifest]
    G --> H[Patched native Intel Program Mapper and Kerngen]
    H --> I[Combined P-ISA + memory metadata]
    I --> J[Native Functional Modeler]
    J --> K[Independent coefficient oracle and all-slot decryption]
    I -. experimental .-> L[Assembler / scheduler / HBM linker]
```

The MP-SPDZ Python compiler is reused, not its C++ MPC execution protocol. FHE inputs are under one test key; secret shares are **not** ciphertexts. HEIR and Fhelipe inspire layout and BSGS choices; OpenFHE inspires rotation hoisting. Intel's native polynomial kernels, cache, namespace and modeler remain the backend. The high-level `HOIST` operation is an extension, not a new P-ISA opcode.

## Current implementation

| Area | Status |
|---|---|
| Native MP-SPDZ post-DCE extraction and bytecode equality | Validated on supported programs |
| v2 automatic BSGS and Hoisting parameter search | Validated on square public matrix × secret vector and linear chains |
| Intel native ROTATE / multiple key binding / HOIST kernel | Validated in fixed test context with patches |
| Exact logical linear-map certificate and independent ciphertext checks | Implemented |
| Earlier scalar / packed immediate / packed lazy RELIN | Separate frozen vector16 baseline harness |
| General encrypted matrix-to-matrix, arbitrary loops, CKKS, multi-key MPC | Not supported by v2 CLI |
| HBM linking and hardware execution | Not validated; known linker failure |
| ≥100× full end-to-end runtime acceptance | Open research target; matched CPU Modeler batch throughput demonstrated |

The v2 CLI accepts a single basic block, a single secret vector, compile-time-proven public square matrices, compatible sequential matrix-vector products and a final reveal/print. Width is a divisor of 8192, between 2 and 64; native ciphertext validation so far is at 8 and 16. Test arithmetic is modulo 65537 with N=16384, 3 active RNS limbs and 1 special limb. Values use a repeated Galois orbit, with the other orbit zero. The prototype is not a substitute for MP-SPDZ's complete integer semantics, party model, or security guarantees. Unsupported operations fail closed.

## Quick start (Linux)

Required: Python 3.13, CMake 3.22+, GCC/C++17, GNU make, OpenMP, Git, patch, network access for pinned upstreams. GitHub workflows target Ubuntu 24.04 and Python 3.13.5. Do not run untrusted `.mpc` files: MP-SPDZ evaluates Python source at compile time.

```bash
sudo apt-get install -y build-essential cmake git patch python3-venv
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/bootstrap.py
scripts/build.sh release
python -m pytest -q tests
python scripts/run_suite.py --suite smoke --out results/smoke
```

Bootstrap checks out exact upstream Git commits; verifies JSON archive and vendored argmap header hashes; applies rotation, HOIST and SNAP build patches. It refuses a nonempty `.deps` to avoid mixing source versions. Local uploaded research archives can be used instead:

```bash
python scripts/bootstrap.py --offline-dir /path/to/original-archives
```

This is an alternative to online bootstrap, not a second step. File names and SHA-256 are in `upstreams.lock.json`. `.deps/`, `build/` and `results/` are ignored. The SDK's optional protobuf/HDF/OpenFHE data format integration is disabled; its Python Kerngen remains in use. Build the native binaries with `scripts/build.sh debug` for `-O0`, or `release` for `-O2` (C++ assertions retained; SNAP object uses `-O0` for bounded build time). Avoid `python -O` / `PYTHONOPTIMIZE`: the test harness intentionally uses assertions.

## Compile an application

```bash
python tools/compile_mpc.py cases/matvec8.mpc \
  --mp-root .deps/mp_spdz \
  --sdk .deps/intel_sdk/p-isa_tools \
  --mapper build/release/bin/program_mapper \
  --mode joint --out results/my-program
```

Use a new/empty output directory. `--mode naive|bsgs|joint` selects strategy; `--cap 1..8` bounds the number of outputs per HOIST kernel (1 disables grouping). Key outputs: `program.bc`, `graph.json`, `candidates.json`, `plan.json`, `trace.csv`, `trace_pisa.csv`, `trace_pisa.tw.mem`, `manifest.json`. The manifest records context, layout, key convention and hashes. This command compiles and checks logical equivalence; it does **not** encrypt/decrypt or execute the P-ISA. Use `run_suite.py` for the native execution and independent verification.

## Correctness and performance

```bash
# All four v2 workloads, native regressions, negative tests, cache/key tests
./reproduce.sh results/full
# Repeated paired comparison, on the same CPU runner, after one warm-up
python scripts/run_suite.py --suite benchmark --repeats 3 --warmups 1 --out results/bench-v2
# Original vector16 scalar P0 vs packed controls, separately
python benchmarks/run_p0.py --repeats 3 --warmups 1 --out results/bench-p0
```

Use `--build debug` (or `BUILD_MODE=debug` for reproduce) if you built debug binaries. All test keys are deterministically regenerated synthetic fixtures. No keys, large ciphertext fixtures or caches belong in the repository. Negative tests must fail for the intended reason; a native validation failure is not a speed result. Historical artifacts live in `evidence/`; new runs create `results/` from scratch. See [benchmarking](docs/benchmarking.md).

Historical v2 results from the prior experiment (CPU Functional Modeler, `-O0`, one paired timing per strategy, not a hardware result):

| Workload | Naive packed P-ISA | BSGS | BSGS + Hoist | Naive / joint Modeler time |
|---|---:|---:|---:|---:|
| Dense 8×8 | 4,520 | 2,660 | 2,414 | 1.93× |
| Dense 16×16 | 9,672 | 4,092 | 3,846 | 3.80× |
| Sparse 8×8 | 3,232 | 1,992 | 1,920 | 1.78× |
| Two-layer 8×8 | 9,040 | 5,320 | 4,828 | 2.09× |

The earlier vector16 P0 experiment observed 17,728 / 1,108 / 590 P-ISA and 30.55× Modeler execution improvement (scalar vs packed lazy). These data are historical, not a new CI run. v2's naive packed baseline is different from P0; do not multiply ratios across workloads. The P0 harness intentionally uses the earlier strategy, not the v2 public-matvec CLI.

## GitHub Actions / releases

| Workflow | Trigger | Gate / output |
|---|---|---|
| `CI` | Pull request, push to main, manual | Planner tests; clean pinned native build; native correctness, cache/key and count regressions; logs even on failure |
| `Benchmark` | Manual | Choose v2 or P0; repeated warm-up/measurement, JSON report with environment and speed ratios |
| `Release candidate (CD)` | Maintainer-created `v*` tag | Requires owner-selected LICENSE, full native correctness; source-only tarball, manifest, SHA256SUMS as Actions artifact |

Workflow tokens are read-only, checkout credentials are not persisted, actions are pinned by SHA. No automatic public release or package publishing; a maintainer reviews the candidate and publishes manually. GitHub runner timing is noisy, so CI gates deterministic instruction counts and correctness, not a fixed wall-clock speedup. Hosted Actions have run on development PRs; see [release-baseline evidence](evidence/release-baseline/README.md), [nonlinear evidence](evidence/release-nonlinear/README.md), [P6 evidence](evidence/release-p6/README.md), and the exact integration PR checks. [Local pre-publication verification](evidence/preflight/README.md) is historical.

## Repository layout

```text
 tools/                 Bridge CLI, graph probe, planner, native test oracle
 cases/                 Trusted synthetic .mpc workloads
 scripts/               Pinned bootstrap, C++ build, correctness and v2 benchmark
 benchmarks/            Frozen P0 benchmark runner
 patches/               Intel rotation, HOIST, SNAP build, experimental assembler fix
 tests/                 Fast planner tests and deterministic fixtures
 evidence/              Prior measured reports (not CI inputs)
 docs/                  Architecture, methods, roadmap, research notes
 third_party/argmap/    Small pinned upstream header and license
 LICENSES/              Preserved upstream license notices
 .github/               CI, benchmark, release candidate and templates
 AGENTS.md              AI agent / contributor instructions
```

## Roadmap

1. Establish hosted CI and clean release-build reproducibility.
2. Resolve HBM linker and verify actual Galois hardware routing; keep the assembler patch experimental until validated.
3. Global layout selection, public matrix fusion, layout conversion and general DAG hoisting.
4. Level/noise/representation constraints and hardware-aware cost model.
5. Matched scalar P0 benchmarks across representative workloads and ≥100× measured acceptance, including clear end-to-end timing scope.

## Licensing and acknowledgements

Upstreams are fetched separately at pinned commits; this repository preserves original license notices and distributes minimal patches plus the pinned argmap header. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [references](docs/references.md). The repository owner approved **Apache-2.0** for the independently developed Bridge code on 2026-12-02. See [LICENSE](LICENSE), [NOTICE](NOTICE), and [ADR-012](docs/decisions.md#adr-012-apache-20-license-adoption). Third-party code and patches retain the applicable upstream terms, copyright and attribution notices. The approval does not establish rights to license material owned by others. The release workflow requires an actual `LICENSE`; source/binary redistribution and release review still apply.
