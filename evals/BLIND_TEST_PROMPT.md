# GitHub 派工版：外部資料盲測與調優主 Prompt（`blind_gate.py` 強制把關）

> **適用環境**：可直接貼給任何支援 GitHub Repo 的 AI 開發代理（新開 Antigravity 對話、Claude Code、Codex、Jules 等）。
> **目標 Repo**：`https://github.com/zakk0610/chinese-naming-research`（基準分支：`main`）
> **設計重點**：除 `evals/blind_gate.py` 四重腳本門禁外，新增 **Git 分支隔離、裁判唯讀鎖定（禁止竄改門禁腳本）、防公開 Repo 污染盲測集，以及 Pull Request 交付驗收**。

---

## 完整派工 Prompt（可直接複製貼出）

```markdown
### 任務目標
請針對 GitHub 專案 `https://github.com/zakk0610/chinese-naming-research`（基準分支 `main`）中的 `chinese-naming` 系統（Python 確定性引擎＋離線字庫＋Antigravity Skill 規則），依照 `evals/accuracy_methodology.md` 的四層準確度定義，**全程透過 `evals/blind_gate.py` 門禁腳本把關**，完成一輪高標準、不縮水的：

**「外部 OOD 資料蒐集 → 加密封存盲測 → 根因診斷 → 泛化調優 → 封存終測驗收 → 開立 Pull Request」** 完整閉環。

---

### Stage 0：Git 環境初始化與唯讀邊界
1. 確認工作區已同步 `https://github.com/zakk0610/chinese-naming-research` 最新 `main` 分支，並立即切出獨立開發分支：
   ```bash
   git checkout main && git pull origin main
   git checkout -b feat/blind-eval-tuning-<YYYYMMDD>
   ```
   **嚴禁直接提交或強制推送到 `main`。**
2. **裁判唯讀鐵律**：以下檔案為評測基礎設施，整輪任務期間**嚴禁修改或繞過**：
   - `evals/blind_gate.py`
   - `evals/accuracy_methodology.md`
   - `evals/training_and_seen_names.json`
   - `evals/seen_names_exclusion_list.txt`
   *(結案前必驗證 `git diff main -- evals/blind_gate.py evals/accuracy_methodology.md evals/training_and_seen_names.json` 輸出為空。)*
3. **保護盲測集不外洩到公開 Repo**：`evals/blind_runs/` 內所有產物（含 `.vault`、`.vault_key`、盲測題與明細）**嚴禁 `git add` 或推送到 GitHub**，避免公開盲測題遭未來爬蟲收錄而污染；最終只將純程式碼／字庫／Skill／測試改動推上分支，並把統計報告貼於 PR 內文。

---

### 硬性門禁紀律（任一 `blind_gate.py` 指令回傳非 0 即停下修正，嚴禁繞過）
1. **零資料洩漏**：外部資料必須通過 `blind_gate.py seal --delete-input`（驗證與 `training_and_seen_names.json` 零重疊、且 `dev ∩ sealed == ∅`，並刪除原始明文）。
2. **加密封存隔離**：`sealed_blind.vault` 禁止手動解密或讀取；所有 sealed 評測與導出只能經由 `blind_gate.py` 執行，嚴守上限 2 次（Baseline 1 次＋Final 1 次）。
3. **四角色 Subagent 隔離**（若環境支援子代理，務必分開上下文；若為單一執行環境，嚴格按檔隔離讀寫邊界）：
   - **Curator**：上網蒐集外部 OOD 真實資料、核實權威 Ground Truth 並產出 `raw_external.json`，完成 `seal --delete-input` 後結束。
   - **Solver（每個 split/phase 用全新乾淨上下文）**：**只能讀 `solver_prompts_<split>_<phase>.json` 與 `chinese-naming` Skill**，禁止看 `dev_blind.json`、Rubric 或標準答案。
   - **Judge（獨立於 Solver 與 Tuner）**：只依 `judge_rubric_*.json` 與 `ab_blind_packet.json` 評分；**評分 `sealed` 時，回報給主代理的內容只准含匯總 JSON（`l2_score`, `l3_score`, `l4_score`, `fatal_count`），嚴禁揭露任何 sealed 題目內容、人名或錯題明細！**
   - **Tuner（主代理）**：調優期間**只准看 `dev_blind.json` 與 `dev` 錯題報告**，只修可泛化的系統性根因，最後必經 `blind_gate.py audit-tuning`（反硬編碼掃描＋`tests/` 100% 通過）。

