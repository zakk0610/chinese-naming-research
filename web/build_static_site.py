#!/usr/bin/env python3
"""將網頁前端與單一來源 Python 引擎／資料／Skill 手冊組裝成 GitHub Pages 靜態站點（_site/）。"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "web" / "static"

# 單一來源清單：從專案原始路徑原封不動複製到 _site/py/<rel_path>
PY_BUNDLE_FILES = [
    "web/__init__.py",
    "web/app/__init__.py",
    "web/app/engine.py",
    "web/app/llm_service.py",
    "web/app/server.py",
    ".agents/skills/chinese-naming/SKILL.md",
    ".agents/skills/chinese-naming/scripts/calendar_bazi.py",
    ".agents/skills/chinese-naming/scripts/name_evaluator.py",
    ".agents/skills/chinese-naming/scripts/history_query.py",
    ".agents/skills/chinese-naming/data/kangxi_wuxing_dict.json",
    ".agents/skills/chinese-naming/data/wuge_81_table.json",
    ".agents/skills/chinese-naming/data/zodiac_radicals.json",
    ".agents/skills/chinese-naming/data/trendy_and_taboo_words.json",
    ".agents/skills/chinese-naming/data/historical_figures_2000.json",
    ".agents/skills/chinese-naming/references/bazi_linkage_and_rules.md",
    ".agents/skills/chinese-naming/references/family_and_parents.md",
    ".agents/skills/chinese-naming/references/gender_and_neutral_naming.md",
    ".agents/skills/chinese-naming/references/scoring_and_ethics.md",
    ".agents/skills/chinese-naming/references/classics_lexicon.md",
    ".agents/skills/chinese-naming/references/fiction_worldbuilding.md",
    ".agents/skills/chinese-naming/references/historical_patterns.md",
]


def build_site(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. 複製靜態前端檔案
    for item in STATIC_DIR.iterdir():
        if item.is_file():
            shutil.copy2(item, out_dir / item.name)

    # 2. 複製單一來源 Python 模組、資料檔與 Skill 參考手冊至 py/
    py_root = out_dir / "py"
    copied: list[str] = []
    for rel in PY_BUNDLE_FILES:
        src = PROJECT_ROOT / rel
        if not src.is_file():
            raise FileNotFoundError(f"打包失敗：找不到必要檔案 {src}")
        dst = py_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(rel)

    # 3. 寫出 manifest.json 供 worker.js 平行載入
    manifest = {"files": copied, "count": len(copied)}
    (py_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 4. 建立 .nojekyll 避免 GitHub Pages 忽略 .agents/ 目錄！
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    print(f"已完成 GitHub Pages 靜態站點組裝：{out_dir}（共收錄 {len(copied)} 個單一來源檔案）")


def main() -> int:
    parser = argparse.ArgumentParser(description="組裝 GitHub Pages 靜態站點（含 Pyodide 單一來源引擎）")
    parser.add_argument("--out", default="_site", help="輸出目錄（預設 _site）")
    args = parser.parse_args()
    build_site((PROJECT_ROOT / args.out).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
