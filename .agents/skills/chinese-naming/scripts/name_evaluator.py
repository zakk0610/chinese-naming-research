#!/usr/bin/env python3
"""中華文化綜合姓名評測與聲學防撞引擎（純 Python 零外部依賴）。

支援雙軌模式：
1. --mode real    ：現實生活取名／測名（八字喜用、命局地支合沖刑害聯動、可選五格三才、生肖參考、音韻字形、國台語諧音、父母避諱與爆款字警示）
2. --mode fiction ：小說／漫畫／遊戲創作取名（好名／反派惡相／偽君子反諷／悲劇宿命伏筆四態評測、嘴邊四句口語壓測、同韻母/同聲母/三平三仄聲學防撞、群體角色名單 --cast 防撞）
"""

from __future__ import annotations

import argparse
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data"

ELEMENT_GENERATES = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
ELEMENT_CONTROLS = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}

# 常見中華複姓清單（供 --cast 與 --parents 正確拆分姓與名）
COMPOUND_SURNAMES = {
    "歐陽", "上官", "司馬", "司徒", "司空", "司寇", "諸葛", "夏侯", "獨孤", "皇甫",
    "端木", "軒轅", "公孫", "長孫", "慕容", "宇文", "尉遲", "東方", "西門", "南宮",
    "北堂", "令狐", "聞人", "赫連", "百里", "申屠", "太叔", "鮮于", "淳于", "單于",
    "呼延", "拓跋", "鍾離", "澹臺", "公羊", "公冶", "宗政", "濮陽", "仲孫", "叔孫",
    "季孫", "漆雕", "樂正", "宰父", "穀梁", "巫馬", "梁丘", "左丘", "東門", "西宮",
    "閭丘", "万俟", "顓孫", "段干",
}


def split_full_name_given(full_name: str) -> str:
    """從完整姓名拆分出「名」部分（支援常見複姓）。"""
    s = full_name.strip()
    if len(s) >= 3 and s[:2] in COMPOUND_SURNAMES:
        return s[2:]
    return s[1:] if len(s) >= 2 else s


# 常見明顯偏旁五行強標識（供字庫補充判定用）
STRONG_RADICAL_WX = {
    "水": "水", "雨": "水", "冫": "水",
    "火": "火", "日": "火",
    "木": "木", "艸": "木", "竹": "木", "禾": "木",
    "金": "金", "刀": "金", "戈": "金",
    "土": "土", "山": "土", "石": "土", "玉": "土", "田": "土",
}


@lru_cache(maxsize=1)
def load_data() -> dict[str, Any]:
    return {
        "kangxi": json.loads((DATA_DIR / "kangxi_wuxing_dict.json").read_text(encoding="utf-8")),
        "wuge": json.loads((DATA_DIR / "wuge_81_table.json").read_text(encoding="utf-8")),
        "zodiac": json.loads((DATA_DIR / "zodiac_radicals.json").read_text(encoding="utf-8")),
        "taboo": json.loads((DATA_DIR / "trendy_and_taboo_words.json").read_text(encoding="utf-8")),
    }


def lookup_char(ch: str, kx_data: dict[str, Any]) -> dict[str, Any] | None:
    chars = kx_data.get("chars", {})
    aliases = kx_data.get("aliases", {})
    if ch in chars:
        return {"char": ch, "resolved": ch, **chars[ch]}
    mapped = aliases.get(ch)
    if mapped and mapped in chars:
        return {"char": ch, "resolved": mapped, **chars[mapped]}
    return None


def num_to_element(num: int, elem_map: dict[str, str]) -> str:
    return elem_map[str(num % 10)]


def lookup_81(num: int, wuge_data: dict[str, Any]) -> dict[str, Any]:
    norm = ((num - 1) % 81) + 1
    info = wuge_data["numbers"][str(norm)]
    return {"number": num, "norm_81": norm, "element": num_to_element(num, wuge_data["element_by_last_digit"]), **info}


def evaluate_sancai(tian_el: str, ren_el: str, di_el: str, favorable: list[str], unfavorable: list[str]) -> dict[str, Any]:
    combo = f"{tian_el}-{ren_el}-{di_el}"
    # 檢查天人、人地關係
    def rel(a: str, b: str) -> str:
        if a == b:
            return "比和"
        if ELEMENT_GENERATES[a] == b:
            return "相生"
        if ELEMENT_GENERATES[b] == a:
            return "反生"
        if ELEMENT_CONTROLS[a] == b:
            return "相剋"
        return "反剋"

    r_tr = rel(tian_el, ren_el)
    r_rd = rel(ren_el, di_el)

    if r_tr in ("相生", "反生") and r_rd in ("相生", "反生"):
        pattern = "全相生流通"
        base_score = 13
    elif tian_el == ren_el == di_el:
        if tian_el == "金":
            pattern = "三金比和（偏剛硬）"
            base_score = 7
        else:
            pattern = "三才同氣比和"
            base_score = 10
    elif r_tr in ("相生", "反生", "比和") and r_rd in ("相生", "反生", "比和"):
        pattern = "生扶比和"
        base_score = 12
    else:
        # 含剋
        pattern = f"含剋（天人{r_tr}、人地{r_rd}）"
        base_score = 7

    bonus = 0
    if favorable and ren_el in favorable:
        bonus += 2
    if unfavorable and ren_el in unfavorable:
        bonus -= 2

    score = max(3, min(15, base_score + bonus))
    return {"combo": combo, "pattern": pattern, "score": score, "max_score": 15}


