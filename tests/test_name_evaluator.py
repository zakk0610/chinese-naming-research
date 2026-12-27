#!/usr/bin/env python3
"""驗證綜合姓名評測、康熙五格、命局聯動淘汰、父母避諱與創作好／壞名防撞。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / ".agents" / "skills" / "chinese-naming" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import name_evaluator as ne  # noqa: E402


class TestNameEvaluator(unittest.TestCase):
    def test_kangxi_special_radicals_and_wuge(self) -> None:
        """驗證特殊部首康熙筆畫與單姓雙名五格計算。"""
        data = ne.load_data()
        kx = data["kangxi"]
        # 必檢特殊部首康熙筆畫
        expected = {
            "陳": 16,  # 阜左 8 + 東 8
            "林": 8,
            "澤": 17,  # 水 4 + 睪 13
            "清": 12,  # 水 4 + 青 8
            "遠": 17,  # 辵 7 + 袁 10
            "若": 11,  # 艸 6 + 右 5
            "鄭": 19,  # 奠 12 + 邑右 7
            "珍": 10,  # 玉 5 + 㐱 5
        }
        for ch, strokes in expected.items():
            info = ne.lookup_char(ch, kx)
            self.assertIsNotNone(info, f"字典應收錄「{ch}」")
            self.assertEqual(info["kx"], strokes, f"「{ch}」康熙筆畫應為 {strokes}，實為 {info['kx']}")

        res = ne.evaluate_name("陳", "清遠", mode="real", include_wuge=True)
        grids = res["wuge"]["grids"]
        # 陳 16, 清 12, 遠 17 -> 天 17, 人 28, 地 29, 外 18, 總 45
        self.assertEqual(grids["天格"]["number"], 17)
        self.assertEqual(grids["人格"]["number"], 28)
        self.assertEqual(grids["地格"]["number"], 29)
        self.assertEqual(grids["外格"]["number"], 18)
        self.assertEqual(grids["總格"]["number"], 45)

    def test_linkage_hard_reject_and_parent_taboo(self) -> None:
        """驗證命中必避地支與犯父母家諱時正確觸發淘汰警訊。"""
        res = ne.evaluate_name(
            "陳", "明宸",
            mode="real",
            favorable=["火", "土"],
            unfavorable=["水", "木"],
            avoid_branches=["辰"],
            parents="陳志明,林雅婷",
        )
        self.assertTrue(res["bazi_and_linkage"]["hard_reject_by_linkage"])
        self.assertGreater(len(res["family_and_taboo"]["taboo_hits"]), 0)
        self.assertIn("淘汰", res["summary"]["verdict"])

    def test_fiction_good_vs_bad_and_cast_collision(self) -> None:
        """驗證小說創作模式之反派煞氣、偽君子反差、群體防撞與四句口語壓測。"""
        bad_res = ne.evaluate_name(
            "謝", "孤煞",
            mode="fiction",
            alignment="bad",
            cast_names=["沈孤雲", "顧清安"],
        )
        self.assertEqual(bad_res["mode"], "fiction")
        self.assertGreaterEqual(bad_res["fiction_evaluation"]["dramatic_fit_score"], 70)
        # 應偵測到與「沈孤雲」撞「孤」字
        self.assertTrue(any("孤" in c for c in bad_res["phonetics_and_form"]["cast_collisions"]))
        self.assertEqual(len(bad_res["phonetics_and_form"]["mouth_pressure_tests"]), 4)

        ironic_res = ne.evaluate_name("岳", "仁謙", mode="fiction", alignment="ironic")
        self.assertGreaterEqual(ironic_res["fiction_evaluation"]["dramatic_fit_score"], 85)

    def test_surname_homophone_and_cliche_detection(self) -> None:
        """驗證姓氏諧音雷區與爆款高重名偵測。"""
        trap = ne.evaluate_name("杜", "子騰", mode="real")
        self.assertTrue(len(trap["phonetics_and_form"]["homophone_alerts"]) > 0)

        cliche = ne.evaluate_name("林", "梓涵", mode="real")
        self.assertTrue(len(cliche["cliche_alerts"]) > 0)


if __name__ == "__main__":
    unittest.main()
