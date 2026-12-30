# 中華文化取名與姓名評測工具（`chinese-naming`）

給台灣繁體中文使用者的**現實取名測名與小說／遊戲創作命名工具**。由三部分組成：中華 3,000 年 2,000 位真實歷史人物資料庫、純 Python 無外部依賴的天文曆法與聲學防撞引擎，以及可搭配 ChatGPT、Claude、Gemini 與各大 AI Agent 使用的 `chinese-naming` Skill。除了直接開[線上網頁版](https://zakk0610.github.io/chinese-naming-research/)免費使用，也能把整包 Skill 交給自己常用的 AI 聊天室。

> **設計理念：算得出來的交給 Python，需要語感與故事的才交給 AI。**
>
> 農曆節氣、真太陽時、八字四柱、地支合沖刑害、康熙筆畫與聲調平仄全由確定性 Python 腳本計算，不讓 AI 心算猜測；同時把「現實生活取名」與「創作角色取名」分開處理，避免八字術語污染小說語感，也不會讓古裝角色穿幫。每組推薦名都會列出亮點與可商榷處，並附上淘汰區與死因。

## 線上網頁版（免安裝、免填 API Key）

直接開啟 **[名硯｜中華文化取名與評測工坊](https://zakk0610.github.io/chinese-naming-research/)** 就能使用（透過 Pyodide 在你的瀏覽器裡執行純 Python 引擎，**輸入的生辰與故事都不會上傳到任何伺服器**）：

- **姓名體檢與嘴邊四句試唸**：支援「現實生活」與「小說／遊戲創作」雙軌切換，並內建**性別氣質光譜分析（男／女／中性）**（含歷史 2,000 人跨性別用字與尾字聲調對照、八字大運順逆與五格現代性別觀）。現實模式可算農曆、真太陽時、八字四柱、命局地支必避字根、生肖喜忌部首圖卡、太陽星座氣質靈感（不計入命理分數），並把五格數理做成預設關閉的選配開關；創作模式隔離八字與五格，專查戲劇張力、AI 套路名與諧音，並附四句依性別調整的台灣國語語音試唸。
- **故事取名所（不用交出 API Key）**：採免金鑰兩步流程。步驟 1 填好故事或寶寶條件，按一下複製帶完整 Skill 參考手冊與算好命盤／朝代典範的提示詞，貼去你平常就在用的 ChatGPT、Gemini 或 Claude；步驟 2 把 AI 回覆貼回網頁，交給純 Python 腳本批次打分並把踩雷候選刷進淘汰區。頁內也附免金鑰範例演示。
- **卡司防撞雷達**：一次貼進 2–40 位作品角色（自動拆解歐陽、司馬、上官等複姓），立刻抓出同字重複、尾音同音、韻母相近與 AI 網文套路名。

## 快速使用（AI 聊天視窗）

如果你想直接在 ChatGPT、Claude 或 Gemini 裡完整對話取名：

1. 點本頁右上角綠色 **`Code`** → **`Download ZIP`** 下載。
2. 打開 ChatGPT、Claude 或 Gemini，上傳 `.zip`（建議開啟程式碼執行／Code Execution 讓 AI 直接跑 Python 腳本）。
   - *註：若介面不能直接傳 `.zip`（如部分 Gemini 介面），請先解壓縮，改傳 [`.agents/skills/chinese-naming/SKILL.md`](.agents/skills/chinese-naming/SKILL.md)、`scripts/` 與 `references/` 裡的檔案。*
3. 看你的需求挑一段複製貼上，改掉【】內的內容後送出：

### 用法 A｜現實生活新生兒取名、改名或測名
```text
請讀取 .agents/skills/chinese-naming/SKILL.md（若我上傳的是壓縮檔請先解壓縮），進入「軌道 A：現實生活取名／測名」。
- 姓氏：【陳】、性別：【男／女／中性】、單雙名偏好：【雙名】
- 出生時間：【國曆 2026-05-18 14:30，台北（若還沒出生或不想算八字就寫略過）】
- 父母或長輩姓名（避諱或意象融合）：【陳志明、林雅婷】
- 家族字輩或期望氣質：【無固定字輩，希望中性耐看、避開近十年常撞名的字】
- 是否參考五格數理：【否（若長輩在意改寫是）】
請先執行 scripts/calendar_bazi.py 排盤，候選名逐一跑 scripts/name_evaluator.py --mode real 驗收，並列出淘汰區與死因。
```

### 用法 B｜小說／漫畫／遊戲角色創作取名（好名或四大類壞名）
```text
請讀取 .agents/skills/chinese-naming/SKILL.md（若我上傳的是壓縮檔請先解壓縮），進入「軌道 B：創作取名」（隔離八字與五格）。
- 世界觀與時代：【南宋武俠／漢唐／明清權謀／現代都市】
- 角色身分與階級檔位：【S 皇族世家／A 書香名門／B 武人商賈／C 市井底層】
- 角色個性與故事大綱：【表面是笑臉迎人的藥鋪掌櫃，其實為了十年前滅門案暗中佈局】
- 命名需求：【同時提供好名與偽君子反諷／悲劇伏筆壞名，並附表字（符合禮制才給）、江湖渾名與稱謂矩陣】
- 同作品既有角色（防撞音與撞字）：【沈孤雲、顧清安】
請先用 scripts/history_query.py 參考同朝代真實人物，候選名逐一跑 scripts/name_evaluator.py --mode fiction 驗收，並附嘴邊四句口語壓測與淘汰區死因。
```

### 用法 C｜查詢中華 3,000 年 2,000 位真實歷史人物命名哲學
```text
請讀取 .agents/skills/chinese-naming/SKILL.md，進入「軌道 C：歷史命名研究與典範檢索」，執行 scripts/history_query.py 幫我查【宋遼金元／女性／出自《詩經》】的真實歷史人物命名範例，整理他們的取名邏輯與名、字搭配關係。
```

- **免費版或無法執行腳本的純文字對話**：也可以直接去[線上網頁版](https://zakk0610.github.io/chinese-naming-research/)「故事取名所」按**步驟 1 複製完整 Skill 提示詞**貼進聊天室，拿到結果後再貼回網頁的**步驟 2** 跑腳本驗收。

---

## 進階安裝（免每次重傳）

### AI Agent（Antigravity / Claude Code / Codex / Gemini CLI / Cursor）
在 Antigravity 直接開啟本專案資料夾就會自動偵測 `.agents/skills/chinese-naming/SKILL.md`；如果想裝到本機全域跨專案使用：

```bash
# 符號連結安裝（更新專案時自動同步）
./install.sh

# 或獨立複製安裝／移除
./install.sh --copy
./install.sh --uninstall
```

使用其他 AI Agent 時，也可以直接貼這句請 Agent 協助安裝：

```text
幫我從 GitHub 安裝這個 Skill：https://github.com/zakk0610/chinese-naming-research
```

### 網頁版 AI 長期安裝
- **Claude 網頁版**：`Customize > Skills` 上傳壓縮後的 `.agents/skills/chinese-naming/`（需先開啟 Code Execution）。
- **ChatGPT 網頁版**：`Plugins > Plugin Directory > Skills` 上傳（依方案開放）。
- **Gemini 網頁版**：在 Skills 建立新技能，貼入 `SKILL.md` 內容並附加 `scripts/`、`data/` 與 `references/` 檔案。

---

## 研究報告與開源資料集

- [中華 3,000 年 2,000 位歷史人物量化分析報告](research/02_3000yr_2000_figures_analysis.md)：涵蓋先秦至近現代 2,000 位零重複真實人物（含 343 位女性、23 位清代台灣歷史人物）。統計顯示先秦與秦漢單名逾八成，隋唐雙名以 54.8% 首度超車，近現代雙名達 90.5%；跨三千年主力典籍為《詩經》（12.2%）、《周易》（7.2%）、《尚書》（7.0%）與《論語》（5.3%）。
- [古今取名系統、五大流派與開源生態研究](research/01_naming_systems_survey.md)：釐清傳統字義音韻、八字喜用與 20 世紀才出現的五格數理之間的歷史脈絡。
- [農曆節氣、八字喜用、地支聯動與父母家族指南](research/03_bazi_calendar_family_guide.md)：整理天文定氣定朔曆法、真太陽時校正、地支合沖刑害審查與父母姓名融合避諱原則。
- [中華文化姓名性別研究報告（男、女、中性光譜）](research/04_gender_naming_study.md)：從 2,000 位真實歷史人物量化統計 194 個跨性別共用字、尾字平仄性別差異（女性尾字平聲 72.4% vs 男性仄聲 39.1%），並整理現代台灣中性命名策略與八字大運順逆、五格現代性別觀。
- 開源原始資料集：[historical_figures_2000.csv](data/historical_figures_2000.csv)（UTF-8 BOM，Excel 可直接開）、[historical_figures_2000.json](data/historical_figures_2000.json) 與 `data/dynasties/` 分朝代 JSON。

---

## 回饋與問題回報

發現諧音漏抓、想補充康熙字庫、調整生肖或創作規則，歡迎直接聯絡作者：
- **Email**：`zakk0610@gmail.com`
- **GitHub 問題回報**：[線上填寫回報（GitHub Issues）](https://github.com/zakk0610/chinese-naming-research/issues)

---

<details>
<summary>開發者參考（本機啟動網頁、CLI 指令、自動化測試與專案結構）</summary>

所有核心引擎與本機網頁伺服器皆使用 Python 3 標準函式庫，**不需要 `pip install` 任何第三方套件**。

```bash
# 1. 本機啟動網頁（http://127.0.0.1:8000）
./run_web.sh

# 2. 組裝 GitHub Pages 純靜態站點（含單一來源 Pyodide 引擎與 .nojekyll）
python3 web/build_static_site.py --out _site

# 3. 排八字＋農曆＋節氣＋命局地支聯動必避字根
python3 .agents/skills/chinese-naming/scripts/calendar_bazi.py --solar 2026-05-18 --time 14:30 --lon 121.56

# 4. 現實生活姓名評測（加 --wuge 開啟選配五格數理）
python3 .agents/skills/chinese-naming/scripts/name_evaluator.py --surname 陳 --given 景行 --mode real --favorable 木,水 --avoid-branches 辰,丑 --parents "陳志明,林雅婷" --wuge

# 5. 小說創作反派評測＋既有角色聲學防撞
python3 .agents/skills/chinese-naming/scripts/name_evaluator.py --surname 謝 --given 孤煞 --mode fiction --alignment bad --cast "沈孤雲,顧清安"

# 6. 檢索 2,000 位真實歷史人物
python3 .agents/skills/chinese-naming/scripts/history_query.py --dynasty 宋遼金元 --classic 詩經 --limit 10 --stats

# 7. 執行全套自動化測試（既有核心引擎＋網頁 API）
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s web/tests -v
```

```text
china_naming_research/
├── README.md
├── LICENSE                                  # MIT License
├── install.sh                               # 安裝 Skill 至 Antigravity 全域目錄
├── run_web.sh                               # 本機啟動網頁伺服器（零外部依賴）
├── .github/workflows/pages.yml              # 自動測試並部署 GitHub Pages
├── web/                                     # 網頁應用（本機伺服器與 Pyodide 靜態版共用）
│   ├── app/                                 # engine.py / llm_service.py / server.py / fastapi_app.py
│   ├── static/                              # index.html / styles.css / app.js / worker.js
│   ├── build_static_site.py                 # 單一來源靜態站點打包腳本
│   └── tests/                               # 網頁 API 與腳本驗收流程測試
├── .agents/skills/chinese-naming/           # Skill 本體（單一事實來源）
│   ├── SKILL.md
│   ├── scripts/                             # calendar_bazi.py / name_evaluator.py / history_query.py
│   ├── data/                                # 2,216 字康熙字典、五格、生肖、諧音與 2,000 歷史人物
│   └── references/                          # 按軌道漸進揭露的 8 份參考手冊
├── research/                                # 4 份研究報告
├── data/                                    # 開源歷史人物 CSV / JSON 與統計摘要
├── analysis/                                # 資料驗證與統計腳本
└── tests/                                   # 核心引擎與盲測門禁單元測試
```

</details>

---

## 免責聲明與授權

- 命理、五行、生肖與星座分析皆屬於文化語境與審美參考，**不作宿命定論**；現實取名仍請以讀音順口、書寫實用與家人共識為主。
- Copyright © 2026 Zakk Chen ([zakk0610](https://github.com/zakk0610))，本專案採 [MIT License](LICENSE) 開源授權。專案內的程式碼、研究報告與整理資料皆採潔淨室原創撰寫；傳統曆法天文公式、古籍原文與歷史史實均屬公共領域文化遺產。
