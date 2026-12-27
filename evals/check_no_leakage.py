#!/usr/bin/env python3
"""驗證 Holdout 盲測集與訓練／已見人名清單之間零資料洩漏（No Leakage Check）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
SEEN_PATH = EVALS_DIR / "training_and_seen_names.json"
HOLDOUT_PATH = EVALS_DIR / "holdout_eval_cases.json"


def main() -> int:
    seen = json.loads(SEEN_PATH.read_text(encoding="utf-8"))
    holdout = json.loads(HOLDOUT_PATH.read_text(encoding="utf-8"))

    seen_full = set(seen["all_seen_full_names"])
    seen_dates = set(seen["buckets"]["dev_and_unit_test_dates"])

    leaks: list[str] = []
    for case in holdout["cases"]:
        cid = case["id"]
        # 檢查日期是否與開發測試日期重疊
        tdate = case.get("test_date")
        if tdate and tdate in seen_dates:
            leaks.append(f"{cid}: test_date {tdate} 與開發測試日期重複")

        # 檢查父母名、候選名是否已出現在訓練／已見全名清單中
        for field in ("test_parents", "candidate_names_to_eval"):
            for name in case.get(field, []):
                if name in seen_full:
                    leaks.append(f"{cid}: {field} 中的「{name}」已出現在 training_and_seen_names.json")

        # 檢查既有角色（允許引用真實歷史背景 NPC 如荀彧，但原創角色不可與開發測試名重疊）
        for cname in case.get("cast_existing", []):
            if cname in set(seen["buckets"]["dev_and_unit_test_names"]):
                leaks.append(f"{cid}: cast_existing 中的「{cname}」與開發測試名重複")

    if leaks:
        print("偵測到資料洩漏（Data Leakage）：")
        for lk in leaks:
            print("  -", lk)
        return 1

    print(f"零洩漏檢查通過！共 {len(holdout['cases'])} 組 Holdout 盲測題與已見測試姓名／日期完全獨立。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
