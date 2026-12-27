#!/usr/bin/env python3
"""自動匯出本專案所有已使用／已見過的人名（歷史資料集、規則範例、黑名單與開發測試案例），
存成獨立排除清單，作為未來 Eval 盲測防止 Overfitting / Data Leakage 之依據。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / ".agents" / "skills" / "chinese-naming"
EVALS_DIR = ROOT / "evals"


def extract_all() -> dict:
    # 1. 2,000 位真實歷史人物資料集（姓名、字、號）
    hist_path = ROOT / "data" / "historical_figures_2000.json"
    hist_records = json.loads(hist_path.read_text(encoding="utf-8"))
    hist_full_names = sorted({r["name"] for r in hist_records})
    hist_given_names = sorted({r["given_name"] for r in hist_records})
    hist_courtesy_names = sorted({r["courtesy_name"] for r in hist_records if r.get("courtesy_name")})
    hist_art_names = sorted({r["art_name"] for r in hist_records if r.get("art_name")})

    # 2. 規則與黑名單檔（trendy_and_taboo_words.json）
    taboo = json.loads((SKILL_DIR / "data" / "trendy_and_taboo_words.json").read_text(encoding="utf-8"))
    cliche_pairs = sorted(set(taboo["trendy_overused"]["top_cliche_pairs"]))
    hokkien_pairs = sorted({"".join(x["chars"]) for x in taboo["taiwanese_hokkien_traps"]})
    negative_figures = sorted(set(taboo["negative_historical_figures"]))

    # 3. references/ 中出現過的具體範例名與 AI 味封殺名單
    ai_cliche_fiction_names = [
        "林默", "沈清", "陸沉", "顧言", "蘇念", "蕭寒", "葉辰", "楚雲",
        "墨淵", "夜宸", "白洛", "慕容雪", "冷月寒", "江離",
        "林清晏", "陸沉舟", "岳不群", "左冷禪", "林平之", "林震南", "狄雲",
        "賈雨村", "甄士隱", "衛梁", "杜桐", "衛岡", "邁兒", "賀梁", "泰兒",
    ]

    # 從 classics_lexicon.md 抽取表格第一欄的推薦名組合
    lexicon_text = (SKILL_DIR / "references" / "classics_lexicon.md").read_text(encoding="utf-8")
    lexicon_terms: set[str] = set()
    for line in lexicon_text.splitlines():
        m = re.match(r"^\|\s*\*\*([^*]+)\*\*\s*\|", line)
        if m:
            for part in m.group(1).split("／"):
                p = part.strip()
                if p:
                    lexicon_terms.add(p)

    # 4. 開發期間單元測試與端對端實測使用過的姓名與日期
    dev_test_names = sorted(
        {
            "陳清遠", "陳明宸", "陳景行", "陳致遠", "陳志明", "林雅婷", "林梓涵",
            "杜子騰", "歐陽景行", "獨孤燼煞", "陳澤軒",
            "謝孤煞", "溫仁謙", "沈孤雲", "顧清安", "林清晏",
        }
    )
    dev_test_dates = sorted(
        {
            "1900-01-31", "1949-10-01", "1980-02-16", "2000-01-01", "2000-01-02",
            "2000-02-05", "2020-05-23", "2023-03-22", "2024-02-04", "2024-02-10",
            "2025-01-29", "2025-07-25", "2026-02-17", "2026-05-18", "2027-02-06",
        }
    )

    all_seen_full_names = sorted(
        set(hist_full_names) | set(negative_figures) | set(ai_cliche_fiction_names) | set(dev_test_names)
    )
    all_seen_given_terms = sorted(
        set(hist_given_names) | set(cliche_pairs) | set(hokkien_pairs) | lexicon_terms
    )

    return {
        "meta": {
            "description": "專案訓練／統計／規則設計與開發測試期間所有已見過之人名清冊，用於盲測評測（Holdout Eval）防 Overfitting 與資料洩漏。",
            "counts": {
                "historical_figures_full": len(hist_full_names),
                "historical_courtesy_names": len(hist_courtesy_names),
                "historical_art_names": len(hist_art_names),
                "classics_lexicon_terms": len(lexicon_terms),
                "cliche_and_hokkien_pairs": len(set(cliche_pairs) | set(hokkien_pairs)),
                "negative_historical_figures": len(negative_figures),
                "ai_cliche_and_reference_examples": len(ai_cliche_fiction_names),
                "dev_and_unit_test_names": len(dev_test_names),
                "dev_and_unit_test_dates": len(dev_test_dates),
                "total_unique_seen_full_names": len(all_seen_full_names),
                "total_unique_seen_given_terms": len(all_seen_given_terms),
            },
        },
        "buckets": {
            "historical_figures_2000": hist_full_names,
            "historical_courtesy_names": hist_courtesy_names,
            "historical_art_names": hist_art_names,
            "classics_lexicon_examples": sorted(lexicon_terms),
            "cliche_overused_pairs": cliche_pairs,
            "taiwanese_hokkien_trap_pairs": hokkien_pairs,
            "negative_historical_figures": negative_figures,
            "ai_cliche_and_reference_examples": sorted(set(ai_cliche_fiction_names)),
            "dev_and_unit_test_names": dev_test_names,
            "dev_and_unit_test_dates": dev_test_dates,
        },
        "all_seen_full_names": all_seen_full_names,
        "all_seen_given_terms": all_seen_given_terms,
    }


def main() -> int:
    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    payload = extract_all()
    out_json = EVALS_DIR / "training_and_seen_names.json"
    out_txt = EVALS_DIR / "seen_names_exclusion_list.txt"

    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_txt.write_text("\n".join(payload["all_seen_full_names"]) + "\n", encoding="utf-8")

    print("已匯出訓練／已見人名清單：")
    for k, v in payload["meta"]["counts"].items():
        print(f"  - {k}: {v}")
    print(f"檔案位置：\n  - {out_json}\n  - {out_txt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
