# Third-party notices and license boundaries

New bridge code license proposal: Apache-2.0, pending owner approval. Do not treat `LICENSE.proposed` as a license grant. Patches retain underlying upstream terms and attribution. This is not legal advice; review redistribution before first public push/release.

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
