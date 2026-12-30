"""網頁 API、引擎整合與 LLM 強制驗收閉環自動化測試（純 Python unittest）。"""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from web.app import engine, llm_service, server


class TestWebAPI(unittest.TestCase):
    def test_health_endpoint(self) -> None:
        status, data = server.handle_api_request("GET", "/api/health", {}, None)
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertGreaterEqual(data["history_count"], 2000)
        self.assertTrue(len(data["city_presets"]) >= 5)

    def test_evaluate_real_with_bazi_and_default_wuge_off(self) -> None:
        status, data = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "陳",
                "given": "景行",
                "calendar_type": "solar",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "longitude": 121.56,
                "parents": "陳志明,林雅婷",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["full_name"], "陳景行")
        self.assertIsNotNone(data["bazi_chart"])
        self.assertNotIn("wuge", data)  # 預設關閉五格
        self.assertTrue(len(data["phonetics_and_form"]["mouth_pressure_tests"]) == 4)
        self.assertTrue(len(data["history_echoes"]) >= 1)

    def test_evaluate_real_with_wuge_enabled(self) -> None:
        status, data = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "陳",
                "given": "景行",
                "include_wuge": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("wuge", data)
        self.assertTrue(data["wuge"]["available"])

    def test_evaluate_fiction_isolates_bazi_and_catches_ai_cliche(self) -> None:
        status, data = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "fiction",
                "surname": "林",
                "given": "默",
                "alignment": "bad",
                "birth_date": "2026-05-18",  # 創作軌道必須忽略此欄位
                "cast_names": "沈默,顧清安",
            },
        )
        self.assertEqual(status, 200)
        self.assertIsNone(data["bazi_chart"])
        self.assertNotIn("wuge", data)
        self.assertTrue(len(data["ai_cliche_alerts"]) >= 1)
        self.assertTrue(len(data["phonetics_and_form"]["cast_collisions"]) >= 1)

    def test_cast_check_radar_detects_collisions_and_compound_surname(self) -> None:
        status, data = server.handle_api_request(
            "POST",
            "/api/cast-check",
            {},
            {
                "names": "沈孤雲\n謝孤煞\n顧清安\n林長安\n歐陽景行\n陸沉",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["total_cast"], 6)
        self.assertGreaterEqual(data["high_collision_count"], 2)  # 孤撞字 + 安撞字
        self.assertEqual(data["ai_cliche_count"], 1)  # 陸沉
        ouyang = next(m for m in data["members"] if m["full_name"] == "歐陽景行")
        self.assertEqual(ouyang["surname"], "歐陽")
        self.assertEqual(ouyang["given"], "景行")

    def test_demo_generation_runs_real_script_verification(self) -> None:
        # 創作 B 檔 Demo：刻意內含與沈孤雲撞字的「謝孤煞」，應被腳本自動攔截進淘汰區
        status, data = server.handle_api_request(
            "POST",
            "/api/generate",
            {},
            {
                "track": "fiction",
                "demo_mode": True,
                "social_tier": "B",
                "cast_names": "沈孤雲,顧清安",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["mode"], "demo")
        self.assertTrue(len(data["candidates"]) >= 2)
        script_rejected = [r for r in data["rejected"] if r["source"] == "script_guard"]
        self.assertTrue(any(r["full_name"] == "謝孤煞" for r in script_rejected))

        # 現實 Demo：內含犯家諱的「陳明宇」，應被腳本自動攔截進淘汰區
        status2, data2 = server.handle_api_request(
            "POST",
            "/api/generate",
            {},
            {"track": "real", "demo_mode": True, "surname": "陳"},
        )
        self.assertEqual(status2, 200)
        self.assertIsNotNone(data2["bazi_chart"])
        script_rejected_real = [r for r in data2["rejected"] if r["source"] == "script_guard"]
        self.assertTrue(any(r["full_name"] == "陳明宇" for r in script_rejected_real))

    def test_llm_generation_pipeline_enforces_script_guard(self) -> None:
        mock_llm_json = json.dumps(
            {
                "framing_summary": "南宋縣吏取名方案",
                "candidates": [
                    {
                        "surname": "趙",
                        "given": "鐵山",
                        "alignment": "good",
                        "perspective_tag": "取名現場派",
                        "courtesy_name": "無",
                        "nickname_or_title": "斷門栓",
                        "meaning": "北地鐵匠家取名，圖個硬朗。",
                        "highlights": "聲調響亮。",
                        "tradeoffs": "偏粗豪。",
                        "address_matrix": {
                            "self": "趙某",
                            "elders": "鐵山",
                            "peers": "趙把頭",
                            "intimates": "山子",
                            "enemies": "趙鐵山",
                        },
                    },
                    {
                        "surname": "林",
                        "given": "默",
                        "alignment": "bad",
                        "perspective_tag": "故事張力派",
                        "courtesy_name": "無",
                        "nickname_or_title": "無",
                        "meaning": "刻意測 AI 套路攔截。",
                        "highlights": "簡短。",
                        "tradeoffs": "套路重。",
                        "address_matrix": {},
                    },
                ],
                "llm_rejected": [{"full_name": "沈清晏", "reason": "全員進士腔"}],
            },
            ensure_ascii=False,
        )

        with patch.object(llm_service, "call_llm_raw", return_value=mock_llm_json):
            status, data = server.handle_api_request(
                "POST",
                "/api/generate",
                {},
                {
                    "track": "fiction",
                    "era": "宋遼金元／南宋武俠",
                    "social_tier": "B",
                    "story": "北地鏢師隱忍復仇",
                    "llm": {"provider": "gemini", "api_key": "fake-key", "model": "gemini-2.5-flash"},
                },
            )
        self.assertEqual(status, 200)
        self.assertEqual(data["mode"], "llm")
        self.assertEqual([c["full_name"] for c in data["candidates"]], ["趙鐵山"])
        # 林默應被 Python 腳本自動踢進淘汰區
        self.assertTrue(any(r["full_name"] == "林默" and r["source"] == "script_guard" for r in data["rejected"]))

    def test_generate_without_key_returns_401(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            status, data = server.handle_api_request(
                "POST",
                "/api/generate",
                {},
                {"track": "fiction", "story": "測試故事"},
            )
        self.assertEqual(status, 401)
        self.assertEqual(data.get("code"), "llm_key_required")

    def test_manual_zodiac_without_birthdate_returns_zodiac_card(self) -> None:
        status, data = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "林",
                "given": "書禾",
                "zodiac": "馬",
            },
        )
        self.assertEqual(status, 200)
        self.assertIsNone(data["bazi_chart"])
        self.assertIsNone(data["western_zodiac"])
        self.assertIsNotNone(data["zodiac_card"])
        self.assertEqual(data["zodiac_card"]["zodiac"], "馬")
        self.assertEqual(data["zodiac_card"]["source"], "manual")
        self.assertTrue(len(data["zodiac_card"]["favorable_radicals"]) > 0)

    def test_solar_birthdate_adds_western_zodiac_without_affecting_score(self) -> None:
        # 2026-05-18 為金牛座（04/20–05/20）且立春後屬馬
        status, data = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "陳",
                "given": "景行",
                "calendar_type": "solar",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["zodiac_card"]["zodiac"], "馬")
        self.assertEqual(data["western_zodiac"]["name"], "金牛座")
        self.assertEqual(data["western_zodiac"]["element"], "土象")

    def test_story_prompt_isolates_astrology_from_historical_eras(self) -> None:
        # 古裝朝代（宋遼金元）即使傳入 western_zodiac 也必須忽略以防穿幫
        status1, data1 = server.handle_api_request(
            "POST",
            "/api/prompt-preview",
            {},
            {
                "track": "fiction",
                "era": "宋遼金元／南宋武俠",
                "western_zodiac": "天蠍座",
                "story": "復仇鏢師",
            },
        )
        self.assertEqual(status1, 200)
        self.assertNotIn("天蠍座", data1["prompt"])

        # 現代都市則應正常注入星座氣質原型參考
        status2, data2 = server.handle_api_request(
            "POST",
            "/api/prompt-preview",
            {},
            {
                "track": "fiction",
                "era": "現代都市",
                "western_zodiac": "天蠍座",
                "story": "冷靜復仇的法醫",
            },
        )
        self.assertEqual(status2, 200)
        self.assertIn("天蠍座", data2["prompt"])

    def test_prompt_preview_dynamically_loads_skill_references_per_track(self) -> None:
        # 創作古裝軌道：載入 fiction_worldbuilding / classics_lexicon / historical_patterns，不載入八字手冊
        s1, d1 = server.handle_api_request(
            "POST",
            "/api/prompt-preview",
            {},
            {"track": "fiction", "era": "宋遼金元／南宋武俠", "story": "北地鏢師"},
        )
        self.assertEqual(s1, 200)
        self.assertIn("fiction_worldbuilding.md", d1["loaded_references"])
        self.assertIn("historical_patterns.md", d1["loaded_references"])
        self.assertNotIn("bazi_linkage_and_rules.md", d1["loaded_references"])
        self.assertIn("取名現場法", d1["prompt"])

        # 現實軌道：載入八字／父母／評分／典籍手冊，不載入創作手冊
        s2, d2 = server.handle_api_request(
            "POST",
            "/api/prompt-preview",
            {},
            {"track": "real", "surname": "陳", "story": "自然耐看"},
        )
        self.assertEqual(s2, 200)
        self.assertIn("bazi_linkage_and_rules.md", d2["loaded_references"])
        self.assertIn("family_and_parents.md", d2["loaded_references"])
        self.assertNotIn("fiction_worldbuilding.md", d2["loaded_references"])

    def test_verify_batch_handles_pasted_json_and_plain_text(self) -> None:
        # 1. 貼回純文字名單（含 AI 套路名林默與撞字謝孤煞）
        s1, d1 = server.handle_api_request(
            "POST",
            "/api/verify-batch",
            {},
            {
                "track": "fiction",
                "cast_names": "沈孤雲,顧清安",
                "pasted_text": "1. **趙鐵山**（北地鏢師）\n2. **林默**（冷面殺手）\n3. 謝孤煞",
            },
        )
        self.assertEqual(s1, 200)
        self.assertEqual(d1["parsed_mode"], "plain_text")
        self.assertEqual([c["full_name"] for c in d1["candidates"]], ["趙鐵山"])
        rej_names = {r["full_name"] for r in d1["rejected"]}
        self.assertIn("林默", rej_names)
        self.assertIn("謝孤煞", rej_names)

        # 2. 貼回 AI 產出的 JSON 區塊（現實軌道含犯家諱）
        pasted_json = '```json\n{"framing_summary":"測試","candidates":[{"surname":"陳","given":"景行"},{"surname":"陳","given":"明宇"}],"llm_rejected":[]}\n```'
        s2, d2 = server.handle_api_request(
            "POST",
            "/api/verify-batch",
            {},
            {
                "track": "real",
                "parents": "陳志明,林雅婷",
                "pasted_text": pasted_json,
            },
        )
        self.assertEqual(s2, 200)
        self.assertEqual(d2["parsed_mode"], "json")
        self.assertEqual([c["full_name"] for c in d2["candidates"]], ["陳景行"])
        self.assertTrue(any(r["full_name"] == "陳明宇" and r["source"] == "script_guard" for r in d2["rejected"]))

    def test_evaluate_da_zhong_tian_with_gender_and_bazi_luck_direction(self) -> None:
        # 2026-05-18 為丙午年（陽年），男命應標示順行大運
        status, data = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "大",
                "given": "中天",
                "gender": "男",
                "calendar_type": "solar",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "longitude": 121.56,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["full_name"], "大中天")
        self.assertEqual(data["gender"], "男")
        gp = data["gender_profile"]
        self.assertEqual(gp["target_gender"], "男")
        self.assertTrue(any("順行大運" in note for note in gp["metaphysics_notes"]))

        # 提示詞預覽應同步載入性別命名光譜手冊
        sp, dp = server.handle_api_request(
            "POST",
            "/api/prompt-preview",
            {},
            {"track": "real", "surname": "大", "gender": "中性", "story": "耐看"},
        )
        self.assertEqual(sp, 200)
        self.assertIn("gender_and_neutral_naming.md", dp["loaded_references"])

    def test_baby_recommend_batch_generation_constraints_and_shuffle(self) -> None:
        # 1. 雙名＋八字＋父母避諱＋中性過濾
        s1, d1 = server.handle_api_request(
            "POST",
            "/api/baby-recommend",
            {},
            {
                "surname": "陳",
                "gender": "中性",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "parents": "陳志明,林雅婷",
                "count": 12,
                "batch_seed": 0,
            },
        )
        self.assertEqual(s1, 200)
        self.assertEqual(len(d1["candidates"]), 12)
        self.assertIsNotNone(d1["bazi_chart"])
        self.assertIsNotNone(d1["zodiac_card"])
        self.assertIsNotNone(d1["western_zodiac"])
        # 確保完全避開父母名中用字「志、明、雅、婷」
        for c in d1["candidates"]:
            for forbidden in ("志", "明", "雅", "婷"):
                self.assertNotIn(forbidden, c["given"])

        # 2. 按「再換一批名字」(batch_seed=1) 應產出不同組合
        s2, d2 = server.handle_api_request(
            "POST",
            "/api/baby-recommend",
            {},
            {
                "surname": "陳",
                "gender": "中性",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "parents": "陳志明,林雅婷",
                "count": 12,
                "batch_seed": 1,
            },
        )
        self.assertEqual(s2, 200)
        names1 = [c["full_name"] for c in d1["candidates"]]
        names2 = [c["full_name"] for c in d2["candidates"]]
        self.assertNotEqual(names1, names2)

        # 3. 家族固定字輩與單名模式
        s3, d3 = server.handle_api_request(
            "POST",
            "/api/baby-recommend",
            {},
            {"surname": "林", "gender": "男", "generation_char": "承", "count": 8},
        )
        self.assertEqual(s3, 200)
        self.assertEqual(len(d3["candidates"]), 8)
        self.assertTrue(all("承" in c["given"] for c in d3["candidates"]))

        s4, d4 = server.handle_api_request(
            "POST",
            "/api/baby-recommend",
            {},
            {"surname": "林", "gender": "女", "name_length_pref": "單名", "count": 6},
        )
        self.assertEqual(s4, 200)
        self.assertEqual(len(d4["candidates"]), 6)
        self.assertTrue(all(len(c["given"]) == 1 for c in d4["candidates"]))

    def test_wuge_always_computed_and_strict_penalties_when_enabled(self) -> None:
        # 1. 未勾五格：仍會回傳 wuge_preview 供對照
        s0, d0 = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "陳",
                "given": "清澄",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "include_wuge": False,
            },
        )
        self.assertEqual(s0, 200)
        self.assertIn("wuge_preview", d0)
        self.assertEqual(len(d0["wuge_preview"]["main_xiong_grids"]), 3)
        self.assertIn("主格含凶", d0["wuge_preview"]["status_tag"])

        # 2. 勾選五格：陳清澄三大主格全凶應嚴格扣分（<=65分），陳思齊五格全吉應維持 S 級（>=90分）
        s1, d1 = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "陳",
                "given": "清澄",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "include_wuge": True,
            },
        )
        self.assertEqual(s1, 200)
        self.assertLessEqual(d1["summary"]["total_score"], 65)
        self.assertIn("主格含凶", d1["summary"]["verdict"])

        s2, d2 = server.handle_api_request(
            "POST",
            "/api/evaluate",
            {},
            {
                "mode": "real",
                "surname": "陳",
                "given": "思齊",
                "birth_date": "2026-05-18",
                "birth_time": "14:30",
                "include_wuge": True,
            },
        )
        self.assertEqual(s2, 200)
        self.assertGreaterEqual(d2["summary"]["total_score"], 90)
        self.assertEqual(d2["wuge"]["status_tag"], "五格全吉")

        # 3. 批量生名：不論有沒有勾，每組都帶 wuge_badge 與 wuge_compact；勾選時優先排無凶組合
        sb, db = server.handle_api_request(
            "POST",
            "/api/baby-recommend",
            {},
            {"surname": "陳", "gender": "中性", "birth_date": "2026-05-18", "birth_time": "14:30", "include_wuge": True, "count": 10},
        )
        self.assertEqual(sb, 200)
        self.assertTrue(all(c.get("wuge_badge") and c.get("wuge_compact") for c in db["candidates"]))
        self.assertTrue(db["candidates"][0]["wuge_level"] in ("good", "ok"))


if __name__ == "__main__":
    unittest.main()
