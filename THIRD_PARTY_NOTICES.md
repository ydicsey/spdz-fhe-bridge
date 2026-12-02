# Third-party notices and license boundaries

Owner-approved license for independently developed Bridge code: Apache-2.0 (2026-12-02; see `LICENSE`, `NOTICE` and ADR-012). This applies only to material the licensors have authority to license. Upstream code, patches and dependencies retain applicable original terms and attribution. This is not a complete legal or redistribution audit; review obligations before any release.

| Component | How used | License / provenance |
|---|---|---|
| MP-SPDZ | Pinned checkout, no full upstream tree in Git | Supplied snapshot `License.txt`: CSIRO 2026 BSD 3-Clause plus additional third-party notices (including University of Bristol terms); full text in `LICENSES/MP-SPDZ-License.txt` |
| Intel Encrypted Computing SDK | Pinned checkout + small patches | Apache-2.0, upstream text in `LICENSES/Intel-SDK-Apache-2.0.txt`; changed files must remain attributable |
| argmap.h | Small vendored header, hash pinned | IBM 2012–2020, Intel 2023; Apache-2.0 header retained, license adjacent; exact supplied bytes |
| nlohmann/json | Download verified archive, not committed | MIT, upstream `LICENSE.MIT` in downloaded archive |
| SNAP | Pinned checkout, not committed | Preserve upstream SNAP license in any future binary distribution; review dependencies and notices at pinned revision |
| NumPy / Pydantic / pytest | Python dependencies, not vendored | Their own upstream license terms |
| HEIR / Fhelipe / OpenFHE / HECO | Algorithm references | No full codebase bundled or linked; Fhelipe GPL code not intentionally copied; independently adapted algorithms and actual source anchors in docs |

The SDK and MP-SPDZ archives were supplied for research. The public package includes only project-authored research files, minimal SDK diff patches, license texts, and the Apache-licensed argmap header (original copyright retained). Public source and binary releases must preserve upstream notices and any applicable reporting obligations. Do not imply endorsement. CD builds a source-only candidate, not redistributed native binaries or a full upstream archive.

## MP-SPDZ usage-monitoring notices

The preserved MP-SPDZ license includes a University of Bristol notice stating that scientific publications or commercial uses should be reported to `OSI-notifications@bristol.ac.uk` (reference 1914) and a separate notice that commercial uses should be reported to `nigel.smart@kuleuven.be`. Both state that this is for impact and usage monitoring. Preserve the original wording in `LICENSES/MP-SPDZ-License.txt`; review and follow applicable reporting terms for actual publication or commercial use. No notification has been sent as part of adopting the Bridge license.

## Modified SDK files

The repository distributes the identifiable unified diffs, not patched upstream source trees or native binaries. Keep the original notices in the pinned checkout; review the applicable Apache-2.0 modified-file notices and any upstream NOTICE files before redistributing a modified source tree or binary package. The `patches/` files document the modifications. Do not replace the original Intel or IBM copyright with a project copyright.
