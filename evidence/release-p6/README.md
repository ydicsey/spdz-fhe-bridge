# Hosted P6 release evidence

Observed 2026-12-02 at head `4b55bca35fc743c7adb1f24637f3430d767034c2`. [Run 46896726172](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46896726172) succeeded in all three jobs. JSON extracted from successful job logs with timestamp prefixes removed and reserialized, numeric values unchanged. These summaries are not full raw artifact archives or a PASS on the integration candidate.

- [Core](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46896726172/job/143515026273): 6 trials.
- [Hybrid small (2 samples)](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46896726172/job/143515026648): 8 trials; uniform/global 4292/2636 instructions, 215.393/142.782 ms median Modeler execution, 1.51x.
- [Hybrid large (32 samples)](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46896726172/job/143515026650): 8 trials; uniform/global 4292/2636 instructions, 154.329/88.3401 ms median execution, 1.75x.

22 native trials, 8,060,928 coefficient checks and 1,343,488 slot checks. Fixed-endpoint matched comparisons only; core is correctness-only (different endpoints). No scalar P0, end-to-end, physical hardware, or general security claim. See original workflow artifacts for complete evidence.
