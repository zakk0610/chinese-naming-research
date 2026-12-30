"""中華文化取名與評測網頁伺服器（純 Python 3 標準函式庫，零外部依賴）。

提供 JSON REST API 與靜態前端檔案託管，本機一行即可啟動：
    python3 -m web.app.server
"""

from __future__ import annotations

import argparse
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import engine, llm_service

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def handle_api_request(method: str, path: str, query: dict[str, list[str]], body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    """純函式風格 API 路由分派器（同時可供標準庫伺服器、FastAPI 與單元測試直接呼叫）。"""
    try:
        if method == "GET" and path == "/api/health":
            return 200, {
                "status": "ok",
                "engine": "china_naming_research",
                "history_count": len(engine.get_history_records()),
                "city_presets": engine.CITY_PRESETS,
                "chinese_zodiacs": engine.CHINESE_ZODIACS,
                "western_zodiacs": [
                    {"name": z["name"], "element": z["element"], "date_range": z["date_range"]}
                    for z in engine.WESTERN_ZODIAC_PROFILES
                ],
                "baby_styles": engine.BABY_NAME_STYLES,
                "astrology_allowed_eras": sorted(engine.ASTROLOGY_ALLOWED_ERAS),
                "server_llm": llm_service.get_server_llm_status(),
            }

        if method == "GET" and path == "/api/history/sample":
            dynasty = (query.get("dynasty") or [None])[0]
            classic = (query.get("classic") or [None])[0]
            keyword = (query.get("keyword") or [None])[0]
            limit = int((query.get("limit") or ["10"])[0])
            return 200, engine.query_history(dynasty=dynasty, classic=classic, keyword=keyword, limit=min(limit, 30))

        if method == "POST" and path == "/api/evaluate":
            return 200, engine.run_evaluate(body or {})

        if method == "POST" and path == "/api/baby-recommend":
            return 200, engine.recommend_baby_names(body or {})

        if method == "POST" and path == "/api/cast-check":
            payload = body or {}
            names = payload.get("names")
            if isinstance(names, str):
                names = [line.strip() for line in names.replace("、", "\n").replace("，", "\n").replace(",", "\n").splitlines() if line.strip()]
            return 200, engine.run_cast_check(names or [])

        if method == "POST" and path == "/api/generate":
            return 200, llm_service.run_story_generation(body or {})

        if method == "POST" and path == "/api/verify-batch":
            return 200, llm_service.verify_pasted_candidates(body or {})

        if method == "POST" and path == "/api/prompt-preview":
            payload = body or {}
            bazi = engine.compute_bazi_from_payload(payload) if payload.get("track") == "real" and payload.get("birth_date") else None
            return 200, llm_service.build_copyable_chat_prompt(payload, bazi)

        if method == "POST" and path == "/api/llm/test":
            return 200, llm_service.test_llm_connection((body or {}).get("llm"))

        return 404, {"error": f"找不到 API 路徑：{path}"}
    except PermissionError as exc:
        return 401, {"error": str(exc), "code": "llm_key_required"}
    except ValueError as exc:
        return 400, {"error": str(exc)}
    except json.JSONDecodeError as exc:
        return 502, {"error": f"AI 回傳的格式無法解析為 JSON，請再試一次（{exc.msg}）。"}
    except Exception as exc:
        return 500, {"error": f"伺服器處理失敗：{exc}"}


class NamingWebHandler(BaseHTTPRequestHandler):
    server_version = "ChinaNamingWeb/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # 精簡日誌輸出，不印出敏感標頭
        print(f"[web] {self.address_string()} - {format % args}")

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "/index.html"
        target = (STATIC_DIR / rel_path.lstrip("/")).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        mime, _ = mimetypes.guess_type(str(target))
        content_type = mime or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"
        raw = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            status, payload = handle_api_request("GET", parsed.path, parse_qs(parsed.query), None)
            self._send_json(status, payload)
        else:
            self._serve_static(parsed.path)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            self.send_error(HTTPStatus.METHOD_NOT_ALLOWED)
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length > 2 * 1024 * 1024:
            self._send_json(413, {"error": "請求內容過大"})
            return
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8")) if raw.strip() else {}
        except json.JSONDecodeError:
            self._send_json(400, {"error": "請求必須為合法 JSON 格式"})
            return
        status, payload = handle_api_request("POST", parsed.path, parse_qs(parsed.query), body)
        self._send_json(status, payload)


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    httpd = ThreadingHTTPServer((host, port), NamingWebHandler)
    print(f"中華文化取名與評測網頁已啟動：http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止網頁伺服器。")
    finally:
        httpd.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="啟動中華文化取名與評測本機網頁")
    parser.add_argument("--host", default="127.0.0.1", help="監聽主機（預設 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8000, help="監聽埠號（預設 8000）")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
