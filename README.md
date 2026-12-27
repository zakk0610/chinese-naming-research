# 中華文化取名研究與 Antigravity Skill（`chinese-naming`）

這套台灣繁體中文開源專案包含三個部分：**中華 3,000 年 2,000 位真實歷史人物量化資料集**、**純 Python 無外部依賴的天文曆法／八字／聲學防撞引擎**，以及 **Antigravity Agent Skill**。

支援兩大使用情境：一是**現實生活取名／測名**，涵蓋新生兒命名、改名、農曆節氣、八字喜用、命局地支合沖刑害聯動審查、父母姓名融合與避諱、家族字輩，以及選配五格與生肖；二是**小說／漫畫／遊戲創作取名**，依角色個性與故事大綱設計好名字與四大類壞名字，並搭配反 AI 味「取名現場」法則、六大階層分流防全員進士腔、名／字／號／小名／江湖渾名與稱謂矩陣、嘴邊四句口語壓測，以及角色群體聲學防撞。

---

## 核心特色與架構設計

1. **三軌硬分流（避免規則互染、拒絕膨脹成垃圾 Skill）**
   - **軌道 A（現實生活取名／測名）**：只載入八字聯動、父母避諱與評分倫理；**五格數理預設關閉（`--wuge` 選配）**，兼顧反偽科學紀律與長輩需求。
   - **軌道 B（小說／漫畫／遊戲創作）**：**完全隔離八字與五格雜訊**，聚焦反 AI 味創作心法、古裝紀年防穿幫（宋前無補五行偏旁、古代無五格、未冠／僕役無表字）、六大階層華麗度預算與好／壞名字設計。
   - **軌道 C（歷史人物哲學查詢）**：即時檢索 2,000 位橫跨商周至當代之真實歷史人物資料庫。

2. **純 Python 零外部依賴確定性引擎（「排盤輸出即事實」，絕不靠 LLM 心算）**
   - `calendar_bazi.py`：以 Jean Meeus 天文太陽／月球視黃經演算法實作正統「定氣定朔＋冬至在十一月＋無中氣置閏」西曆↔農曆雙向換算、精確 24 節氣、真太陽時經度與均時差校正、八字四柱排盤、藏干五行加權、扶抑／調候喜用神，以及**命局地支合沖刑害聯動審查**。
   - `name_evaluator.py`：內建 **2,216 字**台灣正體康熙字典筆畫／部首／五行／國語聲韻離線字典（含 689 組異體與簡繁對照），執行 100 分制評測、國／台語諧音避雷、當代高重名流行字警示、父母家諱檢查、創作好／壞／反諷／悲劇／賤名評測、以及 `--cast` 群體角色聲學防撞與嘴邊四句口語壓測。
   - `history_query.py`：多維度檢索 2,000 位真實歷史人物命名哲學與典籍出處。

3. **中華 3,000 年 2,000 位真實歷史人物量化研究**
   - 收錄先秦（240）、秦漢（270）、魏晉南北朝（230）、隋唐五代（290）、宋遼金元（300）、明（240）、清（230，含 23 位台灣歷史人物）、近現代（200），共 **2,000 位**零重複真實人物（含 **343 位女性**）。
   - 統計顯示：先秦與秦漢單名逾八成 → 隋唐雙名以 54.8% 首度超過單名 → 近現代雙名達 90.5%；《詩經》（12.2%）、《周易／易經》（7.2%）、《尚書》（7.0%）、《論語》（5.3%）才是跨三千年主力典籍。

---

## 專案目錄導覽

