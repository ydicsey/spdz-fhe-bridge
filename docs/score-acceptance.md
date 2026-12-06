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
score shape and verification gates. The 64-feature case is now part of the
Unified Driver regression after the Mapper binding repair. [ADR-004 follow-up](decisions.md#adr-004-follow-up-bind-the-hoist-ciphertext-operand)

## Key reuse across requests

Run both key policies on one runner and one compiled score.

```bash
python benchmarks/run_score.py --out results/score-key-reuse-NEW --compare-key-reuse
```

The fresh and reused policies alternate order across rounds. Each policy
runs one warmup and three measured pairs on the same logical inputs. The
reused policy prepares the synthetic secret, required evaluation keys and
fixed context tables once per strategy. It records that setup separately.
Each timed request re-encodes public operands, encrypts its input, writes a
local fixture containing the evaluation keys, launches a new Modeler and
decrypts the result. The per-request times therefore still include the
full fixture serialization and Modeler startup.

The private key stays in the benchmark process. Each prepared key state
is bound to one program. Each new request gets a deterministic test stream
separate from key generation and from the other strategy. The local
verification replay reconstructs the original input without sending a
second request to the Modeler. Across all reused-key trials the verifier
checks an encryption-mask fingerprint for every input ciphertext and
rejects repeats. Both policies use the same independent ciphertext,
all-slot, padding and score checks. The summary reports fresh-key results
at the top level and reused-key results under `key_reuse`.

Within one approved BGV key domain, a key can serve multiple independently
randomized ciphertexts. A deployment needs vetted parameters and sampling,
isolated private keys, a key lifetime policy, and authorization for
decryption. The published benchmark uses reproducible NumPy test seeds and
synthetic data for a fixed BGV test context. [OpenFHE BGV example](https://github.com/openfheorg/openfhe-development/blob/main/src/pke/examples/simple-integers-bgvrns.cpp) · [FHE security guidelines](https://eprint.iacr.org/2024/463)

## Width comparison

Use `--width` to select the contrast-score fixture. The default is 16.
The cases at widths 4, 16, 32 and 64 share the weight formula and public
bias. Each round uses the same deterministic input vector prefix across
widths. Key generation and request encryption streams are separated by
width. Each width pairs the existing packed driver with the matched
one-ciphertext-per-feature scalar control under both key policies.

```bash
for width in 4 16 32 64; do
  python benchmarks/run_score.py --out "results/score-width-$width-NEW" --width "$width" --compare-key-reuse
done
```

The score acceptance workflow runs all four on one CPU runner and records
each width's independent validation, instruction counts and CPU online
medians and ranges. Use any observed latency crossover to bracket a
follow-up measurement for this workload and key policy. The measured
widths describe the score family and host in the artifact.