def compute_wuge(
    surname_infos: list[dict[str, Any] | None],
    given_infos: list[dict[str, Any] | None],
    wuge_data: dict[str, Any],
    favorable: list[str],
    unfavorable: list[str],
) -> dict[str, Any]:
    if any(x is None for x in surname_infos + given_infos):
        missing = [
            "?" for x in (surname_infos + given_infos) if x is None
        ]
        return {
            "available": False,
            "reason": f"含 {len(missing)} 個未收錄於康熙筆畫字典之字，依誠實原則不估算五格數理。",
        }

    s_strokes = [x["kx"] for x in surname_infos]  # type: ignore[index]
    g_strokes = [x["kx"] for x in given_infos]    # type: ignore[index]
    s_len, g_len = len(s_strokes), len(g_strokes)

    # 標準熊崎氏五格計算規則（四種型態）
    if s_len == 1 and g_len == 2:
        tian = s_strokes[0] + 1
        ren = s_strokes[0] + g_strokes[0]
        di = g_strokes[0] + g_strokes[1]
        wai = g_strokes[1] + 1
        zong = sum(s_strokes) + sum(g_strokes)
    elif s_len == 1 and g_len == 1:
        tian = s_strokes[0] + 1
        ren = s_strokes[0] + g_strokes[0]
        di = g_strokes[0] + 1
        wai = 2  # 傳統單姓單名外格固定為 2（或依流派記 1，此處標註說明）
        zong = s_strokes[0] + g_strokes[0]
    elif s_len >= 2 and g_len == 2:
        tian = sum(s_strokes)
        ren = s_strokes[-1] + g_strokes[0]
        di = g_strokes[0] + g_strokes[1]
        wai = s_strokes[0] + g_strokes[1]
        zong = sum(s_strokes) + sum(g_strokes)
    elif s_len >= 2 and g_len == 1:
        tian = sum(s_strokes)
        ren = s_strokes[-1] + g_strokes[0]
        di = g_strokes[0] + 1
        wai = s_strokes[0] + 1
        zong = sum(s_strokes) + sum(g_strokes)
    else:
        tian = sum(s_strokes) + (1 if s_len == 1 else 0)
        ren = s_strokes[-1] + g_strokes[0]
        di = sum(g_strokes)
        wai = (s_strokes[0] if s_len > 1 else 1) + g_strokes[-1]
        zong = sum(s_strokes) + sum(g_strokes)

    grids = {
        "天格": lookup_81(tian, wuge_data),
        "人格": lookup_81(ren, wuge_data),
        "地格": lookup_81(di, wuge_data),
        "外格": lookup_81(wai, wuge_data),
        "總格": lookup_81(zong, wuge_data),
    }
    sancai = evaluate_sancai(
        grids["天格"]["element"],
        grids["人格"]["element"],
        grids["地格"]["element"],
        favorable,
        unfavorable,
    )

    # 主格（人、地、總）與外格吉凶統計
    core_keys = ["人格", "地格", "外格", "總格"]
    main_keys = ["人格", "地格", "總格"]
    ji_cnt = sum(1 for k in core_keys if grids[k]["luck"] == "吉")
    half_cnt = sum(1 for k in core_keys if grids[k]["luck"] == "半吉")
    xiong_keys = [k for k in core_keys if grids[k]["luck"] == "凶"]
    main_xiong_keys = [k for k in main_keys if grids[k]["luck"] == "凶"]

    if ji_cnt == 4:
        wuge_score = 20
    elif ji_cnt == 3 and half_cnt == 1:
        wuge_score = 17
    elif ji_cnt == 3 and xiong_keys == ["外格"]:
        wuge_score = 14
    elif len(main_xiong_keys) == 0:
        wuge_score = 13
    elif len(main_xiong_keys) == 1 and ji_cnt >= 2:
        wuge_score = 9
    elif len(main_xiong_keys) == 1:
        wuge_score = 6
    elif len(main_xiong_keys) == 2:
        wuge_score = 3
    else:
        wuge_score = 0

    if not xiong_keys and half_cnt == 0:
        status_tag = "五格全吉" if grids["天格"]["luck"] == "吉" else "四主格全吉"
    elif not main_xiong_keys:
        status_tag = "主格無凶"
    else:
        bad_parts = "・".join(f"{k[0]}{grids[k]['number']}凶" for k in main_xiong_keys)
        status_tag = f"主格含凶（{bad_parts}）"

    compact_line = "｜".join(f"{k[0]}{grids[k]['number']}{grids[k]['luck']}" for k in ["天格", "人格", "地格", "外格", "總格"])

    return {
        "available": True,
        "strokes": {"surname": s_strokes, "given": g_strokes, "total": zong},
        "grids": grids,
        "sancai": sancai,
        "score": wuge_score,
        "max_score": 20,
        "xiong_grids": xiong_keys,
        "main_xiong_grids": main_xiong_keys,
        "status_tag": status_tag,
        "compact_line": compact_line,
        "note": "熊崎氏康熙筆畫系統（20 世紀現代輔助參考）。",
    }


def normalize_gender(gender: str | None) -> str:
    """將輸入性別正規化為「男」「女」「中性」三類之一。"""
    if not gender:
        return "中性"
    raw = gender.strip().lower()
    if any(k in raw for k in ("男", "male", "boy")) or raw == "m":
        return "男"
    if any(k in raw for k in ("女", "female", "girl")) or raw == "f":
        return "女"
    return "中性"


