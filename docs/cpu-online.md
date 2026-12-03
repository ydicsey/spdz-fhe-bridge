# Matched CPU online transaction

Priority 7, ADR-019. Separate actual client-to-Modeler transaction latency
from a validation harness that serializes expected ciphertexts and computes
an independent oracle before execution.

```bash
python scripts/run_batch.py --online --case dense --out results/online-dense-NEW
python scripts/run_batch.py --online --case branches --out results/online-branches-NEW
```

Use original dense128 and branches64 matched whole-program scalar
immediate, batch immediate and batch global policies. Same q/t/N, seeds,
workload, native build and exact logical output. Keep the previous normal
validation workflow unchanged. Warm up once and interleave three measured
trials. The single timer includes key/metadata/weight setup, fresh
encryption, input-only JSON serialization, native Modeler invocation,
output file read and client decode. No secret or expected ciphertext
in the fixture. Compilation and full independent verification are outside
the transaction, and are separately measured. No summing stage medians
as a substitute for contiguous transaction measurement.

Native Modeler main.cpp --pof dumps graph output nodes, and
json_data_handler.h::getAllOutputs accepts empty output object. An empty
native validation is not evidence. Require exact sink set, regenerate
byte-identical deterministic fixture, compare every output ciphertext
coefficient to the independent ring reference and every decoded slot
to original source semantics after timing. Abort on any mismatch.
No weakened correctness gate, and no disabled native execution.

Report CPU local-file transaction and CPU Modeler execution separately.
The timed path is not physical end-to-end: device transport, kernel
upload, hardware execution, routing correctness, deployment security
and production key management are not available. Do not equate a batch
throughput ratio with single-sample latency. Report observed ratio even
below 100x. Hosted measurement pending; no new 100x claim.
