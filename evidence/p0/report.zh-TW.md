# 原生 Intel Mapper + Functional Modeler 正確性驗證

## 結論
MP-SPDZ 原生 compile.py（-D）→ post-DCE graph → 限定算術 FHE bridge → legacy HE trace CSV → Intel 原生 program_mapper（CSV kernel library，原生 kerngen，cache/namespace 開啟）→ combined P-ISA → 原生 functional_modeler CLI（JSON data、functional execution、functional validation 全開）→ 外部獨立係數比較及 client 解密。這條有限算術路徑實際通過；不再使用上一輪的隔離 C++ 算術 harness。未使用 OpenFHE、未使用 Protobuf。

輸入為 4 個 16-lane sint vector，計算 z=a*b+c*d；額外 unused=a*c 由原生 MP-SPDZ DCE 消除 16 個 logical multiplication。原始 graph 11 nodes，移除 node 4，10 nodes；instrumentation 前後 bytecode SHA-256 一致。FHE bridge 使用 post-DCE graph 而不是將 MPC rounds 當作 FHE depth。原生 Intel Mapper 產生 trace_pisa.csv 及 trace_pisa.tw.mem；未手改 P-ISA。packed immediate 的 cache enabled vs disabled 輸出 P-ISA 和 memory metadata 逐 byte 一致；兩次 RELIN 使用獨立 internalrelin1NS_ / internalrelin3NS_，僅證明此固定 context 的案例，不能推論任意 context 的 cache 安全性。

## 正確性結果
N=16384，t=65537，3 active RNS moduli + 1 special modulus，2 components input/output；測試用 BGV-style symmetric RLWE fixture，非 production 安全參數。整數 input 0..100，第一個 lane 強制 100*100+100*100=20000，無 plaintext wrap。每個 run 檢查 Modeler return code、Validation: SUCCESS、Mapper memory metadata 的輸入/輸出、實際 --pof 輸出的所有係數（含 Montgomery 表示），及所有解密 slots（含 padding）。Reference 為 Python whole-polynomial NTT/CRT/key-switching oracle，非重跑同一 P-ISA。模型 log 顯示所有輸出比較成功。實際結果：

| 模式 | seeds | P-ISA | 係數 | 解密 slots | CLI execution ms |
|---|---:|---:|---:|---:|---|
| scalar immediate | 1 | 17728 | 1572864 | 262144 | 7347.03 |
| packed immediate | 3 | 1108 | 294912 | 49152 | 508.676, 382.345, 492.776 |
| packed lazy | 3 | 590 | 294912 | 49152 | 240.449, 205.228, 217.03 |
| Total | 7 runs | | 2162688 | 360448 | |

全部 0 mismatch。三種模式 seed0 的 16 個 active lane 逐一相等；seed1、2 比較兩種 packed 模式亦完全一致。scalar seed0 的 CLI 已完成但外部檢查階段遇到工具時間限制，從實際保留的 fixture.json/output.csv 繼續比較及解密（check_saved_scalar.py 和 scalar-recovery.log），未重造輸出。新版 verify_native.py 已改用 np.fromstring 解析輸出，並新增 output SHA256。大型 fixture/output 未包含於壓縮包，可用種子及腳本再生。

同 seed0 的原生 CLI arithmetic execution 比值：scalar/packed immediate=14.44x；scalar/packed lazy=30.55x；packed immediate/packed lazy=2.12x。每模式 seed0 僅一次，不能當正式 benchmark；不含編譯、encrypt/decrypt、JSON I/O、真實硬體搬移，沒有 HERACLES 實測。這輪重點是 correctness，不是宣稱最終達到 10x；若以已 packed 的 prototype 作 baseline，目前不足 10x。尚未驗證 DOTPRODS/ROTATE/MATMUL、跨 level、不同 keys 或正式加密 library 的 interoperability；也沒有執行 MP-SPDZ C++ runtime 對照，只比較其編譯運算語意的明文 reference。Legacy RELIN trace parser 警告 9 欄位只給 6 欄，使用 SDK legacy path（原生 smoke test 同樣如此），在本固定 context 已實測通過，不能外推至任意 decomposition 參數。完整 assembler/HBM linking 不在本次驗證範圍。

重現：`./reproduce.sh /path/to/MP-SPDZ /path/to/p-isa_tools /path/to/build/bin`。需要 Python NumPy 與已離線建置的原生 binaries。`results/verification.json` 為逐 run 結果；各模式保留原始 trace、Mapper cache、combined P-ISA、memory metadata、Modeler log。`source_binary_sha256.txt` 記錄實際上傳 ZIP 及 binary 雜湊。上一輪 build log 在 build-evidence/。此包不包含整套 upstream source 或 binary。此階段不需要新依賴。
