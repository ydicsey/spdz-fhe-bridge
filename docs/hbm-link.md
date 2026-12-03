# Preserved-boundary HBM linking

Priority 5 / ADR-017. The pinned Intel assembler previously failed on dense8
joint with `Could not find MStore with SPAD address 65 in kernel MInsts.`
The CStore at CInst 156 flushed `mul1output0_1_2_1` into SPAD 65; a later
CLoad at 1156 consumed it. It was not an HBM-resident variable. The native
scheduler only issues an MStore when an output is complete or a SPAD
variable needs HBM eviction (asm_scheduler.py post-bundle loop and
__flushVariableFromSPAD). Do not fabricate an HBM transfer.

In single-kernel/non-trace CLI mode, he_link.py selects both keep_hbm_boundary
and keep_spad_boundary. LinkedProgram.prune_minst_kernel,
prune_cinst_kernel_hbm, _update_cinst_kernel_hbm and _preprocess_xinst_kernel
already skip their transformations under these boundaries. Skip the
unnecessary _preprocess_cinst_kernel call in precisely this HBM/both-boundary
case. All other modes retain the original path.

The regression copies the pinned SDK assembler to a fresh directory and
applies the existing iterator patch and the new narrow boundary patch.
It runs upstream linker unit/integration tests, compiles dense8 through
the native Mapper, assembles and links dense8 plus an independent MUL/RELIN
control. Assert identical CInst/XInst operation tokens, equal MINST
synchronization and SPAD operands, consistent unique HBM symbol mappings,
and all declared memory addresses. Do not alter native executable streams
to make tests pass.

```bash
python tools/hbm_link_regression.py --out results/hbm-NEW
```

Local Debug-derived structural evidence: 40 upstream linker tests passed.
Dense8: 360 MINST, 1880 CINST, 9408 XINST; 347 HBM symbols.
MUL/RELIN: 135 MINST, 442 CINST, 2112 XINST; 122 HBM symbols.
See evidence/v4-hbm-local.json. Hosted regression pending.

**Not hardware qualification.** The SDK assembler's parseXNTTKernelLine
accepts extra tokens with a warning and does not carry the extra Galois
parameter into hardware routing. Dense8 uses g=5,25,125,625. The resulting
streams are diagnostic only. Neither routing-table semantics nor physical
device execution are validated, including the identity-only control.
Never present these files as ready for hardware deployment. General
trace-mode cross-kernel pruning with internal SPAD transfers is also open.
No change to fixed cryptographic parameters or production security claims.
