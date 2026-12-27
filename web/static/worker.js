/**
 * Pyodide Web Worker：在訪客瀏覽器內背景執行純 Python 確定性引擎。
 * 所有八字排盤、姓名體檢、卡司防撞與 Skill 提示詞組裝都在本機瀏覽器完成，資料不上傳。
 */

const DEFAULT_PYODIDE_BASE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";

let runtimePromise = null;

async function fetchText(url) {
  const resp = await fetch(url);
  if (!resp.ok) {
    throw new Error(`無法載入資源：${url}（HTTP ${resp.status}）`);
  }
  return resp.text();
}

async function initPyodideRuntime() {
  let loadPyodide;
  try {
    ({ loadPyodide } = await import(`${DEFAULT_PYODIDE_BASE}pyodide.mjs`));
  } catch (err) {
    throw new Error(`無法載入瀏覽器 Python 引擎（Pyodide）：${err?.message || err}`);
  }

  const py = await loadPyodide({ indexURL: DEFAULT_PYODIDE_BASE });
  const manifest = await fetch("./py/manifest.json").then((r) => {
    if (!r.ok) throw new Error("找不到靜態引擎清單（py/manifest.json）");
    return r.json();
  });

  // 平行抓取所有單一來源 Python 模組、資料檔與 Skill 參考手冊
  const files = manifest.files || [];
  const contents = await Promise.all(files.map((rel) => fetchText(`./py/${rel}`)));

  // 在 Pyodide 虛擬檔案系統還原專案相對路徑結構，讓 engine.py 與 scripts/ 無需改動即可運作
  const ROOT = "/workspace";
  for (let i = 0; i < files.length; i += 1) {
    const fullPath = `${ROOT}/${files[i]}`;
    const dir = fullPath.slice(0, fullPath.lastIndexOf("/"));
    py.FS.mkdirTree(dir);
    py.FS.writeFile(fullPath, contents[i]);
  }

  py.runPython(`
import json, sys
sys.path.insert(0, "${ROOT}")
from web.app import server as _web_server

def _dispatch_api(method, path, query_json, body_json):
    query = json.loads(query_json) if query_json else {}
    body = json.loads(body_json) if body_json else None
    status, data = _web_server.handle_api_request(method, path, query, body)
    return json.dumps({"status": status, "data": data}, ensure_ascii=False)
`);

  return {
    py,
    dispatch: py.globals.get("_dispatch_api"),
  };
}

self.onmessage = async (event) => {
  const { id, type, payload } = event.data || {};
  try {
    if (!runtimePromise) {
      runtimePromise = initPyodideRuntime();
      runtimePromise.catch(() => {
        runtimePromise = null;
      });
    }
    const runtime = await runtimePromise;

    if (type === "init") {
      self.postMessage({ id, ok: true, result: { ready: true } });
      return;
    }

    if (type === "api") {
      const { method, path, query, body } = payload;
      const outRaw = runtime.dispatch(
        method || "GET",
        path || "/api/health",
        JSON.stringify(query || {}),
        body == null ? "" : JSON.stringify(body),
      );
      const out = JSON.parse(outRaw);
      self.postMessage({ id, ok: true, result: out });
      return;
    }

    throw new Error(`未知的 Worker 指令：${type}`);
  } catch (err) {
    self.postMessage({ id, ok: false, error: err?.message || String(err) });
  }
};
