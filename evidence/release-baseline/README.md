# Frozen release-mode CPU Modeler baseline

Observed 2026-12-02. Source head `1448cdabe3f5b6cd14a85f83fd393972c887a72a`; Actions PR merge checkout `ced077d840b15da7b7a1fc7e9a442dc8eac4b77a`. The two JSON summaries are extracted from successful job logs (timestamp prefixes removed; JSON reserialized, numeric values unchanged).

- [Benchmark run 46868585791](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46868585791), both jobs succeeded.
- [P0 job](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46868585791/job/143416421364), [artifact](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46868585791/artifacts/15598190104).
- [v2 job](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46868585791/job/143416421650), [artifact](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46868585791/artifacts/15597052937).
- [Companion correctness CI](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46868585755): success.

One warmup and three measured trials per strategy; two OpenMP threads; release -O2 -g0, Ubuntu 24.04. Raw samples, environment metadata and logs were uploaded to the linked artifacts (30-day retention); this directory preserves the summaries, not a copy of the artifact archives. Do not compare timing across separate runners. P0 is scalar immediate versus packed immediate/lazy for sumprod16 (26.44x execution, 12.18x Modeler wall). v2 is packed diagonal versus BSGS/joint on four matched workloads. Neither measures full end-to-end or physical hardware performance. The 100x goal remains unverified.

Historical observations only; future tests must regenerate results.
