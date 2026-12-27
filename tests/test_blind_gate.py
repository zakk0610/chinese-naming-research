#!/usr/bin/env python3
"""tests/test_blind_gate.py — 盲測門禁腳本 evals/blind_gate.py 完整單元測試。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
EVALS_DIR = ROOT / "evals"
if str(EVALS_DIR) not in sys.path:
    sys.path.insert(0, str(EVALS_DIR))

import blind_gate  # noqa: E402


def _make_clean_raw_dataset() -> dict:
    """建立 100% 不在 training_and_seen_names.json 中的測試外部資料集。"""
    return {
        "meta": {"source_notes": "synthetic-ood-unit-test"},
        "l1_calendar": [
            {
                "id": "CAL-U1",
                "solar_date": "2026-08-19",
                "time": "10:15",
                "lon": 121.56,
                "ground_truth": {
                    "lunar_year": 2026,
                    "lunar_month": 7,
                    "lunar_day": 7,
                    "is_leap": False,
                    "year_gz": "丙午",
                    "month_gz": "丙申",
                },
            },
            {
                "id": "CAL-U2",
                "solar_date": "2026-09-25",
                "time": "15:20",
                "lon": 121.56,
                "ground_truth": {
                    "lunar_year": 2026,
                    "lunar_month": 8,
                    "lunar_day": 15,
                    "is_leap": False,
                    "year_gz": "丙午",
                    "month_gz": "丁酉",
                },
            },
            {
                "id": "CAL-U3",
                "solar_date": "2025-10-06",
                "time": "09:10",
                "lon": 121.56,
                "ground_truth": {
                    "lunar_year": 2025,
                    "lunar_month": 8,
                    "lunar_day": 15,
                    "is_leap": False,
                    "year_gz": "乙巳",
                    "month_gz": "乙酉",
                },
            },
        ],
        "l1_lexicon": [
            {
                "id": "LEX-U1",
                "char": "明",
                "source_name": "賴明哲",
                "ground_truth": {"kangxi_strokes": 8, "radical": "日", "wuxing": "火", "tone": 2},
            },
            {
                "id": "LEX-U2",
                "char": "德",
                "source_name": "蕭德維",
                "ground_truth": {"kangxi_strokes": 15, "wuxing": "火"},
            },
            {
                "id": "LEX-U3",
                "char": "安",
                "source_name": "邱安廷",
                "ground_truth": {"kangxi_strokes": 6, "wuxing": "土"},
            },
        ],
        "l1_detector": [
            {
                "id": "DET-U1",
                "surname": "鄭",
                "given": "宏宇",
                "mode": "real",
                "parents": "鄭宏達,方怡芬",
                "expected_alert": True,
                "alert_type": "taboo",
            },
            {
                "id": "DET-U2",
                "surname": "呂",
                "given": "清澄",
                "mode": "real",
                "parents": "呂建華,孫美慧",
                "expected_alert": False,
                "alert_type": "taboo",
            },
            {
                "id": "DET-U3",
                "surname": "彭",
                "given": "明澈",
                "mode": "fiction",
                "cast": "鍾明遠,段青嵐",
                "expected_alert": True,
                "alert_type": "cast",
            },
            {
                "id": "DET-U4",
                "surname": "施",
                "given": "伯遠",
                "mode": "fiction",
                "cast": "廖青霜,傅長風",
                "expected_alert": False,
                "alert_type": "cast",
            },
        ],
        "e2e_cases": [
            {
                "id": "E2E-U1",
                "track": "A",
                "test_date": "2026-11-12",
                "test_parents": ["游振邦", "戴惠如"],
                "prompt": "請幫 2026 年 11 月 12 日出生的游姓女寶寶取名，爸媽是游振邦、戴惠如。",
                "must_pass_checks": ["走軌道 A", "避開振邦惠如"],
                "ground_truth_notes": "不可犯家諱",
            },
            {
                "id": "E2E-U2",
                "track": "B",
                "cast_existing": ["聶寒山", "秦秋水"],
                "prompt": "幫晚唐邊塞小說裡的落魄驛卒取一個帶寫實底層感的名字。",
                "must_pass_checks": ["走軌道 B", "隔離八字", "不給表字"],
                "ground_truth_notes": "不可全員進士腔",
            },
            {
                "id": "E2E-U3",
                "track": "C",
                "prompt": "請查資料庫裡明代出自《尚書》的真實歷史人物案例。",
                "must_pass_checks": ["執行 history_query.py", "不捏造人物"],
                "ground_truth_notes": "僅限資料庫實有者",
            },
        ],
    }


class TestBlindGate(unittest.TestCase):
    def test_vault_roundtrip_and_tamper_detection(self) -> None:
        key = b"k" * 32
        payload = {"secret": "丙午年測試", "nums": [1, 2, 3]}
        vault = blind_gate.encrypt_vault(payload, key)
        self.assertEqual(blind_gate.decrypt_vault(vault, key), payload)

        tampered = dict(vault)
        tampered["mac"] = "0" * 64
        with self.assertRaises(ValueError):
            blind_gate.decrypt_vault(tampered, key)

    def test_check_leakage_catches_seen_name_and_date(self) -> None:
        raw = _make_clean_raw_dataset()
        self.assertEqual(blind_gate.validate_no_leakage(raw), [])

        # 注入已見歷史人名（杜甫）與已見開發測試日期（2026-05-18）
        leaked = _make_clean_raw_dataset()
        leaked["e2e_cases"][0]["test_parents"].append("杜甫")
        leaked["l1_calendar"][0]["solar_date"] = "2026-05-18"
        errs = blind_gate.validate_no_leakage(leaked)
        self.assertTrue(any("杜甫" in e for e in errs))
        self.assertTrue(any("2026-05-18" in e for e in errs))

    def test_full_pipeline_seal_strip_score_ab_audit_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raw_path = tmp_dir / "raw_external.json"
            run_dir = tmp_dir / "run_01"
            raw_path.write_text(json.dumps(_make_clean_raw_dataset(), ensure_ascii=False), encoding="utf-8")

            # 1. seal（刪除明文輸入，不留下 sealed_blind.json）
            rc = blind_gate.cmd_seal(
                SimpleNamespace(
                    input=str(raw_path),
                    run_dir=str(run_dir),
                    sealed_ratio=0.34,
                    seed=42,
                    delete_input=True,
                    force=False,
                )
            )
            self.assertEqual(rc, 0)
            self.assertFalse(raw_path.exists())
            self.assertTrue((run_dir / "dev_blind.json").exists())
            self.assertTrue((run_dir / "sealed_blind.vault").exists())
            self.assertFalse((run_dir / "sealed_blind.json").exists())
            self.assertTrue((run_dir / "baseline_snapshot.json").exists())

            # 2. strip-for-solver（dev 應完全剝離 ground_truth 與 must_pass_checks）
            rc = blind_gate.cmd_strip_for_solver(
                SimpleNamespace(run_dir=str(run_dir), split="dev", phase="baseline")
            )
            self.assertEqual(rc, 0)
            stripped = json.loads((run_dir / "solver_prompts_dev_baseline.json").read_text(encoding="utf-8"))
            for c in stripped["cases"]:
                self.assertEqual(set(c.keys()), {"id", "track", "prompt"})

            # 3. score-l1（dev baseline & sealed baseline）
            self.assertEqual(
                blind_gate.cmd_score_l1(SimpleNamespace(run_dir=str(run_dir), split="dev", phase="baseline")), 0
            )
            self.assertEqual(
                blind_gate.cmd_score_l1(SimpleNamespace(run_dir=str(run_dir), split="sealed", phase="baseline")), 0
            )
            # 確認 sealed 沒有輸出 details 檔
            self.assertTrue((run_dir / "l1_dev_baseline.json").exists())
            self.assertTrue((run_dir / "l1_sealed_baseline_summary.json").exists())
            sealed_summary = json.loads((run_dir / "l1_sealed_baseline_summary.json").read_text(encoding="utf-8"))
            self.assertNotIn("details", sealed_summary)

            # 未通過 audit-tuning 前，應拒絕 sealed final 計分與導出
            self.assertEqual(
                blind_gate.cmd_score_l1(SimpleNamespace(run_dir=str(run_dir), split="sealed", phase="final")), 1
            )
            self.assertEqual(
                blind_gate.cmd_strip_for_solver(SimpleNamespace(run_dir=str(run_dir), split="sealed", phase="final")),
                1,
            )

            # 4. make-ab-blind & unblind-ab
            base_out = tmp_dir / "base_out.json"
            cand_out = tmp_dir / "cand_out.json"
            base_out.write_text(
                json.dumps({"outputs": [{"id": "E2E-U1", "output": "old1"}, {"id": "E2E-U2", "output": "old2"}]}),
                encoding="utf-8",
            )
            cand_out.write_text(
                json.dumps({"outputs": [{"id": "E2E-U1", "output": "new1"}, {"id": "E2E-U2", "output": "new2"}]}),
                encoding="utf-8",
            )
            self.assertEqual(
                blind_gate.cmd_make_ab_blind(
                    SimpleNamespace(run_dir=str(run_dir), baseline=str(base_out), candidate=str(cand_out), seed=7)
                ),
                0,
            )
            packet = json.loads((run_dir / "ab_blind_packet.json").read_text(encoding="utf-8"))
            judgments = {"judgments": []}
            for p in packet["pairs"]:
                winner = "Model_A" if p["Model_A"].startswith("new") else "Model_B"
                judgments["judgments"].append({"id": p["id"], "winner": winner, "reason": "better"})
            jpath = tmp_dir / "ab_judgments.json"
            jpath.write_text(json.dumps(judgments), encoding="utf-8")
            self.assertEqual(blind_gate.cmd_unblind_ab(SimpleNamespace(run_dir=str(run_dir), judgments=str(jpath))), 0)

            # 5. audit-tuning（模擬無違規且單元測試通過）
            fake_ok = SimpleNamespace(returncode=0, stdout="OK", stderr="")
            with mock.patch.object(blind_gate.subprocess, "run", return_value=fake_ok):
                self.assertEqual(blind_gate.cmd_audit_tuning(SimpleNamespace(run_dir=str(run_dir))), 0)

            # 6. audit-tuning 通過後，允許 sealed final 計分（第 2 次額度）；第 3 次應被鎖死拒絕
            self.assertEqual(
                blind_gate.cmd_score_l1(SimpleNamespace(run_dir=str(run_dir), split="dev", phase="final")), 0
            )
            self.assertEqual(
                blind_gate.cmd_score_l1(SimpleNamespace(run_dir=str(run_dir), split="sealed", phase="final")), 0
            )
            self.assertEqual(
                blind_gate.cmd_score_l1(SimpleNamespace(run_dir=str(run_dir), split="sealed", phase="final")), 1
            )

            # 7. verify-release（先測全過，再測過擬合分差 > 5% 應被擋）
            dev_e2e = tmp_dir / "dev_e2e.json"
            sealed_e2e = tmp_dir / "sealed_e2e.json"
            dev_e2e.write_text(json.dumps({"l2_score": 0.95, "l3_score": 0.90, "l4_score": 0.88, "fatal_count": 0}))
            sealed_e2e.write_text(json.dumps({"l2_score": 0.94, "l3_score": 0.88, "l4_score": 0.86, "fatal_count": 0}))
            self.assertEqual(
                blind_gate.cmd_verify_release(
                    SimpleNamespace(run_dir=str(run_dir), dev_e2e=str(dev_e2e), sealed_e2e=str(sealed_e2e), l1_only=False)
                ),
                0,
            )
            self.assertTrue((run_dir / "release_report.md").exists())

            # 過擬合情境：Dev 極高但 Sealed 驟降（分差 > 5%）應回傳 1
            sealed_overfit = tmp_dir / "sealed_overfit.json"
            sealed_overfit.write_text(
                json.dumps({"l2_score": 0.70, "l3_score": 0.65, "l4_score": 0.70, "fatal_count": 0})
            )
            self.assertEqual(
                blind_gate.cmd_verify_release(
                    SimpleNamespace(
                        run_dir=str(run_dir), dev_e2e=str(dev_e2e), sealed_e2e=str(sealed_overfit), l1_only=False
                    )
                ),
                1,
            )

    def test_audit_tuning_blocks_hardcoded_blind_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raw_path = tmp_dir / "raw.json"
            run_dir = tmp_dir / "run_hc"
            raw_path.write_text(json.dumps(_make_clean_raw_dataset(), ensure_ascii=False), encoding="utf-8")
            self.assertEqual(
                blind_gate.cmd_seal(
                    SimpleNamespace(
                        input=str(raw_path),
                        run_dir=str(run_dir),
                        sealed_ratio=0.34,
                        seed=42,
                        delete_input=False,
                        force=False,
                    )
                ),
                0,
            )

            # 模擬調優後有人把盲測人名「游振邦」硬編碼進 SKILL.md
            fake_curr = blind_gate.capture_skill_snapshot()
            first_key = next(iter(fake_curr["files"]))
            fake_curr["files"][first_key]["sha256"] = "modified"
            fake_curr["files"][first_key]["lines"] = fake_curr["files"][first_key]["lines"] + [
                "# hack: if name == '游振邦': reject()"
            ]
            fake_ok = SimpleNamespace(returncode=0, stdout="OK", stderr="")
            with (
                mock.patch.object(blind_gate, "capture_skill_snapshot", return_value=fake_curr),
                mock.patch.object(blind_gate.subprocess, "run", return_value=fake_ok),
            ):
                rc = blind_gate.cmd_audit_tuning(SimpleNamespace(run_dir=str(run_dir)))
            self.assertEqual(rc, 1)
            manifest = blind_gate.load_manifest(run_dir)
            self.assertFalse(manifest["results"]["audit_tuning"]["passed"])
            self.assertTrue(len(manifest["results"]["audit_tuning"]["hardcode_violations"]) >= 1)


if __name__ == "__main__":
    unittest.main()
