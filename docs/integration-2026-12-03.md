# Compiler integration audit (2026-12-03)

Status at preparation: **candidate, not merged or qualified by this document**.
Main was `be4077399376827b487c684e967ba2e21a0c1d7c`.
Follow ADR-008; current candidate native/stress and repeated CPU online checks
must finish successfully before a merge. No self-approval or protection bypass.

## Historical stack already included in main

GitHub compare and local ancestry checks show zero commits missing from main:

| PR | Original head included in main |
| --- | --- |
| #3 | `13d5013812e12eb00fcfa7a394dd5f5f3ddc3caf` |
| #6 | `17749be84bcc8a2288542a9d31fd26a98bd5de9a` |
| #7 | `0d9e40b153228c9a9288abc12fc8346eb6bf02ef` |
| #9 | `4437f129cb1f581680360ed88799953acabc5da4` |
| #11 | `1b80946be7abcff77d7d48673943eee94ee3581d` |
| #13 | `9fa2d8ab8e8e0607096ffb9fc0b8d7ec47c6fe0d` |
| #15 | `4b55bca35fc743c7adb1f24637f3430d767034c2` |

These were included through integration PR #16; do not merge them again or
rewrite their stack. Retain their original references and evidence.

## Candidate parents and scope

| PR | Head retained as ancestor | Scope |
| --- | --- | --- |
| #39 | `809260b1399c62c4055821d1b11bf67ea5dfae61` | Change classification and exact trusted native cache |
| #32 | `35c2cc283e16dcdd8f7f70e24fd9746af89cdae1` | Isolated preserved-boundary structural linker repair |
| #34 | `32f5b546e3e1a375f80b78518d9cdb79e810124f` | Standalone terminal BGV 3-to-2 primitive |
| #28 | `7a233376281b8b504655e4bfd3a5d6e55fded71d` | Opt-in HE row lifetime scheduling |
| #30 | `39cf864a44689ceb34dff495438dc7896dc2f630` | Opt-in identity diagonal decomposition, stacked on #28 |
| #36 | `d61b62e3db46a90da0d02dff73500307af4026da` | Input-only CPU online transaction and independent post-timer verification |

Use a merge commit with the original branch heads as parents, preserving
#28 through #30. Resolve additive architecture/ADR/AGENTS sections by retaining
both contracts. No branch deletion or force push. An integration PR keeps
the mutually dependent native validation on one reviewable tree.

## Review findings and validation

- #39 PR CI [47049504774](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47049504774)
  checked out merge candidate `e1326aa5fdf93c85dcbdfe9232927849faba7594`.
  Cold native build and correctness passed; stress/hybrid-large were skipped.
  Full manual CI [47087030907](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47087030907)
  was requested on exact head `809260b`; its outcome must be checked separately.
  Main-only seed and a later exact warm hit require post-merge hosted evidence.
- #36 [46912985729](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/46912985729)
  failed in both cases: a double-escaped digit class failed to parse the native
  execution time. Repair with a single finite/nonnegative measurement parser;
  reject missing, duplicate and invalid measurements, preserve native logs.
  Eleven positive/negative parsing tests passed locally. No new timing claim.
- All 162 integrated Python tests passed locally after the parser repair;
  Python compilation and diff whitespace checks passed. Native validation is
  hosted on Linux; no local Windows native execution is claimed.
- CI adds stress/hybrid-large and the new lifetime, diagonal, terminal, HBM and
  online regressions to each code PR. The dedicated online workflow keeps
  original dense128/branches64 sizes and 1 warmup + 3 measured repetitions.
- Review retains Apache-2.0, LICENSES, notices, the upstream lock and SDK
  attribution. No GPL implementation was imported; no new opcode, copied SDK
  tree, real key/input, native binary, or result cache is included.

HBM output remains diagnostic, Galois hardware routing unqualified. Terminal
modulus is not composed into the compiler. Lifetime is a component proxy;
diagonal remains opt-in with no runtime speedup claim. CPU online excludes
compilation, independent verification and physical device/network transport.
Begin the independent v4 Unified Driver PR only after this integration passes.

## Integration progress ledger

- PR #39 merged with ancestry preserved as `f88a51860ef0f74ed3d20d71527f2202dd2ab42f` after
  current-merge PR CI and exact-head full manual CI `47087030907` succeeded.
- Documentation-only hosted probe #41 / `47088860298` behaved as expected
  (`documentation_only=True`, planner/native skipped), then closed unmerged.
- Historical #3/#6/#7/#9/#11/#13/#15 closed as already included; no duplicate merge.
- Initial #40 candidate `e59f2736cefe3310ccf79214aec8affa9164503b`, tree
  `3ebe67969f1b9269dde0621b81749f745e754330`, passed dedicated HBM
  `47088374887` and terminal modulus `47088374860` (4 trials, 262144
  coefficients, 65536 slots). These observations do not qualify a later SHA.
- Merge current main into the integration candidate to retain the #39 merge
  itself in ancestry; rerun final-head/merge-tree CI and repeated online checks.
  Main cache seed and warm-hit verification remain pending at this update.

## Final qualified integration evidence

- #39 merged as `f88a51860ef0f74ed3d20d71527f2202dd2ab42f`; #40 merged as `1de86c9473cefc42b53ed1d82e4ebc7c13fe737f`. Tested #40 head `c9740f062bc9907e283bdebbc3665544ae71be7a`, merge candidate `2c979524f6fed59f854104cf29827be6eee89dbb`; main tree exactly `9ab4357f676dc3a48241ccacfafc99ea4f906f73`. All original compiler PR heads remain ancestors; #30 closed as included without another merge.
- Current candidate [CI 47089678440](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47089678440), [HBM 47089678365](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47089678365), [terminal Mod 47089678376](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47089678376), and [CPU online 47089678369](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47089678369) all completed success. CPU cases each had 12 verified trials; local-file transaction ratios 44.7555x dense128 and 35.2888x branches64, below 100x and not physical E2E.
- Main push [47092992250](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47092992250) and full manual main [47095568627](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47095568627) completed success, including all integrated correctness/stress paths.
- Main saved `native-v1-151edd4e3bc331456e0173bc44183775dcdf6c64c9d29cf62a1e1411313bbe8b`. [Diagnostic restore replica 3](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47096874765/job/144220076812) restored that exact key, checked both executable/CMake digests and dynamic libraries, and passed 3 restored-binary native smoke trials. [Artifact](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47096874765/artifacts/15714246365) records the actual key inputs and result. Diagnostic commit `e8aef1b` adds only a temporary workflow; all original cache inputs/compiled-source files match qualified main. No cache save from the diagnostic branch.
- Earlier full warm attempts passed correctness but missed: different image versions and differing Azure/AWS kernel/cloud package inventories (even under the same displayed image label) deliberately change the exact identity. Preserve this conservative invalidation; do not call these misses warm hits or loosen the key. The separate exact restore is the positive evidence.
- Original license/notices, synthetic-only fixtures, source exclusions and review/protection rules were retained. No self-approval, bypass, force push, duplicate historical merge or release. The independent v4 PR begins from this verified integration.
