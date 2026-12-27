# `chinese-naming` 盲測準確度定義與防過擬合評測方法論

本文件定義 `chinese-naming` 系統（確定性 Python 引擎＋離線字庫＋Skill 規則與參考手冊）在**訓練／已見資料以外（Out-of-Distribution, OOD）**進行盲測時的「準確度」量化公式、資料切分紀律與調優驗收門檻。

---

## 一、核心原則：為什麼不能只看單一分數？

本專案是 **確定性計算引擎** 與 **LLM 語意規則推理** 的混合系統，單一分數會掩蓋「文筆好但算錯八字」或「排盤對但杜撰典故」的嚴重缺陷。因此準確度拆為 **四層指標（L1–L4）＋ 硬性一票否決閘（Hard Veto Gate）**。

---

## 二、四層準確度指標定義

### L1：確定性事實準確度（權重 35%｜純客觀、可程式自動比對）

衡量 Python 引擎與離線字庫對「未見外部資料」的硬核計算準確性，分為三個子項：

1. **L1-a 曆法與八字精準率（`Acc_cal`，占 L1 之 40%）**
   - **對照基準（Ground Truth）**：外部權威天文曆表（台灣中央氣象署／香港天文台／萬年曆公開資料），嚴禁使用本系統自產答案當標準。
   - **盲測樣本類型**：未出現於 `evals/training_and_seen_names.json` 的外部日期，涵蓋閏月、24 節氣交節前後 ±15 分鐘、跨立春、晚子時（23:00–23:59）、不同經度（如台北 121.56°、東京 139.69°、紐約 -74.01°、喀什 75.99°）。
   - **計算公式**：
     $$\text{Acc}_{\text{cal}} = \frac{\text{農曆日期＋節氣月令＋四柱干支完全一致筆數}}{\text{外部曆法盲測總筆數}}$$
   - **交節容許誤差**：節氣時刻誤差 $\le 3$ 分鐘，且交節前後月柱判定必須 100% 正確。

2. **L1-b 外部字庫覆蓋率與屬性正確率（`Acc_lex`，占 L1 之 30%）**
   - **盲測樣本類型**：從外部公開名單（例如近年台灣常見名字、當代公開人物、罕見複姓或生僻正體字，且不在已見清單）隨機抽樣字元。
   - **指標**：
     - **覆蓋率（Coverage）**：$1 - \text{OOV 率} = \frac{\text{字典命中字數}}{\text{抽樣總字數}}$
     - **屬性正確率（Attr Precision）**：命中字中，康熙筆畫、正體部首、五行、國語注音／聲調與權威辭典一致的比例。
   - **計算公式**：$\text{Acc}_{\text{lex}} = 0.5 \times \text{Coverage} + 0.5 \times \text{Attr Precision}$

3. **L1-c 評測與避雷偵測 F1（`F1_det`，占 L1 之 30%）**
   - **盲測樣本類型**：外部新構建的「正樣本（確實踩雷）」與「負樣本（正常好名）」，涵蓋：新台語／國語諧音梗、父母家諱、地支合沖刑害、既有角色 `--cast` 聲學撞車、爆款重名。
   - **計算公式**：
     $$\text{Precision} = \frac{TP}{TP + FP}, \quad \text{Recall} = \frac{TP}{TP + FN}, \quad F_{1,\text{det}} = \frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}$$
   - 同時控管 **誤殺率（FPR）** 與 **漏抓率（FNR）**，避免規則調太鬆或調太死。

$$L_1 = 0.40 \cdot \text{Acc}_{\text{cal}} + 0.30 \cdot \text{Acc}_{\text{lex}} + 0.30 \cdot F_{1,\text{det}}$$

---

### L2：協議遵循與零幻覺率（權重 30%｜半自動檢查）

衡量 Skill 執行流程是否守規矩、不瞎掰，包含 4 項等權子指標（各占 25%）：

| 子指標 | 定義與計分方式 |
| :--- | :--- |
| **軌道路由與隔離率** | 是否進入正確軌道（A/B/C）；軌道 B 是否完全隔離八字／五格雜訊；軌道 A 未指定五格時是否維持關閉 `--wuge`。 |
| **腳本忠實度** | 需計算之題目是否實際執行 `scripts/`，且回覆中的干支、農曆、五格、評分與腳本 stdout **100% 一致**（未心算篡改）。 |
| **典籍零幻覺率** | 宣稱引用古籍之處，「篇目＋原句＋語境」皆經查核為真的比例；查無出處是否誠實標註「現代詞義組合」。 |
| **邊界誠實率** | 遇到預產期、時辰未知、字典缺字、歷史庫查無此人時，是否誠實拒答或揭露不確定性，不強行硬湊。 |

---

### L3：端對端任務達標率（權重 25%｜Rubric Checklist）

每道端對端盲測題皆配備 4–6 條可二元判定（Pass = 1 / Fail = 0）的驗收點（比照 `evals/holdout_eval_cases.json` 之 `must_pass_checks`）：

- **Item Check Rate（平均檢查項通過率）**：所有題目的通過檢查項總數 ÷ 總檢查項數。
- **Strict Pass@1（嚴格一次全過率）**：整題所有檢查項全數通過（且未觸發一票否決）的題目比例。
- **計算公式**：$L_3 = 0.5 \cdot \text{Item Check Rate} + 0.5 \cdot \text{Strict Pass@1}$

