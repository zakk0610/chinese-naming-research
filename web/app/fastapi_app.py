"""選配 FastAPI ASGI 入口（供雲端部署 uvicorn web.app.fastapi_app:app 使用）。

與標準庫伺服器共用同一份 handle_api_request 與靜態前端，不重複維護邏輯。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .server import STATIC_DIR, handle_api_request

app = FastAPI(title="中華文化取名與評測網頁", version="1.0.0")


@app.api_route("/api/{subpath:path}", methods=["GET", "POST"])
async def api_proxy(subpath: str, request: Request) -> JSONResponse:
    path = f"/api/{subpath}"
    query: dict[str, list[str]] = {}
    for k, v in request.query_params.multi_items():
        query.setdefault(k, []).append(v)
    body: dict[str, Any] | None = None
    if request.method == "POST":
        raw = await request.body()
        body = await request.json() if raw.strip() else {}
    status, data = handle_api_request(request.method, path, query, body)
    return JSONResponse(status_code=status, content=data)


app.mount("/", StaticFiles(directory=str(Path(STATIC_DIR)), html=True), name="static")
