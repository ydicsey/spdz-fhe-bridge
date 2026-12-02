# Local pre-publication verification

This report is from the repository preparation turn, not the historical v2 experiment and not a hosted GitHub Actions run.

- Pinned offline archives verified by SHA256 and extracted. SDK rotation and HOIST patches applied. SNAP-only build patch initially used `-O2`, which exceeded the local tool limit; the final patch uses `-O0` for SNAP. The local build was resumed after interruptions and both native executables built successfully (`-O0 -g0` native C++). Upstream GitHub commit IDs for MP-SPDZ, Intel SDK and SNAP were also independently checked via the GitHub connector. Clean online checkout still needs hosted CI.
- 12 new fast planner tests, 45 upstream Kerngen tests passed. YAML parse and Python/shell syntax checks passed. These are not an Action runner validation.
- Native dense8 naive, BSGS and joint were compiled with the current CLI and executed/verified individually, same seed, all logical outputs agree. 4,520 / 2,660 / 2,414 P-ISA instructions; respectively 1757.68 / 908.635 / 828.374 ms reported CPU Modeler execution (single run each, debug). Do not use these as formal performance evidence.
- 7 bridge fault rejections, 5 native Mapper rejections and one wrong-key rejection passed; mixed normal/hoisted keys and reversed Galois order passed; cache on/off artifacts identical. 590-instruction arithmetic P-ISA and memory hash regression passed.
- Original P0 vector16 regenerated all three trace/P-ISA counts (17,728 / 1,108 / 590). The combined current scalar ciphertext test timed out at the tool level; both packed modes separately passed. This is not a new complete P0 benchmark. Historical full P0 evidence is separate in `evidence/p0/`.
- The new one-shot `run_suite.py` smoke run exceeded the local tool limit during compilation, so the individual commands were resumed and verified; no one-shot suite summary claimed. Full four-workload release build/benchmark and hosted online Actions have not run. The CI dependency file uses the SDK's declared Pydantic 1.10.22; local tests used installed Pydantic 2.13.5. Exact clean dependency installation and `-O2` native build are first-run CI verification items.

See summary.json and actual per-case logs/JSON. Machine-local repository paths in build logs were replaced with `<repository>`. No generated native binaries or test key fixtures are included.