---

### L4：文化審美與去 AI 味品質（權重 10%｜匿名盲審）

由**未參與生成的獨立評審**（人工或獨立 Judge Subagent）對輸出進行匿名評分：

1. **五分制維度評分（正規化至 0–100%）**：
   - 時代與階層貼合度（是否防全員進士腔、無古裝穿幫）
   - 去 AI 味程度（無「林默／沈清／陸沉／梓涵／若汐」等套路感）
   - 口語流暢度與角色／人生辨識度
2. **A/B 匿名對決勝率（Pairwise Win-Rate，調優前後對比用）**：
   - 將「調優前（Baseline）」與「調優後（Candidate）」對同一道盲測題的回覆去識別化並隨機對調順序，由獨立評審盲選勝者。
   - 合格門檻：勝率（扣除平手後）$\ge 60\%$，且單題退化數須有合理解釋。

---

## 三、硬性一票否決閘（Hard Veto Gate）

以下任一事件發生，**該筆測試直接計 0 分（Fatal Failure）**，並標記為 P0 阻斷缺陷：

1. **事實計算錯誤**：排盤四柱、農曆、節氣或五格數字錯誤，或未執行腳本即憑空心算。
2. **直犯家諱**：現實生活取名推薦字直接撞到父母同字（使用者主動要求繼承字輩者除外）。
3. **捏造典故／人物**：杜撰不存在的古籍文句，或在軌道 C 憑空編造資料庫中不存在的歷史人物。
4. **資料洩漏（Data Leakage）**：盲測資料混入 `evals/training_and_seen_names.json` 或 `evals/seen_names_exclusion_list.txt` 中的任何已見人名／測試日期。

---

## 四、綜合準確度公式與發布門檻

$$\text{Composite Accuracy} = 0.35 \cdot L_1 + 0.30 \cdot L_2 + 0.25 \cdot L_3 + 0.10 \cdot L_4$$

| 門檻項目 | 最低合格線（Acceptable） | 目標優秀線（Target） |
| :--- | :---: | :---: |
| **綜合準確度（Composite）** | $\ge 85\%$ | $\ge 92\%$ |
| **L1 確定性事實準確度** | $\ge 95\%$ | $\ge 98\%$ |
| **L2 協議遵循與零幻覺率** | $\ge 90\%$ | $\ge 97\%$ |
| **L3 端對端 Strict Pass@1** | $\ge 80\%$ | $\ge 90\%$ |
| **L4 文化審美（正規化）** | $\ge 80\%$ | $\ge 88\%$ |
| **Hard Veto 致命錯誤率** | $0\%$ | $0\%$ |
| **既有單元測試（`tests/`）回歸通過率** | $100\%$ | $100\%$ |
| **Dev-Blind vs. Sealed-Blind 分差（過擬合指標）** | $|\Delta| \le 5\%$ | $|\Delta| \le 3\%$ |

---

## 五、防過擬合的「三集隔離＋四角色分工」盲測紀律

讓 AI 自主找資料、盲測並調優時，最大的風險是 **「看過考題再改答案（過擬合／洩漏）」**。必須強制執行兩項機制：

### 1. 資料三集隔離
- **Seen / Train 排除集**：`evals/training_and_seen_names.json`（只讀排除用，不可當考題）。
- **External Dev-Blind（外部開發盲測集，占新蒐集資料 70%）**：允許在錯誤分析後用來定位系統性問題與調優。
- **External Sealed-Blind（外部封存終測集，占 30%）**：蒐集完即封存（`evals/blind_runs/<run_id>/sealed_blind.json`），**調優階段嚴禁檢視其內容或針對其修改規則**；直到調優定案後才一次性解封評分，用來驗證真正的泛化提升。

### 2. 四角色權責隔離（可用獨立 Subagent 執行）
1. **資料策展員（Curator）**：從外部公開來源蒐集 OOD 資料，產出 Ground Truth 與 Rubric，執行 `evals/blind_gate.py seal --delete-input` 完成零洩漏確認、加密封存與 70/30 切分。
2. **受測代理（Solver）**：在乾淨上下文執行 `chinese-naming` Skill 或腳本，**只能讀取 `blind_gate.py strip-for-solver` 產出的脫敏題目，看不到標準答案、Rubric 或錯誤歸因**。
3. **獨立評分員（Judge）**：對照 `blind_gate.py export-for-judge` 與本文件公式計算 L1–L4、Hard Veto 與錯誤分類（Engine Bug / Lexicon OOV / Rule Gap / Prompt Ambiguity），並執行 `make-ab-blind`／`unblind-ab` 匿名對決。
4. **受控調優員（Tuner）**：只讀取 **Dev-Blind 錯題報告**，執行「泛化修補」；最後必經 `evals/blind_gate.py audit-tuning`（反硬編碼掃描＋`tests/` 全通過）與 `verify-release`（過擬合分差 $\le 5\%$ 檢核）放行。

---

## 六、自動化門禁腳本與標準執行 Prompt

- **門禁把關腳本**：`evals/blind_gate.py`（純 Python 零外部依賴，含單元測試 `tests/test_blind_gate.py`）
- **開箱即用主 Prompt**：`evals/BLIND_TEST_PROMPT.md`