def evaluate_gender_profile(
    given_chars: list[str],
    given_infos: list[dict[str, Any] | None],
    phonetics: dict[str, Any],
    gender: str,
    mode: str,
    bazi_chart: dict[str, Any] | None,
    wuge_res: dict[str, Any] | None,
    taboo_data: dict[str, Any],
) -> dict[str, Any]:
    """性別氣質光譜（男／女／中性）、聲調聽感與傳統命理性別機制分析（不扣總分，反刻板印象）。"""
    glex = taboo_data.get("gender_lexicon", {})
    masc_set = set(glex.get("masculine_chars", []))
    fem_set = set(glex.get("feminine_chars", []))
    uni_set = set(glex.get("unisex_classic_chars", []))
    fem_rad_exempt = set(glex.get("female_marked_radicals_exempt", []))

    char_breakdown: list[dict[str, Any]] = []
    deltas: list[int] = []
    for ch, info in zip(given_chars, given_infos):
        rad = info["rad"] if info else ""
        if ch in masc_set:
            tag = "偏男"
            delta = 42
            reason = "字義偏向陽剛、志向或傳統男用高頻印象"
        elif ch in fem_set:
            tag = "偏女"
            delta = -42
            reason = "字義偏向柔美、草木花容或傳統女用高頻印象"
        elif rad == "女" and ch not in fem_rad_exempt:
            tag = "偏女"
            delta = -44
            reason = "含顯性「女」字旁，視覺性別標記明確"
        elif ch in uni_set:
            tag = "中性"
            delta = 0
            reason = "跨三千年男女共用或現代高耐久中性雅字"
        else:
            tag = "中性"
            delta = 0
            reason = "無強性別偏旁標記，屬自然中性字感"
        deltas.append(delta)
        char_breakdown.append({"char": ch, "tendency": tag, "reason": reason})

    tones = phonetics.get("tones") or []
    last_tone = tones[-1] if tones else None
    tone_delta = 0
    phonetic_note = "尾字聲調待人工唸讀確認。"
    if last_tone in (1, 2):
        tone_delta = -8
        phonetic_note = "尾字為平聲（一／二聲），聽感舒緩溫潤（歷史 2,000 人統計中女性尾字平聲占比達 72.4%，中性與女名尤顯清雅）。"
    elif last_tone == 4:
        tone_delta = 12
        phonetic_note = "尾字為去聲（四聲），聽感沉穩果決（歷史 2,000 人統計中男性尾字仄聲達 39.1%，女用亦顯俐落大氣）。"
    elif last_tone == 3:
        tone_delta = 6
        phonetic_note = "尾字為上聲（三聲），語尾微揚有骨氣（男女皆宜，唯須留意前字連讀變調）。"

    avg_char_delta = (sum(deltas) / len(deltas)) if deltas else 0.0
    spectrum_score = max(-100, min(100, int(round(avg_char_delta + tone_delta))))

    if spectrum_score >= 30:
        spectrum_label = "偏陽剛（男用印象強）"
    elif spectrum_score >= 12:
        spectrum_label = "中性偏剛（俐落大氣）"
    elif spectrum_score > -12:
        spectrum_label = "中性平衡（男女皆宜）"
    elif spectrum_score > -30:
        spectrum_label = "中性偏柔（清雅溫潤）"
    else:
        spectrum_label = "偏陰柔（女用印象強）"

    # 與指定性別之客觀契合度解讀（絕不刻板貶抑）
    suggestions: list[str] = []
    if gender == "男":
        if spectrum_score >= 12:
            fit_status = "契合"
            alignment_summary = "整體氣質落於陽剛或中性偏剛區間，符合男名常見的俐落沉穩印象。"
            if spectrum_score >= 45:
                suggestions.append("兩字皆偏強陽剛，若希望 30 歲後更顯溫潤耐看，也可保留一字留白或清朗意象。")
        elif spectrum_score > -12:
            fit_status = "契合（清雅中性）"
            alignment_summary = "屬清雅書卷／中性男名，現代台灣職場與日常接受度高、不顯油膩。"
        else:
            fit_status = "反差提醒"
            alignment_summary = "字面與音韻偏向陰柔，點名或看履歷時容易被先入為主看成女性名。"
            suggestions.append("若刻意追求溫潤陰柔氣質可保留；若想避免日常誤認，建議將其中一字換成中性或偏剛雅字。")
    elif gender == "女":
        if spectrum_score <= -12:
            fit_status = "契合"
            alignment_summary = "整體氣質清雅溫潤，女性辨識度清楚。"
            if spectrum_score <= -45:
                suggestions.append("兩字皆屬強陰柔／花草女旁字，建議確認 30–50 歲職場簽名耐久度，或以一字改採經典／山川雅字拉高格局。")
        elif spectrum_score < 12:
            fit_status = "契合（中性大氣）"
            alignment_summary = "屬中性大氣女名（近似林徽因、謝道韞路線），跨年齡體面且不流於甜膩。"
        else:
            fit_status = "反差提醒"
            alignment_summary = "字面印象偏陽剛，點名或履歷上偶爾會被誤認為男性名；現代觀點視為大氣獨立。"
            suggestions.append("若希望保留大氣但增加一分溫潤，可讓尾字改用平聲或中性清雅字。")
    else:
        if -15 <= spectrum_score <= 15:
            fit_status = "契合"
            alignment_summary = "落於理想中性平衡帶，男用不顯單薄、女用不流甜膩，5–50 歲皆自然得體。"
        elif spectrum_score > 15:
            fit_status = "略偏陽剛"
            alignment_summary = "整體略偏男用陽剛感；若希望達到不看本人都猜不出性別的真中性效果，可微調用字。"
            suggestions.append("可將偏剛字改為自然山川、時令天光或跨性別雅字（如安、寧、知、衡、書、禾、昭、清、川）。")
        else:
            fit_status = "略偏陰柔"
            alignment_summary = "整體略偏女用陰柔感；若希望達到不看本人都猜不出性別的真中性效果，可微調用字。"
            suggestions.append("建議避開顯性女字旁或花草嬌柔字，改以中性清雅字平衡。")

    # 傳統命理性別補充（現實模式專屬）
    metaphysics_notes: list[str] = []
    if mode == "real":
        if bazi_chart:
            year_stem = bazi_chart.get("bazi", {}).get("pillars", {}).get("year", {}).get("stem", "")
            if year_stem:
                is_yang = year_stem in ("甲", "丙", "戊", "庚", "壬")
                yy_label = "陽年" if is_yang else "陰年"
                if gender == "男":
                    direction = "順行" if is_yang else "逆行"
                    metaphysics_notes.append(
                        f"八字性別機制：四柱干支與喜用神本身男女完全相同；僅排大運時依年干「{year_stem}」（{yy_label}）判定男命為「{direction}大運」（陽男順行、陰男逆行）。"
                    )
                elif gender == "女":
                    direction = "逆行" if is_yang else "順行"
                    metaphysics_notes.append(
                        f"八字性別機制：四柱干支與喜用神本身男女完全相同；僅排大運時依年干「{year_stem}」（{yy_label}）判定女命為「{direction}大運」（陰女順行、陽女逆行）。"
                    )
                else:
                    m_dir = "順行" if is_yang else "逆行"
                    f_dir = "逆行" if is_yang else "順行"
                    metaphysics_notes.append(
                        f"八字性別機制：四柱干支與喜用神不分性別；僅排大運順逆依生理性別區分（此盤年干「{year_stem}」屬{yy_label}：男命{m_dir}、女命{f_dir}）。"
                    )
        if wuge_res and wuge_res.get("available"):
            for grid_name, grid_info in wuge_res.get("grids", {}).items():
                gnote = grid_info.get("gender_note")
                if gnote:
                    metaphysics_notes.append(
                        f"五格現代性別觀（{grid_name} {grid_info['number']} 數）：{gnote}（本系統採現代平等視角，不作為女性扣分項）。"
                    )

    return {
        "target_gender": gender,
        "spectrum_score": spectrum_score,
        "spectrum_label": spectrum_label,
        "fit_status": fit_status,
        "alignment_summary": alignment_summary,
        "phonetic_note": phonetic_note,
        "char_breakdown": char_breakdown,
        "suggestions": suggestions,
        "metaphysics_notes": metaphysics_notes,
        "ethics_note": "性別氣質屬於社會語感與歷史統計光譜參考，不影響綜合評分，亦不限制任何性別自由選字。",
    }


