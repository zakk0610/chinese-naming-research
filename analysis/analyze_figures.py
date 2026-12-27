#!/usr/bin/env python3
"""對中華 3,000 年 2,000 位歷史人物命名資料集進行量化統計分析。"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_JSON = ROOT / "data" / "historical_figures_2000.json"
STATS_JSON = ROOT / "data" / "stats_summary.json"

DYNASTY_ORDER = [
    "先秦",
    "秦漢",
    "魏晉南北朝",
    "隋唐五代",
    "宋遼金元",
    "明",
    "清",
    "近現代",
]


def pct(n: int, total: int) -> float:
    return round((n / total) * 100, 2) if total else 0.0


def analyze(records: list[dict]) -> dict:
    total = len(records)
    by_dynasty = defaultdict(list)
    for r in records:
        by_dynasty[r["dynasty"]].append(r)

    # 1. 總覽與性別
    gender_counts = Counter(r["gender"] for r in records)
    domain_counts = Counter(r["domain"] for r in records)
    name_len_counts = Counter(r["name_length"] for r in records)

    # 2. 各朝代單名 vs 雙名演變
    dynasty_overview = []
    for d in DYNASTY_ORDER:
        items = by_dynasty.get(d, [])
        n = len(items)
        single = sum(1 for x in items if x["name_length"] == 1)
        double = sum(1 for x in items if x["name_length"] == 2)
        other = n - single - double
        female = sum(1 for x in items if x["gender"] == "F")
        has_courtesy = sum(1 for x in items if x.get("courtesy_name"))
        has_art = sum(1 for x in items if x.get("art_name"))
        zhi_ending = sum(1 for x in items if x["given_name"].endswith("之"))
        top_phil = Counter(x["philosophy_primary"] for x in items).most_common(3)
        dynasty_overview.append(
            {
                "dynasty": d,
                "count": n,
                "single_name_count": single,
                "single_name_pct": pct(single, n),
                "double_name_count": double,
                "double_name_pct": pct(double, n),
                "other_len_count": other,
                "female_count": female,
                "female_pct": pct(female, n),
                "has_courtesy_pct": pct(has_courtesy, n),
                "has_art_name_pct": pct(has_art, n),
                "zhi_ending_count": zhi_ending,
                "top_philosophies": [{"name": k, "count": v, "pct": pct(v, n)} for k, v in top_phil],
            }
        )

    # 3. 十大命名哲學分布與朝代矩陣
    phil_counts = Counter(r["philosophy_primary"] for r in records)
    phil_overall = [
        {"philosophy": k, "count": v, "pct": pct(v, total)}
        for k, v in phil_counts.most_common()
    ]
    phil_by_dynasty = {}
    for d in DYNASTY_ORDER:
        items = by_dynasty.get(d, [])
        c = Counter(x["philosophy_primary"] for x in items)
        phil_by_dynasty[d] = {k: {"count": v, "pct": pct(v, len(items))} for k, v in c.most_common()}

    # 4. 名與字關係分布（排除無字與含無字雙視角）
    rel_counts = Counter(r["name_courtesy_relation"] for r in records)
    with_courtesy = [r for r in records if r.get("courtesy_name")]
    rel_with_courtesy = Counter(r["name_courtesy_relation"] for r in with_courtesy)

    # 5. 典籍出處排行
    classic_counts = Counter(r["source_classic"] for r in records if r.get("source_classic"))
    classic_ranked = [
        {"classic": k, "count": v, "pct": pct(v, total)}
        for k, v in classic_counts.most_common(25)
    ]

    # 6. 文化特徵標籤排行
    feature_counts = Counter()
    tag_counts = Counter()
    for r in records:
        for f in r.get("cultural_features", []):
            feature_counts[f] += 1
        for t in r.get("philosophy_tags", []):
            tag_counts[t] += 1

    # 7. 高頻用字統計（全體、男性、女性、字、姓氏）
    given_chars_all = Counter()
    given_chars_m = Counter()
    given_chars_f = Counter()
    courtesy_chars = Counter()
    surname_counts = Counter()
    given_chars_by_dynasty: dict[str, list[dict]] = {}

    for r in records:
        surname_counts[r["surname"]] += 1
        for ch in r["given_name"].replace("·", ""):
            given_chars_all[ch] += 1
            if r["gender"] == "M":
                given_chars_m[ch] += 1
            else:
                given_chars_f[ch] += 1
        if r.get("courtesy_name"):
            for ch in r["courtesy_name"]:
                if ch not in "·、，（） ":
                    courtesy_chars[ch] += 1

    for d in DYNASTY_ORDER:
        c = Counter()
        for r in by_dynasty.get(d, []):
            for ch in r["given_name"].replace("·", ""):
                c[ch] += 1
        given_chars_by_dynasty[d] = [{"char": k, "count": v} for k, v in c.most_common(12)]

    # 8. 女性歷史人物專項統計
    females = [r for r in records if r["gender"] == "F"]
    f_total = len(females)
    female_stats = {
        "total": f_total,
        "pct_of_all": pct(f_total, total),
        "single_name_pct": pct(sum(1 for x in females if x["name_length"] == 1), f_total),
        "double_name_pct": pct(sum(1 for x in females if x["name_length"] == 2), f_total),
        "has_courtesy_pct": pct(sum(1 for x in females if x.get("courtesy_name")), f_total),
        "has_art_name_pct": pct(sum(1 for x in females if x.get("art_name")), f_total),
        "philosophies": [
            {"philosophy": k, "count": v, "pct": pct(v, f_total)}
            for k, v in Counter(x["philosophy_primary"] for x in females).most_common()
        ],
        "domains": [
            {"domain": k, "count": v, "pct": pct(v, f_total)}
            for k, v in Counter(x["domain"] for x in females).most_common()
        ],
        "top_chars": [{"char": k, "count": v} for k, v in given_chars_f.most_common(30)],
    }

    # 9. 五行偏旁用字簡單趨勢（金木水火土顯性部首字觀察）
    return {
        "total_figures": total,
        "gender_distribution": {k: {"count": v, "pct": pct(v, total)} for k, v in gender_counts.items()},
        "domain_distribution": [
            {"domain": k, "count": v, "pct": pct(v, total)} for k, v in domain_counts.most_common()
        ],
        "name_length_distribution": {
            str(k): {"count": v, "pct": pct(v, total)} for k, v in sorted(name_len_counts.items())
        },
        "dynasty_overview": dynasty_overview,
        "philosophy_overall": phil_overall,
        "philosophy_by_dynasty": phil_by_dynasty,
        "name_courtesy_relation_all": [
            {"relation": k, "count": v, "pct": pct(v, total)} for k, v in rel_counts.most_common()
        ],
        "name_courtesy_relation_with_courtesy": {
            "total_with_courtesy": len(with_courtesy),
            "pct_of_all": pct(len(with_courtesy), total),
            "breakdown": [
                {"relation": k, "count": v, "pct": pct(v, len(with_courtesy))}
                for k, v in rel_with_courtesy.most_common()
            ],
        },
        "source_classics_top25": classic_ranked,
        "cultural_features_top25": [
            {"feature": k, "count": v, "pct": pct(v, total)} for k, v in feature_counts.most_common(25)
        ],
        "philosophy_tags_top25": [
            {"tag": k, "count": v} for k, v in tag_counts.most_common(25)
        ],
        "top_surnames_25": [{"surname": k, "count": v} for k, v in surname_counts.most_common(25)],
        "top_given_chars_50": [{"char": k, "count": v} for k, v in given_chars_all.most_common(50)],
        "top_male_given_chars_30": [{"char": k, "count": v} for k, v in given_chars_m.most_common(30)],
        "top_female_given_chars_30": [{"char": k, "count": v} for k, v in given_chars_f.most_common(30)],
        "top_courtesy_chars_30": [{"char": k, "count": v} for k, v in courtesy_chars.most_common(30)],
        "top_given_chars_by_dynasty": given_chars_by_dynasty,
        "female_analysis": female_stats,
    }


def main() -> int:
    if not DATA_JSON.exists():
        print(f"找不到資料集：{DATA_JSON}，請先執行 validate_dataset.py --merge", file=sys.stderr)
        return 1
    records = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    summary = analyze(records)
    STATS_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"統計分析完成，已寫入：{STATS_JSON}")
    print(f"總人物數：{summary['total_figures']}（男 {summary['gender_distribution'].get('M', {}).get('count', 0)} / 女 {summary['gender_distribution'].get('F', {}).get('count', 0)}）")
    print("\n各朝代單名率：")
    for row in summary["dynasty_overview"]:
        print(f"  - {row['dynasty']:<6} | 人數 {row['count']:>3} | 單名 {row['single_name_pct']:>5.1f}% | 雙名 {row['double_name_pct']:>5.1f}% | 女性 {row['female_count']:>2} | 有字 {row['has_courtesy_pct']:>5.1f}%")
    print("\n前五大命名哲學：")
    for row in summary["philosophy_overall"][:5]:
        print(f"  - {row['philosophy']}: {row['count']} ({row['pct']}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
