#!/usr/bin/env python3
"""驗證中華 3,000 年 2,000 位歷史人物資料庫完整性與檢索工具。"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_JSON = ROOT / "data" / "historical_figures_2000.json"
SKILL_DATA_JSON = ROOT / ".agents" / "skills" / "chinese-naming" / "data" / "historical_figures_2000.json"
QUERY_SCRIPT = ROOT / ".agents" / "skills" / "chinese-naming" / "scripts" / "history_query.py"


class TestDatasetAndQuery(unittest.TestCase):
    def test_dataset_count_uniqueness_and_distribution(self) -> None:
        self.assertTrue(DATA_JSON.exists(), "合併後的 2,000 人資料檔必須存在")
        self.assertTrue(SKILL_DATA_JSON.exists(), "Skill 內嵌資料檔副本必須存在")
        records = json.loads(DATA_JSON.read_text(encoding="utf-8"))
        self.assertEqual(len(records), 2000)

        names = [r["name"] for r in records]
        self.assertEqual(len(set(names)), 2000, "2,000 位人物不可重複")

        females = sum(1 for r in records if r["gender"] == "F")
        self.assertGreaterEqual(females, 250, f"女性人數應達 250 以上，實為 {females}")

        dyn_counts = Counter(r["dynasty"] for r in records)
        self.assertEqual(len(dyn_counts), 8)
        for dyn, cnt in dyn_counts.items():
            self.assertGreaterEqual(cnt, 200, f"朝代 {dyn} 筆數應 >= 200，實為 {cnt}")

    def test_history_query_cli(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(QUERY_SCRIPT), "--dynasty", "宋遼金元", "--limit", "5", "--json", "--stats"],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["total_matched"], 300)
        self.assertEqual(len(payload["results"]), 5)
        self.assertIn("stats", payload)

    def test_history_query_chinese_aliases(self) -> None:
        """驗證 --dynasty 與 --gender 支援常見中文口語別名。"""
        proc = subprocess.run(
            [sys.executable, str(QUERY_SCRIPT), "--dynasty", "明代", "--gender", "女", "--limit", "5", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertGreater(payload["total_matched"], 0)
        for item in payload["results"]:
            self.assertEqual(item["dynasty"], "明")
            self.assertEqual(item["gender"], "F")

    def test_history_query_era_strictly_matches_era_detail(self) -> None:
        """驗證 --era 僅比對 era_detail，不誤因 explanation 提及他朝而撈出跨朝人物。"""
        proc = subprocess.run(
            [sys.executable, str(QUERY_SCRIPT), "--dynasty", "宋遼金元", "--era", "宋", "--gender", "F", "--limit", "50", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertGreater(payload["total_matched"], 0)
        for item in payload["results"]:
            self.assertIn("宋", item.get("era_detail") or "")


if __name__ == "__main__":
    unittest.main()