def evaluate_phonetics_and_form(
    full_chars: list[str],
    char_infos: list[dict[str, Any] | None],
    surname_str: str,
    given_str: str,
    taboo_data: dict[str, Any],
    cast_names: list[str],
    kx_data: dict[str, Any],
    gender: str = "中性",
) -> dict[str, Any]:
    """聲學防撞（平仄、聲母、韻母、口語諧音、群體撞音）與字形書寫均衡評估。"""
    warnings: list[str] = []
    positives: list[str] = []

    tones = [c["tone"] for c in char_infos if c]
    inits = [c["init"] for c in char_infos if c]
    fins = [c["fin"] for c in char_infos if c]
    pinyins_aligned: list[str | None] = [c["py"] if c else None for c in char_infos]
    pinyins = [p for p in pinyins_aligned if p is not None]
    strokes = [c["kx"] for c in char_infos if c]
    has_missing = any(c is None for c in char_infos)

    # 1. 平仄檢查（1/2 = 平, 3/4 = 仄；未收錄字以 ? 佔位，避免三字名誤顯為兩字平仄）
    pz_aligned = [("平" if c["tone"] in (1, 2) else "仄") if c else "?" for c in char_infos]
    pz = [x for x in pz_aligned if x != "?"]
    tone_score = 4
    if has_missing:
        warnings.append("含字典未收錄字元，拼音與平仄以「?」佔位，部分音韻連讀請人工覆核。")
    if not has_missing and len(pz) >= 3 and len(set(pz)) == 1:
        warnings.append(f"全為「{''.join(pz)}」（三{pz[0]}），聲調缺乏起伏（若是武俠/反派刻意追求壓迫感則可例外）。")
        tone_score -= 2
    elif not has_missing and len(tones) >= 2 and tones[-2] == tones[-1] == 3:
        warnings.append("名兩字連用三聲（上聲連讀易變調拗口）。")
        tone_score -= 1
    elif not has_missing and len(tones) >= 2 and tones[-2] == tones[-1] == 4:
        warnings.append("名兩字連用去聲，語氣較急促硬朗（現實取名略顯剛硬，反派／武人則具威壓感）。")
        tone_score -= 1
    elif pz:
        positives.append(f"平仄「{''.join(pz_aligned)}」錯落有致，唸來順口。")

    # 2. 聲母與韻母撞車檢查（聲學防撞核心）
    init_score = 2
    if len(inits) >= 3 and len(set(inits)) == 1 and inits[0] != "":
        warnings.append(f"三字聲母完全相同（皆為 {inits[0]}），口語急喊容易打結。")
        init_score -= 2
    elif len(inits) >= 2 and inits[-2] == inits[-1] and inits[-1] != "":
        warnings.append(f"名兩字聲母相同（{inits[-1]}），連讀略近繞口。")
        init_score -= 1

    if len(fins) >= 3 and len(set(fins)) == 1:
        warnings.append(f"三字韻母全部撞車（皆為 -{fins[0]}），唸來單調。")
        init_score = max(0, init_score - 1)
    elif len(fins) >= 2 and fins[-2] == fins[-1]:
        warnings.append(f"名兩字同韻母（-{fins[-1]}），請口語急喊確認是否含糊。")

    # 3. 筆畫結構均衡度
    form_score = 4
    if strokes:
        max_s, min_s = max(strokes), min(strokes)
        if max_s - min_s >= 14:
            warnings.append(f"筆畫落差較大（最簡 {min_s} 畫 vs 最繁 {max_s} 畫），書寫視覺略不均。")
            form_score -= 1
        if any(s >= 20 for s in strokes):
            warnings.append("含 20 畫以上繁複字，日常書寫較費力。")
            form_score -= 1
        if form_score == 4:
            positives.append("筆畫疏密適中，書寫視覺均衡。")

    # 4. 國語／姓氏／台語諧音檢查（按實際位置對齊，避免缺字導致錯位誤判）
    homophone_alerts: list[str] = []
    # 4a. 姓氏專屬陷阱
    s_rule = taboo_data["surname_trap_rules"].get(surname_str)
    if s_rule and len(pinyins_aligned) >= len(surname_str) + 1:
        first_given_py = pinyins_aligned[len(surname_str)]
        if first_given_py and first_given_py in s_rule["avoid_pinyin"]:
            homophone_alerts.append(f"姓氏諧音雷區：{s_rule['note']}")
    # 4b. 連續兩字國語諧音黑名單
    for i in range(len(pinyins_aligned) - 1):
        py_a, py_b = pinyins_aligned[i], pinyins_aligned[i + 1]
        if not py_a or not py_b:
            continue
        pair = [py_a, py_b]
        for trap in taboo_data["mandarin_homophone_traps"]:
            if trap["pinyin_seq"] == pair:
                homophone_alerts.append(f"國語諧音警示（{full_chars[i]}{full_chars[i+1]}）：{trap['warning']}")
    # 4c. 台語常見組合警示
    for t_rule in taboo_data["taiwanese_hokkien_traps"]:
        target_seq = "".join(t_rule["chars"])
        trig_s = t_rule.get("trigger_surname")
        if target_seq in given_str or target_seq in (surname_str + given_str):
            if not trig_s or trig_s == surname_str:
                homophone_alerts.append(f"台灣在地／台語提醒：{t_rule['warning']}")

    # 5. 負面歷史人物檢查
    full_name = surname_str + given_str
    for bad_fig in taboo_data["negative_historical_figures"]:
        if full_name == bad_fig:
            homophone_alerts.append(f"與歷史負面人物「{bad_fig}」完全同名，現實取名必避！")

    # 6. 群體角色聲學防撞（--cast；支援複姓與位置對齊）
    cast_collisions: list[str] = []
    given_py_list = [p for p in pinyins_aligned[len(surname_str):] if p]
    given_py_set = set(given_py_list)
    last_given_py = pinyins_aligned[-1] if pinyins_aligned else None
    for other in cast_names:
        other = other.strip()
        if not other or other == full_name:
            continue
        other_given = split_full_name_given(other)
        other_chars = list(other)
        # 檢查同字
        shared_chars = (set(given_str) & set(other_chars))
        if shared_chars:
            cast_collisions.append(f"與現有角色「{other}」撞字：{''.join(sorted(shared_chars))}")
        # 檢查尾字同音或名音重疊（正確拆分複姓之名）
        o_given_infos = [lookup_char(c, kx_data) for c in list(other_given)]
        o_given_pys_aligned = [x["py"] if x else None for x in o_given_infos]
        o_last_py = o_given_pys_aligned[-1] if o_given_pys_aligned else None
        o_given_py_set = {p for p in o_given_pys_aligned if p}
        if o_last_py and last_given_py and o_last_py == last_given_py:
            cast_collisions.append(f"與現有角色「{other}」尾字同音（{last_given_py}），對話中易混聽")
        elif given_py_set and o_given_py_set and (given_py_set & o_given_py_set):
            cast_collisions.append(f"與現有角色「{other}」名音重疊（{'/'.join(sorted(given_py_set & o_given_py_set))}）")

    # 7. 嘴邊四句口語壓測（依指定性別調整稱謂，專供生活與小說實際朗讀）
    first_given = given_str[0] if given_str else ""
    last_given = given_str[-1] if given_str else ""
    if gender == "男":
        intimate_line = f"至親私喚：「阿{last_given}」／「小{last_given}」／「{first_given}哥」"
        formal_line = f"禮貌尊稱：「{surname_str}先生」／「{surname_str}公子」／「{surname_str}兄」"
    elif gender == "女":
        intimate_line = f"至親私喚：「阿{last_given}」／「小{last_given}」／「{first_given}姐」"
        formal_line = f"禮貌尊稱：「{surname_str}小姐」／「{surname_str}姑娘」／「{surname_str}女士」"
    else:
        intimate_line = f"至親私喚：「阿{last_given}」／「小{last_given}」／「{given_str}」"
        formal_line = f"禮貌尊稱：「{surname_str}先生／{surname_str}小姐」／「{surname_str}同學」"

    mouth_tests = [
        f"危急大喊：「{full_name}！快走！」／「{given_str}！」",
        intimate_line,
        formal_line,
        f"仇家冷喊：「{full_name}，今日便是你的死期！」",
    ]

    return {
        "pinyin": " ".join(p if p else "?" for p in pinyins_aligned) if full_chars else "（含未收錄字）",
        "tones": tones,
        "pingze": "".join(pz_aligned),
        "initials": inits,
        "finals": fins,
        "has_missing_chars": has_missing,
        "score": max(0, min(10, tone_score + init_score + form_score)),
        "max_score": 10,
        "positives": positives,
        "warnings": warnings,
        "homophone_alerts": homophone_alerts,
        "cast_collisions": cast_collisions,
        "mouth_pressure_tests": mouth_tests,
    }


