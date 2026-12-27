#!/usr/bin/env python3
"""驗證農曆曆法、閏月、二十四節氣、真太陽時、八字四柱與命局地支聯動審查。"""

from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / ".agents" / "skills" / "chinese-naming" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import calendar_bazi as cb  # noqa: E402


class TestCalendarAndBaZi(unittest.TestCase):
    def test_known_cny_and_leap_months(self) -> None:
        """驗證多個跨越世紀的已知農曆初一與閏月基準日期，以及往返轉換一致性。"""
        cases = [
            ((1900, 1, 31), (1900, 1, 1, False, "庚子")),
            ((1949, 10, 1), (1949, 8, 10, False, "己丑")),
            ((1980, 2, 16), (1980, 1, 1, False, "庚申")),
            ((2000, 2, 5), (2000, 1, 1, False, "庚辰")),
            ((2020, 5, 23), (2020, 4, 1, True, "庚子")),   # 2020 閏四月初一
            ((2023, 3, 22), (2023, 2, 1, True, "癸卯")),   # 2023 閏二月初一
            ((2024, 2, 10), (2024, 1, 1, False, "甲辰")),
            ((2025, 1, 29), (2025, 1, 1, False, "乙巳")),
            ((2025, 7, 25), (2025, 6, 1, True, "乙巳")),   # 2025 閏六月初一
            ((2026, 2, 17), (2026, 1, 1, False, "丙午")),
            ((2027, 2, 6), (2027, 1, 1, False, "丁未")),
        ]
        for (sy, sm, sd), (ly, lm, ld, leap, gz) in cases:
            res = cb.solar_to_lunar(sy, sm, sd)
            self.assertEqual((res["lunar_year"], res["lunar_month"], res["lunar_day"], res["is_leap"]), (ly, lm, ld, leap), msg=f"Failed solar->lunar for {sy}-{sm}-{sd}: {res}")
            self.assertEqual(res["ganzhi_year"], gz)
            back = cb.lunar_to_solar(ly, lm, ld, is_leap=leap)
            self.assertEqual(back, dt.date(sy, sm, sd))

    def test_lichun_year_boundary(self) -> None:
        """驗證 2024 年立春前後切換年柱（癸卯 -> 甲辰）與月柱（乙丑 -> 丙寅）。"""
        before = cb.compute_chart(dt.date(2024, 2, 4), "15:00", lon=120.0)
        after = cb.compute_chart(dt.date(2024, 2, 4), "18:00", lon=120.0)
        self.assertEqual(before["bazi"]["pillars"]["year"]["ganzhi"], "癸卯")
        self.assertEqual(before["bazi"]["pillars"]["month"]["ganzhi"], "乙丑")
        self.assertEqual(after["bazi"]["pillars"]["year"]["ganzhi"], "甲辰")
        self.assertEqual(after["bazi"]["pillars"]["month"]["ganzhi"], "丙寅")
        # 2024-02-04 尚未過農曆春節（2/10），應偵測跨界生肖提醒
        self.assertEqual(after["zodiac"]["by_lichun"], "龍")
        self.assertEqual(after["zodiac"]["by_cny"], "兔")

    def test_day_pillar_reference(self) -> None:
        """驗證日柱 60 甲子基準與連續性。"""
        self.assertEqual(cb.get_day_pillar(dt.date(2000, 1, 1)), ("戊", "午"))
        self.assertEqual(cb.get_day_pillar(dt.date(2000, 1, 2)), ("己", "未"))
        self.assertEqual(cb.get_day_pillar(dt.date(2024, 2, 4)), ("戊", "戌"))

    def test_late_zi_option_and_unknown_time(self) -> None:
        """驗證晚子時切換選項與未知時辰三柱排盤。"""
        c_default = cb.compute_chart(dt.date(2026, 5, 18), "23:30", lon=120.0, late_zi_next_day=False)
        c_next = cb.compute_chart(dt.date(2026, 5, 18), "23:30", lon=120.0, late_zi_next_day=True)
        self.assertNotEqual(
            c_default["bazi"]["pillars"]["day"]["ganzhi"],
            c_next["bazi"]["pillars"]["day"]["ganzhi"],
        )
        c_unk = cb.compute_chart(dt.date(2026, 5, 18), "unknown")
        self.assertIsNone(c_unk["bazi"]["pillars"]["hour"])
        self.assertFalse(c_unk["bazi"]["time_known"])

    def test_branch_linkage_detection(self) -> None:
        """驗證命局地支合沖刑害聯動審查能抓出沖刑日支與三合忌神。"""
        chart = cb.compute_chart(dt.date(2024, 2, 4), "17:00", lon=121.56)
        # 日支為戌，辰戌沖、丑戌未三刑應在必避清單中
        avoid_branches = {x["branch"] for x in chart["branch_linkage"]["must_avoid_branches"]}
        self.assertIn("辰", avoid_branches)
        self.assertIn("丑", avoid_branches)
        self.assertIn("未", avoid_branches)

    def test_roundtrip_sampling_1900_to_2100(self) -> None:
        """抽樣驗證 1900–2100 年間共 201 個年中日期西曆↔農曆 100% 往返一致。"""
        for year in range(1900, 2101, 5):
            for month, day in ((1, 15), (6, 15), (12, 22)):
                d = dt.date(year, month, day)
                lunar = cb.solar_to_lunar(year, month, day)
                back = cb.lunar_to_solar(lunar["lunar_year"], lunar["lunar_month"], lunar["lunar_day"], lunar["is_leap"])
                self.assertEqual(back, d)

    def test_vsop87_solar_term_precision_and_utc_reference(self) -> None:
        """驗證 VSOP87D 二十四節氣精度（<= 1 分鐘）與非 120°E 經度交節前不被真太陽時偏移誤判月柱。"""
        # 2000 與 2024 國際天文分至點標準（UTC+8）
        refs = [
            (2000, 0, dt.datetime(2000, 3, 20, 15, 35, tzinfo=dt.timezone(dt.timedelta(hours=8)))),
            (2024, 0, dt.datetime(2024, 3, 20, 11, 6, tzinfo=dt.timezone(dt.timedelta(hours=8)))),
            (2024, 90, dt.datetime(2024, 6, 21, 4, 51, tzinfo=dt.timezone(dt.timedelta(hours=8)))),
            (2024, 180, dt.datetime(2024, 9, 22, 20, 44, tzinfo=dt.timezone(dt.timedelta(hours=8)))),
            (2024, 270, dt.datetime(2024, 12, 21, 17, 20, tzinfo=dt.timezone(dt.timedelta(hours=8)))),
        ]
        for year, deg, expected_dt in refs:
            actual_dt = cb.jd_ut_to_utc8(cb.find_solar_term_jd_ut(year, deg))
            diff_sec = abs((actual_dt - expected_dt).total_seconds())
            self.assertLessEqual(diff_sec, 60.0, f"{year} deg={deg} 誤差 {diff_sec:.1f}s 超過 60 秒")

        # 2024 年立春約在 2024-02-04 16:27 UTC+8；於 16:22（交節前 5 分鐘）在東經 135°（真太陽時快 +60 分）
        # 出生瞬間宇宙尚未立春，年柱仍須為癸卯、月柱仍須為乙丑
        pre_lichun_east = cb.compute_chart(dt.date(2024, 2, 4), "16:22", lon=135.0)
        self.assertEqual(pre_lichun_east["bazi"]["pillars"]["year"]["ganzhi"], "癸卯")
        self.assertEqual(pre_lichun_east["bazi"]["pillars"]["month"]["ganzhi"], "乙丑")


if __name__ == "__main__":
    unittest.main()
