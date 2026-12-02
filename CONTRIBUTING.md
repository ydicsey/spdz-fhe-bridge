# Contributing

Read [AGENTS.md](AGENTS.md) and [benchmark protocol](docs/benchmarking.md). Start from a branch; keep PRs focused. Explain upstream reuse, exact algorithm and semantic preconditions, include a minimal trusted `.mpc` or graph fixture and positive/negative tests. New upstream changes must be patches, not vendored checkouts. Run planner and native correctness suites, attach sanitized logs on failure, and report actual benchmark scope. Do not change frozen baselines, expected P-ISA counts or tolerances without review and justification. Avoid real key material or private data. Owner must confirm licensing before accepting contributions or publishing releases.

## Commit and pull request conventions

- Use a focused branch per change. Make small, coherent, reviewable commits; avoid mixing unrelated formatting, generated artifacts, and behavior changes.
- Write clear English imperative subjects (for example, `fix(kerngen): propagate Galois elements`). Use the body to explain why, relevant preconditions, tests actually run, and remaining limitations. Reference real issues or PRs when applicable; do not invent references.
- Check the staged diff, upstream licensing and attribution, and secret/artifact exclusions before committing. Keep authorship accurate; do not fabricate `Signed-off-by`, co-author trailers, or test results. Add a DCO sign-off only when required and authorized.
- Open a PR with scope, verification evidence, and known limitations. Request review; do not self-approve, bypass failing checks, force-push, rewrite shared history, or merge without maintainer authorization. Prefer a follow-up commit for review fixes.