def evaluate_parents_and_family(
    surname_str: str,
    given_str: str,
    given_infos: list[dict[str, Any] | None],
    parents_str: str | None,
    generation_char: str | None,
    kx_data: dict[str, Any],
) -> dict[str, Any]:
    """檢核直系長輩／父母避諱（同字與同音同調為硬性家諱，同拼異調列軟提醒）與家族字輩固定條件。"""
    taboo_hits: list[str] = []
    hard_taboo_hits: list[str] = []
    soft_phonetic_notes: list[str] = []
    gen_check = None

    if parents_str:
        parent_names = [p.strip() for p in parents_str.replace("、", ",").replace("，", ",").split(",") if p.strip()]
        given_py_tones: dict[str, set[int]] = {}
        for c in given_infos:
            if c:
                given_py_tones.setdefault(c["py"], set()).add(c["tone"])
        for pname in parent_names:
            # 扣除姓氏僅看長輩之「名」（支援複姓；若只給單字則直接比對）
            p_given = split_full_name_given(pname)
            for ch in given_str:
                if ch in p_given:
                    msg = f"【硬性家諱·同字】「{ch}」與長輩「{pname}」名中用字重複，現實取名必避。"
                    taboo_hits.append(msg)
                    hard_taboo_hits.append(msg)
            for pch in p_given:
                if pch in given_str:
                    continue  # 已於同字家諱通報，避免重複計次
                pinfo = lookup_char(pch, kx_data)
                if pinfo and pinfo["py"] in given_py_tones:
                    if pinfo["tone"] in given_py_tones[pinfo["py"]]:
                        msg = f"【音諱警示·同音同調】與長輩「{pname}」名中「{pch}({pinfo['py']}{pinfo['tone']})」同音同調，建議避開。"
                        taboo_hits.append(msg)
                        hard_taboo_hits.append(msg)
                    else:
                        msg = f"【音諱提醒·同音異調】與長輩「{pname}」名中「{pch}({pinfo['py']}{pinfo['tone']})」同拼異調（非硬性家諱），請確認家族是否在乎音近。"
                        soft_phonetic_notes.append(msg)

    if generation_char:
        if generation_char in given_str:
            pos = given_str.index(generation_char) + 1
            gen_check = {"matched": True, "detail": f"符合家族字輩「{generation_char}」（位於名第 {pos} 字）。"}
        else:
            gen_check = {"matched": False, "detail": f"未包含指定家族字輩「{generation_char}」。"}

    return {
        "taboo_hits": taboo_hits,
        "hard_taboo_hits": hard_taboo_hits,
        "soft_phonetic_notes": soft_phonetic_notes,
        "generation_check": gen_check,
        "passed": len(taboo_hits) == 0 and (gen_check is None or gen_check["matched"]),
    }


def evaluate_bazi_and_linkage(
    given_chars: list[str],
    given_infos: list[dict[str, Any] | None],
    favorable: list[str],
    unfavorable: list[str],
    avoid_branches: list[str],
    bonus_branches: list[str],
    zodiac_name: str | None,
    zodiac_data: dict[str, Any],
) -> dict[str, Any]:
    """評估八字喜用契合度、命局地支聯動審查與生肖參考。"""
    wuxing_details = []
    wx_score = 18  # 預設未提供喜用時給基準分
    if favorable:
        wx_score = 0
        for ch, info in zip(given_chars, given_infos):
            if not info:
                wuxing_details.append(f"{ch}：未收錄，待手動核對五行")
                wx_score += 8
                continue
            wx = info["wx"]
            is_strong = STRONG_RADICAL_WX.get(info["rad"]) == wx
            if wx in favorable:
                pts = 15 if is_strong else 13
                wuxing_details.append(f"{ch}（{wx}，部首「{info['rad']}」）：符合喜用神（{'強標識' if is_strong else '字義補益'}，+{pts}）")
                wx_score += pts
            elif wx in unfavorable:
                pts = 3 if is_strong else 6
                wuxing_details.append(f"{ch}（{wx}，部首「{info['rad']}」）：觸及忌神「{wx}」（扣分，僅得 {pts}）")
                wx_score += pts
            else:
                pts = 10
                wuxing_details.append(f"{ch}（{wx}）：中性平穩（+{pts}）")
                wx_score += pts
        # 單字名等比例換算為滿分 30
        if len(given_chars) == 1:
            wx_score = min(30, wx_score * 2)
        wx_score = min(30, wx_score)

    # 命局地支合沖刑害聯動審查（15 分，支援「康熙強部首＋靜態例字」雙層比對；命中必避地支直接標記高風險）
    branch_roots = zodiac_data["branch_root_chars"]
    branch_radicals = zodiac_data.get("branch_strict_radicals", {})
    linkage_score = 15
    linkage_alerts: list[str] = []
    linkage_bonuses: list[str] = []
    hard_reject = False

    for ch, info in zip(given_chars, given_infos):
        rad = info["rad"] if info else ""
        for br in avoid_branches:
            hit_char = ch in branch_roots.get(br, [])
            hit_rad = bool(rad and rad in branch_radicals.get(br, []))
            if hit_char or hit_rad:
                linkage_score = max(0, linkage_score - 10)
                via = f"部首「{rad}」" if (hit_rad and not hit_char) else "字根"
                linkage_alerts.append(f"「{ch}」含必避地支「{br}」{via}，恐引動原局忌神合局或沖刑日支（建議淘汰）")
                hard_reject = True
        for br in bonus_branches:
            hit_char = ch in branch_roots.get(br, [])
            hit_rad = bool(rad and rad in branch_radicals.get(br, []))
            if hit_char or hit_rad:
                linkage_bonuses.append(f"「{ch}」含喜用聯動地支「{br}」字根，助原局喜神合化")

    # 生肖參考（僅供輔助，明示次於八字）
    zodiac_notes: list[str] = []
    if zodiac_name and zodiac_name in zodiac_data["zodiacs"]:
        zinfo = zodiac_data["zodiacs"][zodiac_name]
        fav_rads = set(zinfo["favorable_radicals"])
        unfav_rads = set(zinfo["unfavorable_radicals"])
        for ch, info in zip(given_chars, given_infos):
            rad = info["rad"] if info else ""
            if rad in fav_rads or ch in fav_rads:
                zodiac_notes.append(f"「{ch}」（部首{rad}）：合生肖「{zodiac_name}」喜用字根")
            elif rad in unfav_rads or ch in unfav_rads:
                zodiac_notes.append(f"「{ch}」（部首{rad}）：屬生肖「{zodiac_name}」忌用參考（若為八字救命喜用神，應以八字為優先）")

    return {
        "wuxing_score": wx_score,
        "wuxing_max": 30,
        "wuxing_details": wuxing_details,
        "linkage_score": linkage_score,
        "linkage_max": 15,
        "linkage_alerts": linkage_alerts,
        "linkage_bonuses": linkage_bonuses,
        "hard_reject_by_linkage": hard_reject,
        "zodiac_notes": zodiac_notes,
    }