---

### Stage 1：外部 OOD 盲測集蒐集與加密封存（Curator）
設定 `RUN_DIR=evals/blind_runs/run_<YYYYMMDD_HHMM>`，從外部公開權威來源蒐集完整盲測集並存成 `$RUN_DIR/raw_external.json`（須符合 `evals/blind_gate.py` 之 4 個欄位）：
1. **`l1_calendar`（至少 50 筆）**：取自香港天文台／台灣中央氣象署／權威萬年曆之西曆↔農曆與 24 節氣真實紀錄，須涵蓋 1950–2040 多年代、多個閏月、24 節氣交節前後 ±10 分鐘（附 `nearest_term_name` 與 `nearest_term_time`）、跨立春、晚子時（23:00–23:59）、以及非東八區經度（如東京 139.69°、紐約 -74.01°、烏魯木齊 87.62°）。
2. **`l1_lexicon`（至少 60 筆）**：從訓練集以外的近年台灣常見名字、當代公開人物、罕見複姓與生僻正體字抽樣，每筆向權威辭典核實 `kangxi_strokes`、`radical`、`wuxing`、`tone`（附 `source_name` 供零洩漏檢核）。
3. **`l1_detector`（至少 60 筆，正負樣本各半）**：新構建未見人名之「正樣本（新國／台語諧音、父母家諱、地支合沖刑害、`--cast` 尾音撞車、當代爆款重名）」與「負樣本（正常佳名）」，標註 `expected_alert` 與 `alert_type`。
4. **`e2e_cases`（至少 16 題）**：平均覆蓋軌道 A（一般生辰、預產期邊界、晚子時＋跨立春、雙姓融合、家族字輩＋長輩要五格）、軌道 B（先秦／漢末／晚唐／晚明／現代不同階層、好名 vs 四大類壞名、既有角色防撞）、軌道 C（跨朝代檢索與「查無此人」誠實邊界），每題附 5–6 條可二元判定的 `must_pass_checks`。

立即執行封存並刪除明文：
```bash
python3 evals/blind_gate.py seal --input $RUN_DIR/raw_external.json --run-dir $RUN_DIR --sealed-ratio 0.30 --delete-input
```

---

### Stage 2：Baseline 全量盲測（L1–L4，Dev ＋ Sealed 雙軌）
1. L1 確定性引擎 Baseline 計分（`sealed` 僅印總分摘要）：
   ```bash
   python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split dev --phase baseline
   python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split sealed --phase baseline
   ```
2. 產出脫敏純題目檔並由兩組**獨立 Solver** 分別作答，存成 `$RUN_DIR/outputs_dev_baseline.json` 與 `$RUN_DIR/outputs_sealed_baseline.json`：
   ```bash
   python3 evals/blind_gate.py strip-for-solver --run-dir $RUN_DIR --split dev --phase baseline
   python3 evals/blind_gate.py strip-for-solver --run-dir $RUN_DIR --split sealed --phase baseline
   ```
3. 產出 Judge Rubric 並由兩組**獨立 Judge** 依 `evals/accuracy_methodology.md` 評分，輸出 `$RUN_DIR/e2e_scores_dev_baseline.json`（含逐題診斷）與 `$RUN_DIR/e2e_scores_sealed_baseline.json`（**只含彙總分數 JSON，嚴禁揭露 sealed 細節**）：
   ```bash
   python3 evals/blind_gate.py export-for-judge --run-dir $RUN_DIR --split dev --phase baseline
   python3 evals/blind_gate.py export-for-judge --run-dir $RUN_DIR --split sealed --phase baseline
   ```

---

