# Identity-limb base-extension optimization

DigitDecompExtend currently converts each RNS digit from NTT/Montgomery
to canonical coefficient residues and extends it to each active/key
modulus. For q_i -> q_i with identity Galois element, the base change is
the identity; restoring Montgomery and applying NTT returns the original
input exactly. Use COPY of the original NTT units into the expected digit
output names. Other target moduli still need actual conversion. For
g != 1 or unsupported shape/context, use the original method.

This is an opt-in wrapper of the existing native Kerngen parser and
operations. No new opcode or upstream source edit. BGV N=16384, 3 active
RNS, 4 key RNS, one component only. Each of three diagonal limbs removes
18 instructions and adds two COPY, saving 48 in total; the 42 eliminated
NTT instructions are individual butterfly instructions, not 42 complete
polynomial transforms. RELIN 524->476, three-output HOIST 1614->1566.
Phase and key semantics unchanged; local paired independent ciphertext
coefficients and all slots passed in Debug, output hashes equal. See
`evidence/v4-diagonal-local.json`. Nonidentity ROTATE g=5 produces
byte-identical Kerngen text. No standalone timing speedup claim.

```bash
python scripts/run_layout_search.py --suite diagonal --out results/diagonal-NEW
```

P6 `--backend-decomp diagonal` changes actual cost evaluation for
RELIN/HOIST and replays the policy in verification. Candidate BSGS and
hoist grouping family is unchanged (not retuned for new weights yet).
Exact native count gate, original polynomial/phase certificate and full
output checks remain. Fresh output/cache directories and wrapper hash are
required. The paired hybrid case compares same HE rows, bytecode and
endpoints. Hosted validation pending. Further NTT/INTT cancellation across
arbitrary kernels requires domain, Galois and modulus proofs; do not
remove nonidentity automorphism or necessary base conversions.
