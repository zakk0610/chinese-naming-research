#!/usr/bin/env python3
"""純 Python 零外部依賴之中華農曆、二十四節氣、真太陽時、八字四柱與命局聯動審查引擎。

演算法依據：
- 太陽視黃經：Jean Meeus, Astronomical Algorithms (Ch. 25)
- 月球視黃經：Jean Meeus, Astronomical Algorithms (Ch. 47 主項級數)
- 農曆編算：正統定氣定朔、冬至在十一月、無中氣置閏法則
- 八字排盤：立春換年、十二節換月、五虎遁、五鼠遁、藏干加權、扶抑與調候用神、地支合沖刑害聯動審查
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data"

STEMS = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
BRANCHES = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
ZODIACS = ["鼠", "牛", "虎", "兔", "龍", "蛇", "馬", "羊", "猴", "雞", "狗", "豬"]

STEM_ELEMENT = {
    "甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土",
    "己": "土", "庚": "金", "辛": "金", "壬": "水", "癸": "水",
}
STEM_YINYANG = {
    "甲": "陽", "乙": "陰", "丙": "陽", "丁": "陰", "戊": "陽",
    "己": "陰", "庚": "陽", "辛": "陰", "壬": "陽", "癸": "陰",
}
BRANCH_ELEMENT = {
    "子": "水", "丑": "土", "寅": "木", "卯": "木", "辰": "土", "巳": "火",
    "午": "火", "未": "土", "申": "金", "酉": "金", "戌": "土", "亥": "水",
}

# 地支藏干與權重比例（主氣、中氣、餘氣總和 = 1.0）
HIDDEN_STEMS: dict[str, list[tuple[str, float]]] = {
    "子": [("癸", 1.0)],
    "丑": [("己", 0.6), ("癸", 0.25), ("辛", 0.15)],
    "寅": [("甲", 0.6), ("丙", 0.25), ("戊", 0.15)],
    "卯": [("乙", 1.0)],
    "辰": [("戊", 0.6), ("乙", 0.25), ("癸", 0.15)],
    "巳": [("丙", 0.6), ("庚", 0.25), ("戊", 0.15)],
    "午": [("丁", 0.7), ("己", 0.3)],
    "未": [("己", 0.6), ("丁", 0.25), ("乙", 0.15)],
    "申": [("庚", 0.6), ("壬", 0.25), ("戊", 0.15)],
    "酉": [("辛", 1.0)],
    "戌": [("戊", 0.6), ("辛", 0.25), ("丁", 0.15)],
    "亥": [("壬", 0.7), ("甲", 0.3)],
}

ELEMENT_GENERATES = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
ELEMENT_GENERATED_BY = {v: k for k, v in ELEMENT_GENERATES.items()}
ELEMENT_CONTROLS = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
ELEMENT_CONTROLLED_BY = {v: k for k, v in ELEMENT_CONTROLS.items()}

NAYIN_TABLE = [
    "海中金", "爐中火", "大林木", "路旁土", "劍鋒金",
    "山頭火", "澗下水", "城頭土", "白蠟金", "楊柳木",
    "泉中水", "屋上土", "霹靂火", "松柏木", "長流水",
    "砂中金", "山下火", "平地木", "壁上土", "金箔金",
    "覆燈火", "天河水", "大驛土", "釵釧金", "桑柘木",
    "大溪水", "沙中土", "天上火", "石榴木", "大海水",
]

# 24 節氣：(黃經度數, 名稱, 是否為中氣)
SOLAR_TERMS_INFO = [
    (0, "春分", True), (15, "清明", False), (30, "穀雨", True), (45, "立夏", False),
    (60, "小滿", True), (75, "芒種", False), (90, "夏至", True), (105, "小暑", False),
    (120, "大暑", True), (135, "立秋", False), (150, "處暑", True), (165, "白露", False),
    (180, "秋分", True), (195, "寒露", False), (210, "霜降", True), (225, "立冬", False),
    (240, "小雪", True), (255, "大雪", False), (270, "冬至", True), (285, "小寒", False),
    (300, "大寒", True), (315, "立春", False), (330, "雨水", True), (345, "驚蟄", False),
]

# 十二節對應八字月支（依太陽黃經區間 [deg, deg+30)）
JIE_TO_MONTH_BRANCH = [
    (315, "寅", 1, "立春"), (345, "卯", 2, "驚蟄"), (15, "辰", 3, "清明"),
    (45, "巳", 4, "立夏"), (75, "午", 5, "芒種"), (105, "未", 6, "小暑"),
    (135, "申", 7, "立秋"), (165, "酉", 8, "白露"), (195, "戌", 9, "寒露"),
    (225, "亥", 10, "立冬"), (255, "子", 11, "大雪"), (285, "丑", 12, "小寒"),
]

LUNAR_MONTH_NAMES = ["正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "臘"]
LUNAR_DAY_NAMES = [
    "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
    "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
    "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十",
]

# Jean Meeus Ch. 47 Table 47.A 月球黃經前 40 個核心週期項：(D, M, Mp, F, coeff in 0.000001 deg)
MOON_LON_TERMS = [
    (0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027), (2, 0, 0, 0, 658314),
    (0, 0, 2, 0, 213618), (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332),
    (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066), (2, 0, 1, 0, 53322),
    (2, -1, 0, 0, 45758), (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
    (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327), (0, 0, 1, 2, -12528),
    (0, 0, 1, -2, 10980), (4, 0, -1, 0, 10675), (0, 0, 3, 0, 10034),
    (4, 0, -2, 0, 8548), (2, 1, -1, 0, -7888), (2, 1, 0, 0, -6766),
    (1, 0, -1, 0, -5163), (1, 1, 0, 0, 4987), (2, -1, 1, 0, 4036),
    (2, 0, 2, 0, 3994), (4, 0, 0, 0, 3861), (2, 0, -3, 0, 3665),
    (0, 1, -2, 0, -2689), (2, 0, -1, 2, -2602), (2, -1, -2, 0, 2390),
    (1, 0, 1, 0, -2348), (2, -2, 0, 0, 2236), (0, 1, 2, 0, -2120),
    (0, 2, 0, 0, -2069), (2, -2, -1, 0, 2048), (2, 0, 1, -2, -1773),
    (2, 0, 0, 2, -1595), (4, -1, -1, 0, 1215), (0, 0, 2, 2, -1110),
    (3, 0, -1, 0, -892), (2, 1, 1, 0, -810), (4, -1, -2, 0, 759),
    (0, 2, -1, 0, -713), (2, 2, -1, 0, -700), (2, 1, -2, 0, 691),
    (2, -1, 0, -2, 596), (4, 0, 1, 0, 549), (0, 0, 4, 0, 537),
    (4, -1, 0, 0, 520), (1, 0, -2, 0, -487),
]


def norm_deg(deg: float) -> float:
    return deg % 360.0


def angle_diff(a: float, b: float) -> float:
    """回傳 (a - b) 落在 (-180, 180] 的有號角度差。"""
    d = (a - b + 180.0) % 360.0 - 180.0
    return d


def delta_t_seconds(year: float) -> float:
    """Espenak & Meeus (2006) ΔT = TT - UT1 近似公式（秒）。"""
    if 1900 <= year < 1920:
        t = year - 1900
        return -2.79 + 1.494119 * t - 0.0598939 * t**2 + 0.0061966 * t**3 - 0.000197 * t**4
    if 1920 <= year < 1941:
        t = year - 1920
        return 21.20 + 0.84493 * t - 0.076100 * t**2 + 0.0020936 * t**3
    if 1941 <= year < 1961:
        t = year - 1950
        return 29.07 + 0.407 * t - t**2 / 233.0 + t**3 / 2547.0
    if 1961 <= year < 1986:
        t = year - 1975
        return 45.45 + 1.067 * t - t**2 / 260.0 - t**3 / 718.0
    if 1986 <= year < 2005:
        t = year - 2000
        return 63.86 + 0.3345 * t - 0.060374 * t**2 + 0.0017275 * t**3 + 0.000651814 * t**4 + 0.00002373599 * t**5
    if 2005 <= year < 2050:
        t = year - 2000
        return 62.92 + 0.32217 * t + 0.005589 * t**2
    if 2050 <= year <= 2150:
        u = (year - 1820) / 100.0
        return -20 + 32 * u**2 - 0.5628 * (2150 - year)
    u = (year - 1820) / 100.0
    return -20 + 32 * u**2


def gregorian_to_jd(year: int, month: int, day: int, hour_utc: float = 0.0) -> float:
    """西曆（格里曆）日期與 UTC 小時轉儒略日 JD。"""
    y, m = year, month
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + (a // 4)
    day_frac = day + hour_utc / 24.0
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + day_frac + b - 1524.5


def jd_to_gregorian_utc(jd: float) -> dt.datetime:
    """儒略日 JD 轉 UTC datetime（精確至秒）。"""
    z = int(jd + 0.5)
    f = (jd + 0.5) - z
    if z < 2299161:
        a = z
    else:
        alpha = int((z - 1867216.25) / 36524.25)
        a = z + 1 + alpha - alpha // 4
    b = a + 1524
    c = int((b - 122.1) / 365.25)
    d = int(365.25 * c)
    e = int((b - d) / 30.6001)
    day_float = b - d - int(30.6001 * e) + f
    day = int(day_float)
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    sec_total = round((day_float - day) * 86400.0)
    base = dt.datetime(year, month, day, tzinfo=dt.timezone.utc)
    return base + dt.timedelta(seconds=sec_total)


def jd_ut_to_jde(jd_ut: float) -> float:
    year = 2000.0 + (jd_ut - 2451545.0) / 365.25
    return jd_ut + delta_t_seconds(year) / 86400.0


def jde_to_jd_ut(jde: float) -> float:
    year = 2000.0 + (jde - 2451545.0) / 365.25
    return jde - delta_t_seconds(year) / 86400.0


def jd_ut_to_utc8(jd_ut: float) -> dt.datetime:
    return jd_to_gregorian_utc(jd_ut + 8.0 / 24.0).replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))


# VSOP87D 地球日心黃經週期項（Jean Meeus, Astronomical Algorithms, Appendix III；單位 1e-8 rad）
EARTH_L0_TERMS = [
    (175347046, 0.0, 0.0),
    (3341656, 4.6692568, 6283.07585),
    (34894, 4.6261, 12566.1517),
    (3497, 2.7441, 5753.3849),
    (3418, 2.8289, 3.5231),
    (3136, 3.6277, 77713.7715),
    (2676, 4.4181, 7860.4194),
    (2343, 6.1352, 3930.2097),
    (1324, 0.7425, 11506.7698),
    (1273, 2.0371, 529.691),
    (1199, 1.1096, 1577.3435),
    (990, 5.233, 5884.927),
    (902, 2.045, 26.298),
    (857, 3.508, 398.149),
    (780, 1.179, 5223.694),
    (753, 2.533, 5507.553),
    (505, 4.583, 18849.228),
    (492, 4.205, 775.523),
    (357, 2.92, 0.067),
    (317, 5.849, 11790.629),
    (284, 1.899, 796.298),
    (271, 0.315, 10977.079),
    (243, 0.345, 5486.778),
    (206, 4.806, 2544.314),
    (205, 1.869, 5573.143),
    (202, 2.458, 6069.777),
    (156, 0.833, 213.299),
    (132, 3.411, 2942.463),
    (126, 1.083, 20.775),
    (115, 0.645, 0.98),
]
EARTH_L1_TERMS = [
    (628331966747, 0.0, 0.0),
    (206059, 2.678235, 6283.07585),
    (4303, 2.6351, 12566.1517),
    (425, 1.59, 3.523),
    (119, 5.796, 26.298),
    (109, 2.966, 1577.344),
    (93, 2.59, 18849.23),
    (72, 1.14, 529.69),
    (68, 1.87, 398.15),
    (67, 4.41, 5507.55),
    (59, 2.89, 5223.69),
    (56, 2.17, 155.42),
    (45, 0.4, 796.3),
    (36, 0.47, 775.52),
    (29, 2.65, 7.11),
]
EARTH_L2_TERMS = [
    (52919, 0.0, 0.0),
    (8720, 1.0721, 6283.0758),
    (309, 0.867, 12566.152),
    (27, 0.05, 3.52),
    (16, 5.19, 26.3),
    (16, 3.68, 155.42),
]
EARTH_L3_TERMS = [
    (289, 5.844, 6283.076),
    (35, 0.0, 0.0),
    (17, 5.49, 12566.15),
]
EARTH_L4_TERMS = [(114, 3.142, 0.0), (8, 4.13, 6283.08)]
EARTH_L5_TERMS = [(1, 3.14, 0.0)]


def solar_apparent_longitude(jde: float) -> float:
    """VSOP87D 高精度太陽地心視黃經（度；Meeus Ch.25 & Appendix III，含 FK5、章動與光行差）。"""
    tau = (jde - 2451545.0) / 365250.0

    def _sum_terms(terms: list[tuple[int, float, float]]) -> float:
        return sum(a * math.cos(b + c * tau) for a, b, c in terms)

    l_rad = (
        _sum_terms(EARTH_L0_TERMS)
        + _sum_terms(EARTH_L1_TERMS) * tau
        + _sum_terms(EARTH_L2_TERMS) * (tau**2)
        + _sum_terms(EARTH_L3_TERMS) * (tau**3)
        + _sum_terms(EARTH_L4_TERMS) * (tau**4)
        + _sum_terms(EARTH_L5_TERMS) * (tau**5)
    ) / 1e8
    theta = norm_deg(math.degrees(l_rad) + 180.0)

    # FK5 系統修正（Meeus Ch.25）
    t = tau * 10.0
    d_theta = -0.09033 / 3600.0

    # IAU 1980 黃經章動主項（Meeus Ch.22）
    omega = math.radians(125.04452 - 1934.136261 * t)
    l_sun = math.radians(280.4665 + 36000.7698 * t)
    l_moon = math.radians(218.3165 + 481267.8813 * t)
    d_psi = (
        -17.20 * math.sin(omega)
        - 1.32 * math.sin(2.0 * l_sun)
        - 0.23 * math.sin(2.0 * l_moon)
        + 0.21 * math.sin(2.0 * omega)
    ) / 3600.0

    # 週年光行差（-20.4898" / R）
    m_rad = math.radians(357.52911 + 35999.05029 * t)
    earth_r = 1.00014 - 0.01671 * math.cos(m_rad) - 0.00014 * math.cos(2.0 * m_rad)
    aberr = (-20.4898 / earth_r) / 3600.0

    return norm_deg(theta + d_theta + d_psi + aberr)


def lunar_apparent_longitude(jde: float) -> float:
    """Jean Meeus Ch. 47 月球地心視黃經（度，包含章動）。"""
    t = (jde - 2451545.0) / 36525.0
    t2, t3, t4 = t * t, t**3, t**4
    lp = norm_deg(218.3164477 + 481267.88123421 * t - 0.0015786 * t2 + t3 / 538841.0 - t4 / 65194000.0)
    d = norm_deg(297.8501921 + 445267.1114034 * t - 0.0018819 * t2 + t3 / 545868.0 - t4 / 113065000.0)
    m = norm_deg(357.5291092 + 35999.0502909 * t - 0.0001536 * t2 + t3 / 24490000.0)
    mp = norm_deg(134.9633964 + 477198.8675055 * t + 0.0087414 * t2 + t3 / 69699.0 - t4 / 14712000.0)
    f = norm_deg(93.2720950 + 483202.0175233 * t - 0.0036539 * t2 - t3 / 3526000.0 + t4 / 863310000.0)
    a1 = math.radians(norm_deg(119.75 + 131.849 * t))
    a2 = math.radians(norm_deg(53.09 + 479264.290 * t))
    e = 1.0 - 0.002516 * t - 0.0000074 * t2

    sigma_l = 0.0
    for cd, cm, cmp, cf, coeff in MOON_LON_TERMS:
        arg = math.radians(cd * d + cm * m + cmp * mp + cf * f)
        term = coeff * math.sin(arg)
        if abs(cm) == 1:
            term *= e
        elif abs(cm) == 2:
            term *= e * e
        sigma_l += term

    sigma_l += 3958 * math.sin(a1) + 1962 * math.sin(math.radians(lp - f)) + 318 * math.sin(a2)
    # 黃經章動主項
    omega = math.radians(125.04452 - 1934.136261 * t)
    l_sun = math.radians(280.4665 + 36000.7698 * t)
    nut_lon = (-17.20 * math.sin(omega) - 1.32 * math.sin(2 * l_sun)) / 3600.0
    return norm_deg(lp + sigma_l / 1_000_000.0 + nut_lon)


@lru_cache(maxsize=512)
def find_solar_term_jd_ut(year: int, target_deg: int) -> float:
    """求西元 year 年太陽視黃經等於 target_deg（0..345）的精確 JD(UT)。"""
    # 先估計一年內大概日期：春分(0°)約 3/20，每 15° 約 15.22 天
    days_from_vernal = ((target_deg % 360) / 360.0) * 365.2422
    # 若 target_deg >= 285（小寒、大寒、立春、雨水、驚蟄）落在 1-3 月
    if target_deg >= 285:
        days_from_vernal -= 365.2422
    jd_est = gregorian_to_jd(year, 3, 20, 12.0) + days_from_vernal
    jde = jd_ut_to_jde(jd_est)
    for _ in range(10):
        lon = solar_apparent_longitude(jde)
        diff = angle_diff(lon, float(target_deg))
        jde -= diff / 0.985647  # 太陽平均日運動度/天
        if abs(diff) < 1e-6:
            break
    return jde_to_jd_ut(jde)


def find_new_moon_jd_ut(jd_approx: float) -> float:
    """從估計時間出發，牛頓法求日月視黃經差 = 0 的精確朔時刻 JD(UT)。"""
    jde = jd_ut_to_jde(jd_approx)
    for _ in range(12):
        diff = angle_diff(lunar_apparent_longitude(jde), solar_apparent_longitude(jde))
        # 日月相對角速度約 12.19075 度/天
        jde -= diff / 12.19075
        if abs(diff) < 1e-5:
            break
    return jde_to_jd_ut(jde)


def jd_ut_to_utc8_date(jd_ut: float) -> dt.date:
    return jd_ut_to_utc8(jd_ut).date()


@lru_cache(maxsize=256)
def build_sui_months(ws_year: int) -> list[dict[str, Any]]:
    """建立「ws_year 年冬至月（農曆十一月）」至「ws_year+1 年冬至月前」的完整朔望月序列。

    依正統定氣定朔與無中氣置閏法則：
    - 冬至必落於農曆十一月。
    - 若兩冬至所屬朔望月之間（含首不含尾）共 13 個月，則第一個不含中氣的朔望月為閏月。
    """
    ws1_jd = find_solar_term_jd_ut(ws_year, 270)
    ws2_jd = find_solar_term_jd_ut(ws_year + 1, 270)
    ws1_date = jd_ut_to_utc8_date(ws1_jd)
    ws2_date = jd_ut_to_utc8_date(ws2_jd)

    # 收集此區間附近所有中氣（UTC+8 日期）
    major_term_dates: set[dt.date] = set()
    for y in (ws_year, ws_year + 1):
        for deg, _, is_zhongqi in SOLAR_TERMS_INFO:
            if is_zhongqi:
                major_term_dates.add(jd_ut_to_utc8_date(find_solar_term_jd_ut(y, deg)))

    # 找第一個朔日 <= ws1_date 且緊鄰其前
    # 從 ws1_jd - 32 天開始找一系列朔日直到超過 ws2_date + 35 天
    nm_jd = find_new_moon_jd_ut(ws1_jd - 29.53)
    while jd_ut_to_utc8_date(nm_jd) > ws1_date:
        nm_jd = find_new_moon_jd_ut(nm_jd - 29.530588)

    new_moons: list[dt.date] = []
    cur = nm_jd
    while True:
        d = jd_ut_to_utc8_date(cur)
        if not new_moons or d > new_moons[-1]:
            new_moons.append(d)
        if d > ws2_date + dt.timedelta(days=35):
            break
        cur = find_new_moon_jd_ut(cur + 29.530588)

    # 定位包含 ws1_date 的月索引 i1，與包含 ws2_date 的月索引 i2
    i1 = max(i for i, d in enumerate(new_moons) if d <= ws1_date)
    i2 = max(i for i, d in enumerate(new_moons) if d <= ws2_date)

    num_months = i2 - i1  # 12（平歲）或 13（閏歲）
    leap_idx: int | None = None
    if num_months == 13:
        for idx in range(i1 + 1, i2):
            start_d = new_moons[idx]
            end_d = new_moons[idx + 1]
            has_zhongqi = any(start_d <= zq < end_d for zq in major_term_dates)
            if not has_zhongqi:
                leap_idx = idx
                break

    months: list[dict[str, Any]] = []
    # i1 對應農曆 ws_year 年十一月
    cur_year = ws_year
    cur_month = 11
    for idx in range(i1, i2):
        start_d = new_moons[idx]
        end_d = new_moons[idx + 1]
        length = (end_d - start_d).days
        if idx == leap_idx:
            # 閏前一個月
            prev = months[-1]
            months.append(
                {
                    "lunar_year": prev["lunar_year"],
                    "lunar_month": prev["lunar_month"],
                    "is_leap": True,
                    "start_date": start_d,
                    "end_date": end_d,
                    "days": length,
                }
            )
        else:
            months.append(
                {
                    "lunar_year": cur_year,
                    "lunar_month": cur_month,
                    "is_leap": False,
                    "start_date": start_d,
                    "end_date": end_d,
                    "days": length,
                }
            )
            cur_month += 1
            if cur_month > 12:
                cur_month = 1
                cur_year += 1

    return months


def solar_to_lunar(year: int, month: int, day: int) -> dict[str, Any]:
    """西曆日期轉農曆。"""
    target = dt.date(year, month, day)
    for ws_y in (year - 1, year):
        for m in build_sui_months(ws_y):
            if m["start_date"] <= target < m["end_date"]:
                lday = (target - m["start_date"]).days + 1
                ly = m["lunar_year"]
                lm = m["lunar_month"]
                is_leap = m["is_leap"]
                stem_idx = (ly - 4) % 10
                branch_idx = (ly - 4) % 12
                month_label = f"{'閏' if is_leap else ''}{LUNAR_MONTH_NAMES[lm - 1]}月"
                day_label = LUNAR_DAY_NAMES[lday - 1]
                return {
                    "lunar_year": ly,
                    "lunar_month": lm,
                    "lunar_day": lday,
                    "is_leap": is_leap,
                    "month_days": m["days"],
                    "ganzhi_year": f"{STEMS[stem_idx]}{BRANCHES[branch_idx]}",
                    "zodiac_by_cny": ZODIACS[branch_idx],
                    "display": f"農曆 {ly} 年（{STEMS[stem_idx]}{BRANCHES[branch_idx]}年）{month_label}{day_label}",
                }
    raise ValueError(f"無法換算日期：{year}-{month:02d}-{day:02d}")


def lunar_to_solar(lunar_year: int, lunar_month: int, lunar_day: int, is_leap: bool = False) -> dt.date:
    """農曆日期轉西曆日期。"""
    for ws_y in (lunar_year - 1, lunar_year):
        for m in build_sui_months(ws_y):
            if m["lunar_year"] == lunar_year and m["lunar_month"] == lunar_month and m["is_leap"] == is_leap:
                if not (1 <= lunar_day <= m["days"]):
                    raise ValueError(f"農曆 {lunar_year} 年 {'閏' if is_leap else ''}{lunar_month} 月僅有 {m['days']} 天，無第 {lunar_day} 日")
                return m["start_date"] + dt.timedelta(days=lunar_day - 1)
    raise ValueError(f"查無農曆 {lunar_year} 年 {'閏' if is_leap else ''}{lunar_month} 月")


def equation_of_time_minutes(day_of_year: int) -> float:
    """均時差近似（分鐘，正值表示真太陽時快於平太陽時）。"""
    b = 2 * math.pi * (day_of_year - 81) / 365.0
    return 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)


def compute_true_solar_time(local_dt: dt.datetime, lon: float, std_lon: float = 120.0) -> tuple[dt.datetime, float]:
    """依出生地經度與均時差計算真太陽時。"""
    doy = local_dt.timetuple().tm_yday
    lon_offset_min = (lon - std_lon) * 4.0
    eot_min = equation_of_time_minutes(doy)
    total_offset = lon_offset_min + eot_min
    return local_dt + dt.timedelta(minutes=total_offset), round(total_offset, 2)


def get_ten_god(day_stem: str, target_stem: str) -> str:
    dm_el = STEM_ELEMENT[day_stem]
    tg_el = STEM_ELEMENT[target_stem]
    same_pol = STEM_YINYANG[day_stem] == STEM_YINYANG[target_stem]
    if tg_el == dm_el:
        return "比肩" if same_pol else "劫財"
    if ELEMENT_GENERATES[dm_el] == tg_el:
        return "食神" if same_pol else "傷官"
    if ELEMENT_CONTROLS[dm_el] == tg_el:
        return "偏財" if same_pol else "正財"
    if ELEMENT_CONTROLLED_BY[dm_el] == tg_el:
        return "七殺" if same_pol else "正官"
    if ELEMENT_GENERATED_BY[dm_el] == tg_el:
        return "偏印" if same_pol else "正印"
    return ""


def get_nayin(stem: str, branch: str) -> str:
    s_idx = STEMS.index(stem)
    b_idx = BRANCHES.index(branch)
    # 60 甲子序號（0..59）
    for idx in range(60):
        if idx % 10 == s_idx and idx % 12 == b_idx:
            return NAYIN_TABLE[idx // 2]
    return ""


def get_day_pillar(date_obj: dt.date) -> tuple[str, str]:
    """以基準 2000-01-01 = 戊午日（60 甲子序號 54）精準推算日柱干支。"""
    base = dt.date(2000, 1, 1)
    delta_days = (date_obj - base).days
    idx60 = (54 + delta_days) % 60
    return STEMS[idx60 % 10], BRANCHES[idx60 % 12]


def get_year_month_pillars(jd_ut: float, solar_year: int) -> dict[str, Any]:
    """以精確天文交節時刻推算年柱（立春界）與月柱（十二節界）。"""
    lichun_jd = find_solar_term_jd_ut(solar_year, 315)
    bazi_year = solar_year if jd_ut >= lichun_jd else solar_year - 1
    y_stem_idx = (bazi_year - 4) % 10
    y_branch_idx = (bazi_year - 4) % 12
    y_stem, y_branch = STEMS[y_stem_idx], BRANCHES[y_branch_idx]

    # 依該時刻太陽視黃經判定所在節氣月令
    jde = jd_ut_to_jde(jd_ut)
    sun_lon = solar_apparent_longitude(jde)
    # 將 315°（立春）平移為 0° 起點，每 30° 一月（寅=0 .. 丑=11）
    shifted = (sun_lon - 315.0) % 360.0
    month_idx = int(shifted // 30.0)  # 0=寅, 1=卯, ..., 11=丑
    m_branch = BRANCHES[(2 + month_idx) % 12]

    # 五虎遁：甲己之年丙作首，乙庚之歲戊為頭，丙辛必定尋庚起，丁壬壬位順行流，若問戊癸何方發，甲寅之上好追求
    yin_stem_start = (y_stem_idx % 5) * 2 + 2  # 甲/己->丙(2), 乙/庚->戊(4), 丙/辛->庚(6), 丁/壬->壬(8), 戊/癸->甲(0)
    m_stem = STEMS[(yin_stem_start + month_idx) % 10]

    # 計算鄰近前後兩個節氣供使用者核對邊界
    all_terms = []
    for y in (solar_year - 1, solar_year, solar_year + 1):
        for deg, name, is_zq in SOLAR_TERMS_INFO:
            t_jd = find_solar_term_jd_ut(y, deg)
            all_terms.append((t_jd, name, deg, is_zq))
    all_terms.sort(key=lambda x: x[0])

    prev_term = next(t for t in reversed(all_terms) if t[0] <= jd_ut)
    next_term = next(t for t in all_terms if t[0] > jd_ut)

    return {
        "bazi_year": bazi_year,
        "year_pillar": (y_stem, y_branch),
        "month_pillar": (m_stem, m_branch),
        "zodiac_by_lichun": ZODIACS[y_branch_idx],
        "lichun_time": jd_ut_to_utc8(lichun_jd).strftime("%Y-%m-%d %H:%M"),
        "prev_solar_term": {
            "name": prev_term[1],
            "time": jd_ut_to_utc8(prev_term[0]).strftime("%Y-%m-%d %H:%M"),
        },
        "next_solar_term": {
            "name": next_term[1],
            "time": jd_ut_to_utc8(next_term[0]).strftime("%Y-%m-%d %H:%M"),
        },
        "near_jie_boundary_hours": round(min(abs(jd_ut - prev_term[0]), abs(next_term[0] - jd_ut)) * 24.0, 2),
    }


def get_hour_pillar(day_stem: str, hour: int) -> tuple[str, str]:
    """五鼠遁起時柱（23:00-00:59 子, 01:00-02:59 丑 ...）。"""
    h_branch_idx = ((hour + 1) // 2) % 12
    h_branch = BRANCHES[h_branch_idx]
    d_stem_idx = STEMS.index(day_stem)
    # 甲己還加甲(0)，乙庚丙作初(2)，丙辛從戊起(4)，丁壬庚子居(6)，戊癸何方發，壬子是真途(8)
    zi_stem_start = (d_stem_idx % 5) * 2
    h_stem = STEMS[(zi_stem_start + h_branch_idx) % 10]
    return h_stem, h_branch


def analyze_wuxing_and_yongshen(
    pillars: dict[str, tuple[str, str] | None],
) -> dict[str, Any]:
    """加權計算五行力量、日主強弱、扶抑用神與季節調候建議。"""
    weights = {"木": 0.0, "火": 0.0, "土": 0.0, "金": 0.0, "水": 0.0}
    raw_counts = {"木": 0, "火": 0, "土": 0, "金": 0, "水": 0}

    pillar_branch_weight = {"year": 1.0, "month": 2.5, "day": 1.2, "hour": 1.0}
    for key, p in pillars.items():
        if not p:
            continue
        stem, branch = p
        s_el = STEM_ELEMENT[stem]
        b_el = BRANCH_ELEMENT[branch]
        raw_counts[s_el] += 1
        raw_counts[b_el] += 1
        # 日干本身計為日主本體（權重 1.0），其餘天干 1.0
        weights[s_el] += 1.0
        bw = pillar_branch_weight[key]
        for h_stem, ratio in HIDDEN_STEMS[branch]:
            weights[STEM_ELEMENT[h_stem]] += bw * ratio

    total_w = sum(weights.values()) or 1.0
    weights_pct = {k: round(v / total_w * 100, 1) for k, v in weights.items()}

    day_stem, day_branch = pillars["day"]  # type: ignore[misc]
    dm_el = STEM_ELEMENT[day_stem]
    resource_el = ELEMENT_GENERATED_BY[dm_el]   # 印梟（生我）
    output_el = ELEMENT_GENERATES[dm_el]        # 食傷（我生）
    wealth_el = ELEMENT_CONTROLS[dm_el]         # 財星（我剋）
    officer_el = ELEMENT_CONTROLLED_BY[dm_el]   # 官殺（剋我）

    # 計算支援日主比例（扣除日主本身 1.0 避免虛高）
    support_w = (weights[dm_el] - 1.0) + weights[resource_el]
    drain_w = weights[output_el] + weights[wealth_el] + weights[officer_el]
    support_ratio = support_w / (support_w + drain_w) if (support_w + drain_w) > 0 else 0.5

    month_branch = pillars["month"][1]  # type: ignore[index]
    month_el = BRANCH_ELEMENT[month_branch]
    de_ling = month_el in (dm_el, resource_el)

    if support_ratio >= 0.60:
        strength = "身旺"
    elif support_ratio >= 0.50:
        strength = "偏強"
    elif support_ratio >= 0.42:
        strength = "中和"
    elif support_ratio >= 0.30:
        strength = "偏弱"
    else:
        strength = "身弱"

    # 扶抑用神建議
    if strength in ("身旺", "偏強"):
        # 身強喜剋洩耗（官殺、食傷、財星），選其中力量較弱或能通關者
        candidates = sorted([officer_el, output_el, wealth_el], key=lambda e: weights[e])
        primary_favorable = [candidates[0], candidates[1]]
        secondary_favorable = [candidates[2]]
        unfavorable = [dm_el, resource_el]
        strategy = f"日主{day_stem}（{dm_el}）{strength}，宜採「剋洩耗」扶抑原則，優先以{primary_favorable[0]}、{primary_favorable[1]}疏導平衡。"
    elif strength in ("身弱", "偏弱"):
        # 身弱喜印比生扶
        primary_favorable = [resource_el, dm_el]
        secondary_favorable = []
        # 找出最旺的異黨作為首要忌神
        drains_sorted = sorted([officer_el, wealth_el, output_el], key=lambda e: weights[e], reverse=True)
        unfavorable = [drains_sorted[0], drains_sorted[1]]
        strategy = f"日主{day_stem}（{dm_el}）{strength}，宜採「印比生扶」原則，優先補{resource_el}（印）與{dm_el}（比劫），避過旺之{unfavorable[0]}。"
    else:
        # 中和格局：補五行最缺弱者或順勢流通
        weakest = sorted(weights.keys(), key=lambda e: weights[e])
        primary_favorable = [weakest[0], weakest[1]]
        secondary_favorable = [dm_el]
        strongest = sorted(weights.keys(), key=lambda e: weights[e], reverse=True)
        unfavorable = [strongest[0]]
        strategy = f"日主{day_stem}（{dm_el}）趨近中和，宜補局中偏弱之{weakest[0]}、{weakest[1]}以促五行流通，忌再助最旺之{strongest[0]}。"

    # 季節調候參考（窮通寶鑑寒暖燥濕基本邏輯）
    if month_branch in ("亥", "子", "丑"):
        season = "冬季（寒濕）"
        tiaohou = "火"
        tiaohou_note = "冬生寒濕，適度見火暖局有助調候生機（仍須兼顧扶抑喜忌）。"
    elif month_branch in ("巳", "午", "未"):
        season = "夏季（炎燥）"
        tiaohou = "水"
        tiaohou_note = "夏生炎燥，適度見水潤局有助降燥調候（仍須兼顧扶抑喜忌）。"
    elif month_branch in ("寅", "卯", "辰"):
        season = "春季（木旺餘寒）"
        tiaohou = "火" if month_branch == "寅" else "金"
        tiaohou_note = "春初餘寒喜火暖，仲春木盛適宜火洩或金修剪。"
    else:
        season = "秋季（金肅漸涼）"
        tiaohou = "火" if month_branch in ("申", "酉") else "水"
        tiaohou_note = "秋金肅殺，適宜見火鍛鍊或水淘洗潤澤。"

    missing = [k for k, v in raw_counts.items() if v == 0]

    return {
        "day_master": f"{day_stem}{dm_el}（{STEM_YINYANG[day_stem]}{dm_el}）",
        "day_master_element": dm_el,
        "de_ling": de_ling,
        "support_ratio_pct": round(support_ratio * 100, 1),
        "strength": strength,
        "raw_counts": raw_counts,
        "weighted_scores": {k: round(v, 2) for k, v in weights.items()},
        "weighted_pct": weights_pct,
        "missing_elements": missing,
        "primary_favorable": primary_favorable,
        "secondary_favorable": secondary_favorable,
        "unfavorable": unfavorable,
        "strategy_summary": strategy,
        "season": season,
        "tiaohou_element": tiaohou,
        "tiaohou_note": tiaohou_note,
    }


def analyze_branch_linkage(
    pillars: dict[str, tuple[str, str] | None],
    unfavorable_elements: list[str],
    favorable_elements: list[str],
) -> dict[str, Any]:
    """命局地支合沖刑害聯動審查：找出加入名字後會引動忌神合局或沖刑日支的必避地支字根。"""
    zodiac_data = json.loads((DATA_DIR / "zodiac_radicals.json").read_text(encoding="utf-8"))
    rels = zodiac_data["branch_relations"]
    root_chars = zodiac_data["branch_root_chars"]

    chart_branches = {k: p[1] for k, p in pillars.items() if p}
    chart_set = set(chart_branches.values())
    day_branch = chart_branches["day"]

    avoid_branches: dict[str, list[str]] = {}
    caution_branches: dict[str, list[str]] = {}
    bonus_branches: dict[str, list[str]] = {}

    def add_reason(bucket: dict[str, list[str]], br: str, reason: str) -> None:
        bucket.setdefault(br, [])
        if reason not in bucket[br]:
            bucket[br].append(reason)

    for candidate in BRANCHES:
        # 1. 檢查三合／半合（候選支與原局任一支湊成 2 或 3 支）
        for sh in rels["sanhe"]:
            if candidate in sh["branches"]:
                matched = [b for b in sh["branches"] if b != candidate and b in chart_set]
                if matched:
                    label = f"{candidate}與局中{'/'.join(matched)}成{sh['name']}"
                    if sh["element"] in unfavorable_elements:
                        add_reason(avoid_branches, candidate, f"引動忌神三合/半合（{label}，助忌神{sh['element']}）")
                    elif sh["element"] in favorable_elements:
                        add_reason(bonus_branches, candidate, f"引動喜用三合/半合（{label}，助喜神{sh['element']}）")

        # 2. 檢查六合
        for lh in rels["liuhe"]:
            if candidate in lh["pair"]:
                other = lh["pair"][0] if lh["pair"][1] == candidate else lh["pair"][1]
                if other in chart_set:
                    label = f"{candidate}{other}（{lh['name']}）"
                    if lh["element"] in unfavorable_elements:
                        add_reason(caution_branches, candidate, f"六合化忌（{label}）")
                    elif lh["element"] in favorable_elements:
                        add_reason(bonus_branches, candidate, f"六合助喜（{label}）")

        # 3. 檢查六沖（沖日支為必避，沖他柱為慎用）
        for a, b in rels["liuchong"]:
            if candidate in (a, b):
                other = b if candidate == a else a
                if other == day_branch:
                    add_reason(avoid_branches, candidate, f"與日支「{day_branch}」六沖（{a}{b}沖，動搖夫妻宮與根基）")
                elif other in chart_set:
                    pos_map = {"year": "年", "month": "月", "day": "日", "hour": "時"}
                    pos = [pos_map.get(k, k) for k, v in chart_branches.items() if v == other]
                    add_reason(caution_branches, candidate, f"與{'/'.join(pos)}支「{other}」六沖（{a}{b}沖）")

        # 4. 檢查相刑（刑日支為必避，自刑或刑他柱為慎用）
        for x in rels["xing"]:
            bs = x["branches"]
            if len(bs) == 2 and bs[0] == bs[1]:
                if candidate == bs[0] and candidate in chart_set:
                    add_reason(caution_branches, candidate, f"與局中「{candidate}」成{x['name']}")
            elif candidate in bs:
                others = [b for b in bs if b != candidate and b in chart_set]
                if day_branch in others:
                    add_reason(avoid_branches, candidate, f"與日支「{day_branch}」構成{x['name']}")
                elif others:
                    add_reason(caution_branches, candidate, f"與局中{'/'.join(others)}構成{x['name']}")

        # 5. 檢查六害（害日支為慎用/避開）
        for a, b in rels["liuhai"]:
            if candidate in (a, b):
                other = b if candidate == a else a
                if other == day_branch:
                    add_reason(caution_branches, candidate, f"與日支「{day_branch}」六害（{a}{b}害）")

    # 整理成結構化清單並附上代表忌字
    avoid_list = [
        {"branch": br, "reasons": reasons, "example_chars": root_chars.get(br, [])[:10]}
        for br, reasons in avoid_branches.items()
    ]
    caution_list = [
        {"branch": br, "reasons": reasons, "example_chars": root_chars.get(br, [])[:8]}
        for br, reasons in caution_branches.items()
        if br not in avoid_branches
    ]
    bonus_list = [
        {"branch": br, "reasons": reasons, "example_chars": root_chars.get(br, [])[:8]}
        for br, reasons in bonus_branches.items()
        if br not in avoid_branches
    ]

    return {
        "chart_branches": chart_branches,
        "must_avoid_branches": avoid_list,
        "caution_branches": caution_list,
        "bonus_branches": bonus_list,
    }


def compute_chart(
    solar_date: dt.date,
    time_str: str = "unknown",
    lon: float = 120.0,
    late_zi_next_day: bool = False,
) -> dict[str, Any]:
    """整合農曆、節氣、真太陽時、八字四柱、五行喜用與命局聯動審查。"""
    lunar_info = solar_to_lunar(solar_date.year, solar_date.month, solar_date.day)

    time_known = time_str.lower() != "unknown"
    if time_known:
        parts = time_str.split(":")
        hh, mm = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
        clock_dt = dt.datetime(solar_date.year, solar_date.month, solar_date.day, hh, mm)
        true_dt, offset_min = compute_true_solar_time(clock_dt, lon)
        eff_dt = true_dt
    else:
        clock_dt = dt.datetime(solar_date.year, solar_date.month, solar_date.day, 12, 0)
        true_dt, offset_min = clock_dt, 0.0
        eff_dt = clock_dt

    # 節氣交節為全球同時發生之天文時刻，須以標準鐘錶時刻（UTC+8 減 8 小時）計算絕對 jd_ut；
    # 真太陽時 eff_dt 則專責決定當地日柱（含晚子時）與時柱。
    utc_hour = clock_dt.hour + clock_dt.minute / 60.0 + clock_dt.second / 3600.0 - 8.0
    jd_ut = gregorian_to_jd(clock_dt.year, clock_dt.month, clock_dt.day, utc_hour)

    ym = get_year_month_pillars(jd_ut, clock_dt.year)
    y_stem, y_branch = ym["year_pillar"]
    m_stem, m_branch = ym["month_pillar"]

    # 日柱計算（處理 23:00-23:59 晚子時流派）
    day_calc_date = eff_dt.date()
    late_zi_note = None
    if time_known and eff_dt.hour == 23:
        if late_zi_next_day:
            day_calc_date = eff_dt.date() + dt.timedelta(days=1)
            late_zi_note = "出生於晚子時（23:00-23:59），已依指定採用「換日柱」流派。"
        else:
            late_zi_note = "出生於晚子時（23:00-23:59），預設採「日柱不換、時柱用次日子時或當日子時依流派」提示（可加 --late-zi-next-day 切換）。"

    d_stem, d_branch = get_day_pillar(day_calc_date)

    if time_known:
        # 晚子時若未換日柱，傳統五鼠遁仍多以次日干起子時或當日干起子時；此處採標準五鼠遁（以 day_calc_date 之日干）
        h_stem, h_branch = get_hour_pillar(d_stem, eff_dt.hour)
        hour_pillar: tuple[str, str] | None = (h_stem, h_branch)
    else:
        hour_pillar = None

    pillars_map: dict[str, tuple[str, str] | None] = {
        "year": (y_stem, y_branch),
        "month": (m_stem, m_branch),
        "day": (d_stem, d_branch),
        "hour": hour_pillar,
    }

    pillar_details = {}
    for k, p in pillars_map.items():
        if p is None:
            pillar_details[k] = None
            continue
        s, b = p
        pillar_details[k] = {
            "ganzhi": f"{s}{b}",
            "stem": s,
            "branch": b,
            "stem_element": STEM_ELEMENT[s],
            "branch_element": BRANCH_ELEMENT[b],
            "ten_god": "日主" if k == "day" else get_ten_god(d_stem, s),
            "hidden_stems": [hs for hs, _ in HIDDEN_STEMS[b]],
            "nayin": get_nayin(s, b),
        }

    wuxing = analyze_wuxing_and_yongshen(pillars_map)
    linkage = analyze_branch_linkage(
        pillars_map,
        unfavorable_elements=wuxing["unfavorable"],
        favorable_elements=wuxing["primary_favorable"],
    )

    zodiac_data = json.loads((DATA_DIR / "zodiac_radicals.json").read_text(encoding="utf-8"))
    z_lichun = ym["zodiac_by_lichun"]
    z_cny = lunar_info["zodiac_by_cny"]
    zodiac_note = (
        f"生肖為「{z_lichun}」（立春界與農曆春節界一致）。"
        if z_lichun == z_cny
        else f"注意跨界！八字命理以立春為界屬「{z_lichun}」，民間俗稱以農曆正月初一為界屬「{z_cny}」。"
    )

    return {
        "input": {
            "solar_date": solar_date.isoformat(),
            "clock_time": time_str if time_known else "未知（僅排三柱）",
            "longitude": lon,
            "true_solar_time": eff_dt.strftime("%Y-%m-%d %H:%M") if time_known else None,
            "true_solar_offset_min": offset_min if time_known else None,
            "late_zi_note": late_zi_note,
        },
        "lunar": lunar_info,
        "solar_terms": {
            "lichun_of_year": ym["lichun_time"],
            "prev_term": ym["prev_solar_term"],
            "next_term": ym["next_solar_term"],
            "hours_from_nearest_term": ym["near_jie_boundary_hours"],
        },
        "zodiac": {
            "by_lichun": z_lichun,
            "by_cny": z_cny,
            "note": zodiac_note,
            "radicals_info": zodiac_data["zodiacs"][z_lichun],
        },
        "bazi": {
            "pillars": pillar_details,
            "eight_chars": " ".join(
                pillar_details[k]["ganzhi"] if pillar_details[k] else "??"
                for k in ("year", "month", "day", "hour")
            ),
            "time_known": time_known,
        },
        "wuxing_analysis": wuxing,
        "branch_linkage": linkage,
    }


def format_markdown(res: dict[str, Any]) -> str:
    inp = res["input"]
    lunar = res["lunar"]
    st = res["solar_terms"]
    p = res["bazi"]["pillars"]
    wx = res["wuxing_analysis"]
    lk = res["branch_linkage"]
    zd = res["zodiac"]

    def col(k: str, field: str) -> str:
        if p[k] is None:
            return "（未知）"
        val = p[k][field]
        return "、".join(val) if isinstance(val, list) else str(val)

    lines = [
        "## 曆法與八字排盤結果（確定性計算）",
        "",
        f"- **國曆**：{inp['solar_date']} {inp['clock_time']}",
        f"- **農曆**：{lunar['display']}",
    ]
    if inp["true_solar_time"]:
        lon_val = float(inp["longitude"])
        lon_label = f"東經 {lon_val}°" if lon_val >= 0 else f"西經 {abs(lon_val)}°"
        lines.append(
            f"- **真太陽時**（{lon_label}）：{inp['true_solar_time']}（偏移 {inp['true_solar_offset_min']:+.2f} 分鐘）"
        )
    if inp["late_zi_note"]:
        lines.append(f"- **子時提醒**：{inp['late_zi_note']}")
    lines.extend(
        [
            f"- **生肖**：{zd['note']}",
            f"- **節氣邊界**：當年立春 `{st['lichun_of_year']}`；前節氣 `{st['prev_term']['name']}`（{st['prev_term']['time']}）、後節氣 `{st['next_term']['name']}`（{st['next_term']['time']}）",
            "",
            "### 四柱八字命盤",
            "",
            "| 項目 | 年柱 | 月柱 | **日柱（日主）** | 時柱 |",
            "| :--- | :---: | :---: | :---: | :---: |",
            f"| **干支** | {col('year', 'ganzhi')} | {col('month', 'ganzhi')} | **{col('day', 'ganzhi')}** | {col('hour', 'ganzhi')} |",
            f"| **十神** | {col('year', 'ten_god')} | {col('month', 'ten_god')} | **日主** | {col('hour', 'ten_god')} |",
            f"| **五行** | {col('year', 'stem_element')}{col('year', 'branch_element')} | {col('month', 'stem_element')}{col('month', 'branch_element')} | **{col('day', 'stem_element')}{col('day', 'branch_element')}** | {col('hour', 'stem_element')}{col('hour', 'branch_element')} |",
            f"| **藏干** | {col('year', 'hidden_stems')} | {col('month', 'hidden_stems')} | {col('day', 'hidden_stems')} | {col('hour', 'hidden_stems')} |",
            f"| **納音** | {col('year', 'nayin')} | {col('month', 'nayin')} | {col('day', 'nayin')} | {col('hour', 'nayin')} |",
            "",
            "### 五行加權與喜用神分析",
            "",
            f"- **日主強弱**：{wx['day_master']}，**{wx['strength']}**（生扶占比 {wx['support_ratio_pct']}%，月令{'得令' if wx['de_ling'] else '失令'}）",
            f"- **五行加權占比**：" + " / ".join(f"{k} {v}%" for k, v in wx["weighted_pct"].items()),
            f"- **明面缺失五行**：{'、'.join(wx['missing_elements']) if wx['missing_elements'] else '五行俱全'}",
            f"- **首要喜用神**：{'、'.join(wx['primary_favorable'])}（{wx['strategy_summary']}）",
            f"- **忌神**：{'、'.join(wx['unfavorable'])}",
            f"- **季節調候**：{wx['season']}，調候參考五行「{wx['tiaohou_element']}」——{wx['tiaohou_note']}",
            "",
            "### 命局地支合沖刑害聯動審查（取名避雷核心）",
            "",
        ]
    )
    if lk["must_avoid_branches"]:
        lines.append("**必避忌字根（直接引動忌神合局或沖刑日支）：**")
        for item in lk["must_avoid_branches"]:
            lines.append(f"- 地支「**{item['branch']}**」：{'；'.join(item['reasons'])}（常見含根字：{'、'.join(item['example_chars'])}）")
    else:
        lines.append("- 原局無特別強烈的單支引動忌神合局或日支沖刑。")

    if lk["caution_branches"]:
        lines.append("")
        lines.append("**慎用字根：**")
        for item in lk["caution_branches"]:
            lines.append(f"- 地支「{item['branch']}」：{'；'.join(item['reasons'])}")

    if lk["bonus_branches"]:
        lines.append("")
        lines.append("**聯動加分字根（助喜用合局）：**")
        for item in lk["bonus_branches"]:
            lines.append(f"- 地支「{item['branch']}」：{'；'.join(item['reasons'])}（代表字：{'、'.join(item['example_chars'])}）")

    lines.extend(
        [
            "",
            "### 生肖姓名學參考（次於八字喜用神）",
            f"- 喜用部首：{'、'.join(zd['radicals_info']['favorable_radicals'])}（{zd['radicals_info']['favorable_notes']}）",
            f"- 忌用部首：{'、'.join(zd['radicals_info']['unfavorable_radicals'])}（{zd['radicals_info']['unfavorable_notes']}）",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="中華農曆、節氣、八字四柱與命局聯動審查計算器")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--solar", help="國曆日期 YYYY-MM-DD")
    group.add_argument("--lunar", help="農曆日期 YYYY-MM-DD")
    parser.add_argument("--leap", action="store_true", help="農曆日期為閏月時加上此旗標")
    parser.add_argument("--time", default="unknown", help="出生時間 HH:MM（24小時制），未知可填 unknown")
    parser.add_argument("--lon", type=float, default=120.0, help="出生地東經（預設 120.0，台北 121.56）")
    parser.add_argument("--late-zi-next-day", action="store_true", help="晚子時（23:00-23:59）日柱切換為次日")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式輸出")
    args = parser.parse_args()

    if args.solar:
        y, m, d = (int(x) for x in args.solar.split("-"))
        solar_date = dt.date(y, m, d)
    else:
        y, m, d = (int(x) for x in args.lunar.split("-"))
        solar_date = lunar_to_solar(y, m, d, is_leap=args.leap)

    result = compute_chart(
        solar_date=solar_date,
        time_str=args.time,
        lon=args.lon,
        late_zi_next_day=args.late_zi_next_day,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
