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

    def test_oov_placeholder_and_wuge_incomplete(self) -> None:
        """驗證遇字典未收錄字時，拼音與平仄以 ? 佔位且 --wuge 明確標示未完整計分。"""
        res = ne.evaluate_name("陳", "𠀀遠", mode="real", include_wuge=True)
        self.assertIn("?", res["phonetics_and_form"]["pinyin"])
        self.assertEqual(len(res["phonetics_and_form"]["pingze"]), 3)
        self.assertIn("?", res["phonetics_and_form"]["pingze"])
        self.assertFalse(res["wuge"]["available"])
        self.assertTrue(res["summary"]["wuge_incomplete"])
        self.assertIn("不含五格", res["summary"]["verdict"])

    def test_ironic_penalizes_explicit_bad_chars_and_ai_cliche(self) -> None:
        """驗證偽君子反諷模式會對顯性煞字扣分，且創作模式能偵測常見 AI 套路名。"""
        explicit_bad = ne.evaluate_name("羅", "血煞", mode="fiction", alignment="ironic")
        self.assertLess(explicit_bad["fiction_evaluation"]["dramatic_fit_score"], 70)
        self.assertTrue(any("反差扣分" in n for n in explicit_bad["fiction_evaluation"]["notes"]))

        ai_cliche = ne.evaluate_name("蘇", "墨淵", mode="fiction", alignment="good")
        self.assertTrue(len(ai_cliche["cliche_alerts"]) > 0)

    def test_expanded_surname_and_trendy_detection(self) -> None:
        """驗證擴充之台灣姓氏諧音（林/柯）與 2020s 爆款單字組合偵測。"""
        lin_trap = ne.evaluate_name("林", "北安", mode="real")
        self.assertTrue(len(lin_trap["phonetics_and_form"]["homophone_alerts"]) > 0)

        ke_trap = ne.evaluate_name("柯", "以安", mode="real")
        self.assertTrue(len(ke_trap["phonetics_and_form"]["homophone_alerts"]) > 0)

        trendy_pair = ne.evaluate_name("江", "沐宸", mode="real")
        self.assertTrue(len(trendy_pair["cliche_alerts"]) > 0)

    def test_unihan_expanded_lexicon_coverage_and_aliases(self) -> None:
        """驗證擴充後之 13,000+ 正體字庫覆蓋率與簡轉繁別名映射。"""
        data = ne.load_data()
        kx = data["kangxi"]
        self.assertGreaterEqual(len(kx["chars"]), 13000)
        for ch, expected_rad in (("瀲", "水"), ("顓", "頁"), ("頊", "頁"), ("韞", "韋"), ("纘", "糸")):
            info = ne.lookup_char(ch, kx)
            self.assertIsNotNone(info, f"應收錄正體字「{ch}」")
            self.assertEqual(info["rad"], expected_rad)
        # 簡體別名自動對應正體
        simp = ne.lookup_char("泽", kx)
        self.assertIsNotNone(simp)
        self.assertEqual(simp["resolved"], "澤")

    def test_radical_level_branch_linkage_and_compound_surname_split(self) -> None:
        """驗證康熙強部首雙層地支聯動比對與複姓拆分（不誤把複姓第二字當名）。"""
        # 釀(酉部)命中忌酉、駝(馬部)命中忌午
        res_you = ne.evaluate_name("趙", "釀清", mode="real", avoid_branches=["酉"])
        self.assertTrue(res_you["bazi_and_linkage"]["hard_reject_by_linkage"])
        res_wu = ne.evaluate_name("趙", "駝山", mode="real", avoid_branches=["午"])
        self.assertTrue(res_wu["bazi_and_linkage"]["hard_reject_by_linkage"])

        # 父母為複姓「歐陽志遠」，候選名含「陽」不應誤觸父母名「志遠」家諱
        res_compound = ne.evaluate_name("歐陽", "陽明", mode="real", parents="歐陽志遠,林淑芳")
        self.assertTrue(res_compound["family_and_taboo"]["passed"])

        # 同拼異調（書 shu1 vs 淑 shu2）僅列軟提醒，不誤判硬家諱
        res_soft = ne.evaluate_name("周", "書安", mode="real", parents="周建華,陳淑芬")
        self.assertTrue(res_soft["family_and_taboo"]["passed"])
        self.assertTrue(len(res_soft["family_and_taboo"]["soft_phonetic_notes"]) > 0)

    def test_gender_profile_spectrum_wuge_note_and_mouth_tests(self) -> None:
        """驗證男／女／中性性別氣質光譜、五格現代性別觀與嘴邊四句稱謂調整。"""
        # 1. 顯性陽剛名（男）
        res_m = ne.evaluate_name("趙", "剛威", mode="real", gender="男")
        self.assertEqual(res_m["gender"], "男")
        self.assertGreaterEqual(res_m["gender_profile"]["spectrum_score"], 30)
        self.assertTrue(any("先生" in line for line in res_m["phonetics_and_form"]["mouth_pressure_tests"]))

        # 2. 顯性陰柔名（女）
        res_f = ne.evaluate_name("林", "婉婷", mode="real", gender="女")
        self.assertEqual(res_f["gender"], "女")
        self.assertLessEqual(res_f["gender_profile"]["spectrum_score"], -30)
        self.assertTrue(any("小姐" in line for line in res_f["phonetics_and_form"]["mouth_pressure_tests"]))

        # 3. 中性雅名（中性）
        res_n = ne.evaluate_name("周", "書禾", mode="real", gender="中性")
        self.assertEqual(res_n["gender"], "中性")
        self.assertGreaterEqual(res_n["gender_profile"]["spectrum_score"], -15)
        self.assertLessEqual(res_n["gender_profile"]["spectrum_score"], 15)
        self.assertEqual(res_n["gender_profile"]["fit_status"], "契合")

        # 4. 五格 29 數帶 gender_note（陳清遠地格 29）應以現代性別觀輸出
        res_wg = ne.evaluate_name("陳", "清遠", mode="real", gender="女", include_wuge=True)
        self.assertTrue(
            any("五格現代性別觀" in n and "29" in n for n in res_wg["gender_profile"]["metaphysics_notes"])
        )

        # 5. 天格凶但四主格全吉應標「四主格全吉」，三金比和應標「偏剛硬」
        res_lsh = ne.evaluate_name("林", "書禾", mode="real", gender="女", include_wuge=True)
        self.assertEqual(res_lsh["wuge"]["status_tag"], "四主格全吉")
        res_cqc = ne.evaluate_name("陳", "清澄", mode="real", include_wuge=True)
        self.assertIn("偏剛硬", res_cqc["wuge"]["sancai"]["pattern"])


if __name__ == "__main__":
    unittest.main()
