#!/usr/bin/env python3
"""中華 3,000 年 2,000 位真實歷史人物命名哲學資料庫檢索器（純 Python）。"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_PATH = SCRIPT_DIR.parent / "data" / "historical_figures_2000.json"


DYNASTY_ALIASES = {
    "先秦": "先秦", "春秋": "先秦", "戰國": "先秦", "春秋戰國": "先秦", "周": "先秦", "周代": "先秦",
    "秦漢": "秦漢", "秦": "秦漢", "秦代": "秦漢", "漢": "秦漢", "漢代": "秦漢", "西漢": "秦漢", "東漢": "秦漢",
    "魏晉南北朝": "魏晉南北朝", "魏晉": "魏晉南北朝", "南北朝": "魏晉南北朝", "三國": "魏晉南北朝", "六朝": "魏晉南北朝",
    "隋唐五代": "隋唐五代", "隋": "隋唐五代", "隋唐": "隋唐五代", "唐": "隋唐五代", "唐代": "隋唐五代", "五代": "隋唐五代",
    "宋遼金元": "宋遼金元", "宋": "宋遼金元", "宋代": "宋遼金元", "北宋": "宋遼金元", "南宋": "宋遼金元", "遼": "宋遼金元", "金": "宋遼金元", "元": "宋遼金元", "元代": "宋遼金元",
    "明": "明", "明代": "明", "明朝": "明",
    "清": "清", "清代": "清", "清朝": "清",
    "近現代": "近現代", "民國": "近現代", "現代": "近現代", "當代": "近現代",
}
GENDER_ALIASES = {"M": "M", "m": "M", "男": "M", "男性": "M", "F": "F", "f": "F", "女": "F", "女性": "F"}


def main() -> int:
    parser = argparse.ArgumentParser(description="檢索中華 3,000 年 2,000 位歷史人物命名資料庫")
    parser.add_argument("--dynasty", help="篩選朝代（先秦/秦漢/魏晉南北朝/隋唐五代/宋遼金元/明/清/近現代；支援口語別名如 唐代、明代）")
    parser.add_argument("--era", help="細分時期關鍵字（如 南宋、盛唐、三國、台灣）")
    parser.add_argument("--philosophy", help="主命名哲學（如 儒家德行、志向抱負、典籍引據）")
    parser.add_argument("--classic", help="典籍出處關鍵字（如 詩經、楚辭、論語、周易、莊子）")
    parser.add_argument("--relation", help="名與字關係（同義互訓/反義相對/連類延展/因果對應/典故拆分/排行字輩）")
    parser.add_argument("--gender", help="性別篩選（M/F 或 男/女）")
    parser.add_argument("--domain", help="領域篩選（如 文學藝術、政治軍事、思想哲學、科學技術）")
    parser.add_argument("--keyword", help="全文關鍵字（搜尋姓名、字、號、標籤、解析）")
    parser.add_argument("--name-length", type=int, help="名長度篩選（1=單名, 2=雙名）")
    parser.add_argument("--limit", type=int, default=15, help="最多顯示筆數（預設 15）")
    parser.add_argument("--stats", action="store_true", help="顯示符合條件之子集合統計摘要")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式輸出")
    args = parser.parse_args()

    norm_dynasty = DYNASTY_ALIASES.get(args.dynasty, args.dynasty) if args.dynasty else None
    norm_gender = GENDER_ALIASES.get(args.gender) if args.gender else None
    if args.gender and not norm_gender:
        print(f"錯誤：不支援的性別值「{args.gender}」，請使用 M/F 或 男/女。", file=sys.stderr)
        return 2

    if not DATA_PATH.exists():
        print(f"錯誤：找不到資料庫 {DATA_PATH}", file=sys.stderr)
        return 1

    records = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    matched = []
    for r in records:
        if norm_dynasty and r["dynasty"] != norm_dynasty:
            continue
        if args.era and args.era not in (r.get("era_detail") or ""):
            continue
        if args.philosophy and args.philosophy not in r["philosophy_primary"]:
            continue
        if args.classic and args.classic not in (r.get("source_classic") or ""):
            continue
        if args.relation and args.relation != r.get("name_courtesy_relation"):
            continue
        if norm_gender and r["gender"] != norm_gender:
            continue
        if args.domain and args.domain not in r["domain"]:
            continue
        if args.name_length and r["name_length"] != args.name_length:
            continue
        if args.keyword:
            blob = " ".join(
                [
                    r["name"],
                    r.get("courtesy_name") or "",
                    r.get("art_name") or "",
                    r.get("source_classic") or "",
                    r.get("explanation") or "",
                    " ".join(r.get("philosophy_tags", [])),
                    " ".join(r.get("cultural_features", [])),
                ]
            )
            if args.keyword not in blob:
                continue
        matched.append(r)

    if args.json:
        out = {
            "total_matched": len(matched),
            "results": matched[: args.limit],
        }
        if args.stats:
            out["stats"] = {
                "dynasties": dict(Counter(r["dynasty"] for r in matched)),
                "philosophies": dict(Counter(r["philosophy_primary"] for r in matched)),
                "single_name_pct": round(sum(1 for r in matched if r["name_length"] == 1) / len(matched) * 100, 1) if matched else 0,
            }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    print(f"符合條件共 {len(matched)} 位歷史人物（顯示前 {min(len(matched), args.limit)} 筆）：\n")
    if args.stats and matched:
        single = sum(1 for r in matched if r["name_length"] == 1)
        fem = sum(1 for r in matched if r["gender"] == "F")
        top_p = Counter(r["philosophy_primary"] for r in matched).most_common(5)
        print(f"- 單名占比：{single}/{len(matched)} ({single/len(matched)*100:.1f}%)｜女性：{fem} 人")
        print("- 前五大命名哲學：" + "、".join(f"{k}({v})" for k, v in top_p))
        print()

    for r in matched[: args.limit]:
        zi = f"，字{r['courtesy_name']}" if r.get("courtesy_name") else ""
        hao = f"，號{r['art_name']}" if r.get("art_name") else ""
        src = f"｜典出：{r['source_classic']}" if r.get("source_classic") and r["source_classic"] != "無明確單一典出" else ""
        print(f"- **{r['name']}**（{r['era_detail']}｜{r['domain']}）{zi}{hao}")
        print(f"  - 哲學：{r['philosophy_primary']}｜名與字：{r['name_courtesy_relation']}{src}")
        print(f"  - 解析：{r['explanation']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
