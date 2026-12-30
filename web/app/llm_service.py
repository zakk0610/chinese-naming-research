"""LLM 混合取名管線＋Python 引擎強制驗收流程（零外部依賴）。

支援 BYOK（單次請求金鑰）與後端環境變數，相容 Gemini / OpenAI / OpenAI-Compatible（含本機 Ollama）。
所有 LLM 產出的候選名字都必須送進 engine.run_evaluate() 實跑驗收，自動篩出踩雷候選進入淘汰區。
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from . import engine

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "compatible": "qwen2.5:14b",
}

ERA_TO_DYNASTY = {
    "先秦": "先秦",
    "秦漢": "秦漢",
    "魏晉南北朝": "魏晉南北朝",
    "隋唐五代": "隋唐五代",
    "宋遼金元／南宋武俠": "宋遼金元",
    "明清權謀": "明",
    "清代／台灣史": "清",
    "民國": "近現代",
}

SPEAK_HUMAN_STYLE_RULES = """
【輸出語感與台灣在地化鐵律】
1. 一律使用台灣繁體中文與全形中文標點（「」、，。：；！？）。
2. 禁用中國用語（禁用：質量、信息、水平、爆款、默認、反饋、落地、賦能、閉環、接地氣）。
3. 禁用 AI 套話與空洞讚美（禁用：標誌著、見證了、彰顯了、極其、極致、不僅⋯⋯更⋯⋯、總的來說、綜上所述、深遠意義、令人回味無窮）。
4. 說明直接講具體細節、字義由來、聲調聽感或劇情作用；缺點與可商榷處要講真話，不硬湊好評。
""".strip()

REAL_TRACK_REFERENCES = [
    "bazi_linkage_and_rules.md",
    "family_and_parents.md",
    "gender_and_neutral_naming.md",
    "scoring_and_ethics.md",
    "classics_lexicon.md",
]

FICTION_TRACK_REFERENCES = [
    "fiction_worldbuilding.md",
    "gender_and_neutral_naming.md",
    "classics_lexicon.md",
]


def load_skill_references(track: str, era: str | None = None) -> tuple[list[str], str]:
    """依 SKILL.md 三軌硬分流原則，動態讀取該軌道專屬的 references/*.md 實體手冊。"""
    if track == "real":
        files = list(REAL_TRACK_REFERENCES)
    else:
        files = list(FICTION_TRACK_REFERENCES)
        if era and era in ERA_TO_DYNASTY:
            files.append("historical_patterns.md")

    loaded_names: list[str] = []
    chunks: list[str] = []
    for fname in files:
        content = engine.read_reference_text(fname).strip()
        if content:
            loaded_names.append(fname)
            chunks.append(f"=== Skill 參考手冊：{fname} ===\n{content}")

    return loaded_names, "\n\n".join(chunks)


def get_server_llm_status() -> dict[str, Any]:
    """回報伺服器端環境變數是否已預先設定 LLM 金鑰（絕不洩漏金鑰內容）。"""
    if os.environ.get("GEMINI_API_KEY"):
        return {"configured": True, "provider": "gemini", "model": os.environ.get("GEMINI_MODEL", DEFAULT_MODELS["gemini"])}
    if os.environ.get("OPENAI_API_KEY"):
        return {"configured": True, "provider": "openai", "model": os.environ.get("OPENAI_MODEL", DEFAULT_MODELS["openai"])}
    if os.environ.get("LLM_API_KEY") and os.environ.get("LLM_BASE_URL"):
        return {"configured": True, "provider": "compatible", "model": os.environ.get("LLM_MODEL", DEFAULT_MODELS["compatible"])}
    return {"configured": False, "provider": None, "model": None}


def resolve_llm_config(req_llm: dict[str, Any] | None) -> dict[str, str]:
    """解析最終要呼叫的 LLM 設定（優先序：前端 BYOK > 伺服器環境變數）。"""
    cfg = req_llm or {}
    provider = (cfg.get("provider") or "").strip().lower()
    api_key = (cfg.get("api_key") or "").strip()
    model = (cfg.get("model") or "").strip()
    base_url = (cfg.get("base_url") or "").strip()

    if api_key or (provider == "compatible" and base_url):
        provider = provider or "gemini"
        model = model or DEFAULT_MODELS.get(provider, "gemini-2.5-flash")
        return {
            "provider": provider,
            "api_key": api_key,
            "model": model,
            "base_url": base_url,
            "source": "byok",
        }

    # 回退到伺服器環境變數
    if os.environ.get("GEMINI_API_KEY"):
        return {
            "provider": "gemini",
            "api_key": os.environ["GEMINI_API_KEY"],
            "model": model or os.environ.get("GEMINI_MODEL", DEFAULT_MODELS["gemini"]),
            "base_url": "",
            "source": "server_env",
        }
    if os.environ.get("OPENAI_API_KEY"):
        return {
            "provider": "openai",
            "api_key": os.environ["OPENAI_API_KEY"],
            "model": model or os.environ.get("OPENAI_MODEL", DEFAULT_MODELS["openai"]),
            "base_url": "",
            "source": "server_env",
        }
    if os.environ.get("LLM_BASE_URL"):
        return {
            "provider": "compatible",
            "api_key": os.environ.get("LLM_API_KEY", ""),
            "model": model or os.environ.get("LLM_MODEL", DEFAULT_MODELS["compatible"]),
            "base_url": os.environ["LLM_BASE_URL"],
            "source": "server_env",
        }

    return {"provider": "", "api_key": "", "model": "", "base_url": "", "source": "none"}


def call_llm_raw(system_prompt: str, user_prompt: str, config: dict[str, str], timeout: int = 60) -> str:
    """呼叫 Gemini / OpenAI / OpenAI-Compatible API 並回傳純文字內容。"""
    provider = config["provider"]
    api_key = config["api_key"]
    model = config["model"]

    if provider == "gemini":
        if not api_key:
            raise ValueError("尚未填寫 Gemini API Key。")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.8,
                "responseMimeType": "application/json",
            },
        }
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Gemini API 回應錯誤（HTTP {e.code}）：{err_body[:240]}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"無法連線至 Gemini API：{e.reason}") from e

        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini 未回傳候選結果，請檢查模型名稱或輸入內容。")
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)

    if provider in ("openai", "compatible"):
        base = (config.get("base_url") or "https://api.openai.com/v1").rstrip("/")
        url = f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        body = {
            "model": model,
            "temperature": 0.8,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if provider == "openai":
            body["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"LLM API 回應錯誤（HTTP {e.code}）：{err_body[:240]}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"無法連線至指定端點（{base}）：{e.reason}") from e

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("LLM 未回傳內容。")
        return choices[0].get("message", {}).get("content", "")

    raise ValueError(f"不支援的 LLM Provider：{provider}")


def test_llm_connection(req_llm: dict[str, Any] | None) -> dict[str, Any]:
    """測試使用者填入的 API Key 與端點是否可正常連線。"""
    cfg = resolve_llm_config(req_llm)
    if cfg["source"] == "none":
        raise ValueError("尚未設定任何 API Key 或相容端點。")
    raw = call_llm_raw(
        system_prompt="你是連線測試工具，請只回傳 JSON：{\"ok\": true, \"message\": \"連線正常\"}。",
        user_prompt="測試連線",
        config=cfg,
        timeout=20,
    )
    return {
        "ok": True,
        "provider": cfg["provider"],
        "model": cfg["model"],
        "source": cfg["source"],
        "sample": raw[:120],
    }


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """從 LLM 回傳文字中穩健擷取 JSON 物件。"""
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    # 移除常見多餘尾逗號
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)


def build_prompts(payload: dict[str, Any], bazi_chart: dict[str, Any] | None = None) -> tuple[str, str, list[dict[str, Any]], list[str]]:
    """依軌道動態載入真實 Skill 參考手冊，組裝嚴格隔離的系統提示詞與使用者需求。"""
    track = payload.get("track", "fiction")
    era = payload.get("era") or "宋遼金元／南宋武俠"
    loaded_refs, skill_manual_text = load_skill_references(track, era if track == "fiction" else None)

    if track == "real":
        system_prompt = f"""你是中華文化現實生活取名顧問，正嚴格執行 `chinese-naming` Skill（軌道 A：現實生活取名）。必須嚴守以下規則：
1. 確定性八字命盤與必避地支由 Python 腳本算好提供，絕對不可自行推翻或另行心算。
2. 凡引用古籍典故，必須核對下方《classics_lexicon.md》並寫出「篇目＋原句＋語境」；沒有核實典故就誠實標註「現代詞義組合，未強行掛典」。
3. 每組推薦名都要誠實列出「亮點」與「可商榷處」，不藏短板。
4. 嚴禁使用宿命恐嚇語氣，保持理性文化參考態度。
{SPEAK_HUMAN_STYLE_RULES}

{skill_manual_text}

請只輸出單一合法 JSON 物件，格式如下：
{{
  "framing_summary": "一句話總結本次命名的音韻、氣質與命局約束策略",
  "candidates": [
    {{
      "surname": "姓",
      "given": "名",
      "style_tag": "平衡派／現代審美派／書香典故派／家族傳承派",
      "classic_source": "核實典故（篇目＋原句）或「現代詞義組合，未強行掛典」",
      "meaning": "逐字釋義與父母期許連結",
      "highlights": "具體亮點（1-2句）",
      "tradeoffs": "誠實點出可商榷處（1句）"
    }}
  ],
  "llm_rejected": [
    {{
      "full_name": "被你主動刷掉的候選名",
      "reason": "具體死因（如高重名、諧音或觸犯家諱）"
    }}
  ]
}}
請產出 6 組 candidates 與 2 組 llm_rejected。"""

        bazi_block = "未提供出生日期（本次不看八字，專注音形義、家諱與現代審美）。"
        resolved_zodiac = (payload.get("zodiac") or "").strip() or None
        resolved_astro = engine.get_western_zodiac_profile(payload.get("western_zodiac"))

        if bazi_chart:
            wx = bazi_chart["wuxing_analysis"]
            lk = bazi_chart["branch_linkage"]
            avoid_list = [f"{x['branch']}（{';'.join(x['reasons'])}）" for x in lk["must_avoid_branches"]]
            resolved_zodiac = bazi_chart["zodiac"]["by_lichun"]
            if not resolved_astro and bazi_chart.get("input", {}).get("solar_date"):
                _, sm, sd = (int(x) for x in bazi_chart["input"]["solar_date"].split("-"))
                resolved_astro = engine.compute_western_zodiac(sm, sd)
            bazi_block = (
                f"- 農曆：{bazi_chart['lunar']['display']}\n"
                f"- 八字四柱：{bazi_chart['bazi']['eight_chars']}\n"
                f"- 日主與強弱：{wx['day_master']}（{wx['strength']}）\n"
                f"- 首要喜用神：{'、'.join(wx['primary_favorable'])}\n"
                f"- 忌神：{'、'.join(wx['unfavorable'])}\n"
                f"- 命局必避地支字根：{'；'.join(avoid_list) if avoid_list else '無強制必避單支'}\n"
                f"- 生肖：{resolved_zodiac}"
            )

        zodiac_block = ""
        if resolved_zodiac:
            zcard = engine.build_chinese_zodiac_card(resolved_zodiac, bazi_chart, [])
            if zcard:
                zodiac_block = (
                    f"\n- 生肖部首參考（屬「{zcard['zodiac']}」，僅作次於八字的民俗輔助）："
                    f"喜用部首「{'、'.join(zcard['favorable_radicals'])}」、忌用部首「{'、'.join(zcard['unfavorable_radicals'])}」"
                )

        astro_block = ""
        if resolved_astro:
            astro_block = (
                f"\n- 星座氣質靈感（{resolved_astro['name']}／{resolved_astro['element']}，純作現代審美與氣質參考，非命理評分項）："
                f"{resolved_astro['vibe_real']}選字方向：{resolved_astro['suggested_tone']}"
            )

        user_prompt = (
            f"【現實生活取名需求】\n"
            f"- 姓氏：{payload.get('surname', '陳')}\n"
            f"- 性別：{payload.get('gender', '中性')}\n"
            f"- 單雙名偏好：{payload.get('name_length_pref', '雙名')}\n"
            f"- 父母或長輩姓名（供避諱或意象融合）：{payload.get('parents') or '未填寫'}\n"
            f"- 家族字輩：{payload.get('generation_char') or '無'}\n"
            f"- 期望氣質、家庭故事或避用字：{payload.get('story') or '自然耐看、書寫順手、30歲後依然得體'}\n"
            f"- 確定性排盤結果：\n{bazi_block}{zodiac_block}{astro_block}"
        )
        return system_prompt, user_prompt, [], loaded_refs

    # 創作軌道（軌道 B）：嚴格隔離八字與五格
    dynasty_key = ERA_TO_DYNASTY.get(era)
    history_refs: list[dict[str, Any]] = []
    if dynasty_key:
        history_refs = engine.query_history(dynasty=dynasty_key, limit=6).get("results", [])

    history_lines = "\n".join(
        f"- {r['name']}（{r.get('era_detail','')}｜字：{r.get('courtesy_name') or '無'}｜{r.get('philosophy_primary','')}）"
        for r in history_refs
    ) or "（現代／架空設定，不強制綁定古朝代）"

    tier = payload.get("social_tier") or "B"
    perspective = payload.get("perspective") or "both"
    alignments = payload.get("alignments") or ["good", "ironic"]
    if isinstance(alignments, str):
        alignments = [alignments]

    align_labels = {
        "good": "正派／清雅／剛正好名",
        "bad": "直白惡相／煞氣威壓壞名",
        "ironic": "衣冠禽獸／偽君子反差壞名",
        "tragic": "悲劇宿命／草蛇灰線伏筆壞名",
        "humble": "底層邊緣／卑微賤名",
    }
    wanted_align_str = "、".join(align_labels.get(a, a) for a in alignments)

    tier_desc = {
        "S": "S 檔（頂級雅致：皇室、大世家宗主、大儒名士；可講究典故、表字與別號）",
        "A": "A 檔（清正有度：書香門第、名門中堅、文官；典雅不浮誇）",
        "B": "B 檔（硬朗寫實／煙火氣：北地軍漢、鄉村郎中、匠人商賈；拒絕全員進士腔）",
        "C": "C 檔（粗俗從屬／底層隱匿：僕役丫鬟、流民乞兒、亡命徒；禁與世家搶雅字，無表字）",
    }.get(tier, tier)

    persp_desc = {
        "scene": "取名現場派（嚴禁偷看劇本劇透！從父母識字程度、出生時令與戒懼補償出發）",
        "tension": "故事張力派（依角色個性與大綱弧線，直球打造善惡辨識度或宿命伏筆）",
        "both": "雙視角並呈（同時給出符合「取名現場」的寫實名，以及具「故事張力」的反差／伏筆名）",
    }.get(perspective, perspective)

    system_prompt = f"""你是中華文化小說、漫畫與遊戲角色命名顧問，正嚴格執行 `chinese-naming` Skill（軌道 B：創作取名）。必須嚴守以下規則：
1. 本軌道嚴格隔離現代八字喜用、五格數理與生肖規則（切勿在創作理由裡談五格或八字缺水）。
2. 嚴守下方《fiction_worldbuilding.md》的歷史紀年防穿幫、六大階層華麗度預算與四大類壞名字技法；未冠少年、農匠、僕役原則上沒有表字（表字填「無」）。
3. 嚴禁產出 AI 高頻套路名（林默、沈清、陸沉、顧言、雲澈、墨淵、謝辭、蘇清）。
4. 每個推薦名須誠實列出「亮點」與「可商榷處」，並附稱謂矩陣與 2–3 個淘汰區候選與死因。
{SPEAK_HUMAN_STYLE_RULES}

{skill_manual_text}

請只輸出單一合法 JSON 物件，格式如下：
{{
  "framing_summary": "說明本次鎖定的階級檔位、時代慣例與命名切入角度（2句內）",
  "candidates": [
    {{
      "surname": "姓",
      "given": "名",
      "alignment": "good 或 bad 或 ironic 或 tragic 或 humble",
      "perspective_tag": "取名現場派 或 故事張力派",
      "courtesy_name": "表字（不適用或未冠／底層請填「無」）",
      "nickname_or_title": "別號、小名或江湖渾名（附一句旁人怎麼叫開的）",
      "meaning": "取名現場來歷或劇情意象拆解",
      "highlights": "具體亮點",
      "tradeoffs": "誠實點出可商榷處",
      "address_matrix": {{
        "self": "自稱",
        "elders": "長輩／上司怎麼喊",
        "peers": "平輩怎麼稱呼",
        "intimates": "至親私喚",
        "enemies": "仇家／怒斥怎麼喊"
      }}
    }}
  ],
  "llm_rejected": [
    {{
      "full_name": "主動淘汰的候選名",
      "reason": "具體死因（如全員進士腔、時代穿幫、過於 AI 網文感或撞音）"
    }}
  ]
}}
請產出 6 組 candidates（平均覆蓋使用者勾選的傾向）與 2–3 組 llm_rejected。"""

    # 古裝朝代強制忽略西洋星座以防穿幫；僅現代／奇幻／民國可帶入星座人設氣質參考
    fic_astro_block = ""
    if era in engine.ASTROLOGY_ALLOWED_ERAS:
        astro_prof = engine.get_western_zodiac_profile(payload.get("western_zodiac"))
        if astro_prof:
            fic_astro_block = (
                f"- 角色星座氣質原型（{astro_prof['name']}／{astro_prof['element']}，僅供掌握人物氛圍）："
                f"{astro_prof['vibe_fiction']}選字方向：{astro_prof['suggested_tone']}\n"
            )

    user_prompt = (
        f"【創作角色取名需求】\n"
        f"- 世界觀與時代：{era}\n"
        f"- 指定姓氏：{payload.get('surname') or '不限，請依時代與角色氣質自選'}\n"
        f"- 角色性別與年齡：{payload.get('gender') or '不限'}\n"
        f"- 命名視角：{persp_desc}\n"
        f"- 階級華麗度：{tier_desc}\n"
        f"- 希望產出的名字類型：{wanted_align_str}\n"
        f"{fic_astro_block}"
        f"- 同作品既有角色（務必避開同字與撞音）：{payload.get('cast_names') or '無'}\n"
        f"- 角色個性、身世與故事大綱：\n{payload.get('story') or '請依設定發揮'}\n\n"
        f"【同朝代真實歷史人物命名參考】\n{history_lines}"
    )
    return system_prompt, user_prompt, history_refs, loaded_refs


def build_copyable_chat_prompt(payload: dict[str, Any], bazi_chart: dict[str, Any] | None = None) -> dict[str, Any]:
    """組裝給 ChatGPT／Gemini／Claude 免費網頁版直接貼上的完整 Skill 提示詞（附可回貼驗收 JSON 指示）。"""
    sys_p, user_p, history_refs, loaded_refs = build_prompts(payload, bazi_chart)
    chat_prompt = (
        f"{sys_p}\n\n"
        f"---\n\n"
        f"{user_p}\n\n"
        f"---\n"
        f"【回貼驗收提示】請直接輸出上述單一 JSON 物件（用 ```json 區塊包起來），讓我複製貼回純 Python 腳本自動驗收平仄、諧音、八字聯動與角色撞音。"
    )
    return {
        "prompt": chat_prompt,
        "loaded_references": loaded_refs,
        "history_references": history_refs,
        "bazi_chart": bazi_chart,
        "char_count": len(chat_prompt),
    }


def verify_and_partition_candidates(
    track: str,
    raw_candidates: list[dict[str, Any]],
    llm_rejected: list[dict[str, Any]],
    payload: dict[str, Any],
    bazi_chart: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """把每一組 LLM 候選強制送進 Python 引擎實跑打分，踩硬雷者移入淘汰區。"""
    approved: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    cast_list = engine._split_list(payload.get("cast_names"))

    for item in raw_candidates:
        surname = (item.get("surname") or "").strip()
        given = (item.get("given") or "").strip()
        if not surname or not given:
            full = (item.get("full_name") or "").strip()
            surname, given = engine.split_chinese_name(full)
        if not surname or not given:
            continue

        full_name = surname + given
        eval_payload: dict[str, Any] = {
            "mode": "real" if track == "real" else "fiction",
            "surname": surname,
            "given": given,
            "gender": payload.get("gender") or "中性",
        }

        if track == "real":
            eval_payload.update({
                "include_wuge": bool(payload.get("include_wuge", False)),
                "parents": payload.get("parents"),
                "generation_char": payload.get("generation_char"),
                "zodiac": payload.get("zodiac"),
                "calendar_type": payload.get("calendar_type", "solar"),
                "birth_date": payload.get("birth_date"),
                "birth_time": payload.get("birth_time"),
                "longitude": payload.get("longitude", 121.56),
            })
        else:
            alignment = item.get("alignment") or "good"
            eval_payload.update({
                "alignment": alignment,
                "cast_names": cast_list,
            })

        try:
            script_eval = engine.run_evaluate(eval_payload)
        except Exception as exc:
            rejected.append({
                "full_name": full_name,
                "source": "script_guard",
                "reason": f"腳本驗收異常：{exc}",
            })
            continue

        hard_reasons: list[str] = []
        ph = script_eval.get("phonetics_and_form", {})
        if track == "real":
            bz = script_eval.get("bazi_and_linkage", {})
            if bz.get("hard_reject_by_linkage"):
                hard_reasons.extend(bz.get("linkage_alerts", []))
            if script_eval.get("family_and_taboo", {}).get("taboo_hits"):
                hard_reasons.extend(script_eval["family_and_taboo"]["taboo_hits"])
            if ph.get("homophone_alerts"):
                hard_reasons.extend(ph["homophone_alerts"])
        else:
            if ph.get("cast_collisions"):
                hard_reasons.extend(ph["cast_collisions"])
            if script_eval.get("ai_cliche_alerts"):
                hard_reasons.extend(script_eval["ai_cliche_alerts"])
            if item.get("alignment") not in ("tragic", "ironic") and ph.get("homophone_alerts"):
                hard_reasons.extend(ph["homophone_alerts"])

        enriched = {
            **item,
            "surname": surname,
            "given": given,
            "full_name": full_name,
            "script_eval": {
                "summary": script_eval.get("summary"),
                "pinyin": ph.get("pinyin"),
                "pingze": ph.get("pingze"),
                "char_details": script_eval.get("char_details"),
                "mouth_pressure_tests": ph.get("mouth_pressure_tests", []),
                "warnings": ph.get("warnings", []),
                "homophone_alerts": ph.get("homophone_alerts", []),
                "cliche_alerts": script_eval.get("cliche_alerts", []),
                "ai_cliche_alerts": script_eval.get("ai_cliche_alerts", []),
            },
        }

        if hard_reasons:
            rejected.append({
                "full_name": full_name,
                "source": "script_guard",
                "reason": "；".join(hard_reasons),
                "score": script_eval.get("summary", {}).get("total_score")
                or script_eval.get("summary", {}).get("dramatic_fit_score"),
            })
        else:
            approved.append(enriched)

    # 合併 LLM 主動淘汰的候選
    for rej in llm_rejected or []:
        fn = (rej.get("full_name") or "").strip()
        if fn:
            rejected.append({
                "full_name": fn,
                "source": "llm_self_check",
                "reason": rej.get("reason") or "經比對與設定不合，予以淘汰。",
            })

    # 依實測分數排序（高到低）
    approved.sort(
        key=lambda x: (
            x["script_eval"]["summary"].get("total_score")
            or x["script_eval"]["summary"].get("dramatic_fit_score")
            or 0
        ),
        reverse=True,
    )
    return approved, rejected


def build_demo_result(payload: dict[str, Any]) -> dict[str, Any]:
    """無 API Key 時的即時範例演示：內建故事與候選仍會真實跑過 Python 腳本打分與淘汰！"""
    track = payload.get("track", "fiction")

    if track == "real":
        demo_payload = {
            **payload,
            "surname": payload.get("surname") or "陳",
            "birth_date": payload.get("birth_date") or "2026-05-18",
            "birth_time": payload.get("birth_time") or "14:30",
            "parents": payload.get("parents") or "陳志明,林雅婷",
        }
        bazi_chart = engine.compute_bazi_from_payload(demo_payload)
        raw_candidates = [
            {
                "surname": demo_payload["surname"],
                "given": "景行",
                "style_tag": "書香典故派",
                "classic_source": "《詩經・小雅・車舝》「高山仰止，景行行止」，比喻光明正大的德行。",
                "meaning": "「景」為光明闊大，「行」指立身行道，讀音上聲接陽平，轉折清楚。",
                "highlights": "典故出處明確，字形左右與雙人旁結構平衡，長大後簽署正式文件也得體。",
                "tradeoffs": "「行」屬多音字（ㄒㄧㄥˊ／ㄏㄤˊ），自我介紹時偶爾需口頭帶過讀音。",
            },
            {
                "surname": demo_payload["surname"],
                "given": "書禾",
                "style_tag": "現代審美派",
                "classic_source": "現代詞義組合，未強行掛典。",
                "meaning": "「書」有沉靜學養感，「禾」為實木稼穡意象，帶生活煙火氣而不浮誇。",
                "highlights": "筆畫適中，避開近十年高重名流行字，中性耐看。",
                "tradeoffs": "全名偏平聲，朗讀氣勢較溫和，若偏好響亮轉折可改用仄聲收尾。",
            },
            {
                "surname": demo_payload["surname"],
                "given": "明宇",
                "style_tag": "測試踩雷範例（會被腳本抓出犯家諱）",
                "classic_source": "現代詞義組合，未強行掛典。",
                "meaning": "刻意放入與父親「陳志明」同字之範例，演示腳本自動防雷攔截。",
                "highlights": "字義開闊。",
                "tradeoffs": "觸犯長輩同字家諱。",
            },
        ]
        llm_rejected = [
            {
                "full_name": f"{demo_payload['surname']}子軒",
                "reason": "近十年台灣新生兒很常撞名，也容易帶明顯的世代標籤。",
            }
        ]
        approved, rejected = verify_and_partition_candidates("real", raw_candidates, llm_rejected, demo_payload, bazi_chart)
        prompt_pkg = build_copyable_chat_prompt(demo_payload, bazi_chart)
        return {
            "mode": "demo",
            "track": "real",
            "framing_summary": "範例演示：以 2026-05-18 14:30（台北）現場排盤，示範 Python 腳本如何同步檢查八字聯動、音律平仄與父母家諱（下方「明宇」會因同字家諱被腳本自動踢進淘汰區）。",
            "bazi_chart": bazi_chart,
            "loaded_references": prompt_pkg["loaded_references"],
            "candidates": approved,
            "rejected": rejected,
            "copyable_prompt": prompt_pkg["prompt"],
        }

    # 創作軌道 Demo：隨階級 S/A/B/C 動態切換，直接展示「拒絕全員進士腔」！
    tier = payload.get("social_tier") or "B"
    era = payload.get("era") or "宋遼金元／南宋武俠"
    cast_names = payload.get("cast_names") or "沈孤雲,顧清安"

    tier_demos: dict[str, dict[str, Any]] = {
        "S": {
            "summary": "範例演示（S 檔世家／皇室）：同一段「表面溫潤、實則為復仇佈局十年的暗線主謀」人設，套用南宋名門規格，搭配高德反諷表字與悲劇伏筆。",
            "candidates": [
                {
                    "surname": "裴",
                    "given": "慎徽",
                    "alignment": "ironic",
                    "perspective_tag": "故事張力派",
                    "courtesy_name": "伯謙",
                    "nickname_or_title": "玉面判官（江南士林私下稱他「不沾血的裴大郎」）",
                    "meaning": "「慎徽」出自《尚書・舜典》「慎徽五典」，字面滿是謹慎美德，與他暗中借刀殺人的作風形成寒意反差。",
                    "highlights": "符合南宋世家雙名書卷氣，且聲調去平相錯，禮教偽裝感強。",
                    "tradeoffs": "「徽」字筆畫略繁，若角色每章都出場，讀者快速掃讀會比較費眼。",
                    "address_matrix": {
                        "self": "晚輩慎徽／裴某",
                        "elders": "慎徽",
                        "peers": "伯謙兄／裴學士",
                        "intimates": "大郎",
                        "enemies": "裴慎徽！你這滿口仁義的畜生",
                    },
                },
                {
                    "surname": "謝",
                    "given": "晚舟",
                    "alignment": "tragic",
                    "perspective_tag": "取名現場派",
                    "courtesy_name": "子渡",
                    "nickname_or_title": "寒江散人（退隱後的自號）",
                    "meaning": "生於霜降渡江逃難夜，父輩只盼一家平安渡水；回頭看卻成了一生飄零無歸岸的宿命伏筆。",
                    "highlights": "取名現場合理不劇透，讀到結局再回頭看這兩個字，才發現早埋好離散伏筆。",
                    "tradeoffs": "氣質偏文弱清冷，不適合寫成橫練硬功武將。",
                    "address_matrix": {
                        "self": "謝某／晚舟",
                        "elders": "晚舟",
                        "peers": "子渡兄",
                        "intimates": "阿舟",
                        "enemies": "姓謝的",
                    },
                },
                {
                    "surname": "沈",
                    "given": "默",
                    "alignment": "bad",
                    "perspective_tag": "測試踩雷範例（會被腳本抓出 AI 套路名）",
                    "courtesy_name": "無",
                    "nickname_or_title": "無",
                    "meaning": "刻意放入高頻 AI 套路名，展示腳本防雷攔截。",
                    "highlights": "無。",
                    "tradeoffs": "過度網文套路感。",
                    "address_matrix": {"self": "我", "elders": "沈默", "peers": "沈兄", "intimates": "默兒", "enemies": "沈默"},
                },
            ],
            "rejected": [
                {"full_name": "顧清羽", "reason": "與既有角色「顧清安」同姓又撞「清」字，也很像量產仙俠名。"}
            ],
        },
        "B": {
            "summary": "範例演示（B 檔武人／商賈／縣吏）：不讓所有角色都像進士出身。同樣是隱忍十年的復仇角色，放進北地鏢師與縣衙捕快階層，字面硬朗樸實，雅氣留給店鋪堂號。",
            "candidates": [
                {
                    "surname": "趙",
                    "given": "鐵山",
                    "alignment": "good",
                    "perspective_tag": "取名現場派",
                    "courtesy_name": "無（行伍出身，平輩稱趙把頭）",
                    "nickname_or_title": "斷門栓（曾獨自拿門栓頂住寨門撐到天亮）",
                    "meaning": "鐵匠家生在太行山腳，沒讀過幾年私塾，只圖兒子命硬站得住腳。",
                    "highlights": "去聲起手接上平收尾，唸起來有份量，一聽就是靠雙手吃飯的漢子。",
                    "tradeoffs": "若後期角色要混進京城文官圈當謀士，這名字會顯得格格不入（反而可拿來做反差）。",
                    "address_matrix": {
                        "self": "趙某／粗人一個",
                        "elders": "鐵山",
                        "peers": "趙把頭／老趙",
                        "intimates": "山子",
                        "enemies": "趙鐵山！",
                    },
                },
                {
                    "surname": "嚴",
                    "given": "德厚",
                    "alignment": "ironic",
                    "perspective_tag": "故事張力派",
                    "courtesy_name": "無（藥鋪掌櫃，字號「仁春堂」）",
                    "nickname_or_title": "笑面秤（稱藥從不少半錢，算人命卻一分不讓）",
                    "meaning": "老派商戶最常取的「德、厚、昌、發」忠厚名，實際上是放印子錢又賣假藥的黑心幕後。",
                    "highlights": "比「岳不群」更像市井真實人物，把溫吞煙火氣變成偽君子保護色。",
                    "tradeoffs": "第一眼過於路人，需要靠開場反差橋段建立讀者記憶點。",
                    "address_matrix": {
                        "self": "小老兒／嚴某",
                        "elders": "德厚",
                        "peers": "嚴掌櫃",
                        "intimates": "當家的",
                        "enemies": "嚴老狗／嚴德厚",
                    },
                },
                {
                    "surname": "謝",
                    "given": "孤煞",
                    "alignment": "bad",
                    "perspective_tag": "故事張力派",
                    "courtesy_name": "無",
                    "nickname_or_title": "黑風剪（專剪馬腳筋的劫道頭目）",
                    "meaning": "刻意示範「直白惡相」反派名，同時故意與既有角色「沈孤雲」撞字，讓淘汰區展示防撞攔截。",
                    "highlights": "去聲收尾具壓迫感。",
                    "tradeoffs": "與既有角色撞「孤」字。",
                    "address_matrix": {"self": "老子", "elders": "無", "peers": "謝爺", "intimates": "無", "enemies": "謝孤煞"},
                },
            ],
            "rejected": [
                {"full_name": "林清晏", "reason": "全員進士腔：縣城鏢局教頭取《詩經》式清雅名，嚴重脫離階層背景。"}
            ],
        },
        "C": {
            "summary": "範例演示（C 檔市井底層／亡命徒）：不給表字、不套儒家雅詞，用行第、特徵與賤名建立真實邊緣感與黑化張力。",
            "candidates": [
                {
                    "surname": "陳",
                    "given": "狗剩",
                    "alignment": "humble",
                    "perspective_tag": "取名現場派",
                    "courtesy_name": "無（底層出身無表字）",
                    "nickname_or_title": "灰狼（逃荒後專在亂葬崗扒鐵甲賣，外人喊開的）",
                    "meaning": "災年連夭折兩個兄長，爹娘照鄉俗取賤名圖好養活；成年後自己最恨別人喊這本名。",
                    "highlights": "零文青腔，名字本身就帶著階級羞辱與人物心結，特別適合逆襲或黑化線。",
                    "tradeoffs": "若作品調性偏唯美古偶，太過粗礪的賤名可能破壞整體畫風。",
                    "address_matrix": {
                        "self": "小的／我",
                        "elders": "狗剩",
                        "peers": "陳老三／灰狼哥",
                        "intimates": "剩兒",
                        "enemies": "你這臭要飯的狗剩！",
                    },
                },
                {
                    "surname": "周",
                    "given": "七",
                    "alignment": "tragic",
                    "perspective_tag": "故事張力派",
                    "courtesy_name": "無",
                    "nickname_or_title": "沒影七（總在人群最邊邊，死了三天都沒人發現）",
                    "meaning": "大宅買來的第七個粗使小廝，連正式名字都沒賜，只剩一個排行數字。",
                    "highlights": "單字行第乾脆俐落，叫兩遍就記住，跟高門大戶的華麗名字擺在一起時，階級落差很明顯。",
                    "tradeoffs": "行第名辨識度靠姓氏與外號支撐，全書不宜超過兩位角色用純數字命名。",
                    "address_matrix": {
                        "self": "小的周七",
                        "elders": "周七",
                        "peers": "七哥／老七",
                        "intimates": "阿七",
                        "enemies": "周七那賤奴",
                    },
                },
            ],
            "rejected": [
                {"full_name": "陸沉", "reason": "典型 AI 網文冷面套路名，且與流民底層身分毫無關係。"}
            ],
        },
    }

    picked = tier_demos.get(tier, tier_demos["B"])
    demo_payload = {**payload, "era": era, "social_tier": tier, "cast_names": cast_names}
    approved, rejected = verify_and_partition_candidates(
        "fiction", picked["candidates"], picked["rejected"], demo_payload
    )
    prompt_pkg = build_copyable_chat_prompt(demo_payload)
    return {
        "mode": "demo",
        "track": "fiction",
        "framing_summary": picked["summary"],
        "history_references": prompt_pkg["history_references"],
        "loaded_references": prompt_pkg["loaded_references"],
        "candidates": approved,
        "rejected": rejected,
        "copyable_prompt": prompt_pkg["prompt"],
    }


def _parse_plain_text_candidates(raw_text: str, default_alignment: str = "good") -> list[dict[str, Any]]:
    """從使用者貼回的一般純文字或 Markdown 條列回覆中擷取候選中文姓名。"""
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 切行與常見分隔符
    lines = re.split(r"[\n\r]+", raw_text.strip())
    for line in lines:
        cleaned = line.strip()
        if not cleaned:
            continue
        # 優先處理 Markdown 粗體 **姓名** 或開頭編號「1. 姓名」
        bold_hits = re.findall(r"\*\*([\u4e00-\u9fff]{2,4})\*\*", cleaned)
        if bold_hits:
            tokens = bold_hits
        else:
            # 去掉開頭列表符號與編號
            stripped = re.sub(r"^[\-\*•\d一二三四五六七八九十]+[\.、\)\s]+", "", cleaned)
            # 若一行有多個逗號／頓號分隔的短名字（如「陳景行、陳書禾、陳明宇」）
            parts = [p.strip() for p in re.split(r"[、，,／/|]+", stripped) if p.strip()]
            tokens = []
            for p in parts:
                # 取最前面的 2–4 個中文字（遇到括號、冒號、破折號、空格即停）
                m = re.match(r"^([\u4e00-\u9fff]{2,4})(?:[\s（(：:\-—]|$)", p)
                if m:
                    tokens.append(m.group(1))
        for tok in tokens:
            if tok in seen or tok in {"淘汰區", "精選區", "亮點", "可商榷處", "表字", "稱謂矩陣", "死因"}:
                continue
            surname, given = engine.split_chinese_name(tok)
            if not surname or not given:
                continue
            seen.add(tok)
            candidates.append({
                "surname": surname,
                "given": given,
                "alignment": default_alignment,
                "meaning": "由外部 AI 回覆貼回，經本網頁純 Python 腳本實測驗收。",
                "highlights": "請對照腳本平仄、諧音與結構評分，以及你原本的 AI 解說綜合挑選。",
                "tradeoffs": "若為純名單貼回，建議同步確認字義典故是否符合角色或家庭期待。",
            })
    return candidates


def verify_pasted_candidates(payload: dict[str, Any]) -> dict[str, Any]:
    """免 API Key 兩步驗收：把從 ChatGPT／Gemini／Claude 拿到的回覆整段貼回來跑 Python 腳本硬驗收。"""
    raw_text = (payload.get("pasted_text") or "").strip()
    if not raw_text:
        raise ValueError("請貼上 AI 回覆的 JSON 區塊，或貼入一行一個的候選名字清單。")

    track = payload.get("track", "fiction")
    bazi_chart = None
    if track == "real" and payload.get("birth_date"):
        bazi_chart = engine.compute_bazi_from_payload(payload)

    parsed_mode = "json"
    framing_summary = ""
    raw_candidates: list[dict[str, Any]] = []
    llm_rejected: list[dict[str, Any]] = []

    try:
        parsed = _extract_json_object(raw_text)
        if isinstance(parsed, dict) and isinstance(parsed.get("candidates"), list):
            framing_summary = parsed.get("framing_summary") or "已完成貼回 JSON 的純 Python 腳本實測驗收。"
            raw_candidates = parsed.get("candidates") or []
            llm_rejected = parsed.get("llm_rejected") or []
        else:
            parsed_mode = "plain_text"
    except Exception:
        parsed_mode = "plain_text"

    if parsed_mode == "plain_text":
        aligns = payload.get("alignments") or ["good"]
        default_align = aligns[0] if isinstance(aligns, list) and aligns else "good"
        raw_candidates = _parse_plain_text_candidates(raw_text, default_alignment=default_align)
        if not raw_candidates:
            raise ValueError("無法從貼上的文字中辨識出 2–4 字中文姓名，請貼上 AI 產出的 JSON 區塊，或改用一行一個名字的清單。")
        framing_summary = f"已從貼回的文字中擷取 {len(raw_candidates)} 組候選名，全數送進純 Python 引擎完成音律、諧音、避諱與防撞驗收。"

    approved, rejected = verify_and_partition_candidates(
        track=track,
        raw_candidates=raw_candidates,
        llm_rejected=llm_rejected,
        payload=payload,
        bazi_chart=bazi_chart,
    )
    prompt_pkg = build_copyable_chat_prompt(payload, bazi_chart)

    return {
        "mode": "pasted_verify",
        "parsed_mode": parsed_mode,
        "track": track,
        "framing_summary": framing_summary,
        "bazi_chart": bazi_chart,
        "loaded_references": prompt_pkg["loaded_references"],
        "candidates": approved,
        "rejected": rejected,
    }


def run_story_generation(payload: dict[str, Any]) -> dict[str, Any]:
    """故事／新生兒取名主入口：支援 Demo 模式、BYOK 或伺服器金鑰，一律強制經過 Python 腳本驗收。"""
    if payload.get("demo_mode"):
        return build_demo_result(payload)

    track = payload.get("track", "fiction")
    bazi_chart = None
    if track == "real" and payload.get("birth_date"):
        bazi_chart = engine.compute_bazi_from_payload(payload)

    sys_prompt, user_prompt, history_refs, loaded_refs = build_prompts(payload, bazi_chart)
    cfg = resolve_llm_config(payload.get("llm"))

    if cfg["source"] == "none":
        raise PermissionError(
            "尚未設定 AI 直連金鑰。不用貼金鑰也能直接按「步驟 1：複製完整 Skill 提示詞」貼到 ChatGPT／Gemini／Claude，"
            "再把結果貼回本頁跑 Python 腳本驗收；或先點「免金鑰看範例演示」。"
        )

    raw_text = call_llm_raw(sys_prompt, user_prompt, cfg, timeout=75)
    parsed = _extract_json_object(raw_text)

    approved, rejected = verify_and_partition_candidates(
        track=track,
        raw_candidates=parsed.get("candidates") or [],
        llm_rejected=parsed.get("llm_rejected") or [],
        payload=payload,
        bazi_chart=bazi_chart,
    )

    return {
        "mode": "llm",
        "provider": cfg["provider"],
        "model": cfg["model"],
        "track": track,
        "framing_summary": parsed.get("framing_summary") or "",
        "bazi_chart": bazi_chart,
        "history_references": history_refs,
        "loaded_references": loaded_refs,
        "candidates": approved,
        "rejected": rejected,
        "copyable_prompt": build_copyable_chat_prompt(payload, bazi_chart)["prompt"],
    }
