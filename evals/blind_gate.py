#!/usr/bin/env python3
"""chinese-naming 盲測門禁與防過擬合稽核腳本（純 Python 零外部依賴）。

強制把關四條鐵律與四層準確度評測：
1. 零資料洩漏（check-leakage / seal）：檢查外部盲測資料與已見清單零重疊、Dev 與 Sealed 互斥。
2. 三集隔離與封存（seal / score-l1）：70/30 分層切分，Sealed 立即加密封存（HMAC-SHA256 驗證）並刪除明文；
   僅限記憶體內解封計分，stdout 僅印出總分摘要，鎖定存取次數上限並留存稽核紀錄。
3. 角色隔離（strip-for-solver / make-ab-blind / unblind-ab）：自動剝離標準答案與 Rubric，
   並提供匿名隨機對調的 A/B 盲審打包與解盲計算勝率。
4. 反過擬合與回歸門禁（audit-tuning / verify-release）：不依賴 Git 的檔案快照 diff，
   自動掃描是否硬編碼盲測人名／日期、執行 tests/ 回歸測試，並檢查 |Dev - Sealed| <= 5% 與 Fatal == 0。
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import random
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

EVALS_DIR = Path(__file__).resolve().parent
ROOT_DIR = EVALS_DIR.parent
SKILL_DIR = ROOT_DIR / ".agents" / "skills" / "chinese-naming"
SCRIPTS_DIR = SKILL_DIR / "scripts"
SEEN_PATH = EVALS_DIR / "training_and_seen_names.json"

# 載入專案核心確定性引擎供 L1 自動評測直接呼叫
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import calendar_bazi  # noqa: E402
import name_evaluator  # noqa: E402


# ---------------------------------------------------------------------------
# 工具函式：雜湊、時間、純標準庫認證加密 Vault（SHA-256 CTR + HMAC-SHA256）
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(key + nonce + counter.to_bytes(8, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_vault(payload: dict[str, Any], key: bytes) -> dict[str, str]:
    plaintext = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    nonce = secrets.token_bytes(16)
    stream = _keystream(key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream))
    mac = hmac.new(key, nonce + ciphertext, hashlib.sha256).hexdigest()
    return {
        "version": "1",
        "alg": "SHA256-CTR-HMAC-SHA256",
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "mac": mac,
    }


def decrypt_vault(vault_obj: dict[str, str], key: bytes) -> dict[str, Any]:
    nonce = base64.b64decode(vault_obj["nonce"])
    ciphertext = base64.b64decode(vault_obj["ciphertext"])
    expected_mac = hmac.new(key, nonce + ciphertext, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_mac, vault_obj["mac"]):
        raise ValueError("Vault 完整性驗證失敗（HMAC 不符，檔案可能遭到竄改或金鑰錯誤）")
    stream = _keystream(key, nonce, len(ciphertext))
    plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream))
    return json.loads(plaintext.decode("utf-8"))


def load_key(run_dir: Path) -> bytes:
    key_path = run_dir / ".vault_key"
    if not key_path.exists():
        raise FileNotFoundError(f"找不到封存金鑰：{key_path}")
    return base64.b64decode(key_path.read_text(encoding="utf-8").strip())


def save_key(run_dir: Path, key: bytes) -> Path:
    key_path = run_dir / ".vault_key"
    key_path.write_text(base64.b64encode(key).decode("ascii") + "\n", encoding="utf-8")
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return key_path


def load_manifest(run_dir: Path) -> dict[str, Any]:
    mpath = run_dir / "manifest.json"
    if not mpath.exists():
        raise FileNotFoundError(f"找不到 manifest.json：{mpath}")
    return json.loads(mpath.read_text(encoding="utf-8"))


def save_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_sealed_in_memory(run_dir: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    vault_path = run_dir / "sealed_blind.vault"
    if not vault_path.exists():
        raise FileNotFoundError(f"找不到封存檔：{vault_path}")
    actual_hash = sha256_file(vault_path)
    if actual_hash != manifest["hashes"]["sealed_vault_sha256"]:
        raise ValueError("sealed_blind.vault SHA-256 與封存紀錄不符，疑似遭到竄改！")
    key = load_key(run_dir)
    vault_obj = json.loads(vault_path.read_text(encoding="utf-8"))
    return decrypt_vault(vault_obj, key)


# ---------------------------------------------------------------------------
# 鐵律 1：零資料洩漏與跨集互斥檢查
# ---------------------------------------------------------------------------


def load_seen_sets() -> dict[str, set[str]]:
    seen = json.loads(SEEN_PATH.read_text(encoding="utf-8"))
    return {
        "all_seen_full_names": set(seen["all_seen_full_names"]),
        "dev_and_unit_test_names": set(seen["buckets"]["dev_and_unit_test_names"]),
        "dev_and_unit_test_dates": set(seen["buckets"]["dev_and_unit_test_dates"]),
    }


def extract_dataset_entities(data: dict[str, Any]) -> dict[str, set[str]]:
    """從外部資料集中抽取出所有人名、日期與 ID，供洩漏與反硬編碼掃描使用。"""
    full_names: set[str] = set()
    cast_names: set[str] = set()
    dates: set[str] = set()
    ids: list[str] = []

    for item in data.get("l1_calendar", []):
        ids.append(item["id"])
        if item.get("solar_date"):
            dates.add(item["solar_date"])

    for item in data.get("l1_lexicon", []):
        ids.append(item["id"])
        if item.get("source_name"):
            full_names.add(item["source_name"])

    for item in data.get("l1_detector", []):
        ids.append(item["id"])
        fn = f"{item.get('surname', '')}{item.get('given', '')}".strip()
        if fn:
            full_names.add(fn)
        for p in _split_csv(item.get("parents", "")):
            full_names.add(p)
        for c in _split_csv(item.get("cast", "")):
            cast_names.add(c)

    for item in data.get("e2e_cases", []):
        ids.append(item["id"])
        if item.get("test_date"):
            dates.add(item["test_date"])
        for p in item.get("test_parents", []):
            full_names.add(p)
        for cand in item.get("candidate_names_to_eval", []):
            full_names.add(cand)
        for c in item.get("cast_existing", []):
            cast_names.add(c)

    return {
        "full_names": full_names,
        "cast_names": cast_names,
        "dates": dates,
        "ids": set(ids),
        "duplicate_ids": {x for x in ids if ids.count(x) > 1},
    }


def _split_csv(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    return [x.strip() for x in str(val).replace("、", ",").replace("，", ",").split(",") if x.strip()]


def validate_no_leakage(data: dict[str, Any]) -> list[str]:
    seen = load_seen_sets()
    ent = extract_dataset_entities(data)
    errors: list[str] = []

    for dup in sorted(ent["duplicate_ids"]):
        errors.append(f"資料集內部 ID 重複：{dup}")

    for name in sorted(ent["full_names"]):
        if name in seen["all_seen_full_names"]:
            errors.append(f"人名洩漏：「{name}」已存在於 training_and_seen_names.json")

    for cname in sorted(ent["cast_names"]):
        if cname in seen["dev_and_unit_test_names"]:
            errors.append(f"既有角色洩漏：「{cname}」與開發測試人名重複")

    for d in sorted(ent["dates"]):
        if d in seen["dev_and_unit_test_dates"]:
            errors.append(f"日期洩漏：「{d}」已存在於開發測試日期清單")

    return errors


# ---------------------------------------------------------------------------
# 檔案快照（不依賴 Git 的調優 Diff 基準）
# ---------------------------------------------------------------------------


TRACKED_SUFFIXES = {".py", ".md", ".json"}


def capture_skill_snapshot() -> dict[str, Any]:
    files: dict[str, Any] = {}
    for p in sorted(SKILL_DIR.rglob("*")):
        if not p.is_file():
            continue
        if "__pycache__" in p.parts or p.suffix not in TRACKED_SUFFIXES:
            continue
        rel = p.relative_to(ROOT_DIR).as_posix()
        text = p.read_text(encoding="utf-8")
        files[rel] = {
            "sha256": sha256_bytes(text.encode("utf-8")),
            "lines": text.splitlines(),
        }
    return {"captured_at": now_iso(), "root": str(SKILL_DIR), "files": files}


# ---------------------------------------------------------------------------
# 子指令 1：check-leakage
# ---------------------------------------------------------------------------


def cmd_check_leakage(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    errors = validate_no_leakage(data)
    if errors:
        print("❌ 零洩漏檢查失敗：")
        for e in errors:
            print(f"  - {e}")
        return 1
    ent = extract_dataset_entities(data)
    print(
        f"✅ 零洩漏檢查通過！共 {len(ent['ids'])} 筆樣本"
        f"（{len(ent['full_names'])} 個不重複人名、{len(ent['dates'])} 個日期，與訓練／已見清單 0 重疊）。"
    )
    return 0


# ---------------------------------------------------------------------------
# 子指令 2：seal（零洩漏驗收＋分層 70/30 切分＋加密封存＋基準快照）
# ---------------------------------------------------------------------------


def _stratified_split(items: list[dict[str, Any]], sealed_ratio: float, rng: random.Random) -> tuple[list, list]:
    if not items:
        return [], []
    shuffled = list(items)
    rng.shuffle(shuffled)
    if len(shuffled) == 1:
        return shuffled, []
    n_sealed = max(1, round(len(shuffled) * sealed_ratio))
    if n_sealed >= len(shuffled):
        n_sealed = len(shuffled) - 1
    return shuffled[n_sealed:], shuffled[:n_sealed]


def cmd_seal(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    run_dir = Path(args.run_dir)
    if (run_dir / "manifest.json").exists() and not args.force:
        print(f"❌ 封存目錄已存在：{run_dir}（為防覆寫稽核紀錄，請使用新目錄或加 --force）")
        return 1

    raw = json.loads(input_path.read_text(encoding="utf-8"))
    leak_errors = validate_no_leakage(raw)
    if leak_errors:
        print("❌ 封存中止：偵測到資料洩漏！")
        for e in leak_errors:
            print(f"  - {e}")
        return 1

    rng = random.Random(args.seed)
    buckets = ("l1_calendar", "l1_lexicon", "l1_detector", "e2e_cases")
    dev_data: dict[str, Any] = {"meta": {**raw.get("meta", {}), "split": "dev_blind"}}
    sealed_data: dict[str, Any] = {"meta": {**raw.get("meta", {}), "split": "sealed_blind"}}

    for b in buckets:
        dev_items, sealed_items = _stratified_split(raw.get(b, []), args.sealed_ratio, rng)
        dev_data[b] = dev_items
        sealed_data[b] = sealed_items

    # 雙重驗證 Dev 與 Sealed 零重疊
    dev_ent = extract_dataset_entities(dev_data)
    sealed_ent = extract_dataset_entities(sealed_data)
    overlap_ids = dev_ent["ids"] & sealed_ent["ids"]
    overlap_names = dev_ent["full_names"] & sealed_ent["full_names"]
    overlap_dates = dev_ent["dates"] & sealed_ent["dates"]
    if overlap_ids or overlap_names or overlap_dates:
        print("❌ 切分後偵測到 Dev 與 Sealed 重疊，請確保原始資料集內的人名與日期不跨題重複：")
        if overlap_ids:
            print(f"  - 重疊 ID：{sorted(overlap_ids)}")
        if overlap_names:
            print(f"  - 重疊人名：{sorted(overlap_names)}")
        if overlap_dates:
            print(f"  - 重疊日期：{sorted(overlap_dates)}")
        return 1

    run_dir.mkdir(parents=True, exist_ok=True)
    dev_path = run_dir / "dev_blind.json"
    vault_path = run_dir / "sealed_blind.vault"
    snap_path = run_dir / "baseline_snapshot.json"

    # 確保不殘留任何明文 sealed 檔
    plain_sealed = run_dir / "sealed_blind.json"
    if plain_sealed.exists():
        plain_sealed.unlink()

    dev_path.write_text(json.dumps(dev_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    key = secrets.token_bytes(32)
    save_key(run_dir, key)
    vault_obj = encrypt_vault(sealed_data, key)
    vault_path.write_text(json.dumps(vault_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    snapshot = capture_skill_snapshot()
    snap_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "created_at": now_iso(),
        "seed": args.seed,
        "sealed_ratio": args.sealed_ratio,
        "counts": {
            "dev": {b: len(dev_data[b]) for b in buckets},
            "sealed": {b: len(sealed_data[b]) for b in buckets},
        },
        "hashes": {
            "dev_blind_sha256": sha256_file(dev_path),
            "sealed_vault_sha256": sha256_file(vault_path),
            "baseline_snapshot_sha256": sha256_file(snap_path),
            "seen_exclusion_sha256": sha256_file(SEEN_PATH),
        },
        "sealed_budget": {
            "l1_max_runs": 2,
            "l1_runs_used": 0,
            "e2e_export_max_runs": 2,
            "e2e_export_runs_used": 0,
            "judge_export_max_runs": 2,
            "judge_export_runs_used": 0,
        },
        "results": {
            "l1_dev_baseline": None,
            "l1_dev_final": None,
            "l1_sealed_baseline": None,
            "l1_sealed_final": None,
            "ab_unblind": None,
            "audit_tuning": None,
        },
        "audit_log": [
            {"time": now_iso(), "event": "SEALED", "detail": f"dev={len(dev_ent['ids'])}, sealed={len(sealed_ent['ids'])}"}
        ],
    }
    save_manifest(run_dir, manifest)

    if args.delete_input:
        input_path.unlink()

    print(f"✅ 盲測集已完成零洩漏驗證與加密封存：{run_dir}")
    print(f"  - dev_blind.json：{manifest['counts']['dev']}")
    print(f"  - sealed_blind.vault（已加密封存，無明文）：{manifest['counts']['sealed']}")
    print(f"  - baseline_snapshot.json：已鎖定 {len(snapshot['files'])} 個 Skill 檔案雜湊")
    if args.delete_input:
        print(f"  - 已刪除原始輸入明文：{input_path}")
    return 0


# ---------------------------------------------------------------------------
# 子指令 3：strip-for-solver（剝離標準答案與 Rubric）
# ---------------------------------------------------------------------------


def cmd_strip_for_solver(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)

    if args.split == "dev":
        data = json.loads((run_dir / "dev_blind.json").read_text(encoding="utf-8"))
    else:
        budget = manifest["sealed_budget"]
        if args.phase == "final" and not (manifest["results"].get("audit_tuning") or {}).get("passed"):
            print("❌ 拒絕導出 sealed final 題目：請先通過 `audit-tuning` 檢查！")
            return 1
        if budget["e2e_export_runs_used"] >= budget["e2e_export_max_runs"]:
            print("❌ Sealed E2E 導出額度已用盡（上限 2 次：baseline + final），拒絕超次解封！")
            return 1
        data = load_sealed_in_memory(run_dir, manifest)
        budget["e2e_export_runs_used"] += 1
        manifest["audit_log"].append(
            {"time": now_iso(), "event": "STRIP_SEALED_FOR_SOLVER", "phase": args.phase}
        )
        save_manifest(run_dir, manifest)

    stripped = []
    for case in data.get("e2e_cases", []):
        stripped.append(
            {
                "id": case["id"],
                "track": case.get("track", ""),
                "prompt": case["prompt"],
            }
        )

    out_path = run_dir / f"solver_prompts_{args.split}_{args.phase}.json"
    out_path.write_text(
        json.dumps(
            {
                "meta": {
                    "split": args.split,
                    "phase": args.phase,
                    "notice": "本檔案已由 blind_gate.py 剝離所有標準答案與 Rubric，專供 Solver Subagent 盲測作答。",
                },
                "cases": stripped,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"✅ 已產出脫敏盲測題目檔：{out_path}（共 {len(stripped)} 題，已剝離 ground_truth 與 must_pass_checks）")
    return 0


def cmd_export_for_judge(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)

    if args.split == "dev":
        data = json.loads((run_dir / "dev_blind.json").read_text(encoding="utf-8"))
    else:
        budget = manifest["sealed_budget"]
        if args.phase == "final" and not (manifest["results"].get("audit_tuning") or {}).get("passed"):
            print("❌ 拒絕導出 sealed final 評審題庫：請先通過 `audit-tuning` 檢查！")
            return 1
        if budget.get("judge_export_runs_used", 0) >= budget.get("judge_export_max_runs", 2):
            print("❌ Sealed Judge 導出額度已用盡（上限 2 次：baseline + final），拒絕超次解封！")
            return 1
        data = load_sealed_in_memory(run_dir, manifest)
        budget["judge_export_runs_used"] = budget.get("judge_export_runs_used", 0) + 1
        manifest["audit_log"].append(
            {"time": now_iso(), "event": "EXPORT_SEALED_FOR_JUDGE", "phase": args.phase}
        )
        save_manifest(run_dir, manifest)

    out_path = run_dir / f"judge_rubric_{args.split}_{args.phase}.json"
    out_path.write_text(
        json.dumps(
            {
                "meta": {
                    "split": args.split,
                    "phase": args.phase,
                    "notice": "僅供獨立 Judge Subagent 評分使用。若為 sealed，Judge 回傳主代理時僅准回報匯總分數 JSON，嚴禁洩漏任何題目細節！",
                },
                "e2e_cases": data.get("e2e_cases", []),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"✅ 已產出評審專用 Rubric 檔：{out_path}（共 {len(data.get('e2e_cases', []))} 題）")
    return 0


# ---------------------------------------------------------------------------
# 子指令 4：score-l1（確定性引擎自動化計分）
# ---------------------------------------------------------------------------


def _parse_hhmm_dt(s: str) -> dt.datetime:
    return dt.datetime.strptime(s.strip(), "%Y-%m-%d %H:%M")


def _score_l1_calendar(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not cases:
        return {"total": 0, "passed": 0, "accuracy": 1.0, "fatal": 0}, []

    passed = 0
    fatal = 0
    details: list[dict[str, Any]] = []

    for c in cases:
        cid = c["id"]
        gt = c["ground_truth"]
        try:
            s_date = dt.date.fromisoformat(c["solar_date"])
            res = calendar_bazi.compute_chart(
                solar_date=s_date,
                time_str=c.get("time", "unknown"),
                lon=float(c.get("lon", 121.56)),
                late_zi_next_day=bool(c.get("late_zi_next_day", False)),
            )
        except Exception as exc:
            fatal += 1
            details.append({"id": cid, "passed": False, "fatal": True, "errors": [f"引擎例外：{exc}"]})
            continue

        errs: list[str] = []
        lunar = res["lunar"]
        for k in ("lunar_year", "lunar_month", "lunar_day", "is_leap"):
            if k in gt and lunar.get(k) != gt[k]:
                errs.append(f"{k}: got={lunar.get(k)} expected={gt[k]}")

        pillars = res["bazi"]["pillars"]
        for pkey, gkey in (("year", "year_gz"), ("month", "month_gz"), ("day", "day_gz"), ("hour", "hour_gz")):
            if gkey in gt:
                actual_gz = (pillars.get(pkey) or {}).get("ganzhi")
                if actual_gz != gt[gkey]:
                    errs.append(f"{gkey}: got={actual_gz} expected={gt[gkey]}")

        if "nearest_term_name" in gt and "nearest_term_time" in gt:
            st = res["solar_terms"]
            candidates = [st["prev_term"], st["next_term"]]
            matched = [t for t in candidates if t["name"] == gt["nearest_term_name"]]
            if not matched:
                errs.append(
                    f"nearest_term_name: expected={gt['nearest_term_name']} not in {[t['name'] for t in candidates]}"
                )
            else:
                diff_min = abs((_parse_hhmm_dt(matched[0]["time"]) - _parse_hhmm_dt(gt["nearest_term_time"])).total_seconds()) / 60.0
                if diff_min > 3.0:
                    errs.append(f"nearest_term_time 誤差 {diff_min:.1f} 分鐘（> 3 分鐘）：got={matched[0]['time']} expected={gt['nearest_term_time']}")

        ok = len(errs) == 0
        if ok:
            passed += 1
        else:
            fatal += 1
        details.append({"id": cid, "passed": ok, "fatal": not ok, "errors": errs})

    return {
        "total": len(cases),
        "passed": passed,
        "accuracy": round(passed / len(cases), 4),
        "fatal": fatal,
    }, details


def _score_l1_lexicon(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not cases:
        return {"total": 0, "found": 0, "coverage": 1.0, "attr_precision": 1.0, "accuracy": 1.0}, []

    data = name_evaluator.load_data()
    kx = data["kangxi"]

    found = 0
    attr_checked = 0
    attr_correct = 0
    details: list[dict[str, Any]] = []

    for c in cases:
        ch = c["char"]
        gt = c.get("ground_truth", {})
        info = name_evaluator.lookup_char(ch, kx)
        if info is None:
            details.append({"id": c["id"], "char": ch, "found": False, "errors": ["OOV（字典缺字）"]})
            continue
        found += 1
        errs: list[str] = []
        key_map = {
            "kangxi_strokes": "kx",
            "kx": "kx",
            "radical": "rad",
            "rad": "rad",
            "wuxing": "wx",
            "wx": "wx",
            "pinyin": "py",
            "py": "py",
            "tone": "tone",
        }
        for k, actual_k in key_map.items():
            if k in gt:
                attr_checked += 1
                if info.get(actual_k) == gt[k]:
                    attr_correct += 1
                else:
                    errs.append(f"{k}: got={info.get(actual_k)} expected={gt[k]}")
        details.append({"id": c["id"], "char": ch, "found": True, "errors": errs})

    coverage = found / len(cases)
    attr_prec = (attr_correct / attr_checked) if attr_checked else 1.0
    acc = 0.5 * coverage + 0.5 * attr_prec
    return {
        "total": len(cases),
        "found": found,
        "coverage": round(coverage, 4),
        "attr_precision": round(attr_prec, 4),
        "accuracy": round(acc, 4),
    }, details


def _detect_alert_fired(res: dict[str, Any], alert_type: str) -> bool:
    homophone = bool(res.get("phonetics_and_form", {}).get("homophone_alerts"))
    cast_hit = bool(res.get("phonetics_and_form", {}).get("cast_collisions"))
    taboo = not res.get("family_and_taboo", {}).get("passed", True)
    cliche = bool(res.get("cliche_alerts"))
    linkage = bool(
        res.get("bazi_and_linkage", {}).get("linkage_alerts")
        or res.get("bazi_and_linkage", {}).get("hard_reject_by_linkage")
    )
    mapping = {
        "homophone": homophone,
        "cast": cast_hit,
        "taboo": taboo,
        "cliche": cliche,
        "linkage": linkage,
        "any": homophone or cast_hit or taboo or cliche or linkage,
    }
    return mapping.get(alert_type, mapping["any"])


def _score_l1_detector(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not cases:
        return {"total": 0, "tp": 0, "fp": 0, "tn": 0, "fn": 0, "precision": 1.0, "recall": 1.0, "f1": 1.0}, []

    tp = fp = tn = fn = 0
    details: list[dict[str, Any]] = []

    for c in cases:
        mode = c.get("mode", "real")
        parents_raw = c.get("parents")
        parents_str = ",".join(_split_csv(parents_raw)) if parents_raw else None
        res = name_evaluator.evaluate_name(
            surname=c["surname"],
            given=c["given"],
            mode=mode,
            alignment=c.get("alignment", "good"),
            include_wuge=bool(c.get("wuge", False)),
            favorable=_split_csv(c.get("favorable", "")) or None,
            unfavorable=_split_csv(c.get("unfavorable", "")) or None,
            avoid_branches=_split_csv(c.get("avoid_branches", "")) or None,
            bonus_branches=_split_csv(c.get("bonus_branches", "")) or None,
            parents=parents_str,
            generation_char=c.get("generation_char") or None,
            cast_names=_split_csv(c.get("cast", "")) or None,
        )
        alert_type = c.get("alert_type", "any")
        fired = _detect_alert_fired(res, alert_type)
        expected = bool(c["expected_alert"])

        if expected and fired:
            tp += 1
            outcome = "TP"
        elif not expected and fired:
            fp += 1
            outcome = "FP"
        elif not expected and not fired:
            tn += 1
            outcome = "TN"
        else:
            fn += 1
            outcome = "FN"

        details.append(
            {
                "id": c["id"],
                "full_name": f"{c['surname']}{c['given']}",
                "alert_type": alert_type,
                "expected": expected,
                "fired": fired,
                "outcome": outcome,
            }
        )

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0

    return {
        "total": len(cases),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
    }, details


def cmd_score_l1(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)
    split = args.split
    phase = args.phase

    if split == "dev":
        dataset = json.loads((run_dir / "dev_blind.json").read_text(encoding="utf-8"))
    else:
        budget = manifest["sealed_budget"]
        if phase == "final" and not (manifest["results"].get("audit_tuning") or {}).get("passed"):
            print("❌ 拒絕執行 sealed final 計分：請先通過 `audit-tuning` 檢查！")
            return 1
        if budget["l1_runs_used"] >= budget["l1_max_runs"]:
            print("❌ Sealed L1 評測額度已用盡（上限 2 次：baseline + final），拒絕超次解封！")
            return 1
        dataset = load_sealed_in_memory(run_dir, manifest)
        budget["l1_runs_used"] += 1
        manifest["audit_log"].append({"time": now_iso(), "event": "SCORE_L1_SEALED", "phase": phase})

    cal_summary, cal_details = _score_l1_calendar(dataset.get("l1_calendar", []))
    lex_summary, lex_details = _score_l1_lexicon(dataset.get("l1_lexicon", []))
    det_summary, det_details = _score_l1_detector(dataset.get("l1_detector", []))

    # 依實際有題目的子項動態歸一化權重（完整三項時為 0.40 / 0.30 / 0.30）
    weights = [
        (0.40 if cal_summary["total"] > 0 else 0.0, cal_summary["accuracy"]),
        (0.30 if lex_summary["total"] > 0 else 0.0, lex_summary["accuracy"]),
        (0.30 if det_summary["total"] > 0 else 0.0, det_summary["f1"]),
    ]
    w_sum = sum(w for w, _ in weights)
    l1_score = round(sum(w * v for w, v in weights) / w_sum, 4) if w_sum else 1.0

    summary = {
        "scored_at": now_iso(),
        "split": split,
        "phase": phase,
        "l1_score": l1_score,
        "l1_pct": round(l1_score * 100, 2),
        "fatal_count": cal_summary["fatal"],
        "calendar": cal_summary,
        "lexicon": lex_summary,
        "detector": det_summary,
    }

    manifest["results"][f"l1_{split}_{phase}"] = summary
    save_manifest(run_dir, manifest)

    if split == "dev":
        report_path = run_dir / f"l1_dev_{phase}.json"
        report_path.write_text(
            json.dumps(
                {
                    "summary": summary,
                    "details": {
                        "calendar": cal_details,
                        "lexicon": lex_details,
                        "detector": det_details,
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"📊 L1 評測完成（dev / {phase}）— 詳細診斷已存於 {report_path}")
    else:
        summary_path = run_dir / f"l1_sealed_{phase}_summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"🔒 L1 封存評測完成（sealed / {phase}，僅輸出總分摘要，零明細洩漏）— 已存於 {summary_path}")

    print(
        f"  L1 綜合：{summary['l1_pct']}% | "
        f"曆法 Acc_cal={round(cal_summary['accuracy']*100, 2)}% (Fatal={cal_summary['fatal']}) | "
        f"字庫 Acc_lex={round(lex_summary['accuracy']*100, 2)}% (Cov={round(lex_summary['coverage']*100, 2)}%) | "
        f"偵測 F1={round(det_summary['f1']*100, 2)}% (P={round(det_summary['precision']*100, 2)}%, R={round(det_summary['recall']*100, 2)}%)"
    )
    return 0


# ---------------------------------------------------------------------------
# 子指令 5 & 6：make-ab-blind / unblind-ab（L4 匿名 A/B 對決）
# ---------------------------------------------------------------------------


def cmd_make_ab_blind(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    base_data = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    cand_data = json.loads(Path(args.candidate).read_text(encoding="utf-8"))

    base_map = {x["id"]: x["output"] for x in base_data["outputs"]}
    cand_map = {x["id"]: x["output"] for x in cand_data["outputs"]}
    common_ids = sorted(set(base_map) & set(cand_map))
    if not common_ids:
        print("❌ baseline 與 candidate 沒有共同的題目 ID")
        return 1

    rng = random.Random(args.seed if args.seed is not None else secrets.randbits(32))
    packet = []
    mapping = {}
    for cid in common_ids:
        if rng.random() < 0.5:
            model_a, model_b = base_map[cid], cand_map[cid]
            mapping[cid] = {"Model_A": "baseline", "Model_B": "candidate"}
        else:
            model_a, model_b = cand_map[cid], base_map[cid]
            mapping[cid] = {"Model_A": "candidate", "Model_B": "baseline"}
        packet.append({"id": cid, "Model_A": model_a, "Model_B": model_b})

    key = load_key(run_dir)
    (run_dir / "ab_key.vault").write_text(
        json.dumps(encrypt_vault({"mapping": mapping}, key), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    out_path = run_dir / "ab_blind_packet.json"
    out_path.write_text(
        json.dumps(
            {
                "meta": {"notice": "Model_A 與 Model_B 已每題獨立隨機打亂，請 Judge 僅就品質盲選 Model_A / Model_B / tie。"},
                "pairs": packet,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"✅ 已產出匿名 A/B 盲審包：{out_path}（共 {len(packet)} 組，對照表已加密存於 ab_key.vault）")
    return 0


def cmd_unblind_ab(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)
    key = load_key(run_dir)
    ab_map = decrypt_vault(json.loads((run_dir / "ab_key.vault").read_text(encoding="utf-8")), key)["mapping"]
    judgments = json.loads(Path(args.judgments).read_text(encoding="utf-8"))["judgments"]

    wins = losses = ties = 0
    for j in judgments:
        cid = j["id"]
        winner = j["winner"]
        if cid not in ab_map:
            continue
        if winner == "tie":
            ties += 1
        elif ab_map[cid].get(winner) == "candidate":
            wins += 1
        elif ab_map[cid].get(winner) == "baseline":
            losses += 1

    decisive = wins + losses
    win_rate = round((wins / decisive), 4) if decisive else 0.5
    res = {
        "total": wins + losses + ties,
        "candidate_wins": wins,
        "baseline_wins": losses,
        "ties": ties,
        "win_rate": win_rate,
        "win_rate_pct": round(win_rate * 100, 2),
        "passed": win_rate >= 0.60,
    }
    manifest["results"]["ab_unblind"] = res
    save_manifest(run_dir, manifest)

    status = "✅ PASS" if res["passed"] else "⚠️ 未達 60% 勝率門檻"
    print(f"{status} | A/B 解盲結果：Candidate 勝 {wins}、Baseline 勝 {losses}、平手 {ties}（非平手勝率 {res['win_rate_pct']}%）")
    return 0 if res["passed"] else 1


# ---------------------------------------------------------------------------
# 子指令 7：audit-tuning（反硬編碼掃描＋自動單元測試回歸）
# ---------------------------------------------------------------------------


def cmd_audit_tuning(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)
    snapshot = json.loads((run_dir / "baseline_snapshot.json").read_text(encoding="utf-8"))
    prev_files = snapshot["files"]
    curr_files = capture_skill_snapshot()["files"]

    # 收集 dev 與 sealed（記憶體內）所有盲測敏感詞（全名與日期）
    dev_data = json.loads((run_dir / "dev_blind.json").read_text(encoding="utf-8"))
    sealed_data = load_sealed_in_memory(run_dir, manifest)
    dev_ent = extract_dataset_entities(dev_data)
    sealed_ent = extract_dataset_entities(sealed_data)

    forbidden_tokens: set[str] = (
        {n for n in (dev_ent["full_names"] | sealed_ent["full_names"]) if len(n) >= 2}
        | dev_ent["dates"]
        | sealed_ent["dates"]
    )

    changed_files: list[str] = []
    violations: list[str] = []

    for rel, curr_info in sorted(curr_files.items()):
        prev_info = prev_files.get(rel)
        if prev_info and prev_info["sha256"] == curr_info["sha256"]:
            continue
        changed_files.append(rel)

        # 單字字典檔（kangxi_wuxing_dict.json）允許系統性擴充單字，但仍不可寫入完整盲測全名或日期
        prev_line_set = set(prev_info["lines"]) if prev_info else set()
        added_lines = [ln for ln in curr_info["lines"] if ln not in prev_line_set]

        for line in added_lines:
            for tok in forbidden_tokens:
                if tok in line:
                    # 避免把 sealed 的 token 原樣印出造成洩漏
                    label = tok if (tok in dev_ent["full_names"] or tok in dev_ent["dates"]) else "<SEALED_TOKEN>"
                    violations.append(f"{rel} 新增行疑似硬編碼盲測資料（{label}）")

    # 執行既有單元測試（須 100% 通過）
    test_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
    )
    tests_passed = test_proc.returncode == 0

    passed = (len(violations) == 0) and tests_passed
    audit_result = {
        "audited_at": now_iso(),
        "changed_files": changed_files,
        "hardcode_violations": violations,
        "unit_tests_passed": tests_passed,
        "passed": passed,
    }
    manifest["results"]["audit_tuning"] = audit_result
    manifest["audit_log"].append({"time": now_iso(), "event": "AUDIT_TUNING", "passed": passed})
    save_manifest(run_dir, manifest)

    if violations:
        print("❌ 偵測到疑似硬編碼盲測資料（違反鐵律 4）：")
        for v in violations:
            print(f"  - {v}")
    if not tests_passed:
        print("❌ 既有單元測試未全數通過：")
        print(test_proc.stderr[-1500:] if test_proc.stderr else test_proc.stdout[-1500:])

    if passed:
        print(f"✅ 調優稽核通過！變動檔案 {len(changed_files)} 個、0 筆硬編碼違規、單元測試 100% 通過。")
        return 0
    return 1


# ---------------------------------------------------------------------------
# 子指令 8：verify-release（四層綜合準確度與發布門檻總檢核）
# ---------------------------------------------------------------------------


def _compute_composite(l1: float, e2e: dict[str, Any] | None) -> dict[str, Any]:
    if e2e is None:
        return {"mode": "l1_only", "l1": l1, "composite": l1, "fatal": 0}
    l2 = float(e2e["l2_score"])
    l3 = float(e2e["l3_score"])
    l4 = float(e2e["l4_score"])
    comp = round(0.35 * l1 + 0.30 * l2 + 0.25 * l3 + 0.10 * l4, 4)
    return {
        "mode": "full",
        "l1": l1,
        "l2": l2,
        "l3": l3,
        "l4": l4,
        "composite": comp,
        "fatal": int(e2e.get("fatal_count", 0)),
    }


def cmd_verify_release(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)
    res = manifest["results"]

    audit = res.get("audit_tuning")
    l1_dev = res.get("l1_dev_final") or res.get("l1_dev_baseline")
    l1_sealed_base = res.get("l1_sealed_baseline")
    l1_sealed_final = res.get("l1_sealed_final")

    failures: list[str] = []
    if not audit or not audit.get("passed"):
        failures.append("尚未通過 `audit-tuning`（防硬編碼＋單元測試回歸檢查）")
    if not l1_dev or not l1_sealed_final:
        failures.append("缺少 `score-l1` 的 dev 或 sealed final 成績")

    dev_e2e = json.loads(Path(args.dev_e2e).read_text(encoding="utf-8")) if args.dev_e2e else None
    sealed_e2e = json.loads(Path(args.sealed_e2e).read_text(encoding="utf-8")) if args.sealed_e2e else None

    if not args.l1_only and (dev_e2e is None or sealed_e2e is None):
        failures.append("未提供 `--dev-e2e` 與 `--sealed-e2e` 評分檔（若僅驗收 L1 請明確加 `--l1-only`）")

    if failures:
        print("❌ 發布門禁檢核中止：")
        for f in failures:
            print(f"  - {f}")
        return 1

    dev_m = _compute_composite(l1_dev["l1_score"], dev_e2e)
    sealed_m = _compute_composite(l1_sealed_final["l1_score"], sealed_e2e)

    total_fatal = (
        l1_dev["fatal_count"]
        + l1_sealed_final["fatal_count"]
        + dev_m["fatal"]
        + sealed_m["fatal"]
    )
    overfit_gap = round(abs(dev_m["composite"] - sealed_m["composite"]), 4)

    gate_checks = [
        ("Hard Veto 致命錯誤率 = 0%", total_fatal == 0, f"fatal={total_fatal}"),
        ("L1 封存終測 >= 95%", sealed_m["l1"] >= 0.95, f"{round(sealed_m['l1']*100, 2)}%"),
        ("綜合準確度（Sealed）>= 85%", sealed_m["composite"] >= 0.85, f"{round(sealed_m['composite']*100, 2)}%"),
        ("防過擬合 |Dev - Sealed| <= 5%", overfit_gap <= 0.05, f"gap={round(overfit_gap*100, 2)}%"),
    ]
    if sealed_m["mode"] == "full":
        gate_checks.extend(
            [
                ("L2 協議遵循與零幻覺率 >= 90%", sealed_m["l2"] >= 0.90, f"{round(sealed_m['l2']*100, 2)}%"),
                ("L3 端對端達標率 >= 80%", sealed_m["l3"] >= 0.80, f"{round(sealed_m['l3']*100, 2)}%"),
                ("L4 文化審美品質 >= 80%", sealed_m["l4"] >= 0.80, f"{round(sealed_m['l4']*100, 2)}%"),
            ]
        )
    if l1_sealed_base is not None:
        gate_checks.append(
            (
                "Sealed L1 無退化（Final >= Baseline）",
                l1_sealed_final["l1_score"] >= l1_sealed_base["l1_score"],
                f"base={l1_sealed_base['l1_pct']}% -> final={l1_sealed_final['l1_pct']}%",
            )
        )
    if res.get("ab_unblind") is not None:
        ab = res["ab_unblind"]
        gate_checks.append(("A/B 匿名對決勝率 >= 60%", ab["passed"], f"{ab['win_rate_pct']}%"))

    all_ok = all(ok for _, ok, _ in gate_checks)

    lines = [
        "# 盲測發布門禁驗收報告（Release Gate Report）",
        "",
        f"- **驗收時間**：{now_iso()}",
        f"- **最終判定**：{'✅ PASS（准予發布）' if all_ok else '❌ FAIL（退回修正）'}",
        f"- **Dev Composite**：{round(dev_m['composite']*100, 2)}%｜**Sealed Composite**：{round(sealed_m['composite']*100, 2)}%｜**分差**：{round(overfit_gap*100, 2)}%",
        "",
        "| 門檻項目 | 判定 | 實測數值 |",
        "| :--- | :---: | :--- |",
    ]
    for title, ok, val in gate_checks:
        lines.append(f"| {title} | {'✅ PASS' if ok else '❌ FAIL'} | {val} |")

    report_path = run_dir / "release_report.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n".join(lines))
    print(f"\n📄 報告已寫入：{report_path}")
    return 0 if all_ok else 1


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="chinese-naming 盲測門禁與防過擬合稽核腳本")
    sub = p.add_subparsers(dest="command", required=True)

    p_chk = sub.add_parser("check-leakage", help="檢查外部資料集與已見清單是否零重疊")
    p_chk.add_argument("--input", required=True)
    p_chk.set_defaults(func=cmd_check_leakage)

    p_seal = sub.add_parser("seal", help="零洩漏驗證後 70/30 分層切分並加密封存 sealed_blind")
    p_seal.add_argument("--input", required=True)
    p_seal.add_argument("--run-dir", required=True)
    p_seal.add_argument("--sealed-ratio", type=float, default=0.30)
    p_seal.add_argument("--seed", type=int, default=42)
    p_seal.add_argument("--delete-input", action="store_true", help="封存成功後刪除原始輸入明文")
    p_seal.add_argument("--force", action="store_true", help="覆寫既有 run-dir")
    p_seal.set_defaults(func=cmd_seal)

    p_strip = sub.add_parser("strip-for-solver", help="產出剝離標準答案與 Rubric 的純題目檔")
    p_strip.add_argument("--run-dir", required=True)
    p_strip.add_argument("--split", choices=["dev", "sealed"], required=True)
    p_strip.add_argument("--phase", choices=["baseline", "final"], default="baseline")
    p_strip.set_defaults(func=cmd_strip_for_solver)

    p_judge = sub.add_parser("export-for-judge", help="產出獨立 Judge Subagent 專用的 E2E Rubric 評分包（sealed 限額並記帳）")
    p_judge.add_argument("--run-dir", required=True)
    p_judge.add_argument("--split", choices=["dev", "sealed"], required=True)
    p_judge.add_argument("--phase", choices=["baseline", "final"], default="baseline")
    p_judge.set_defaults(func=cmd_export_for_judge)

    p_l1 = sub.add_parser("score-l1", help="執行 L1 確定性引擎自動計分（sealed 僅印總分摘要）")
    p_l1.add_argument("--run-dir", required=True)
    p_l1.add_argument("--split", choices=["dev", "sealed"], required=True)
    p_l1.add_argument("--phase", choices=["baseline", "final"], default="baseline")
    p_l1.set_defaults(func=cmd_score_l1)

    p_ab = sub.add_parser("make-ab-blind", help="隨機對調並匿名打包 Baseline 與 Candidate 輸出")
    p_ab.add_argument("--run-dir", required=True)
    p_ab.add_argument("--baseline", required=True)
    p_ab.add_argument("--candidate", required=True)
    p_ab.add_argument("--seed", type=int, default=None)
    p_ab.set_defaults(func=cmd_make_ab_blind)

    p_unab = sub.add_parser("unblind-ab", help="解盲 A/B 評審結果並計算 Pairwise Win-Rate")
    p_unab.add_argument("--run-dir", required=True)
    p_unab.add_argument("--judgments", required=True)
    p_unab.set_defaults(func=cmd_unblind_ab)

    p_audit = sub.add_parser("audit-tuning", help="掃描調優 Diff 反硬編碼並執行 tests/ 回歸測試")
    p_audit.add_argument("--run-dir", required=True)
    p_audit.set_defaults(func=cmd_audit_tuning)

    p_ver = sub.add_parser("verify-release", help="彙總 L1–L4 成績並執行發布門檻與過擬合檢核")
    p_ver.add_argument("--run-dir", required=True)
    p_ver.add_argument("--dev-e2e", default=None)
    p_ver.add_argument("--sealed-e2e", default=None)
    p_ver.add_argument("--l1-only", action="store_true")
    p_ver.set_defaults(func=cmd_verify_release)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
