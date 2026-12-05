# v4.2 public score acceptance

The example in [public_score16.mpc](../cases/public_score16.mpc) scores one
synthetic 4-by-4 feature grid. It uses 16 fixed public integer weights,
one public bias and a party-0 vector. The authorized output is one residue
of the affine score in Z/65537Z, at lane zero of each output period.

On Linux, prepare the locked Python packages, pinned upstreams and native
Release tools:

```bash
python -m pip install -r requirements.txt
python scripts/bootstrap.py
scripts/build.sh release
```

After that preparation, reproduce the first verified artifact with one
application command:

```bash
./fhecc cases/public_score16.mpc --contract bgv-test-65537-public-dot-v1 --out results/score-artifact-NEW
```

The application author supplies the source, numerical and output contract
and fresh destination. The source declares the workload's weights and bias.
The compiler chooses packing, rotation grouping and the native kernels.
The acceptance runner records the number of application source lines, the
CLI inputs and elapsed time from a ready SDK to the first independently
verified native artifact. That wall time includes frontend compilation,
planning, Mapper and mandatory verification. The source-line and command
counts describe this task. A developer-time comparison would require a user
study with a matched task and operator experience.

Run the matched CPU comparison from the same prepared environment:

```bash
python benchmarks/run_score.py --out results/score-acceptance-NEW
```

The control adapts P0's scalar ciphertext organization to the same affine
program. Each feature gets one ciphertext on the score lane, with a centered
ring constant as its public multiplier. Reduce the weighted terms with native
ADD and add the same public bias. Both modes execute the whole program once
per trial and produce the same output period and zero padding. Linear
ciphertext-plaintext arithmetic needs no relinearization. The frozen
P0 sumprod benchmark remains a separate workload.

The two modes share field, ring parameters, synthetic key seed, input
features, bias, CPU runner and build. Generate each mode's required evaluation
keys and report them separately. Use one warmup per mode and alternate the
order of three measured pairs with matched seeds. The contiguous CPU timer
covers key and public operand preparation, encryption, input-only local
fixture serialization and digest, the native Modeler, output read and
decryption. The compile times, verified artifact time and independent checks
have their own fields. This is one CPU local-file transaction for one score.

The runner checks the native/probe source record, phase proofs, exact
instruction count and sinks before timing. After timing it regenerates the
same fixture, checks every output coefficient with an independent ring
reference and checks every decrypted slot against the original score. It
requires identical logical input hashes and scores in each pair. A failed
verification leaves logs without a successful `summary.json`.

The [score acceptance workflow](../.github/workflows/score-acceptance.yml)
uses pinned tools and uploads the summaries, raw timing samples, manifests
and logs. Fixture JSON, ciphertext dumps and keys are ephemeral. The
comparison reports the paired medians and ranges even when the packed
compiler path takes longer. Static P-ISA counts and Modeler execution
measurements are listed separately from CPU transaction time.

An initial [64-feature score](https://github.com/ydicsey/spdz-fhe-bridge/blob/1ec9fbce58f9746291353dcdb9963986f978c1ba/cases/public_score64.mpc) passed
frontend and phase qualification, but the mapped memory trace contained an
unbound `input0` ciphertext. The driver rejected publication during its
independent native check. The [diagnostic run](https://github.com/ydicsey/spdz-fhe-bridge/actions/runs/47478787136)
retains the failure logs. The acceptance uses 16 features with the same
score shape and verification gates.