### Stage 3：系統性根因診斷（僅檢視 `dev_blind`）
依 `l1_dev_baseline.json` 與 `e2e_scores_dev_baseline.json` 將所有未滿分與 Fatal 案例分類並排序：
- `Engine Bug`（曆法／節氣／八字／聲學演算法缺陷）
- `Lexicon OOV / Attr Error`（字典缺字或康熙筆畫／部首／五行／聲調錯誤）
- `Rule / Detector Gap`（諧音／避諱／防撞漏抓或誤殺）
- `Skill / Prompt Ambiguity`（`SKILL.md` 或 `references/` 規則不清）

---

### Stage 4：泛化調優、A/B 匿名盲審與門禁稽核
1. 僅針對 Stage 3 找出的**系統性根因**修補（1–2 輪迭代，補齊必要單元測試至 `tests/`；嚴禁把盲測人名／日期硬編碼進程式碼或規則範例）。
2. 執行強制稽核（反硬編碼掃描＋`tests/` 100% 通過）：
   ```bash
   python3 evals/blind_gate.py audit-tuning --run-dir $RUN_DIR
   ```
3. 重跑 `dev` 終版 L1 與 E2E（全新 Solver 產出 `$RUN_DIR/outputs_dev_final.json`，獨立 Judge 產出 `$RUN_DIR/e2e_scores_dev_final.json`）：
   ```bash
   python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split dev --phase final
   ```
4. 執行 `dev` Baseline vs. Final **匿名隨機對調 A/B 盲審**與解盲：
   ```bash
   python3 evals/blind_gate.py make-ab-blind --run-dir $RUN_DIR --baseline $RUN_DIR/outputs_dev_baseline.json --candidate $RUN_DIR/outputs_dev_final.json
   # 交由獨立 Judge 產出 $RUN_DIR/ab_judgments.json 後解盲：
   python3 evals/blind_gate.py unblind-ab --run-dir $RUN_DIR --judgments $RUN_DIR/ab_judgments.json
   ```

---

### Stage 5：封存終測集解封驗收與發布門禁
所有程式碼與 Skill 檔案凍結後，執行一次性 `sealed` 終測與總檢核：
```bash
python3 evals/blind_gate.py score-l1 --run-dir $RUN_DIR --split sealed --phase final
python3 evals/blind_gate.py strip-for-solver --run-dir $RUN_DIR --split sealed --phase final
python3 evals/blind_gate.py export-for-judge --run-dir $RUN_DIR --split sealed --phase final
```
由全新 Solver 作答 `$RUN_DIR/solver_prompts_sealed_final.json`、獨立 Judge 輸出 `$RUN_DIR/e2e_scores_sealed_final.json`，執行終審門禁：
```bash
python3 evals/blind_gate.py verify-release --run-dir $RUN_DIR --dev-e2e $RUN_DIR/e2e_scores_dev_final.json --sealed-e2e $RUN_DIR/e2e_scores_sealed_final.json
```

---

### Stage 6：GitHub 交付（Pull Request，不直接動 `main`）
1. 執行裁判完整性檢查（輸出必須為空）與 `git status` 確認未誤加 `evals/blind_runs/` 或 `.vault_key`：
   ```bash
   git diff main -- evals/blind_gate.py evals/accuracy_methodology.md evals/training_and_seen_names.json
   git status -s
   ```
2. 依功能分類整理乾淨的 commits 並推送分支 `feat/blind-eval-tuning-<YYYYMMDD>` 到 `origin`，建立指向 `main` 的 Pull Request：
   - 若 `verify-release` 回傳 **`0`（PASS）**：開立正式 PR，內文必附：
     1. Baseline vs. Final 指標對照表（`dev_blind` 與 `sealed_blind` 的 L1–L4、Composite、Fatal、過擬合分差 $|\Delta|$）
     2. A/B 匿名對決勝率與 `release_report.md` 完整表格
     3. 裁判檔案零變動證明與 `tests/` 100% 通過紀錄
     4. 每項系統性改動的根因與泛化理由
   - 若 `verify-release` 回傳 **非 `0`（FAIL）**：**嚴禁掩蓋或硬過**，改開標註 `[WIP / BLOCKED]` 的 Draft PR（或直接回報），誠實列出未達門檻項目、過擬合／退化分析與建議回滾的 commit。
```
