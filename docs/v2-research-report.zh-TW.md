# MP-SPDZ + Intel FHE Compiler v2：BSGS 與 Rotation Hoisting 聯合最佳化

## 1. 驗收範圍

本版在上一版 `intel_rotation_native` 的 rotation patch 上新增一個多輸出 HE kernel `HOIST`，以及自動選擇 BSGS baby-step size / 同源 rotation 分組的 bridge。支援的語言子集：單 basic block、單一 secret input vector、編譯時可證明為公開常數的 square matrix × vector、串接這類線性運算、僅最後 reveal/print。n 為 8192 的因數且 2≤n≤64（目前密文驗證 8、16）。拒絕未支援 opcode/shape/公開性。輸入 layout 是 BGV 的 `<5>` Galois orbit 上重複 n 個元素，另一 orbit 為零；輸出維持此 layout，兩層不需轉換。原始 MP-SPDZ compiler 仍使用 `-D`，以實際 post-DCE graph 提供 MATMULS 和 data dependency，native/probe bytecode hash 4/4 相同。不是執行 MP-SPDZ C++ MPC VM，也不宣稱一般 MPC 協定可換成同一把 FHE key。明文語意固定在 mod 65537，測試 RLWE/evaluation keys 僅供研究，未做 production security/noise assessment。

固定參數：BGV-style N=16384，active RNS=3，key RNS=4，special modulus 1；Montgomery/NTT。所有原生 kernel 使用 Intel 原本的 NTT/INTT、DigitDecompExtend、KeyMul、Mod、Add。沒有新增 P-ISA opcode、外部依賴或重寫算術模型。

## 2. 新版架構

```
.mpc -> native compile.py -D -> post-DCE graph -> public constant + MATMULS recognition
     -> legal fixed-orbit layout -> enumerate b=1..n and hoist grouping
     -> exact basis certificate of emitted HE trace -> native Program Mapper
     -> native namespace/cache -> native Kerngen HOIST / MUL / ADD / ROTATE
     -> combined P-ISA and .tw.mem -> native Functional Modeler -> independent CRT/NTT oracle + decrypt
```

`tools/compile_mpc.py` 是真正接受 .mpc 的 CLI（已測試），不是手寫 HE trace。`tools/compiler.py` 定義 graph parser、candidate selection、trace generator 和 certificate。`tools/verify.py` 的 key generation、independent ring oracle、native execution 是測試 harness，不是 production runtime。`tools/test_extra.py` 有 cache/key 和 negative tests。

## 3. 演算法與 correctness

公開矩陣 A，向量 x，左 rotation R^k。D_k[i]=A[i,(i+k) mod n]。

原式 `y = Σ_k D_k * R^k(x)`。令 k=jb+i，可改為 `y=Σ_j R^(jb)(Σ_i R^(-jb)(D_(jb+i)) * R^i(x))`。因為 rotation 是逐 slot 加法及乘法的同態，展開每個 term 恰好恢復原式。公開 diagonal 的反向旋轉在編譯/明文 encoding 階段完成；若矩陣為 encrypted，不能使用此成本模型。

同源 baby rotations 共用一次 decomposition。原生 normal rotation 的 key convention 為 σ_g(s)→s；hoisted inverse-target key 為 s→σ_(g^-1)(s)，完成 key switching 後才施加 σ_g。這是兩組不同 evaluation keys，即使 g 相同也不能互換。Native Mapper/Modeler 使用 `gkg...`、`gkhg...` 分開命名。旋轉只在同一固定 layout、level、key、NTT representation 的同一 SSA value 上批次化，dependent giant steps 不共用 decomposition。每批最多 8 個輸出是此 prototype 的工程限制，不是硬體上限。

Planner 以實測 static P-ISA count 為成本：normal rotate=620，hoisted group m≥2=276+446m，CT-PT MUL=12，2-part ADD=12。對每個 b 枚舉 active diagonals，依序分組 baby shifts；DP 求受限 batch size 下最小成本分割，並比較不用 Hoist 的解。跳過公開的 zero diagonal；全零矩陣以一次 CT-PT zero MUL 保持輸出型別。所有候選只在此固定 diagonal family / context 最佳化，不是跨 layout 的 global optimum。可指定 cap=1 禁止 Hoist。未把 key transfer/peak live memory/cycles/noise 納入 cost，因此不能以 P-ISA 最小推論 runtime 最小。

