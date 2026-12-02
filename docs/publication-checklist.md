# First public push checklist

1. Owner creates public repo `spdz-fhe-bridge` (or chosen name), default branch main. Prefer empty repo (no generated README/.gitignore), choose/confirm license separately. Description/topics in `repository.json`. Owner grants collaborator/app access appropriate to push or PR; no access token in chat or files.
2. Owner confirmed Apache-2.0 for independently developed Bridge code on 2026-12-02. The formal `LICENSE` uses the standard text, with `NOTICE` and unchanged upstream license copies; see ADR-012. Preserve third-party notices and actual ownership. Confirm author/citation metadata; check MP-SPDZ third-party reporting notice. Decide whether to retain the small vendored argmap header; currently Apache notice included.
3. Unpack repository ZIP (includes dotfiles, excludes `.deps`, build, generated results). Review `git status --short`, `git ls-files` and staged diff after init. Check no original full archives, secrets, binary fixtures, private data, machine paths or caches. Do not import past generated files wholesale.
4. Initial commit and push/PR after owner grants permission. Enable Actions. CI should run from fresh checkout. Review hosted logs; only mark green after actual success. Recommend require CI planner + native-correctness checks on main and review before merge; enable Dependabot and private vulnerability reporting if available.
5. Dispatch Benchmark twice (v2 and P0), retain artifacts. Validate Python pin and release flags, runner CPU/memory, online pinned checkout, actual benchmark. Timing from hosted runner is noisy; use dedicated hardware later for acceptance.
6. Once full correctness passes, owner may tag proposed `v0.2.0-alpha.1`; CD builds source-only candidate and SHA256SUMS. Review artifacts manually before GitHub Release publication. Do not publish binaries or claim 100× before acceptance.

## Local preflight for the handoff

See `evidence/preflight/README.md`. The full clean hosted workflow and release-mode benchmark have not yet run. No GitHub repo, remote push, branch or release was created in preparing this package.

## License adoption follow-up (2026-12-02)

The initial license selection is complete. Review the actual integrated commit, notices, original upstream terms, contribution provenance and any further redistribution requirements. Owner/copyright-holder identification and citation metadata remain to be confirmed before making any specific authorship claim. Release approval, tags, commercial/scientific usage notifications where applicable, and binary redistribution are separate steps. Keep the preflight text above as historical context.