def evaluate_fiction_alignment(
    given_chars: list[str],
    phonetics: dict[str, Any],
    wuge_res: dict[str, Any] | None,
    alignment: str,
    taboo_data: dict[str, Any],
) -> dict[str, Any]:
    """創作模式（好名／直白反派／偽君子反諷／悲劇伏筆／邊緣賤名）專屬戲劇張力評測。"""
    lex = taboo_data["fiction_alignment_lexicon"]
    pz = phonetics["pingze"]
    tones = phonetics["tones"]

    notes: list[str] = []
    score = 70  # 創作張力基準

    if alignment == "good":
        hits = [c for c in given_chars if c in lex["good_noble_chars"]]
        if hits:
            score += 12
            notes.append(f"含清雅正向核心字「{''.join(hits)}」，正派辨識度佳。")
        if len(set(pz)) > 1:
            score += 10
            notes.append(f"平仄「{pz}」起伏自然，朗讀具正氣與記憶點。")
        if phonetics["homophone_alerts"]:
            score -= 15
            notes.append("存在明顯口語諧音出戲風險，建議更換。")

    elif alignment == "bad":
        hits = [c for c in given_chars if c in lex["bad_villain_chars"]]
        if hits:
            score += 16
            notes.append(f"含反派煞氣／冷峻字「{''.join(hits)}」，壓迫感與惡相辨識度強。")
        melodrama_hits = [c for c in given_chars if c in lex.get("explicit_melodramatic_bad_chars", [])]
        if melodrama_hits:
            notes.append(
                f"寫實提醒：含顯性玄幻／武俠煞字「{''.join(melodrama_hits)}」，適用於奇幻武俠強反派；若屬現代商戰或寫實懸疑題材，建議改用冷硬克制字彙以免臉譜化出戲。"
            )
        if tones and tones[-1] == 4:
            score += 10
            notes.append("尾字為去聲（四聲），急喊或冷喝時具斬釘截鐵的威壓感。")
        elif len(pz) >= 2 and all(x == "仄" for x in pz[-2:]):
            score += 8
            notes.append("名兩字全仄，節奏冷硬短促，適合陰鷙或霸道反派。")
        if wuge_res and wuge_res.get("available") and wuge_res.get("xiong_grids"):
            score += 4
            notes.append(f"（戲劇加分）數理帶波瀾凶格（{'、'.join(wuge_res['xiong_grids'])}），暗合梟雄多難或覆滅命格。")

    elif alignment == "ironic":
        hits = [c for c in given_chars if c in lex["ironic_hypocrite_chars"]]
        bad_hits = [c for c in given_chars if c in lex["bad_villain_chars"]]
        if hits:
            score += 18
            notes.append(f"精準使用高德清名用字「{''.join(hits)}」，與角色陰險本性形成強烈「衣冠禽獸」反諷張力。")
        else:
            notes.append("未命中傳統高德詞彙，若欲強化偽君子反差，可改採仁、德、謙、君、正、群、清等字。")
        if bad_hits:
            score -= 15
            notes.append(f"反差扣分：含顯性煞氣／冷峻字「{''.join(bad_hits)}」，過於直白而失去「衣冠禽獸」溫文禮教偽裝感。")
        elif len(set(x for x in pz if x != "?")) > 1:
            score += 8
            notes.append("表面聲調溫潤和雅，極具欺騙性與禮教偽裝感。")

    elif alignment == "tragic":
        hits = [c for c in given_chars if c in lex["tragic_foreshadow_chars"]]
        if hits:
            score += 16
            notes.append(f"含飄零／殘缺／宿命意象字「{''.join(hits)}」，具備《紅樓夢》式草蛇灰線伏筆感。")
        if wuge_res and wuge_res.get("available") and wuge_res.get("xiong_grids"):
            score += 8
            notes.append(f"（宿命伏筆加分）數理落入波折凶數（{'、'.join(wuge_res['xiong_grids'])}），隱喻悲劇命運走向。")
        if phonetics["homophone_alerts"]:
            notes.append("留意諧音是否能巧用作命運雙關（如賈雨村＝假語村言）；若屬無意滑稽諧音則仍應避開。")

    elif alignment == "humble":
        hits = [c for c in given_chars if c in lex["humble_marginal_chars"]]
        if hits:
            score += 18
            notes.append(f"貼合底層／邊緣／庶子賤名語感（「{''.join(hits)}」），去文青腔、寫實感強。")

    if phonetics["cast_collisions"]:
        score -= 12 * len(phonetics["cast_collisions"])
        notes.append("與作品內其他角色撞字或撞音，易造成讀者閱讀混淆。")

    return {
        "alignment": alignment,
        "dramatic_fit_score": max(0, min(100, score)),
        "notes": notes,
    }


