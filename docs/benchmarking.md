# Benchmark and correctness protocol

## Baselines

- **P0**: original scalar-immediate ciphertext strategy, frozen `cases/sumprod16.mpc` with 16 logical lanes. `benchmarks/run_p0.py` reconstructs the earlier native graph and trace, runs scalar immediate / packed immediate / packed lazy using the same logical values and test key context. It validates native output coefficients and every slot, then compares medians. New representative workloads must have an independently correct matching scalar implementation before claiming 100×.
- **v2 controls**: naive packed diagonal, BSGS only, BSGS + Hoist. Four cases: dense8, dense16, sparse8, chain8. All use the same logical vectors, matrices, context, seed and CPU. Normal and inverse-target hoist evaluation keys are necessarily different. These comparisons isolate algorithm improvements on already-packed inputs, not P0 speedup.

## Commands

```
python scripts/run_suite.py --suite benchmark --out results/b1 --repeats 5 --warmups 1
python scripts/run_suite.py --suite benchmark --case matvec8 --out results/b2 --repeats 5 --warmups 1
python benchmarks/run_p0.py --out results/p0 --repeats 5 --warmups 1
```

Default build is release (`-O2` native mapper/modeler); debug is `-O0`. Keep OMP_NUM_THREADS=2 and OPENBLAS_NUM_THREADS=1. All strategies run in one invocation on the same runner, order rotated, warmups excluded from medians. The subprocess is new each time; this is not an in-process warmed hardware model. Keep both median and range/raw samples. `samples.json` preserves each trial. `summary.json` compares medians; `environment.json` records build and dependency metadata. Per-trial logs retained. Compile times include Python compiler and bridge plus Mapper for v2; P0 separately records Mapper time. `execution_ms` is the native modeler's reported arithmetic execution field; `wall_seconds` is Modeler subprocess duration including parser/fixture I/O and other Modeler overhead, excluding fixture generation and independent verification. Neither includes all client keygen, encryption/decryption/packing, transfer or physical accelerator latency. `mapper_seconds` in repeated v2 trials may hit cache, unlike fresh compile time.

## Acceptance

1. All strategies must pass logical semantics, native execution, independent coefficient and all-slot decryption comparison; compare logical outputs across modes. Stop on mismatch, not merely return code.
2. CI deterministically gates P-ISA counts for the pinned v2 context, cache ON/OFF, wrong-key rejection, and historical arithmetic P-ISA/memory hash regression. Changes to legitimate cost or emitted order must be explained and new reference values reviewed. No timing thresholds on shared runners.
3. Report `speedup = median(T_scalar_P0) / median(T_optimized)` for each matched workload and agreed metric. ≥100× on Modeler execution is a useful intermediate result, not end-to-end hardware acceptance. For final claim include client and transfer costs or clearly define a reproducible evaluator-only metric, and report end-to-end separately. No ratios across different workloads or static count as runtime.
4. Never claim production FHE security or general MPC equivalence using synthetic BGV parameters. Report HBM/hardware as unverified until actually executed and checked.

Historical experiment data in `evidence/` are read-only research evidence, not freshly generated results. `docs/v2-research-report.zh-TW.md` contains old paths; use current README commands instead. The new run drivers create fresh outputs, never fabricate regression flags from historical files.

## Hosted baseline runs

The Benchmark workflow runs both comparison families on pull requests that change the benchmark workflow or either benchmark driver (three measured repetitions and one warmup). Each family runs on its own hosted runner; compare strategies only within a family and workload, never across jobs. Manual dispatch still selects one family and a repetition count. The workflow publishes distinct artifacts per family, commit, run and attempt, with raw samples, summaries, environment metadata and logs. No timing threshold is applied. A completed workflow is not evidence of 100× unless the measured results support that metric.

## P0 scaling (64 / 128 / 256 lanes)

`python benchmarks/run_p0.py --width 128 --out results/p0-128 --repeats 3 --warmups 1`

The 16-lane source is unchanged. The other `.mpc` files change only the four input widths. Each comparison compiles the actual MP-SPDZ graph after native DCE and executes the whole scalar or packed P-ISA program in one native Modeler invocation per trial; no scalar lane extrapolation or summed subprocess timings. Expected deterministic counts are `1108 * width` / `1108` / `590`; native counts are asserted, not inferred as runtime. The oracle checks every coefficient, all slots, complete logical output coverage and equality across strategies. The same input seed and boundary lane are used within a comparison. A streaming fixture writer avoids constructing a giant Python JSON object; it preserves the native schema and byte representation, not the measured Modeler arithmetic. Native time still excludes fixture creation and client/physical hardware costs.

The P0 SIMD Scaling workflow runs 64, 128, and 256 separately, one warmup and three measured trials for each strategy. Each width must fit the hosted runner's memory/time budget; a failed or incomplete width is not a passing result. Modeler memory grows with full-width scalar register allocation. Do not extrapolate a failing width or compare wall times across runners. `100x_modeler_execution_observed` is a measured intermediate flag, not end-to-end acceptance.


## Programmability acceptance (proposed)

The primary mission is reducing FHE application development complexity. This evaluation complements, and never replaces, the existing correctness and performance protocol. No developer-experience measurements have been collected by this documentation change.

Compare equivalent applications (public matvec, linear chain, dot product, quadratic and branching graphs, then additional qualified workloads) in the MP-SPDZ bridge and a pinned direct Intel SDK or conventional FHE-library implementation. Match input/output semantics, numerical domain, threat/ownership contract and feasible parameter context; document any unavoidable differences. Include build/setup separately from application implementation and identify unsupported cases rather than dropping them.

| Metric | Proposed measurement / direction |
|---|---|
| Application source complexity | Report nonblank noncomment application lines and FHE-specific calls; include required configuration separately. |
| Manual FHE decisions | Count mandatory packing, layout, rotations, key selection, RELIN, levels and kernel decisions; target zero for supported default paths. |
| Source portability across strategies | Same source hash across valid optimization choices; record any required source changes. |
| Time to first correct result | Record setup, implementation, debugging and execution separately; use a documented task and comparable experience, repeat where feasible. |
| Frontend coverage | Report supported/qualified and rejected types, operations and representative workloads against a versioned coverage inventory. |
| Diagnostics | Check unsupported operations and infeasible plans fail closed with actionable source/operation context; no silent semantic changes. |
| Correctness and performance | Apply existing independent correctness gates and matched timing protocol; report throughput, latency and scope separately. |

Record tool versions, source/config hashes, task definitions, raw observations and limitations. Do not infer developer time from source lines or P-ISA counts. A simple unified CLI and automated strategy selection are goals, not current acceptance claims. Report partial and failed tasks explicitly; never weaken cryptographic or correctness constraints to improve usability metrics.

The [v4.2 score acceptance](score-acceptance.md) supplies one reproducible
application workflow, first verified artifact time and a paired CPU online
comparison against a matched scalar P0 control.