**例：8×8 dense**：no-hoist 有多個同成本解，tie-break 選 b=2；joint 選 b=4。baby shifts 1,2,3（g=5,25,125）用 `HOIST` 一次，giant shift 4（g=625）仍正常 ROTATE。rotation 數同為 4，decomposition 4→2，P-ISA 2660→2414。若只固定原先 b=2 的 BSGS 結果，baby group 只有 1 個，無法取得這個收益。`results/matvec8_joint/trace.csv` 是實際 emitted trace。

Certificate 直接解讀 emitted CSV 中的 mul/add/rotate/hoist 與 PT diagonals（不信任 plan 所聲稱的 algebra），檢查 type、context、SSA、rotation orbit，並以 n 個 basis vectors 比對原矩陣或矩陣乘積。因為受限程式對 secret vector 是線性 map，基底檢查等價於整個 logical linear map 在 Z_t 上相同。Physical slot 重複/另一 orbit 零的 invariant 另以全部 N slots 的解密比對確認。這是受限明文語意的精確等價性檢查，不是任意 FHE compiler 或密碼學安全性的形式證明。

## 4. 原生執行結果

所有四個 workload 的 naive diagonal / BSGS / joint 都執行 native Mapper + native Functional Modeler（functional execution、validation 開啟），同一 workload 的三種策略用相同 input seed（key convention 不同）。另有 dense8 joint 第二 seed。另兩個 native tests 驗證同一程式含同 g 的 normal/hoisted keys 及 Galois list 反序。共 15 個正向 native executions、1,867,776 個 ciphertext coefficients 與 311,296 個 decoded slots，全部一致；13 次 matvec execution 對應 1408 個 logical basis matrix coefficients（含同 plan 第二 seed 的重複）。每次驗證檢查 `.tw.mem` output sink 與 oracle 一致，無額外公開 partial results。Native outputs 必須逐 coefficient 匹配獨立數學 oracle，且 decrypt 後比對包括 zero orbit/padding 的全部 slots。

| Workload | Naive P-ISA | BSGS P-ISA | Joint P-ISA | Naive/BSGS+Hoist count | Naive/BSGS+Hoist CPU execution |
|---|---:|---:|---:|---:|---:|
| 8×8 | 4520 | 2660 | 2414 | 1.872× | 1.928× |
| 16×16 | 9672 | 4092 | 3846 | 2.515× | 3.801× |
| sparse 8×8 | 3232 | 1992 | 1920 | 1.683× | 1.784× |
| two-layer 8×8 | 9040 | 5320 | 4828 | 1.872× | 2.088× |

| Workload | Naive ms | BSGS ms | Joint ms | BSGS/joint execution |
|---|---:|---:|---:|---:|
| 8×8 | 2073.97 | 1186.68 | 1075.70 | 1.103× |
| 16×16 | 6317.01 | 1801.80 | 1662.02 | 1.084× |
| sparse 8×8 | 1483.04 | 852.951 | 831.259 | 1.026× |
| two-layer 8×8 | 4613.51 | 2541.58 | 2209.76 | 1.150× |

實際 `Execution` 欄位是 `-O0` CPU Modeler 計時，每個比較同 seed 一次，非正式 hardware benchmark。完整 Modeler subprocess wall time 也記錄在 comparison.csv，因 fixture/解析等成本，部分 joint 比 BSGS wall time 更慢；不宣稱 end-to-end 一定提升。未計入 client encoding/keygen/encryption/decryption/transfer。Naive diagonal 已是 packed baseline，**不是最初 scalar immediate prototype**，不能將這些 ratio 與先前其他 workload 的 423× P-ISA ratio 相乘。100× 正式 runtime acceptance 尚未完成。公開矩陣小尺寸時，低成本 CT-PT scalar 或 client replication 方案可能比 diagonal packing 快；下輪應將這些 layout 納入相同資源約束的搜尋。兩層都是公開線性矩陣，也可以預乘矩陣；這次刻意不 fusion，驗證兩個 dependent HOIST groups 和 namespace。

## 5. Regression / negative