def evaluate_name(
    surname: str,
    given: str,
    mode: str = "real",
    alignment: str = "good",
    include_wuge: bool = False,
    bazi_chart: dict[str, Any] | None = None,
    favorable: list[str] | None = None,
    unfavorable: list[str] | None = None,
    avoid_branches: list[str] | None = None,
    bonus_branches: list[str] | None = None,
    zodiac_name: str | None = None,
    parents: str | None = None,
    generation_char: str | None = None,
    cast_names: list[str] | None = None,
    gender: str | None = None,
) -> dict[str, Any]:
    data = load_data()
    kx_data = data["kangxi"]
    wuge_data = data["wuge"]
    zodiac_data = data["zodiac"]
    taboo_data = data["taboo"]
    norm_gender = normalize_gender(gender)

    # 若提供 bazi_chart JSON，自動解出喜用、忌神、必避地支與生肖
    fav = list(favorable or [])
    unfav = list(unfavorable or [])
    avoid_br = list(avoid_branches or [])
    bonus_br = list(bonus_branches or [])
    z_name = zodiac_name

    if bazi_chart:
        wx = bazi_chart.get("wuxing_analysis", {})
        lk = bazi_chart.get("branch_linkage", {})
        if not fav:
            fav = wx.get("primary_favorable", [])
        if not unfav:
            unfav = wx.get("unfavorable", [])
        if not avoid_br:
            avoid_br = [x["branch"] for x in lk.get("must_avoid_branches", [])]
        if not bonus_br:
            bonus_br = [x["branch"] for x in lk.get("bonus_branches", [])]
        if not z_name:
            z_name = bazi_chart.get("zodiac", {}).get("by_lichun")

    s_chars = list(surname)
    g_chars = list(given)
    full_chars = s_chars + g_chars
    s_infos = [lookup_char(c, kx_data) for c in s_chars]
    g_infos = [lookup_char(c, kx_data) for c in g_chars]
    full_infos = s_infos + g_infos

    missing_chars = [c for c, inf in zip(full_chars, full_infos) if inf is None]

    phonetics = evaluate_phonetics_and_form(
        full_chars, full_infos, surname, given, taboo_data, cast_names or [], kx_data, gender=norm_gender
    )
    family = evaluate_parents_and_family(surname, given, g_infos, parents, generation_char, kx_data)

    # 爆款重名風險（現實模式，支援依指定性別更精準提示）與創作 AI 套路名風險（創作模式）
    trendy = taboo_data["trendy_overused"]
    cliche_alerts: list[str] = []
    if mode == "real":
        if given in trendy["top_cliche_pairs"]:
            cliche_alerts.append(f"「{given}」屬於當代高重名爆款組合，現實取名重名率極高。")
        else:
            if norm_gender == "男":
                pool = set(trendy["male_chars"])
                pool_label = "男名高頻爆款字"
            elif norm_gender == "女":
                pool = set(trendy["female_chars"])
                pool_label = "女名高頻爆款字"
            else:
                pool = set(trendy["male_chars"]) | set(trendy["female_chars"])
                pool_label = "高頻爆款字"
            overused_hits = [c for c in g_chars if c in pool]
            if len(overused_hits) >= 2:
                cliche_alerts.append(f"名兩字皆為 2010s–2020s {pool_label}（{'、'.join(overused_hits)}），時代標籤感較重。")
    else:
        fic_lex = taboo_data.get("fiction_alignment_lexicon", {})
        full_name_str = surname + given
        if full_name_str in fic_lex.get("fiction_ai_cliche_full_names", []):
            cliche_alerts.append(f"「{full_name_str}」屬於常見 AI／網文高頻套路名，創作辨識度偏低，建議替換。")
        elif given in fic_lex.get("fiction_ai_cliche_given_names", []):
            cliche_alerts.append(f"名「{given}」屬於常見網文／AI 套路字組，建議改採更具時代與階層特色之用字。")

    wuge_res = compute_wuge(s_infos, g_infos, wuge_data, fav, unfav) if include_wuge else None
    gender_profile = evaluate_gender_profile(
        g_chars, g_infos, phonetics, norm_gender, mode, bazi_chart if mode == "real" else None, wuge_res, taboo_data
    )

    result: dict[str, Any] = {
        "full_name": surname + given,
        "surname": surname,
        "given_name": given,
        "mode": mode,
        "gender": norm_gender,
        "missing_from_dict": missing_chars,
        "char_details": [
            (
                {
                    "char": c,
                    "kangxi_strokes": inf["kx"],
                    "radical": inf["rad"],
                    "wuxing": inf["wx"],
                    "pinyin": inf["py"],
                    "tone": inf["tone"],
                }
                if inf
                else {"char": c, "status": "未收錄"}
            )
            for c, inf in zip(full_chars, full_infos)
        ],
        "phonetics_and_form": phonetics,
        "gender_profile": gender_profile,
        "family_and_taboo": family,
        "cliche_alerts": cliche_alerts,
    }

    if mode == "real":
        bazi_eval = evaluate_bazi_and_linkage(g_chars, g_infos, fav, unfav, avoid_br, bonus_br, z_name, zodiac_data)
        result["bazi_and_linkage"] = bazi_eval
        if wuge_res:
            result["wuge"] = wuge_res

        # 統一 100 分制（依是否開啟五格自動重分配權重，確保滿分皆為 100）
        # 基礎：音韻字形 + 諧音避諱 + 爆款字 + 八字喜用 + 命局聯動 + （可選五格三才）
        safety_score = 15
        if phonetics["homophone_alerts"]:
            safety_score -= min(15, 8 * len(phonetics["homophone_alerts"]))
        if family["taboo_hits"]:
            safety_score -= min(15, 10 * len(family["taboo_hits"]))
        if cliche_alerts:
            safety_score -= 4
        safety_score = max(0, safety_score)

        wuge_incomplete = bool(include_wuge and (not wuge_res or not wuge_res.get("available")))
        if include_wuge and wuge_res and wuge_res.get("available"):
            # 八字30 + 聯動15 + 五格20 + 三才15 + 音韻字形10 + 避諱安全10 = 100
            main_xiong_cnt = len(wuge_res.get("main_xiong_grids", []))
            wuge_penalty = 14 if main_xiong_cnt >= 3 else (8 if main_xiong_cnt == 2 else 0)
            total_score = (
                bazi_eval["wuxing_score"]
                + bazi_eval["linkage_score"]
                + wuge_res["score"]
                + wuge_res["sancai"]["score"]
                + phonetics["score"]
                + round(safety_score * 10 / 15)
                - wuge_penalty
            )
        else:
            # 預設（不依賴五格偽科學，強調八字＋聯動＋音韻字形＋避諱安全）：
            # 八字40 + 聯動20 + 音韻字形20 + 避諱安全20 = 100
            total_score = (
                round(bazi_eval["wuxing_score"] * 40 / 30)
                + round(bazi_eval["linkage_score"] * 20 / 15)
                + phonetics["score"] * 2
                + round(safety_score * 20 / 15)
            )

        total_score = max(0, min(100, total_score))
        grade = "S" if total_score >= 90 else "A" if total_score >= 80 else "B" if total_score >= 70 else "C" if total_score >= 60 else "D"
        hard_taboos = family.get("hard_taboo_hits", family["taboo_hits"])
        if bazi_eval["hard_reject_by_linkage"] or hard_taboos:
            verdict = "淘汰建議（觸犯命局必避地支或嚴重家諱）"
        else:
            notes_suffix = []
            if wuge_incomplete:
                notes_suffix.append("不含五格：含未收錄字")
            elif include_wuge and wuge_res and wuge_res.get("main_xiong_grids"):
                notes_suffix.append(wuge_res["status_tag"])
            if family.get("soft_phonetic_notes"):
                notes_suffix.append("含同音異調音近提醒")
            suffix_str = f"（{'；'.join(notes_suffix)}）" if notes_suffix else ""
            verdict = f"評級 {grade}（{total_score}/100）{suffix_str}"
        result["summary"] = {
            "total_score": total_score,
            "grade": grade,
            "verdict": verdict,
            "wuge_enabled": include_wuge,
            "wuge_incomplete": wuge_incomplete,
        }
    else:
        fic = evaluate_fiction_alignment(g_chars, phonetics, wuge_res, alignment, taboo_data)
        if cliche_alerts:
            fic["dramatic_fit_score"] = max(0, fic["dramatic_fit_score"] - 18)
            fic["notes"].append("AI／網文套路名扣分：建議跳脫高頻套路字組以強化角色獨特性。")
        result["fiction_evaluation"] = fic
        if wuge_res:
            result["wuge"] = wuge_res
        result["summary"] = {
            "dramatic_fit_score": fic["dramatic_fit_score"],
            "alignment": alignment,
            "verdict": f"創作契合度 {fic['dramatic_fit_score']}/100（傾向：{alignment}）",
        }

    return result