```text
china_naming_research/
├── README.md
├── LICENSE                                  # MIT License
├── install.sh                               # 選用：一鍵安裝 Skill 至 Antigravity 全域目錄
├── research/                                # 研究報告
│   ├── 01_naming_systems_survey.md          # 古今取名系統、五大流派與開源生態研究
│   ├── 02_3000yr_2000_figures_analysis.md   # 中華 3,000 年 2,000 位歷史人物量化分析報告
│   └── 03_bazi_calendar_family_guide.md     # 農曆節氣、八字喜用、地支聯動與父母家族指南
├── data/                                    # 開源結構化研究資料集
│   ├── historical_figures_2000.json         # 2,000 位歷史人物完整 JSON
│   ├── historical_figures_2000.csv          # 對應 CSV（UTF-8 BOM，Excel 友善）
│   ├── stats_summary.json                   # Python 量化統計結果
│   └── dynasties/01_pre_qin.json ~ 08_modern.json  # 按朝代模組化分檔（便於 PR 擴充）
├── analysis/                                # 資料驗證與統計腳本
│   ├── validate_dataset.py                  # Schema、零重複、繁體正字檢查與合併工具
│   └── analyze_figures.py                   # 量化統計產出工具
├── .agents/skills/chinese-naming/           # Antigravity Skill 本體（工作區自動發現）
│   ├── SKILL.md                             # 主指令檔（<120 行三軌硬分流入口）
│   ├── scripts/
│   │   ├── calendar_bazi.py                 # 農曆／節氣／真太陽時／八字／地支聯動引擎
│   │   ├── name_evaluator.py                # 綜合評測／康熙五格／諧音避諱／創作防撞引擎
│   │   └── history_query.py                 # 2,000 位歷史人物檢索器
│   ├── data/                                # 離線字典與規則檔（2,216 字康熙字典等）
│   └── references/                          # 按軌道漸進揭露的 7 份專業參考手冊
└── tests/                                   # 完整自動化單元測試套件
```

---

## Antigravity 使用與安裝方式

### 方式一：工作區直接使用（預設）
直接在 Antigravity 開啟本專案資料夾，系統會自動偵測 `.agents/skills/chinese-naming/SKILL.md`，無須安裝任何 Python 第三方套件即可使用。

### 方式二：安裝至本機全域（選用，跨專案可用）
若希望在其他 Antigravity 工作區也能隨時呼叫此 Skill，可於終端機執行：
```bash
# 符號連結安裝（建議：更新專案時自動同步）
./install.sh

# 或獨立複製安裝
./install.sh --copy

# 移除全域安裝
./install.sh --uninstall
```

---

## CLI 腳本快速試用

```bash
# 1. 排八字＋農曆＋節氣＋命局地支聯動必避字根
python3 .agents/skills/chinese-naming/scripts/calendar_bazi.py --solar 2026-05-18 --time 14:30 --lon 121.56

# 2. 現實生活姓名綜合評測（加 --wuge 可開啟選配五格數理）
python3 .agents/skills/chinese-naming/scripts/name_evaluator.py --surname 陳 --given 景行 --mode real --favorable 木,水 --avoid-branches 辰,丑 --parents "陳志明,林雅婷" --wuge

# 3. 小說創作反派／偽君子／悲劇伏筆評測＋既有角色聲學防撞
python3 .agents/skills/chinese-naming/scripts/name_evaluator.py --surname 謝 --given 孤煞 --mode fiction --alignment bad --cast "沈孤雲,顧清安"

# 4. 檢索 2,000 位真實歷史人物命名典範
python3 .agents/skills/chinese-naming/scripts/history_query.py --dynasty 宋遼金元 --classic 詩經 --limit 10 --stats

# 5. 執行完整自動化測試套件
python3 -m unittest discover -s tests -v
```

---

## 版權與授權條款

Copyright © 2026 Zakk Chen ([zakk0610](https://github.com/zakk0610))

本專案採用 [MIT License](LICENSE) 開源授權，歡迎自由使用、修改與散佈，使用時請保留原版權與授權宣告。專案內的程式碼、研究報告與整理資料皆採潔淨室原創編寫；傳統曆法天文公式、古籍原文與歷史史實均屬公共領域文化遺產。
