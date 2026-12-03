# Natural-slot to shared-orbit ABI conversion

The previous natural-slot ABI stores independent samples in slots 0..b-1 of
one ciphertext per feature. P6 anchor-separated F stores the same samples
at <5> orbit exponents n*j modulo period p=n*b, repeated across the orbit,
with zero other slots. Both have n ciphertexts; this is not a free reshape.
The standalone converter works for period <=128, widths 2..16, two components,
the existing BGV test context. It is a prerequisite, not yet a third family
in P6's global search.

For natural source slot s and destination d, rotation convention is
R_g(x)[d]=x[(g*(2*d+1) mod 2N - 1)/2]. Choose
g=(2*s+1)/(2*d+1) mod 2N. Repeated anchor representatives differ by
multiplication in H=<5^p>. Canonicalizing g in that coset allows grouping
destinations under one rotation; use a binary destination mask per group,
balanced sum, and native same-source HOIST where beneficial. From natural
to anchor, each sample initially has one selected anchor in its residue
class. Add R_(5^p), then R_(5^(2p)), etc. to fill the class; supports remain
disjoint. The reverse gathers directly to the natural destinations. This
supports cross-orbit Galois elements; no plaintext/ciphertext host permutation
in the evaluator.

Independent verification applies every sample basis vector to the emitted
trace and checks every physical slot, including zero padding and the other
orbit. Each feature uses the identical template with distinct ciphertext
names; public mask and key metadata are shared, not secret values. Full-slot
mask coefficients use centered inverse plaintext NTT. Propagate exact integer
phase bounds, including every rotation's switching error and mask L1 norm.
Reject above the centered modulus limit. A prior ciphertext's phase bound
must be carried forward; never assume a post-activation ciphertext has the
fresh encryption bound. Composed conversions may be unqualified.

```bash
python -m pytest -q tests/test_abi_conversion.py
python tools/abi_native.py build/release/bin .deps/intel_sdk/p-isa_tools results/abi-NEW
```

Native regression uses both directions, two feature/batch sizes, fixed test
parameters, actual Mapper counts, independent ring reference and all-slot
decryption. Submitted for hosted tests, no local execution claimed. No
measured throughput or fully integrated hybrid ABI claim. Fhelipe source
references and alternatives are in ADR-014.