- 原生 Kerngen 45/45 tests PASS；四個 MP-SPDZ bytecode hash 比對 PASS。CLI smoke 的 trace、P-ISA、memory metadata 與已驗證 dense8 joint 完全相同。
- 上一輪 590-instruction arithmetic regression 的 P-ISA 和 memory metadata hash 完全一致。
- 7 個 bridge IR fault injection 成功拒絕（錯 Galois/output order、重複 ge、3-component、duplicate SSA、context、diagonal、非公開矩陣）；5 個 native Mapper invalid input cases exit 1；wrong-key convention 的 native Modeler Validation FAILURE。
- Mixed key run cache on/off bytewise identical；在同一 cache 目錄反轉 Galois list 產生兩個不同 cache templates，兩種 order 均通過密文驗證。新 cache key 有 ordered ge list、shape/context；未保證任意跨 context/並行寫入/中斷 cache 的 correctness。
- `negative_tests.json` 也記錄 identity、zero、single diagonal、cap=1 不啟用 hoist 的 planner checks（非密文執行）。

## 6. 修改與 backend 失敗

`patches/rotation_v1.patch` 是前版修正；`patches/hoist_v2.patch` 新增 CSV parser extension、`genKernInput` / cache key、BGV manifest 及 `hoist.py`。原生 Program Mapper 自動進行 graph-based IO binding、namespace、cache 和 memory metadata。CSV read path / new Kerngen / JSON Modeler only；未驗證 protobuf/HDF、CKKS、任意 modulus chain、raw DSL mixed context 或一般 trace serialization。SDK patch 只用於工作副本，原始 ZIP 未改。

原生 assembler 對 dense8 joint：`he_prep` rc=0，input after NTT lowering 5222，bank-coloring output 6212。原生 `he_as` rc=1（`__PriorityQueueIter` 不可迭代）；在隔離 assembler copy 中加入 iterator `__iter__` 修正後，下一個錯誤為 `__RBIterator`。三個 iterator 類別修正後 `he_as` rc=0，產生 XINST/CINST/MINST；但是 HBM `he_link` rc=1：`Could not find MStore with SPAD address 65 in kernel MInsts.`。保留 logs、experimental iterator patch 和生成 streams。未驗證 backend Galois routing/metadata semantics 或 hardware execution，不將 assembler smoke 成功當作 hardware correctness。HBM linker 問題仍需追根因，這不是 HOIST 密文失敗。

## 7. 重現與檔案

需要本專案已上傳的 MP-SPDZ、Intel SDK、json、argmap、SNAP 及上一輪 offline configured build（ENABLE_DATA_FORMATS=OFF、native Mapper/Modeler ON，使用 -O0）。如用乾淨 SDK，在 `p-isa_tools/` 依序 `patch -p1 < rotation_v1.patch`、`patch -p1 < hoist_v2.patch`，重新 build。`reproduce.sh MP-root rotation-v1-patched-p-isa_tools configured-build-dir` 會重跑 native graph、三策略及驗證。腳本語法檢查通過，實驗子命令已實際分批執行，未在全新 build 一次跑完整腳本；初次批次與 16-naive 受工具時限中斷，後來單獨重跑通過。Assembler 探索不包含在主 reproduce script；可按本節命令和 logs 獨立重現。大 JSON 密文 fixtures 不封裝，利用 seed 重生；所有 trace、native output instruction streams、manifest、hash、log、result summaries 保留。

CLI:
```
python tools/compile_mpc.py cases/matvec8.mpc \
  --mp-root /path/MP-SPDZ --sdk /path/p-isa_tools \
  --mapper /path/build/bin/program_mapper --out /path/new-empty-dir
```

參考上一版已實際查閱的 HEIR `lib/Kernel/KernelImplementation.h`（blob 697b2a940d4c5bd10048656b218e4f4995df6112）與 OpenFHE `EvalFastRotationPrecompute`/`EvalFastRotation`，本版在 Intel kernels 上獨立組合實作，不連結整套外部 compiler。原生 source anchors: `program_mapper/trace_parser/program_trace_helper.cpp::parseInstruction`, `program_mapper/p_isa/pisakernel.cpp::genKernInput/createKernelFilepath`, `kerngen/pisa_generators/hoist.py`, `decomp.py`, `basic.py`, `mod.py`, `ntt.py`。

下一階段：修復 HBM linker，測試 Galois hardware metadata，建立 layout candidate conversion/transfer cost、公共矩陣 fusion 與一般 fanout DAG grouping，最後固定同 workload 的最初 scalar prototype baseline 做 100× acceptance。
