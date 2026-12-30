"""確定性取名與評測引擎封裝層（純 Python 零外部依賴）。

直接複用 `.agents/skills/chinese-naming/scripts/` 內的曆法八字與姓名評測核心，
不重複實作演算法，確保網頁結果與 CLI 腳本完全一致。
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = PROJECT_ROOT / ".agents" / "skills" / "chinese-naming"
SCRIPTS_DIR = SKILL_DIR / "scripts"
DATA_DIR = SKILL_DIR / "data"
REFS_DIR = SKILL_DIR / "references"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import calendar_bazi  # noqa: E402
import name_evaluator  # noqa: E402

# 常見中文複姓表（用於整名自動拆解）
COMPOUND_SURNAMES = {
    "歐陽", "司馬", "上官", "諸葛", "東方", "獨孤", "南宮", "慕容",
    "夏侯", "皇甫", "尉遲", "公孫", "長孫", "宇文", "司徒", "司空",
    "太史", "端木", "百里", "令狐", "軒轅", "聞人", "赫連", "澹台",
    "公冶", "宗政", "濮陽", "淳于", "單于", "申屠", "公羊", "仲孫",
    "鍾離", "拓跋", "呼延", "鮮于", "西門", "北宮", "第五", "呼延",
    "公西", "叔孫", "司寇", "南門", "東郭", "百里", "左丘", "羊舌",
}

# 小說／網文常見 AI 高頻套路名（預設於創作體檢與防撞雷達提醒）
AI_FICTION_CLICHE_FULL = {
    "林默", "沈清", "陸沉", "顧言", "蘇清", "謝辭", "蕭景", "雲澈",
    "墨淵", "夜宸", "楚離", "葉凡", "顧辭", "沈硯", "陸離", "白澤",
    "顧清", "沈默", "蘇墨", "林淵", "蕭寒", "葉塵", "凌風", "沐風",
}

AI_FICTION_CLICHE_GIVEN_CHARS = {
    "默", "澈", "宸", "淵", "辭", "硯", "汐", "燼", "離", "沉",
}

CITY_PRESETS = [
    {"label": "台北（東經 121.56°）", "lon": 121.56},
    {"label": "新北（東經 121.46°）", "lon": 121.46},
    {"label": "桃園（東經 121.30°）", "lon": 121.30},
    {"label": "新竹（東經 120.97°）", "lon": 120.97},
    {"label": "台中（東經 120.67°）", "lon": 120.67},
    {"label": "彰化（東經 120.54°）", "lon": 120.54},
    {"label": "台南（東經 120.21°）", "lon": 120.21},
    {"label": "高雄（東經 120.30°）", "lon": 120.30},
    {"label": "花蓮（東經 121.60°）", "lon": 121.60},
    {"label": "香港（東經 114.17°）", "lon": 114.17},
    {"label": "新加坡（東經 103.82°）", "lon": 103.82},
    {"label": "東京（東經 139.69°）", "lon": 139.69},
    {"label": "標準中原經度（東經 120.00°）", "lon": 120.00},
]

CHINESE_ZODIACS = ["鼠", "牛", "虎", "兔", "龍", "蛇", "馬", "羊", "猴", "雞", "狗", "豬"]

# 允許使用星座人設標籤的非古裝時代（古裝朝代強制忽略以防穿幫）
ASTROLOGY_ALLOWED_ERAS = {"現代都市", "仙俠奇幻", "民國"}

# 西洋 12 星座氣質靈感對照（僅作現代審美與人設快捷參考，絕不計入傳統命理分數）
WESTERN_ZODIAC_PROFILES: list[dict[str, Any]] = [
    {
        "name": "摩羯座",
        "element": "土象",
        "date_range": "12/22–01/19",
        "start": (12, 22),
        "end": (1, 19),
        "vibe_real": "沉穩耐看、帶長遠格局與克制分寸，適合不花俏的實詞。",
        "vibe_fiction": "克制內斂、耐得住長線佈局的實幹派或冷面權謀者。",
        "suggested_tone": "筆畫端正、平仄沉穩、偏山石木器與端方字眼。",
    },
    {
        "name": "水瓶座",
        "element": "風象",
        "date_range": "01/20–02/18",
        "start": (1, 20),
        "end": (2, 18),
        "vibe_real": "獨立清醒、不愛跟風撞名，適合帶疏離感與清亮字義。",
        "vibe_fiction": "不按牌理出牌、旁觀世事的怪才、發明家或局外觀察者。",
        "suggested_tone": "避開高頻流行字，可選清朗、開闊、帶風雲或思辨感的字。",
    },
    {
        "name": "雙魚座",
        "element": "水象",
        "date_range": "02/19–03/20",
        "start": (2, 19),
        "end": (3, 20),
        "vibe_real": "溫柔細膩、有畫面感，適合清雅柔潤但不流於甜膩的字。",
        "vibe_fiction": "感受力強、容易共鳴，適合藝術家、治癒系或帶宿命感的悲劇角。",
        "suggested_tone": "聲調柔和順耳，可搭水木光影意象，但留一點骨氣防太軟。",
    },
    {
        "name": "牡羊座",
        "element": "火象",
        "date_range": "03/21–04/19",
        "start": (3, 21),
        "end": (4, 19),
        "vibe_real": "直爽明快、有行動力，適合唸起來響亮俐落的名字。",
        "vibe_fiction": "先出手再說話、直球破局的熱血主角、先鋒或硬派武人。",
        "suggested_tone": "開口音響亮、字義乾脆直接，少用迂迴晦澀字。",
    },
    {
        "name": "金牛座",
        "element": "土象",
        "date_range": "04/20–05/20",
        "start": (4, 20),
        "end": (5, 20),
        "vibe_real": "溫厚踏實、重視質感與長久耐看，不追一時流行。",
        "vibe_fiction": "固執守諾、愛惜物器與日常煙火的匠人、掌櫃或靠山角色。",
        "suggested_tone": "字形厚實安定，偏五穀器物、禾木溫潤意象。",
    },
    {
        "name": "雙子座",
        "element": "風象",
        "date_range": "05/21–06/20",
        "start": (5, 21),
        "end": (6, 20),
        "vibe_real": "靈活機敏、口語輕快，唸起來節奏跳脫有記憶點。",
        "vibe_fiction": "反應快、兩面反差大、靠口才與情報周旋的雙面角色。",
        "suggested_tone": "聲調高低錯落、字面輕盈俐落，可帶雙層語意。",
    },
    {
        "name": "巨蟹座",
        "element": "水象",
        "date_range": "06/21–07/22",
        "start": (6, 21),
        "end": (7, 22),
        "vibe_real": "溫潤顧家、有親和力，適合融入父母或家族情感連結。",
        "vibe_fiction": "重情護短、外柔內硬、被家世或舊日記憶牽動的角色。",
        "suggested_tone": "溫厚安穩、可連結家屋歸處或父母名中的字義。",
    },
    {
        "name": "獅子座",
        "element": "火象",
        "date_range": "07/23–08/22",
        "start": (7, 23),
        "end": (8, 22),
        "vibe_real": "大方開朗、有主見與舞台感，適合格局舒展、響亮好喊的名字。",
        "vibe_fiction": "存在感強、愛面子也扛事的領袖型主角、名門繼承人或霸主。",
        "suggested_tone": "聲母響亮、字面舒展開闊，避開過度小家子氣的字眼。",
    },
    {
        "name": "處女座",
        "element": "土象",
        "date_range": "08/23–09/22",
        "start": (8, 23),
        "end": (9, 22),
        "vibe_real": "清雅克制、講究細節與結構平衡，書寫起來乾淨俐落。",
        "vibe_fiction": "潔癖講規矩、觀察入微的偵探、醫師、幕僚或冷靜反派。",
        "suggested_tone": "結構勻稱、筆畫不過度繁複、字義精準不浮誇。",
    },
    {
        "name": "天秤座",
        "element": "風象",
        "date_range": "09/23–10/22",
        "start": (9, 23),
        "end": (10, 22),
        "vibe_real": "溫和得體、重視音律和諧與第一印象，各年齡層都順眼。",
        "vibe_fiction": "長袖善舞、面面俱到且講究體面的外交官、仲介或笑面偽君子。",
        "suggested_tone": "平仄勻稱、音韻流暢、氣質斯文有分寸。",
    },
    {
        "name": "天蠍座",
        "element": "水象",
        "date_range": "10/23–11/21",
        "start": (10, 23),
        "end": (11, 21),
        "vibe_real": "沉靜專注、有深度與邊界感，耐看且帶一點神祕氣質。",
        "vibe_fiction": "記仇執念深、外表平靜但心底盤算深的腹黑反派或復仇者。",
        "suggested_tone": "字義深沉有留白，可帶去聲收尾或冷峻靜謐意象。",
    },
    {
        "name": "射手座",
        "element": "火象",
        "date_range": "11/22–12/21",
        "start": (11, 22),
        "end": (12, 21),
        "vibe_real": "自在開闊、有遠行與探索感，適合大氣不拘束的名字。",
        "vibe_fiction": "浪跡四方、不願被體制綁住的遊俠、冒險者或自由記者。",
        "suggested_tone": "意象偏向山海行旅、風雲天光，讀音流暢敞亮。",
    },
]

WESTERN_ZODIAC_BY_NAME = {item["name"]: item for item in WESTERN_ZODIAC_PROFILES}


def compute_western_zodiac(month: int, day: int) -> dict[str, Any]:
    """依國曆月日計算太陽星座與氣質靈感（不計入傳統命理評分）。"""
    md = (month, day)
    for item in WESTERN_ZODIAC_PROFILES:
        start = item["start"]
        end = item["end"]
        if start <= end:
            if start <= md <= end:
                return {k: v for k, v in item.items() if k not in ("start", "end")}
        else:
            # 摩羯座跨年（12/22–01/19）
            if md >= start or md <= end:
                return {k: v for k, v in item.items() if k not in ("start", "end")}
    return {k: v for k, v in WESTERN_ZODIAC_PROFILES[0].items() if k not in ("start", "end")}


def get_western_zodiac_profile(name: str | None) -> dict[str, Any] | None:
    if not name:
        return None
    clean = name.strip()
    if clean and not clean.endswith("座"):
        clean += "座"
    item = WESTERN_ZODIAC_BY_NAME.get(clean)
    if not item:
        return None
    return {k: v for k, v in item.items() if k not in ("start", "end")}


def build_chinese_zodiac_card(
    zodiac_name: str | None,
    bazi_chart: dict[str, Any] | None,
    zodiac_notes: list[str],
) -> dict[str, Any] | None:
    """整理清楚的生肖喜忌部首圖卡資料。"""
    resolved = zodiac_name
    source = "manual"
    boundary_note = "手動指定生肖（若寶寶出生在國曆 1–2 月，建議填寫完整生日以確認立春與農曆初一交界）。"

    if bazi_chart and bazi_chart.get("zodiac"):
        z = bazi_chart["zodiac"]
        resolved = z.get("by_lichun") or resolved
        source = "bazi"
        boundary_note = z.get("note") or ""

    if not resolved:
        return None

    zodiac_data = get_eval_data()["zodiac"]["zodiacs"].get(resolved)
    if not zodiac_data:
        return None

    return {
        "zodiac": resolved,
        "source": source,
        "boundary_note": boundary_note,
        "favorable_radicals": zodiac_data.get("favorable_radicals", []),
        "favorable_notes": zodiac_data.get("favorable_notes", ""),
        "unfavorable_radicals": zodiac_data.get("unfavorable_radicals", []),
        "unfavorable_notes": zodiac_data.get("unfavorable_notes", ""),
        "matches": zodiac_notes,
        "priority_note": "生肖部首屬於民俗輔助參考，不直接扣重分；若與八字救命喜用神衝突，仍應以八字與讀音實用度為優先。",
    }


@lru_cache(maxsize=1)
def get_eval_data() -> dict[str, Any]:
    return name_evaluator.load_data()


@lru_cache(maxsize=1)
def get_history_records() -> list[dict[str, Any]]:
    path = DATA_DIR / "historical_figures_2000.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=16)
def read_reference_text(filename: str) -> str:
    path = REFS_DIR / filename
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def split_chinese_name(full_name: str) -> tuple[str, str]:
    """將完整中文姓名拆成 (姓氏, 名字)，自動辨識常見複姓。"""
    cleaned = "".join(ch for ch in full_name.strip() if "\u4e00" <= ch <= "\u9fff")
    if len(cleaned) <= 1:
        return cleaned, ""
    if len(cleaned) >= 3 and cleaned[:2] in COMPOUND_SURNAMES:
        return cleaned[:2], cleaned[2:]
    return cleaned[:1], cleaned[1:]


def _split_list(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    raw = str(val).replace("、", ",").replace("，", ",").replace("\n", ",")
    return [x.strip() for x in raw.split(",") if x.strip()]


def _extract_initial_final(py: str) -> tuple[str, str]:
    initials = ("zh", "ch", "sh", "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x", "r", "z", "c", "s", "y", "w")
    for ini in initials:
        if py.startswith(ini):
            return ini, py[len(ini):] or py
    return "", py


def find_history_echoes(surname: str, given: str, limit: int = 3) -> list[dict[str, Any]]:
    """從 2,000 位真實歷史人物中找出同字或同名參考。"""
    records = get_history_records()
    full_name = surname + given
    given_chars = set(given)
    exact: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []

    for r in records:
        r_name = r.get("name", "")
        if r_name == full_name:
            exact.append(r)
        elif given and any(ch in r_name[1:] for ch in given_chars):
            # 優先挑選名字重疊較多者
            overlap = sum(1 for ch in given_chars if ch in r_name[1:])
            partial.append({"_overlap": overlap, **r})

    partial.sort(key=lambda x: x["_overlap"], reverse=True)
    picked = exact + [{k: v for k, v in item.items() if k != "_overlap"} for item in partial]
    out: list[dict[str, Any]] = []
    for r in picked[:limit]:
        out.append({
            "name": r.get("name"),
            "courtesy_name": r.get("courtesy_name"),
            "dynasty": r.get("dynasty"),
            "era_detail": r.get("era_detail"),
            "philosophy_primary": r.get("philosophy_primary"),
            "source_classic": r.get("source_classic"),
            "explanation": r.get("explanation"),
        })
    return out


def query_history(
    dynasty: str | None = None,
    classic: str | None = None,
    keyword: str | None = None,
    gender: str | None = None,
    limit: int = 12,
) -> dict[str, Any]:
    records = get_history_records()
    matched = []
    for r in records:
        if dynasty and dynasty not in (r.get("dynasty") or "") and dynasty not in (r.get("era_detail") or ""):
            continue
        if classic and classic not in (r.get("source_classic") or ""):
            continue
        if gender and r.get("gender") != gender:
            continue
        if keyword:
            blob = " ".join([
                r.get("name") or "",
                r.get("courtesy_name") or "",
                r.get("art_name") or "",
                r.get("era_detail") or "",
                r.get("source_classic") or "",
                r.get("explanation") or "",
                r.get("philosophy_primary") or "",
            ])
            if keyword not in blob:
                continue
        matched.append(r)

    return {
        "total_matched": len(matched),
        "results": matched[:limit],
    }


def compute_bazi_from_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """依請求中的國曆或農曆日期計算八字命盤。未提供日期時回傳 None。"""
    cal_type = payload.get("calendar_type", "solar")
    date_str = (payload.get("birth_date") or "").strip()
    if not date_str:
        return None

    parts = [int(x) for x in date_str.split("-")]
    if len(parts) != 3:
        raise ValueError("出生日期格式須為 YYYY-MM-DD")
    y, m, d = parts
    if cal_type == "lunar":
        solar_date = calendar_bazi.lunar_to_solar(y, m, d, is_leap=bool(payload.get("is_leap_month", False)))
    else:
        solar_date = dt.date(y, m, d)

    time_str = (payload.get("birth_time") or "").strip() or "unknown"
    lon = float(payload.get("longitude", 121.56))
    late_zi = bool(payload.get("late_zi_next_day", False))

    return calendar_bazi.compute_chart(
        solar_date=solar_date,
        time_str=time_str,
        lon=lon,
        late_zi_next_day=late_zi,
    )


def detect_ai_fiction_cliche(surname: str, given: str) -> list[str]:
    """檢查小說／遊戲創作常見的 AI 套路名與高頻網文感。"""
    alerts: list[str] = []
    full = surname + given
    if full in AI_FICTION_CLICHE_FULL:
        alerts.append(f"「{full}」是中文網文跟 AI 最常重複吐出的套路名，讀者容易一眼出戲。")
    else:
        hits = [ch for ch in given if ch in AI_FICTION_CLICHE_GIVEN_CHARS]
        if len(hits) >= 2:
            alerts.append(f"名中同時出現「{'、'.join(hits)}」，偏向近年 AI 高頻仙俠／冷面男主套路用字。")
    return alerts


def run_evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    """雙軌姓名體檢（現實軌道與創作軌道嚴格隔離）。"""
    mode = payload.get("mode", "real")
    if mode not in ("real", "fiction"):
        raise ValueError("mode 僅支援 real 或 fiction")

    surname = (payload.get("surname") or "").strip()
    given = (payload.get("given") or "").strip()
    if not surname and payload.get("full_name"):
        surname, given = split_chinese_name(payload["full_name"])

    if not surname or not given:
        raise ValueError("請同時填寫姓氏與名字。")

    bazi_chart = None
    zodiac_card = None
    western_zodiac = None
    gender = (payload.get("gender") or "中性").strip() or "中性"
    if mode == "real":
        bazi_chart = compute_bazi_from_payload(payload)
        include_wuge = bool(payload.get("include_wuge", False))
        manual_zodiac = (payload.get("zodiac") or "").strip() or None
        eval_res = name_evaluator.evaluate_name(
            surname=surname,
            given=given,
            mode="real",
            include_wuge=include_wuge,
            bazi_chart=bazi_chart,
            favorable=_split_list(payload.get("favorable")),
            unfavorable=_split_list(payload.get("unfavorable")),
            avoid_branches=_split_list(payload.get("avoid_branches")),
            bonus_branches=_split_list(payload.get("bonus_branches")),
            zodiac_name=manual_zodiac,
            parents=(payload.get("parents") or "").strip() or None,
            generation_char=(payload.get("generation_char") or "").strip() or None,
            gender=gender,
        )
        zodiac_card = build_chinese_zodiac_card(
            manual_zodiac,
            bazi_chart,
            eval_res.get("bazi_and_linkage", {}).get("zodiac_notes", []),
        )
        if bazi_chart and bazi_chart.get("input", {}).get("solar_date"):
            _, sm, sd = (int(x) for x in bazi_chart["input"]["solar_date"].split("-"))
            western_zodiac = compute_western_zodiac(sm, sd)
    else:
        # 創作軌道嚴格隔離八字與五格雜訊
        alignment = payload.get("alignment", "good")
        if alignment not in ("good", "bad", "ironic", "tragic", "humble"):
            alignment = "good"
        eval_res = name_evaluator.evaluate_name(
            surname=surname,
            given=given,
            mode="fiction",
            alignment=alignment,
            include_wuge=False,
            cast_names=_split_list(payload.get("cast_names")),
            gender=gender,
        )
        eval_res["ai_cliche_alerts"] = detect_ai_fiction_cliche(surname, given)

    eval_res["bazi_chart"] = bazi_chart
    eval_res["zodiac_card"] = zodiac_card
    eval_res["western_zodiac"] = western_zodiac
    eval_res["history_echoes"] = find_history_echoes(surname, given, limit=3)
    return eval_res


def run_cast_check(raw_names: list[str]) -> dict[str, Any]:
    """角色群聲學防撞雷達（零 LLM 即時全體 Pairwise 掃描）。"""
    names = [n.strip() for n in raw_names if n and n.strip()]
    # 去除重複空白行，保留順序
    seen_exact: set[str] = set()
    unique_names: list[str] = []
    duplicate_exact: list[str] = []
    for n in names:
        if n in seen_exact:
            duplicate_exact.append(n)
        else:
            seen_exact.add(n)
            unique_names.append(n)

    if len(unique_names) < 2:
        raise ValueError("請至少輸入 2 位角色姓名以進行防撞掃描。")
    if len(unique_names) > 40:
        raise ValueError("單次最多掃描 40 位角色，請分批檢查。")

    data = get_eval_data()
    kx = data["kangxi"]
    taboo = data["taboo"]

    members: list[dict[str, Any]] = []
    for idx, full in enumerate(unique_names):
        surname, given = split_chinese_name(full)
        if not given:
            surname, given = full[:1], full[1:]
        s_infos = [name_evaluator.lookup_char(c, kx) for c in surname]
        g_infos = [name_evaluator.lookup_char(c, kx) for c in given]
        all_infos = s_infos + g_infos

        pinyins = [inf["py"] if inf else "?" for inf in all_infos]
        tones = [inf["tone"] if inf else 0 for inf in all_infos]
        pz = "".join(("平" if t in (1, 2) else "仄" if t in (3, 4) else "?") for t in tones)
        last_py = pinyins[-1] if pinyins else "?"
        last_ini, last_fin = _extract_initial_final(last_py) if last_py != "?" else ("", "")

        # 呼叫核心評測取得諧音與嘴邊四句
        single_eval = name_evaluator.evaluate_name(
            surname=surname,
            given=given or surname,
            mode="fiction",
            alignment="good",
            include_wuge=False,
        ) if given else None

        ai_alerts = detect_ai_fiction_cliche(surname, given) if given else []
        homophone_alerts = single_eval["phonetics_and_form"]["homophone_alerts"] if single_eval else []
        mouth_tests = single_eval["phonetics_and_form"]["mouth_pressure_tests"] if single_eval else []

        members.append({
            "index": idx,
            "full_name": full,
            "surname": surname,
            "given": given,
            "pinyin_display": " ".join(pinyins),
            "pinyins": pinyins,
            "tones": tones,
            "pingze": pz,
            "last_pinyin": last_py,
            "last_initial": last_ini,
            "last_final": last_fin,
            "ai_cliche_alerts": ai_alerts,
            "homophone_alerts": homophone_alerts,
            "mouth_pressure_tests": mouth_tests,
            "collision_count": 0,
        })

    collisions: list[dict[str, Any]] = []

    if duplicate_exact:
        for dup in duplicate_exact:
            collisions.append({
                "severity": "high",
                "type": "完全撞名",
                "pair": [dup, dup],
                "detail": f"名單中重複出現「{dup}」。",
            })

    # 兩兩不重複比對
    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            a = members[i]
            b = members[j]
            pair = [a["full_name"], b["full_name"]]

            # 1. 名中同字
            shared_chars = sorted(set(a["given"]) & set(b["given"]))
            if shared_chars:
                collisions.append({
                    "severity": "high",
                    "type": "名中撞字",
                    "pair": pair,
                    "detail": f"名字共用「{'、'.join(shared_chars)}」字（若非同輩字輩或親屬，建議錯開）。",
                })
                a["collision_count"] += 1
                b["collision_count"] += 1
                continue

            # 2. 尾字完全同音
            if a["last_pinyin"] != "?" and a["last_pinyin"] == b["last_pinyin"]:
                collisions.append({
                    "severity": "high",
                    "type": "尾字同音",
                    "pair": pair,
                    "detail": f"尾字讀音同為 `{a['last_pinyin']}`，對話喊人時容易聽混。",
                })
                a["collision_count"] += 1
                b["collision_count"] += 1
                continue

            # 3. 尾字同韻母（且同為雙名或同為單名，聽覺相近）
            if (
                a["last_final"]
                and a["last_final"] == b["last_final"]
                and len(a["last_final"]) >= 2
            ):
                collisions.append({
                    "severity": "medium",
                    "type": "尾音韻母相近",
                    "pair": pair,
                    "detail": f"尾字同收韻母 `-{a['last_final']}`（{a['last_pinyin']}／{b['last_pinyin']}），連著出場時讀感偏近。",
                })
                a["collision_count"] += 1
                b["collision_count"] += 1

            # 4. 雙名首字完全同音且同姓氏或同長度
            if (
                len(a["given"]) >= 2
                and len(b["given"]) >= 2
                and a["pinyins"][len(a["surname"])] != "?"
                and a["pinyins"][len(a["surname"])] == b["pinyins"][len(b["surname"])]
            ):
                py_mid = a["pinyins"][len(a["surname"])]
                collisions.append({
                    "severity": "medium",
                    "type": "名首字同音",
                    "pair": pair,
                    "detail": f"名字第一字讀音皆為 `{py_mid}`，同場戲易產生視覺與聽覺殘影。",
                })
                a["collision_count"] += 1
                b["collision_count"] += 1

    # 群體層級分析：姓氏集中、平仄單調、AI 套路名濃度
    group_notes: list[str] = []
    surname_counts = Counter(m["surname"] for m in members)
    for sn, cnt in surname_counts.items():
        if cnt >= 3 and cnt / len(members) >= 0.4:
            group_notes.append(f"姓氏「{sn}」占 {cnt}/{len(members)} 位，若非同家族群像，建議拉開姓氏分布。")

    pz_counts = Counter(m["pingze"] for m in members if "?" not in m["pingze"])
    if pz_counts:
        top_pz, top_cnt = pz_counts.most_common(1)[0]
        if top_cnt >= 3 and top_cnt / len(members) >= 0.5:
            group_notes.append(f"有 {top_cnt} 位角色平仄同為「{top_pz}」，整體朗讀節奏偏單一。")

    ai_cliche_members = [m["full_name"] for m in members if m["ai_cliche_alerts"]]
    if ai_cliche_members:
        group_notes.append(f"名單裡有 AI 網文套路感偏重的角色：{'、'.join(ai_cliche_members)}，建議改寫，免得讀者一眼看膩。")

    # 計算卡司健康分數（滿分 100）
    high_cnt = sum(1 for c in collisions if c["severity"] == "high")
    med_cnt = sum(1 for c in collisions if c["severity"] == "medium")
    homo_cnt = sum(1 for m in members if m["homophone_alerts"])
    health_score = max(10, 100 - high_cnt * 14 - med_cnt * 6 - len(ai_cliche_members) * 8 - homo_cnt * 6)
    grade = "S" if health_score >= 90 else "A" if health_score >= 80 else "B" if health_score >= 70 else "C" if health_score >= 60 else "D"

    return {
        "total_cast": len(members),
        "health_score": health_score,
        "grade": grade,
        "high_collision_count": high_cnt,
        "medium_collision_count": med_cnt,
        "ai_cliche_count": len(ai_cliche_members),
        "collisions": collisions,
        "group_notes": group_notes,
        "members": members,
    }
