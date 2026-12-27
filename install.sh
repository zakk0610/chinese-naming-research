#!/usr/bin/env bash
set -euo pipefail

# 安裝 chinese-naming Skill 至本機 Antigravity 全域目錄
# 預設以符號連結（symlink）安裝；傳入 --copy 改為獨立複製

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="${SCRIPT_DIR}/.agents/skills/chinese-naming"
DEST_PARENT="${HOME}/.gemini/config/skills"
DEST_DIR="${DEST_PARENT}/chinese-naming"

MODE="symlink"
if [[ "${1:-}" == "--copy" ]]; then
  MODE="copy"
elif [[ "${1:-}" == "--uninstall" ]]; then
  if [[ -L "${DEST_DIR}" || -d "${DEST_DIR}" ]]; then
    rm -rf "${DEST_DIR}"
    echo "已移除全域 Skill：${DEST_DIR}"
  else
    echo "全域目錄中未找到 chinese-naming Skill。"
  fi
  exit 0
fi

if [[ ! -f "${SRC_DIR}/SKILL.md" ]]; then
  echo "錯誤：找不到 Skill 來源目錄 ${SRC_DIR}" >&2
  exit 1
fi

mkdir -p "${DEST_PARENT}"

if [[ -L "${DEST_DIR}" || -d "${DEST_DIR}" ]]; then
  echo "偵測到既有安裝，正在覆寫：${DEST_DIR}"
  rm -rf "${DEST_DIR}"
fi

if [[ "${MODE}" == "symlink" ]]; then
  ln -s "${SRC_DIR}" "${DEST_DIR}"
  echo "已透過符號連結安裝 chinese-naming Skill -> ${DEST_DIR}"
else
  cp -R "${SRC_DIR}" "${DEST_DIR}"
  echo "已透過獨立複製安裝 chinese-naming Skill -> ${DEST_DIR}"
fi
