# Hosted matched nonlinear release evidence

Observed 2026-12-02, source head `9fa2d8ab8e8e0607096ffb9fc0b8d7ec47c6fe0d`. These JSON summaries are extracted from successful GitHub Actions job logs (timestamp prefixes removed and JSON reserialized, numeric values unchanged).

- [Feature Batch run 46889317000](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46889317000): both native jobs succeeded.
- [dense128 job](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46889317000/job/143488795098).
- [branches64 job](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46889317000/job/143488795621).
- [CI](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46889316530) and [Quadratic IR](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46889316914): success.

One warmup and three measured repetitions per mode; release -O2 -g0, two OpenMP threads. Full scalar execution, no extrapolation. The summaries preserve historical observations, not the complete uploaded artifact archives. All coefficients and slots checked. Compare strategies only within each workload/runner. Dense128: 131.80x Modeler execution, 303.09x Modeler wall. Branches64: 102.72x execution, 148.00x Modeler wall; 1.60x execution over packed immediate. These are matched batch throughput, not single-example latency, physical hardware or end-to-end acceptance. No new test PASS claim from historical data.