def format_markdown(res: dict[str, Any]) -> str:
    lines = [
        f"## 姓名評測報告：{res['full_name']}（模式：{res['mode']}）",
        "",
        f"- **綜合結論**：**{res['summary']['verdict']}**",
        f"- **拼音與平仄**：`{res['phonetics_and_form']['pinyin']}`｜平仄 `{res['phonetics_and_form']['pingze']}`",
    ]
    if res["missing_from_dict"]:
        lines.append(f"- **字典誠實提醒**：以下字元未收錄於內建字庫，請手動查核康熙筆畫與五行：`{'、'.join(res['missing_from_dict'])}`")

    lines.append("")
    lines.append("### 逐字解析")
    lines.append("| 字 | 康熙筆畫 | 部首 | 五行 | 拼音 | 聲調 |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :---: |")
    for item in res["char_details"]:
        if item.get("status") == "未收錄":
            lines.append(f"| {item['char']} | [未收錄] | - | - | - | - |")
        else:
            lines.append(
                f"| {item['char']} | {item['kangxi_strokes']} | {item['radical']} | {item['wuxing']} | {item['pinyin']} | {item['tone']} |"
            )

    if res["mode"] == "real":
        bz = res["bazi_and_linkage"]
        lines.extend(["", "### 八字喜用與命局聯動審查"])
        for d in bz["wuxing_details"]:
            lines.append(f"- {d}")
        for a in bz["linkage_alerts"]:
            lines.append(f"- ⚠️ **聯動淘汰警訊**：{a}")
        for b in bz["linkage_bonuses"]:
            lines.append(f"- ✅ **聯動加分**：{b}")
        for z in bz["zodiac_notes"]:
            lines.append(f"- 生肖參考：{z}")
    else:
        fic = res["fiction_evaluation"]
        lines.extend(["", f"### 創作戲劇張力分析（傾向：`{fic['alignment']}`）"])
        for n in fic["notes"]:
            lines.append(f"- {n}")

    if "wuge" in res:
        wg = res["wuge"]
        lines.extend(["", "### 五格剖象與三才配置（選配輔助參考）"])
        if wg["available"]:
            for k, v in wg["grids"].items():
                gn = f"（{v['gender_note']}）" if v.get("gender_note") else ""
                lines.append(f"- **{k} {v['number']}（{v['element']}｜{v['luck']}）**：{v['title']}——{v['summary']}{gn}")
            sc = wg["sancai"]
            lines.append(f"- **三才配置**：`{sc['combo']}`（{sc['pattern']}，{sc['score']}/{sc['max_score']} 分）")
            lines.append(f"- *{wg['note']}*")
        else:
            lines.append(f"- {wg['reason']}")

    ph = res["phonetics_and_form"]
    lines.extend(["", "### 聲學防撞、諧音與避諱檢查"])
    for p in ph["positives"]:
        lines.append(f"- ✅ {p}")
    for w in ph["warnings"]:
        lines.append(f"- ⚠️ {w}")
    for h in ph["homophone_alerts"]:
        lines.append(f"- 🚨 {h}")
    for c in ph["cast_collisions"]:
        lines.append(f"- 🚨 **群體防撞警訊**：{c}")
    for t in res["family_and_taboo"]["taboo_hits"]:
        lines.append(f"- 🚨 {t}")
    for sn in res["family_and_taboo"].get("soft_phonetic_notes", []):
        lines.append(f"- ℹ️ {sn}")
    if res["family_and_taboo"]["generation_check"]:
        lines.append(f"- 字輩檢核：{res['family_and_taboo']['generation_check']['detail']}")
    for cl in res["cliche_alerts"]:
        lines.append(f"- 💡 重名風險：{cl}")

    gp = res.get("gender_profile")
    if gp:
        lines.extend([
            "",
            f"### 性別氣質光譜分析（目標：{gp['target_gender']}）",
            f"- **光譜定位**：{gp['spectrum_label']}（指標 `{gp['spectrum_score']:+d}`｜判定：{gp['fit_status']}）",
            f"- **綜合觀察**：{gp['alignment_summary']}",
            f"- **尾字聲調聽感**：{gp['phonetic_note']}",
        ])
        for cb in gp.get("char_breakdown", []):
            lines.append(f"- 逐字「{cb['char']}」（{cb['tendency']}）：{cb['reason']}")
        for sg in gp.get("suggestions", []):
            lines.append(f"- 💡 調整建議：{sg}")
        for mn in gp.get("metaphysics_notes", []):
            lines.append(f"- 命理補充：{mn}")

    lines.extend(["", "### 嘴邊四句口語壓測（請實際唸出口確認）"])
    for mt in ph["mouth_pressure_tests"]:
        lines.append(f"- {mt}")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="中華文化綜合姓名評測與聲學防撞工具")
    parser.add_argument("--surname", required=True, help="姓氏（單姓或複姓）")
    parser.add_argument("--given", required=True, help="名字（單字或雙字）")
    parser.add_argument("--mode", choices=["real", "fiction"], default="real", help="real=現實取名, fiction=小說創作")
    parser.add_argument(
        "--alignment",
        choices=["good", "bad", "ironic", "tragic", "humble"],
        default="good",
        help="創作傾向：good(正派) / bad(直白反派煞氣) / ironic(偽君子反差) / tragic(悲劇宿命伏筆) / humble(底層賤名)",
    )
    parser.add_argument("--wuge", action="store_true", help="啟用五格剖象法與三才計算（預設關閉，僅作輔助參考）")
    parser.add_argument("--bazi-json", type=Path, help="由 calendar_bazi.py --json 產出的命盤檔案路徑")
    parser.add_argument("--favorable", help="喜用神五行，逗號分隔如 木,水")
    parser.add_argument("--unfavorable", help="忌神五行，逗號分隔如 火,土")
    parser.add_argument("--avoid-branches", help="必避地支字根，逗號分隔如 辰,丑,未")
    parser.add_argument("--bonus-branches", help="喜用聯動地支，逗號分隔如 午,寅")
    parser.add_argument("--zodiac", help="生肖（鼠/牛/虎/兔/龍/蛇/馬/羊/猴/雞/狗/豬）")
    parser.add_argument("--parents", help="父母或直系長輩姓名，逗號分隔如 陳志明,林雅婷")
    parser.add_argument("--generation-char", help="家族固定字輩字")
    parser.add_argument("--cast", help="同作品既有角色姓名清單（逗號分隔，供聲學防撞）")
    parser.add_argument("--gender", default="中性", help="性別傾向：男 / 女 / 中性（預設 中性）")
    parser.add_argument("--json", action="store_true", help="輸出 JSON 格式")
    args = parser.parse_args()

    bazi_chart = json.loads(args.bazi_json.read_text(encoding="utf-8")) if args.bazi_json else None
    split_csv = lambda s: [x.strip() for x in s.replace("、", ",").replace("，", ",").split(",") if x.strip()] if s else []

    res = evaluate_name(
        surname=args.surname,
        given=args.given,
        mode=args.mode,
        alignment=args.alignment,
        include_wuge=args.wuge,
        bazi_chart=bazi_chart,
        favorable=split_csv(args.favorable),
        unfavorable=split_csv(args.unfavorable),
        avoid_branches=split_csv(args.avoid_branches),
        bonus_branches=split_csv(args.bonus_branches),
        zodiac_name=args.zodiac,
        parents=args.parents,
        generation_char=args.generation_char,
        cast_names=split_csv(args.cast),
        gender=args.gender,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
