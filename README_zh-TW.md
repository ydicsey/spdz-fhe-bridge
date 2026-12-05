# SPDZ-FHE Bridge（繁體中文）

**首要目標：透過 MP-SPDZ 高階程式設計模型與面向 Intel FHE 架構的最佳化編譯器，降低全同態加密應用程式的開發難度。**

以實際 pinned upstream source 為基礎，研究 MP-SPDZ 的 compilation flow、VM instruction set、IR、型別與最佳化 Pass，在語意相容的前提下重用或改造。逐步讓使用者不必手動處理 packing、rotation、RELIN、level 與 P-ISA；正確性是必要條件，不假設任意 MPC protocol 都可直接轉換。詳見[前端支援與研究規劃](docs/frontend-coverage.md)及[易用性驗收規劃](docs/benchmarking.md#programmability-acceptance-proposed)。

研究型 FHE compiler bridge：重用 MP-SPDZ 的 frontend / DAG / DCE，加入 FHE-specific optimization，再交給 Intel HERACLES 原生 Program Mapper、Kerngen、Functional Modeler。目標相對最初 Scalar Immediate Prototype 的**相同 workload 實測時間 ≥100×**，已於匹配的 CPU Modeler 批次吞吐量測突破 100×；完整端到端與實體硬體尚未驗收。

目前 v2 支援固定 BGV 測試 context 的公開常數方陣 × secret vector，及相容的多層線性運算。自動選擇 BSGS baby-step size、稀疏 diagonal、同源 rotation hoisting；精確基底等價性檢查後才進入 Intel backend。不是通用 MP-SPDZ VM 或 production FHE，HBM Linker 尚未通過。詳細範圍與歷史測試請看 [English README](README.md) 與 [研究報告](docs/v2-research-report.zh-TW.md)。

## v3 最新研究進度

以[八個 Pass 架構](docs/architecture.md)、[ADR](docs/decisions.md) 與 [P6 全域布局](docs/global-layout.md) 為最新範圍。已支援有限二次 DAG、feature-major batching、共用 orbit 的跨 ciphertext layout conversion 與有限 layout/RELIN 聯合搜尋。Dense128 / Branches64 在各自 hosted Release 的配對 Modeler Execution 實測為 131.80× / 102.72×；P6 的 32 樣本同端點 hybrid 對 uniform 為 1.75×。見[非線性證據](evidence/release-nonlinear/README.md)及 [P6 證據](evidence/release-p6/README.md)。以上為批次吞吐量，不代表單筆延遲或完整端到端。整合分支須重新驗收。下方為原始 v2 路徑說明。

## 建置與測試

Linux，Python 3.13、C++17、CMake ≥3.22、OpenMP；先建立 virtualenv。

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/bootstrap.py         # 固定 upstream commits，套用 patches
scripts/build.sh release            # C++ Mapper / Modeler -O2
python -m pytest -q tests
python scripts/run_suite.py --suite smoke --out results/smoke
```

離線可改用 `python scripts/bootstrap.py --offline-dir /path/to/archives`，不是兩種 bootstrap 都執行。每次使用空的輸出目錄。不要執行不可信任的 `.mpc`，也不要關閉 Python asserts。

```bash
python tools/compile_mpc.py cases/matvec8.mpc --mp-root .deps/mp_spdz \
  --sdk .deps/intel_sdk/p-isa_tools --mapper build/release/bin/program_mapper \
  --out results/demo --mode joint
./reproduce.sh results/full
python scripts/run_suite.py --suite benchmark --repeats 3 --warmups 1 --out results/bench
python benchmarks/run_p0.py --repeats 3 --warmups 1 --out results/p0
```

CI：PR 執行 planner 測試及 native smoke；main push 執行 full correctness；Benchmark workflow 手動指定 v2/P0；`v*` tag 執行 release candidate（source-only artifact，需 owner 已確認 LICENSE）。不把測試密文、key、cache 或 native binary 上傳 Git。正確性是 hard gate，速度使用同 runner 配對多次量測，不把 P-ISA ratio 當 runtime。

公開 repo 建議 `spdz-fhe-bridge`。Owner 已於 2026-12-02 確認自行開發且有權授權的 Bridge code 採用 [Apache-2.0](LICENSE)。保留 [NOTICE](NOTICE)、[第三方授權聲明](THIRD_PARTY_NOTICES.md) 與各 upstream 原有條款；不重新授權第三方程式碼。更多開發規則見 [AGENTS.md](AGENTS.md)；完整驗收條件見 [benchmarking.md](docs/benchmarking.md)；第一次上傳前見 [publication checklist](docs/publication-checklist.md)。

## v4 Unified Driver Prototype

完成既有的 pinned setup/native build 後，可用單一入口自動選擇已 qualified 的編譯路徑：

```bash
./fhecc cases/chain8.mpc --contract bgv-test-65537-logical-v1 --out results/unified-NEW
./fhecc cases/public_dot4.mpc --contract bgv-test-65537-public-dot-v1 --out results/dot-NEW
./fhecc cases/public_score4.mpc --contract bgv-test-65537-public-dot-v1 --out results/score-NEW
```

數值契約明確限定為模 65537、party 0 單一輸入向量與最終 reveal，原生前端及 probe 使用相同 prime；不默默替換一般整數或 fixed-point 語意。Driver 在獨立原生驗證全部係數與 slots 通過後，才發布新輸出、manifest 與 certificate。原有研究 CLI 保留。詳見 [driver/ABI/限制](docs/unified-driver.md) 與 [整合證據](docs/integration-2026-12-03.md)。

公開權重內積支援編譯時已知的權重向量及一個可選的公開純量 bias。Manifest 記錄純量的輸出 lane 與週期。
