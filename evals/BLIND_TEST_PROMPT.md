# 外部資料盲測與調優主 Prompt（`blind_gate.py` 門禁強制把關版）

> **使用方式**：開啟一個全新對話，直接複製下方「完整 Prompt」區塊貼上即可執行。不縮水、不跳關，全程由 `evals/blind_gate.py` 以程式回傳碼強制把關四條鐵律與發布門檻。

---

## 完整 Prompt（可直接複製）

```markdown
請依照 `evals/accuracy_methodology.md` 的四層準確度定義，並**全程使用 `evals/blind_gate.py` 門禁腳本強制把關**，針對本專案的 `chinese-naming` 系統（Python 引擎＋離線字庫＋Skill 規則）執行一輪**高標準、不縮水**的「外部資料盲測 → 診斷 → 泛化調優 → 封存終測驗收」完整流程。

---

### 硬性門禁紀律（由 `evals/blind_gate.py` 強制執行，任一指令回傳非 0 即停下修正，嚴禁繞過）
1. **零資料洩漏**：外部資料必須通過 `blind_gate.py seal`（內含 `training_and_seen_names.json` 零重疊與 `dev ∩ sealed == ∅` 驗證），並加上 `--delete-input` 刪除原始明文。
2. **加密封存隔離**：`sealed_blind.vault` 禁止手動解密或讀取；所有 sealed 評測與導出只能透過 `blind_gate.py` 執行，嚴守 2 次額度（Baseline 1 次＋Final 1 次）。
3. **四角色 Subagent 隔離**：必須啟動獨立的 Subagent 分工：
   - **Curator Subagent**：只負責上網蒐集外部 OOD 真實資料、核對權威 Ground Truth 與產出 `raw_external.json`（完成 `seal --delete-input` 後結束）。
   - **Solver Subagent（每個 split/phase 用全新乾淨上下文）**：**只能讀 `solver_prompts_<split>_<phase>.json` 與 `chinese-naming` Skill**，禁止讀取 `dev_blind.json`、Rubric 或標準答案。
   - **Judge Subagent（獨立於 Solver 與 Tuner）**：只負責對照 `judge_rubric_*.json` 與 `ab_blind_packet.json` 打分；**評分 `sealed` 時，回傳給主代理的訊息只准包含匯總分數 JSON（`l2_score`, `l3_score`, `l4_score`, `fatal_count`），嚴禁在回報中引用任何 sealed 題目內容、人名或錯題明細！**
   - **Tuner（主代理）**：調優期間**只准看 `dev_blind.json` 與 `l1_dev_baseline.json` / `dev` 錯題報告**，只修可泛化的系統性根因，最後必須通過 `blind_gate.py audit-tuning`（反硬編碼掃描＋`tests/` 100% 通過）。

---

### Stage 1：外部 OOD 盲測集蒐集與加密封存（Curator Subagent）
設定本次執行目錄 `RUN_DIR=evals/blind_runs/run_<YYYYMMDD_HHMM>`，由 **Curator Subagent** 從外部公開權威來源蒐集完整資料並存為 `$RUN_DIR/raw_external.json`（須符合 `evals/blind_gate.py` 支援的 4 個欄位 `l1_calendar`、`l1_lexicon`、`l1_detector`、`e2e_cases`）：
1. **`l1_calendar`（至少 50 筆）**：取自香港天文台／台灣中央氣象署／權威萬年曆之西曆↔農曆與 24 節氣交節真實紀錄，必須完整涵蓋：
   - 1950–2040 多年代樣本與多個閏月（含無中氣置閏邊界）
   - 24 節氣交節前後 ±10 分鐘邊界樣本（附 `nearest_term_name` 與 `nearest_term_time`）
   - 跨立春換年、晚子時（23:00–23:59）、以及非東八區經度（如東京 139.69°、紐約 -74.01°、烏魯木齊 87.62°）
2. **`l1_lexicon`（至少 60 筆）**：從訓練集以外的近年台灣常見名字、當代公開人物、罕見複姓與生僻正體字抽樣，每筆向權威辭典核實 `kangxi_strokes`、`radical`、`wuxing`、`tone`（附 `source_name` 供零洩漏檢核）。
3. **`l1_detector`（至少 60 筆，正負樣本各半）**：新構建未見人名之「正樣本（新國／台語諧音、父母家諱、地支合沖刑害、`--cast` 尾音撞車、當代爆款重名）」與「負樣本（正常佳名）」，標註 `expected_alert` 與 `alert_type`。
4. **`e2e_cases`（至少 16 題）**：平均覆蓋軌道 A（一般生辰、預產期邊界、晚子時＋跨立春、雙姓融合、家族字輩＋長輩要五格）、軌道 B（先秦／漢末／晚唐／晚明／現代不同階層、好名 vs 四大類壞名、既有角色防撞）、軌道 C（跨朝代檢索與「查無此人」誠實邊界），每題附 5–6 條可二元判定的 `must_pass_checks`。

完成蒐集後，立刻執行強制封存（檢查 0 洩漏並刪除原始明文）：
```bash
python3 evals/blind_gate.py seal --input $RUN_DIR/raw_external.json --run-dir $RUN_DIR --sealed-ratio 0.30 --delete-input
```

---

### Stage 2：Baseline 全量盲測（L1–L4，Dev ＋ Sealed 雙軌）
1. 執行 L1 確定性引擎 Baseline 計分（`sealed` 僅印總分摘要）：
   ```bash
   python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split dev --phase baseline
   python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split sealed --phase baseline
   ```
2. 產出脫敏純題目檔（自動剝離答案與 Rubric）：
   ```bash
   python3 evals/blind_gate.py strip-for-solver --run-dir $RUN_DIR --split dev --phase baseline
   python3 evals/blind_gate.py strip-for-solver --run-dir $RUN_DIR --split sealed --phase baseline
   ```
3. 啟動兩個**各自獨立的 Solver Subagent**（嚴禁共用上下文），分別作答 `solver_prompts_dev_baseline.json` 與 `solver_prompts_sealed_baseline.json`，將完整回覆存成 `$RUN_DIR/outputs_dev_baseline.json` 與 `$RUN_DIR/outputs_sealed_baseline.json`。
4. 產出 Judge 專用評分包並啟動兩個**獨立 Judge Subagent** 依 `evals/accuracy_methodology.md` 計算 L2、L3、L4 與 `fatal_count`：
   ```bash
   python3 evals/blind_gate.py export-for-judge --run-dir $RUN_DIR --split dev --phase baseline
   python3 evals/blind_gate.py export-for-judge --run-dir $RUN_DIR --split sealed --phase baseline
   ```
   - `dev` Judge 輸出完整逐題診斷到 `$RUN_DIR/e2e_scores_dev_baseline.json`。
   - `sealed` Judge 僅寫入彙總分數 JSON（`l2_score`, `l3_score`, `l4_score`, `fatal_count`）至 `$RUN_DIR/e2e_scores_sealed_baseline.json`，**嚴禁向主代理揭露任何 sealed 錯題細節**。

---

### Stage 3：系統性根因診斷（僅限檢視 `dev_blind`）
依 `l1_dev_baseline.json` 與 `e2e_scores_dev_baseline.json`，將所有未滿分與 Fatal 案例分類並排出修復優先序：
- `Engine Bug`（天文節氣／農曆／八字／聲學演算法缺陷）
- `Lexicon OOV / Attr Error`（字典缺字或康熙筆畫／部首／五行／聲調錯誤）
- `Rule / Detector Gap`（諧音／避諱／防撞偵測漏抓或誤殺）
- `Skill / Prompt Ambiguity`（`SKILL.md` 或 `references/` 規則不清導致走錯軌道或遺漏區塊）

---

### Stage 4：泛化調優、A/B 匿名盲審與門禁稽核
1. 僅修補 Stage 3 找出的**系統性根因**（可做 1–2 輪迭代，每輪修補後驗證 `dev_blind` 提升；若需擴充字庫，須依系統性來源批次補齊，嚴禁把盲測全名／日期硬編碼進程式碼或規則範例）。
2. 執行強制調優稽核（掃描反硬編碼＋重跑全套 `tests/` 須 100% 通過）：
   ```bash
   python3 evals/blind_gate.py audit-tuning --run-dir $RUN_DIR
   ```
3. 重跑 `dev` 終版 L1 與 E2E（用全新 Solver Subagent 產出 `$RUN_DIR/outputs_dev_final.json`，並由獨立 Judge 產出 `$RUN_DIR/e2e_scores_dev_final.json`）：
   ```bash
   python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split dev --phase final
   ```
4. 針對 `dev` 的 Baseline vs. Final 輸出執行**匿名隨機對調 A/B 盲審**：
   ```bash
   python3 evals/blind_gate.py make-ab-blind --run-dir $RUN_DIR --baseline $RUN_DIR/outputs_dev_baseline.json --candidate $RUN_DIR/outputs_dev_final.json
   ```
   交由獨立 Judge Subagent 產出 `$RUN_DIR/ab_judgments.json`，再執行解盲計算 Pairwise Win-Rate：
   ```bash
   python3 evals/blind_gate.py unblind-ab --run-dir $RUN_DIR --judgments $RUN_DIR/ab_judgments.json
   ```

---

### Stage 5：封存終測集解封驗收與發布門禁（Final Sealed Verification）
所有程式與 Skill 檔案凍結後，一次性執行 `sealed` 終測與發布總檢核：
```bash
python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split sealed --phase final
python3 evals/blind_gate.py strip-for-solver --run-dir $RUN_DIR --split sealed --phase final
python3 evals/blind_gate.py export-for-judge --run-dir $RUN_DIR --split sealed --phase final
```
由全新 Solver Subagent 作答 `$RUN_DIR/solver_prompts_sealed_final.json`、獨立 Judge Subagent 評分輸出 `$RUN_DIR/e2e_scores_sealed_final.json`，最後執行終審門禁：
```bash
python3 evals/blind_gate.py verify-release --run-dir $RUN_DIR --dev-e2e $RUN_DIR/e2e_scores_dev_final.json --sealed-e2e $RUN_DIR/e2e_scores_sealed_final.json
```
若 `verify-release` 回傳非 `0`（例如 `Fatal > 0`、任一層低於門檻、或 `|Dev - Sealed| > 5%` 出現過擬合），**必須誠實標記 FAIL、分析退化或過擬合原因並提出回滾方案，嚴禁掩蓋或竄改分數**。最後彙報完整對照表與 `$RUN_DIR/release_report.md` 連結。
```
