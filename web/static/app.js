/**
 * 名硯｜中華文化取名與評測工坊前端模組
 */

const LLM_STORAGE_KEY = "china_naming_llm_cfg";

const ALIGNMENT_LABELS = {
  good: "正派好名",
  bad: "直白惡相",
  ironic: "偽君子反諷",
  tragic: "悲劇伏筆",
  humble: "底層賤名",
};

const state = {
  runtimeMode: "detecting", // "server" | "pyodide"
  worker: null,
  workerSeq: 0,
  workerPending: new Map(),
  serverLLM: { configured: false, provider: null, model: null },
  llmConfig: loadLLMConfig(),
  lastCopyablePrompt: "",
  babyBatchSeed: 0,
  astrologyAllowedEras: new Set(["現代都市", "仙俠奇幻", "民國"]),
};

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 2600);
}

function loadLLMConfig() {
  try {
    const raw = sessionStorage.getItem(LLM_STORAGE_KEY);
    if (!raw) return { provider: "gemini", api_key: "", model: "gemini-2.5-flash", base_url: "" };
    return JSON.parse(raw);
  } catch {
    return { provider: "gemini", api_key: "", model: "gemini-2.5-flash", base_url: "" };
  }
}

function saveLLMConfig(cfg) {
  state.llmConfig = cfg;
  sessionStorage.setItem(LLM_STORAGE_KEY, JSON.stringify(cfg));
  updateLLMStatusUI();
}

function updateLLMStatusUI() {
  const dot = document.getElementById("llm-status-dot");
  const text = document.getElementById("llm-status-text");
  const hasByok = Boolean(state.llmConfig.api_key || (state.llmConfig.provider === "compatible" && state.llmConfig.base_url));

  if (hasByok) {
    dot.classList.add("ready");
    text.textContent = `AI 直連：${state.llmConfig.provider.toUpperCase()}`;
  } else if (state.serverLLM.configured) {
    dot.classList.add("ready");
    text.textContent = `伺服器金鑰（${state.serverLLM.provider}）`;
  } else {
    dot.classList.remove("ready");
    text.textContent = "進階：AI 直連（選配）";
  }
}

/* ---------------- Web Speech API 嘴邊四句語音試唸 ---------------- */
function speakText(text) {
  if (!("speechSynthesis" in window)) {
    showToast("目前瀏覽器不支援語音朗讀，請直接口唸確認諧音。");
    return;
  }
  const clean = text.replace(/^[^「]+「/, "").replace(/」$/, "").replace(/【[^】]+】/g, "");
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(clean);
  utter.lang = "zh-TW";
  utter.rate = 0.96;
  const voices = window.speechSynthesis.getVoices();
  const twVoice = voices.find((v) => v.lang === "zh-TW" || v.lang === "zh_TW");
  if (twVoice) utter.voice = twVoice;
  window.speechSynthesis.speak(utter);
}

function speakSequence(lines) {
  if (!("speechSynthesis" in window)) {
    showToast("目前瀏覽器不支援語音朗讀。");
    return;
  }
  window.speechSynthesis.cancel();
  lines.forEach((line) => {
    const clean = line.replace(/^[^「]+「/, "").replace(/」$/, "").replace(/【[^】]+】/g, "");
    const utter = new SpeechSynthesisUtterance(clean);
    utter.lang = "zh-TW";
    utter.rate = 0.96;
    window.speechSynthesis.speak(utter);
  });
}

/* ---------------- 雙模通訊層（本機伺服器 ↔ 瀏覽器 Pyodide） ---------------- */
function ensurePyodideWorker() {
  if (state.worker) return state.worker;
  const worker = new Worker("./worker.js", { type: "module" });
  worker.onmessage = (event) => {
    const { id, ok, result, error } = event.data || {};
    const entry = state.workerPending.get(id);
    if (!entry) return;
    state.workerPending.delete(id);
    if (ok) entry.resolve(result);
    else entry.reject(new Error(error || "瀏覽器 Python 引擎執行失敗"));
  };
  worker.onerror = (err) => {
    const msg = err?.message || "無法啟動 Pyodide 背景執行緒";
    state.workerPending.forEach((p) => p.reject(new Error(msg)));
    state.workerPending.clear();
  };
  state.worker = worker;
  return worker;
}

function callPyodideWorker(type, payload) {
  const worker = ensurePyodideWorker();
  const id = ++state.workerSeq;
  return new Promise((resolve, reject) => {
    state.workerPending.set(id, { resolve, reject });
    worker.postMessage({ id, type, payload });
  });
}

async function callDirectLLMFromBrowser(promptText, cfg) {
  const provider = (cfg?.provider || "gemini").toLowerCase();
  const apiKey = (cfg?.api_key || "").trim();
  const model = (cfg?.model || "").trim() || (provider === "openai" ? "gpt-4o-mini" : "gemini-2.5-flash");
  const baseUrl = (cfg?.base_url || "").trim();

  if (!apiKey && !(provider === "compatible" && baseUrl)) {
    const err = new Error("尚未設定 AI 直連金鑰。不用填金鑰也能直接用「步驟 1 複製提示詞 → 步驟 2 貼回驗收」。");
    err.code = "llm_key_required";
    throw err;
  }

  if (provider === "gemini") {
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent?key=${encodeURIComponent(apiKey)}`;
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        contents: [{ role: "user", parts: [{ text: promptText }] }],
        generationConfig: { temperature: 0.8, responseMimeType: "application/json" },
      }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error?.message || `Gemini API 錯誤（HTTP ${resp.status}）`);
    return (data.candidates?.[0]?.content?.parts || []).map((p) => p.text || "").join("");
  }

  const endpoint = `${(baseUrl || "https://api.openai.com/v1").replace(/\/+$/, "")}/chat/completions`;
  const headers = { "Content-Type": "application/json" };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  const resp = await fetch(endpoint, {
    method: "POST",
    headers,
    body: JSON.stringify({
      model,
      temperature: 0.8,
      messages: [{ role: "user", content: promptText }],
    }),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(data.error?.message || `LLM API 錯誤（HTTP ${resp.status}）`);
  return data.choices?.[0]?.message?.content || "";
}

async function apiRequest(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const bodyObj = options.body ? JSON.parse(options.body) : null;

  if (state.runtimeMode === "pyodide") {
    if (url === "/api/llm/test") {
      const cfg = bodyObj?.llm || state.llmConfig;
      const sample = await callDirectLLMFromBrowser("請只回傳 JSON：{\"ok\": true}", cfg);
      return { ok: true, provider: cfg.provider, model: cfg.model, sample: sample.slice(0, 120) };
    }
    if (url === "/api/generate" && !bodyObj?.demo_mode) {
      const promptPkg = await apiRequest("/api/prompt-preview", {
        method: "POST",
        body: JSON.stringify(bodyObj),
      });
      const rawText = await callDirectLLMFromBrowser(promptPkg.prompt, bodyObj?.llm || state.llmConfig);
      const verified = await apiRequest("/api/verify-batch", {
        method: "POST",
        body: JSON.stringify({ ...bodyObj, pasted_text: rawText }),
      });
      return {
        ...verified,
        mode: "llm",
        provider: (bodyObj?.llm || state.llmConfig).provider,
        model: (bodyObj?.llm || state.llmConfig).model,
      };
    }

    const parsedUrl = new URL(url, window.location.origin);
    const query = {};
    parsedUrl.searchParams.forEach((v, k) => {
      query[k] = query[k] ? [...query[k], v] : [v];
    });
    const out = await callPyodideWorker("api", {
      method,
      path: parsedUrl.pathname,
      query,
      body: bodyObj,
    });
    if (out.status >= 400) {
      const err = new Error(out.data?.error || `請求失敗（狀態 ${out.status}）`);
      err.status = out.status;
      err.code = out.data?.code;
      throw err;
    }
    return out.data;
  }

  const reqUrl = url.startsWith("/") ? `.${url}` : url;
  const resp = await fetch(reqUrl, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(data.error || `請求失敗（HTTP ${resp.status}）`);
    err.status = resp.status;
    err.code = data.code;
    throw err;
  }
  return data;
}

/* ---------------- 分頁與子模式切換 ---------------- */
function setBabySubmode(mode) {
  document.querySelectorAll("[data-baby-submode]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.babySubmode === mode);
  });
  document.getElementById("baby-view-batch").classList.toggle("hidden", mode !== "batch");
  document.getElementById("baby-view-eval").classList.toggle("hidden", mode !== "eval");
}

function setStorySubmode(mode) {
  document.querySelectorAll("[data-story-submode]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.storySubmode === mode);
  });
  document.getElementById("story-view-generate").classList.toggle("hidden", mode !== "generate");
  document.getElementById("story-view-eval").classList.toggle("hidden", mode !== "eval");
}

function bindTabs() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${target}`));
    });
  });

  document.querySelectorAll("[data-baby-submode]").forEach((btn) => {
    btn.addEventListener("click", () => setBabySubmode(btn.dataset.babySubmode));
  });

  document.querySelectorAll("[data-story-submode]").forEach((btn) => {
    btn.addEventListener("click", () => setStorySubmode(btn.dataset.storySubmode));
  });
}

/* ---------------- 初始化 ---------------- */
async function initApp() {
  bindTabs();
  bindBabyBatchForm();
  bindEvaluateRealForm();
  bindStoryForm();
  bindFictionEvaluateForm();
  bindCastForm();
  bindLLMModal();

  const footerStats = document.getElementById("footer-stats");
  let health = null;

  try {
    const resp = await fetch("./api/health", { cache: "no-store" });
    const ct = resp.headers.get("Content-Type") || "";
    if (resp.ok && ct.includes("application/json")) {
      const data = await resp.json();
      if (data && data.status === "ok") {
        state.runtimeMode = "server";
        health = data;
      }
    }
  } catch {
    // 本機 API 不存在，改走純靜態 Pyodide 模式
  }

  if (!health) {
    state.runtimeMode = "pyodide";
    footerStats.textContent = "首次載入瀏覽器內建純 Python 引擎（Pyodide，約需 3–5 秒，資料不會上傳）⋯⋯";
    try {
      health = await apiRequest("/api/health");
    } catch (err) {
      footerStats.textContent = `引擎初始化失敗：${err.message}`;
      return;
    }
  }

  try {
    state.serverLLM = health.server_llm || { configured: false };
    updateLLMStatusUI();

    const populateSelect = (id, items, getVal, getLabel) => {
      const sel = document.getElementById(id);
      if (!sel) return;
      items.forEach((it) => {
        const opt = document.createElement("option");
        opt.value = getVal(it);
        opt.textContent = getLabel(it);
        sel.appendChild(opt);
      });
    };

    const cities = health.city_presets || [];
    populateSelect("baby-lon", cities, (c) => String(c.lon), (c) => c.label);
    populateSelect("eval-lon", cities, (c) => String(c.lon), (c) => c.label);

    if (Array.isArray(health.astrology_allowed_eras)) {
      state.astrologyAllowedEras = new Set(health.astrology_allowed_eras);
    }

    const wz = health.western_zodiacs || [];
    populateSelect("story-fic-astro", wz, (a) => a.name, (a) => `${a.name}（${a.element}）`);
    syncFictionAstroVisibility();

    const runtimeLabel = state.runtimeMode === "pyodide"
      ? "瀏覽器本機運算（Pyodide，資料不上傳）"
      : "本機 Python 伺服器運作中";
    footerStats.textContent =
      `${runtimeLabel}｜康熙正體 13,000+ 字字典・${health.history_count.toLocaleString()} 位歷史人物資料`;

    if (state.serverLLM.configured) {
      const banner = document.getElementById("server-llm-banner");
      banner.textContent = `伺服器已設定好預設金鑰（${state.serverLLM.provider} / ${state.serverLLM.model}），不需要換模型就能直接使用。`;
      banner.classList.remove("hidden");
    }
  } catch (err) {
    footerStats.textContent = `初始化失敗：${err.message}`;
  }
}

/* ---------------- 分頁一・模式 A：寶寶批量取名（生一堆名字挑選） ---------------- */
function bindBabyBatchForm() {
  function collectBabyBatchPayload(seedOverride = null) {
    return {
      surname: document.getElementById("baby-surname").value.trim(),
      gender: document.getElementById("baby-gender").value || "中性",
      name_length_pref: document.getElementById("baby-len").value || "雙名",
      style: document.getElementById("baby-style").value || "全部",
      count: Number(document.getElementById("baby-count").value || 12),
      calendar_type: document.getElementById("baby-cal-type").value || "solar",
      birth_date: document.getElementById("baby-birth-date").value,
      birth_time: document.getElementById("baby-birth-time").value || "unknown",
      longitude: parseFloat(document.getElementById("baby-lon").value || "121.56"),
      parents: document.getElementById("baby-parents").value.trim(),
      generation_char: document.getElementById("baby-gen-char").value.trim(),
      avoid_chars: document.getElementById("baby-avoid-chars").value.trim(),
      exclude_trendy: document.getElementById("baby-exclude-trendy").checked,
      include_wuge: document.getElementById("baby-wuge").checked,
      batch_seed: seedOverride != null ? seedOverride : state.babyBatchSeed,
    };
  }

  function collectBabyAIPayload(demoMode = false) {
    const base = collectBabyBatchPayload();
    return {
      track: "real",
      demo_mode: demoMode,
      surname: base.surname || "陳",
      gender: base.gender,
      name_length_pref: base.name_length_pref,
      calendar_type: base.calendar_type,
      birth_date: base.birth_date,
      birth_time: base.birth_time,
      longitude: base.longitude,
      parents: base.parents,
      generation_char: base.generation_char,
      include_wuge: base.include_wuge,
      story: document.getElementById("baby-ai-story").value.trim(),
      llm: state.llmConfig,
    };
  }

  async function runBabyBatch(shuffle = false) {
    const container = document.getElementById("baby-batch-result");
    if (shuffle) state.babyBatchSeed += 1;
    else state.babyBatchSeed = 0;

    const payload = collectBabyBatchPayload(state.babyBatchSeed);
    if (!payload.surname) {
      showToast("請先填寫寶寶姓氏。");
      return;
    }

    container.innerHTML = `<div class="card loading-card">正在用純 Python 引擎從耐久字池組合並逐組打分避雷⋯⋯</div>`;
    try {
      const res = await apiRequest("/api/baby-recommend", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      renderBabyBatchResult(res, payload, container, () => runBabyBatch(true));
    } catch (err) {
      container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
    }
  }

  const batchPresets = {
    da_boy: () => {
      document.getElementById("baby-surname").value = "大";
      document.getElementById("baby-gender").value = "男";
      document.getElementById("baby-len").value = "雙名";
      document.getElementById("baby-style").value = "全部";
      document.getElementById("baby-count").value = "12";
      document.getElementById("baby-cal-type").value = "solar";
      document.getElementById("baby-birth-date").value = "2026-05-18";
      document.getElementById("baby-birth-time").value = "14:30";
      document.getElementById("baby-parents").value = "";
      document.getElementById("baby-gen-char").value = "";
      document.getElementById("baby-avoid-chars").value = "";
      document.getElementById("baby-exclude-trendy").checked = true;
      document.getElementById("baby-wuge").checked = false;
    },
    lin_girl: () => {
      document.getElementById("baby-surname").value = "林";
      document.getElementById("baby-gender").value = "女";
      document.getElementById("baby-len").value = "雙名";
      document.getElementById("baby-style").value = "自然山水";
      document.getElementById("baby-count").value = "12";
      document.getElementById("baby-cal-type").value = "solar";
      document.getElementById("baby-birth-date").value = "";
      document.getElementById("baby-birth-time").value = "";
      document.getElementById("baby-parents").value = "";
      document.getElementById("baby-gen-char").value = "";
      document.getElementById("baby-avoid-chars").value = "";
      document.getElementById("baby-exclude-trendy").checked = true;
      document.getElementById("baby-wuge").checked = false;
    },
    chen_neutral: () => {
      document.getElementById("baby-surname").value = "陳";
      document.getElementById("baby-gender").value = "中性";
      document.getElementById("baby-len").value = "雙名";
      document.getElementById("baby-style").value = "全部";
      document.getElementById("baby-count").value = "12";
      document.getElementById("baby-cal-type").value = "solar";
      document.getElementById("baby-birth-date").value = "2026-05-18";
      document.getElementById("baby-birth-time").value = "14:30";
      document.getElementById("baby-parents").value = "陳志明,林雅婷";
      document.getElementById("baby-gen-char").value = "";
      document.getElementById("baby-avoid-chars").value = "";
      document.getElementById("baby-exclude-trendy").checked = true;
      document.getElementById("baby-wuge").checked = false;
    },
  };

  document.querySelectorAll("[data-baby-batch-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.babyBatchPreset;
      if (key === "da_zhong_tian_eval") {
        setBabySubmode("eval");
        const evalBtn = document.querySelector('[data-eval-preset="real_good"]');
        if (evalBtn) evalBtn.click();
        return;
      }
      const fn = batchPresets[key];
      if (fn) {
        fn();
        runBabyBatch(false);
      }
    });
  });

  document.getElementById("baby-batch-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runBabyBatch(false);
  });

  document.getElementById("baby-batch-shuffle").addEventListener("click", () => runBabyBatch(true));

  // 進階 AI 區塊（收合於表單底部）
  document.getElementById("baby-copy-prompt-btn").addEventListener("click", async () => {
    const metaEl = document.getElementById("baby-prompt-meta");
    try {
      const res = await apiRequest("/api/prompt-preview", {
        method: "POST",
        body: JSON.stringify(collectBabyAIPayload(false)),
      });
      await navigator.clipboard.writeText(res.prompt);
      const refs = (res.loaded_references || []).join("、");
      metaEl.textContent = `已複製完整 Skill 提示詞（共 ${res.char_count?.toLocaleString() || res.prompt.length} 字，載入手冊：${refs || "主規則"}）。拿到 AI 回覆後貼進下方步驟 2 驗收。`;
      showToast("已複製完整現實取名提示詞。");
    } catch (err) {
      showToast(`複製失敗：${err.message}`);
    }
  });

  async function runBabyAI(demoMode) {
    const container = document.getElementById("baby-batch-result");
    container.innerHTML = `<div class="card loading-card">${demoMode ? "正在載入 AI 範例並現場跑 Python 腳本驗收⋯⋯" : "正在呼叫 AI 擬名並逐組送回 Python 引擎驗收⋯⋯"}</div>`;
    try {
      const res = await apiRequest("/api/generate", {
        method: "POST",
        body: JSON.stringify(collectBabyAIPayload(demoMode)),
      });
      renderStoryResult(res, container);
    } catch (err) {
      if (err.code === "llm_key_required") {
        container.innerHTML = `
          <div class="card">
            <h4 class="block-title">還沒設定 AI 直連</h4>
            <p style="font-size:14px;color:var(--ink-muted);margin-top:0;">${escapeHtml(err.message)}</p>
            <div class="action-row" style="margin-top:12px;">
              <button type="button" class="btn-primary" id="baby-inline-open-llm">開啟進階直連設定</button>
              <button type="button" class="btn-secondary" id="baby-inline-run-batch">改用免金鑰批量生名</button>
            </div>
          </div>`;
        container.querySelector("#baby-inline-open-llm").addEventListener("click", () => openLLMModal());
        container.querySelector("#baby-inline-run-batch").addEventListener("click", () => runBabyBatch(false));
      } else {
        container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
      }
    }
  }

  document.getElementById("baby-ai-demo-btn").addEventListener("click", () => runBabyAI(true));
  document.getElementById("baby-ai-direct-btn").addEventListener("click", () => runBabyAI(false));

  document.getElementById("baby-verify-paste-btn").addEventListener("click", async () => {
    const pasted = document.getElementById("baby-paste-input").value.trim();
    const container = document.getElementById("baby-batch-result");
    if (!pasted) {
      showToast("請先把 AI 回覆的 JSON 或候選名字貼到步驟 2 欄位。");
      return;
    }
    container.innerHTML = `<div class="card loading-card">正在逐組跑純 Python 腳本驗收音律、諧音、八字聯動與家諱⋯⋯</div>`;
    try {
      const res = await apiRequest("/api/verify-batch", {
        method: "POST",
        body: JSON.stringify({ ...collectBabyAIPayload(false), pasted_text: pasted }),
      });
      renderStoryResult(res, container);
    } catch (err) {
      container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
    }
  });
}

function renderBabyBatchResult(res, usedPayload, container, onShuffle) {
  const cands = res.candidates || [];
  let baziSummary = "未填生日：本次以音韻平仄、字形結構、性別光譜、諧音與家諱實測排序。";
  if (res.bazi_chart) {
    const wx = res.bazi_chart.wuxing_analysis;
    const zodiac = res.zodiac_card ? `屬${res.zodiac_card.zodiac}` : "";
    const astro = res.western_zodiac ? res.western_zodiac.name : "";
    baziSummary = `八字四柱：${res.bazi_chart.bazi.eight_chars}｜喜用神：${wx.primary_favorable.join("、")}｜忌神：${wx.unfavorable.join("、")}${zodiac ? `｜${zodiac}` : ""}${astro ? `・${astro}` : ""}`;
  }

  const cardsHtml = cands.map((c, idx) => {
    const wxBadges = (c.char_details || [])
      .slice(c.surname.length)
      .map((ch) => ch.wuxing ? `<span class="wx-badge wx-${escapeHtml(ch.wuxing)}" style="margin-top:0;">${escapeHtml(ch.char)}・${escapeHtml(ch.wuxing)}</span>` : "")
      .join(" ");
    const styleTags = (c.style_tags || []).map((st) => `<span class="tag">${escapeHtml(st)}</span>`).join("");
    const gpLabel = c.gender_profile?.spectrum_label || "";
    const wgBadgeCls = c.wuge_level === "good" ? "tag-score" : c.wuge_level === "warn" ? "tag-bad" : "";
    const wgBadgeHtml = c.wuge_badge ? `<span class="tag ${wgBadgeCls}">${escapeHtml(c.wuge_badge)}</span>` : "";

    return `
      <article class="baby-pick-card">
        <div class="baby-pick-head">
          <span class="baby-pick-name">${escapeHtml(c.full_name)}</span>
          <span class="baby-pick-score">${escapeHtml(c.grade)} 級・${c.total_score} 分</span>
        </div>
        <div class="tag-row">
          <span class="pinyin-tag">${escapeHtml(c.pinyin)}｜${escapeHtml(c.pingze)}</span>
          ${wxBadges}
        </div>
        <div class="tag-row">
          ${styleTags}
          ${gpLabel ? `<span class="tag">${escapeHtml(gpLabel)}</span>` : ""}
          ${wgBadgeHtml}
        </div>
        <p class="baby-pick-meaning">${escapeHtml(c.meaning)}</p>
        ${c.wuge_compact ? `<p class="wuge-compact-line">${escapeHtml(c.wuge_compact)}</p>` : ""}
        <div class="baby-pick-actions">
          <button type="button" class="speak-btn" data-baby-speak="${idx}">試唸</button>
          <button type="button" class="btn-link-eval" data-baby-inspect="${idx}">看完整體檢 →</button>
        </div>
      </article>
    `;
  }).join("");

  const rejHtml = (res.rejected_samples || []).length
    ? `
      <div class="rejected-card">
        <h4 class="block-title" style="color:var(--seal-red);">Python 防雷過濾紀錄（隨機抽列）</h4>
        ${res.rejected_samples.map((r) => `
          <div class="rejected-item">
            <div>
              <strong>${escapeHtml(r.full_name)}</strong>
              <div style="color:var(--ink-muted);margin-top:2px;">攔截原因：${escapeHtml(r.reason)}</div>
            </div>
            <span class="rej-badge">已自動避開</span>
          </div>
        `).join("")}
      </div>`
    : "";

  container.innerHTML = `
    <div class="card">
      <div class="score-banner">
        <div>
          <div class="tag-row" style="margin-bottom:6px;">
            <span class="tag tag-score">免金鑰純 Python 實測精選 ${cands.length} 組</span>
            <span class="tag">性別：${escapeHtml(res.gender)}</span>
            <span class="tag">風格：${escapeHtml(res.style)}</span>
            <span class="tag">已掃描 ${res.total_evaluated} 組</span>
          </div>
          <p class="form-hint" style="margin:0;color:var(--ink-muted);">${escapeHtml(baziSummary)}</p>
        </div>
        <button type="button" class="btn-secondary" id="result-shuffle-btn">換一批新名字</button>
      </div>
    </div>

    ${cands.length
      ? `<div class="baby-batch-grid">${cardsHtml}</div>`
      : `<div class="card"><p>目前避諱與條件較嚴格，沒有篩出符合的組合；請放寬「避開爆款字」或減少「不想用到的字」後再試。</p></div>`
    }
    ${rejHtml}
  `;

  const shuffleBtn = container.querySelector("#result-shuffle-btn");
  if (shuffleBtn) shuffleBtn.addEventListener("click", onShuffle);

  container.querySelectorAll("[data-baby-speak]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cand = cands[Number(btn.dataset.babySpeak)];
      if (cand) speakText(cand.mouth_pressure_tests?.[0] || cand.full_name);
    });
  });

  // 一鍵帶入「2. 填名字看分數」執行完整報告
  container.querySelectorAll("[data-baby-inspect]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cand = cands[Number(btn.dataset.babyInspect)];
      if (!cand) return;
      document.getElementById("eval-surname").value = cand.surname;
      document.getElementById("eval-given").value = cand.given;
      document.getElementById("eval-gender").value = usedPayload.gender || "中性";
      document.getElementById("eval-cal-type").value = usedPayload.calendar_type || "solar";
      document.getElementById("eval-birth-date").value = usedPayload.birth_date || "";
      document.getElementById("eval-birth-time").value = usedPayload.birth_time === "unknown" ? "" : (usedPayload.birth_time || "");
      document.getElementById("eval-lon").value = String(usedPayload.longitude ?? 121.56);
      document.getElementById("eval-parents").value = usedPayload.parents || "";
      document.getElementById("eval-gen-char").value = usedPayload.generation_char || "";
      document.getElementById("eval-wuge").checked = Boolean(usedPayload.include_wuge);
      setBabySubmode("eval");
      window.scrollTo({ top: 0, behavior: "smooth" });
      document.getElementById("eval-form").requestSubmit();
    });
  });
}

/* ---------------- 分頁一・模式 B：現實姓名體檢（填名字看分數） ---------------- */
function bindEvaluateRealForm() {
  const presets = {
    real_good: () => {
      document.getElementById("eval-surname").value = "大";
      document.getElementById("eval-given").value = "中天";
      document.getElementById("eval-gender").value = "男";
      document.getElementById("eval-cal-type").value = "solar";
      document.getElementById("eval-birth-date").value = "2026-05-18";
      document.getElementById("eval-birth-time").value = "14:30";
      document.getElementById("eval-parents").value = "";
      document.getElementById("eval-gen-char").value = "";
      document.getElementById("eval-wuge").checked = false;
    },
    real_trap: () => {
      document.getElementById("eval-surname").value = "魏";
      document.getElementById("eval-given").value = "生";
      document.getElementById("eval-gender").value = "中性";
      document.getElementById("eval-birth-date").value = "";
      document.getElementById("eval-birth-time").value = "";
      document.getElementById("eval-parents").value = "";
      document.getElementById("eval-gen-char").value = "";
      document.getElementById("eval-wuge").checked = false;
    },
  };

  document.querySelectorAll("[data-eval-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const fn = presets[btn.dataset.evalPreset];
      if (fn) {
        fn();
        document.getElementById("eval-form").requestSubmit();
      }
    });
  });

  document.getElementById("eval-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const container = document.getElementById("eval-result");
    const payload = {
      mode: "real",
      surname: document.getElementById("eval-surname").value.trim(),
      given: document.getElementById("eval-given").value.trim(),
      gender: document.getElementById("eval-gender").value || "中性",
      calendar_type: document.getElementById("eval-cal-type").value,
      birth_date: document.getElementById("eval-birth-date").value,
      birth_time: document.getElementById("eval-birth-time").value || "unknown",
      longitude: parseFloat(document.getElementById("eval-lon").value || "121.56"),
      parents: document.getElementById("eval-parents").value.trim(),
      generation_char: document.getElementById("eval-gen-char").value.trim(),
      include_wuge: document.getElementById("eval-wuge").checked,
    };

    container.innerHTML = `<div class="card loading-card">正在執行純 Python 引擎評測⋯⋯</div>`;
    try {
      const res = await apiRequest("/api/evaluate", { method: "POST", body: JSON.stringify(payload) });
      renderEvaluateResult(res, container);
    } catch (err) {
      container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
    }
  });
}

/* ---------------- 分頁二・模式 B：創作角色名體檢 ---------------- */
function bindFictionEvaluateForm() {
  const presets = {
    villain: () => {
      document.getElementById("fic-eval-surname").value = "謝";
      document.getElementById("fic-eval-given").value = "孤煞";
      document.getElementById("fic-eval-gender").value = "男";
      document.getElementById("fic-eval-alignment").value = "bad";
      document.getElementById("fic-eval-cast").value = "沈孤雲,顧清安";
    },
    ironic: () => {
      document.getElementById("fic-eval-surname").value = "岳";
      document.getElementById("fic-eval-given").value = "仁謙";
      document.getElementById("fic-eval-gender").value = "男";
      document.getElementById("fic-eval-alignment").value = "ironic";
      document.getElementById("fic-eval-cast").value = "沈孤雲,顧清安";
    },
  };

  document.querySelectorAll("[data-fic-eval-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const fn = presets[btn.dataset.ficEvalPreset];
      if (fn) {
        fn();
        document.getElementById("fic-eval-form").requestSubmit();
      }
    });
  });

  document.getElementById("fic-eval-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const container = document.getElementById("fic-eval-result");
    const payload = {
      mode: "fiction",
      surname: document.getElementById("fic-eval-surname").value.trim(),
      given: document.getElementById("fic-eval-given").value.trim(),
      gender: document.getElementById("fic-eval-gender").value || "中性",
      alignment: document.getElementById("fic-eval-alignment").value,
      cast_names: document.getElementById("fic-eval-cast").value.trim(),
    };

    container.innerHTML = `<div class="card loading-card">正在執行純 Python 創作評測⋯⋯</div>`;
    try {
      const res = await apiRequest("/api/evaluate", { method: "POST", body: JSON.stringify(payload) });
      renderEvaluateResult(res, container);
    } catch (err) {
      container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
    }
  });
}

/* ---------------- 共用姓名體檢結果渲染器（現實與創作共用） ---------------- */
function renderEvaluateResult(res, container) {
  const sum = res.summary || {};
  const ph = res.phonetics_and_form || {};
  const isReal = res.mode === "real";
  const scoreVal = isReal ? sum.total_score : sum.dramatic_fit_score;
  const gradeLetter = isReal
    ? sum.grade
    : scoreVal >= 85 ? "S" : scoreVal >= 75 ? "A" : scoreVal >= 65 ? "B" : "C";
  const isReject = (sum.verdict || "").includes("淘汰");

  const charCards = (res.char_details || []).map((c) => {
    if (c.status === "未收錄") {
      return `<div class="char-box"><div class="char-glyph">${escapeHtml(c.char)}</div><div class="char-meta">字典未收錄</div></div>`;
    }
    return `
      <div class="char-box">
        <div class="char-glyph">${escapeHtml(c.char)}</div>
        <div class="char-meta">${escapeHtml(c.pinyin)}（${c.tone}聲）｜${c.kangxi_strokes} 畫</div>
        <div class="char-meta">部首：${escapeHtml(c.radical)}</div>
        <span class="wx-badge wx-${escapeHtml(c.wuxing)}">${escapeHtml(c.wuxing)}</span>
      </div>`;
  }).join("");

  const alertItems = [];
  (ph.homophone_alerts || []).forEach((x) => alertItems.push(`<li class="alert-danger">諧音警訊：${escapeHtml(x)}</li>`));
  (ph.cast_collisions || []).forEach((x) => alertItems.push(`<li class="alert-danger">角色防撞：${escapeHtml(x)}</li>`));
  (res.family_and_taboo?.taboo_hits || []).forEach((x) => alertItems.push(`<li class="alert-danger">家諱警訊：${escapeHtml(x)}</li>`));
  (res.ai_cliche_alerts || []).forEach((x) => alertItems.push(`<li class="alert-warn">AI 套路提醒：${escapeHtml(x)}</li>`));
  (res.cliche_alerts || []).forEach((x) => alertItems.push(`<li class="alert-warn">重名提醒：${escapeHtml(x)}</li>`));
  (ph.warnings || []).forEach((x) => alertItems.push(`<li class="alert-warn">音律字形提醒：${escapeHtml(x)}</li>`));
  (ph.positives || []).forEach((x) => alertItems.push(`<li class="alert-ok">亮點：${escapeHtml(x)}</li>`));
  if (res.family_and_taboo?.generation_check) {
    alertItems.push(`<li class="alert-ok">字輩核對：${escapeHtml(res.family_and_taboo.generation_check.detail)}</li>`);
  }

  let modeCardHtml = "";
  if (isReal) {
    const bz = res.bazi_and_linkage || {};
    const chart = res.bazi_chart;
    let chartTable = "";
    if (chart) {
      const p = chart.bazi.pillars;
      const wx = chart.wuxing_analysis;
      const lk = chart.branch_linkage;
      const col = (k, f) => (p[k] ? escapeHtml(Array.isArray(p[k][f]) ? p[k][f].join("、") : p[k][f]) : "未知");
      const avoidHtml = (lk.must_avoid_branches || []).length
        ? lk.must_avoid_branches.map((b) => `<li class="alert-danger">必避地支「${escapeHtml(b.branch)}」：${escapeHtml(b.reasons.join("；"))}（常見字根：${escapeHtml(b.example_chars.join("、"))}）</li>`).join("")
        : `<li class="alert-ok">原局沒有必須強制避開的單一地支合沖。</li>`;

      chartTable = `
        <p class="form-hint" style="margin-bottom:8px;">
          農曆：${escapeHtml(chart.lunar.display)}｜生肖：${escapeHtml(chart.zodiac.by_lichun)}
          ${chart.input.true_solar_time ? `｜真太陽時：${escapeHtml(chart.input.true_solar_time)}` : ""}
        </p>
        <table class="data-table">
          <thead><tr><th>項目</th><th>年柱</th><th>月柱</th><th>日柱（日主）</th><th>時柱</th></tr></thead>
          <tbody>
            <tr><td><strong>干支</strong></td><td>${col("year", "ganzhi")}</td><td>${col("month", "ganzhi")}</td><td><strong>${col("day", "ganzhi")}</strong></td><td>${col("hour", "ganzhi")}</td></tr>
            <tr><td>十神</td><td>${col("year", "ten_god")}</td><td>${col("month", "ten_god")}</td><td>日主</td><td>${col("hour", "ten_god")}</td></tr>
            <tr><td>藏干</td><td>${col("year", "hidden_stems")}</td><td>${col("month", "hidden_stems")}</td><td>${col("day", "hidden_stems")}</td><td>${col("hour", "hidden_stems")}</td></tr>
          </tbody>
        </table>
        <p style="font-size:13.5px;margin:12px 0 8px;">
          日主 <strong>${escapeHtml(wx.day_master)}</strong>（${escapeHtml(wx.strength)}）｜首要喜用：<strong>${escapeHtml(wx.primary_favorable.join("、"))}</strong>｜忌神：${escapeHtml(wx.unfavorable.join("、"))}
        </p>
        <ul class="bullet-list" style="margin-bottom:12px;">${avoidHtml}</ul>
      `;
    }

    const bzNotes = [
      ...(bz.wuxing_details || []).map((x) => `<li>${escapeHtml(x)}</li>`),
      ...(bz.linkage_alerts || []).map((x) => `<li class="alert-danger">地支聯動警訊：${escapeHtml(x)}</li>`),
      ...(bz.linkage_bonuses || []).map((x) => `<li class="alert-ok">地支聯動加分：${escapeHtml(x)}</li>`),
    ].join("");

    let zodiacCardHtml = "";
    if (res.zodiac_card) {
      const zc = res.zodiac_card;
      const favChips = (zc.favorable_radicals || []).map((r) => `<span class="radical-chip">${escapeHtml(r)}</span>`).join("");
      const unfavChips = (zc.unfavorable_radicals || []).map((r) => `<span class="radical-chip">${escapeHtml(r)}</span>`).join("");
      const matchList = (zc.matches || []).length
        ? `<ul class="bullet-list" style="margin-top:8px;">${zc.matches.map((m) => `<li>${escapeHtml(m)}</li>`).join("")}</ul>`
        : `<p class="form-hint" style="margin-top:6px;">這個名字沒有踩到「屬${escapeHtml(zc.zodiac)}」的常見忌用部首，也沒有刻意套用喜用部首。</p>`;

      zodiacCardHtml = `
        <div class="card">
          <h4 class="block-title">
            <span>生肖部首（屬${escapeHtml(zc.zodiac)}）</span>
            <span class="tag">次於八字</span>
          </h4>
          <div class="zodiac-split">
            <div class="zodiac-box fav">
              <strong>喜用部首</strong>
              <div class="radical-chips">${favChips}</div>
            </div>
            <div class="zodiac-box unfav">
              <strong>忌用部首</strong>
              <div class="radical-chips">${unfavChips}</div>
            </div>
          </div>
          ${matchList}
        </div>`;
    }

    let astroCardHtml = "";
    if (res.western_zodiac) {
      const wz = res.western_zodiac;
      astroCardHtml = `
        <div class="card astro-card">
          <h4 class="block-title">
            <span>星座靈感：${escapeHtml(wz.name)}（${escapeHtml(wz.element)}）</span>
            <span class="tag">不計分</span>
          </h4>
          <p style="margin:0 0 4px;font-size:14px;">${escapeHtml(wz.vibe_real)}</p>
          <p class="form-hint" style="margin:0;">選字方向：${escapeHtml(wz.suggested_tone)}</p>
        </div>`;
    }

    // 五格與三才獨立卡片（不論有無勾選預設皆算，清楚精簡呈現）
    let wugeCardHtml = "";
    const wgData = res.wuge || res.wuge_preview;
    const wgWeighted = Boolean(sum.wuge_enabled);
    if (wgData) {
      if (wgData.available) {
        const order = ["天格", "人格", "地格", "外格", "總格"];
        const tiles = order.map((k) => {
          const v = wgData.grids[k];
          if (!v) return "";
          const luckCls = v.luck === "吉" ? "luck-ji" : v.luck === "凶" ? "luck-xiong" : "luck-half";
          return `
            <div class="wuge-tile ${luckCls}">
              <div class="wuge-tile-top">
                <span>${escapeHtml(k)}</span>
                <span class="luck-badge ${luckCls}">${escapeHtml(v.luck)}</span>
              </div>
              <div class="wuge-tile-num">${v.number}<small>${escapeHtml(v.element)}</small></div>
              <div class="wuge-tile-title">${escapeHtml(v.title)}</div>
            </div>`;
        }).join("");
        const statusCls = !(wgData.xiong_grids || []).length
          ? "tag-score"
          : (wgData.main_xiong_grids || []).length ? "tag-bad" : "";
        const genderNotes = order
          .map((k) => wgData.grids[k]?.gender_note ? `${k} ${wgData.grids[k].number}：${wgData.grids[k].gender_note}` : "")
          .filter(Boolean);
        wugeCardHtml = `
          <div class="card">
            <h4 class="block-title">
              <span>五格與三才（康熙筆畫）</span>
              <div class="tag-row">
                <span class="tag ${statusCls}">${escapeHtml(wgData.status_tag || "")}</span>
                <span class="tag">${wgWeighted ? "已計入總分" : "參考・未計分"}</span>
              </div>
            </h4>
            <div class="wuge-grid-5">${tiles}</div>
            <p class="wuge-sancai-line">
              <strong>三才配置：</strong>${escapeHtml(wgData.sancai.combo)}（${escapeHtml(wgData.sancai.pattern)}）
            </p>
            ${genderNotes.length ? `<p class="form-hint" style="margin-top:4px;">現代性別觀：${escapeHtml(genderNotes.join("；"))}</p>` : ""}
          </div>`;
      } else {
        wugeCardHtml = `
          <div class="card">
            <h4 class="block-title">五格與三才</h4>
            <p class="form-hint">${escapeHtml(wgData.reason)}</p>
          </div>`;
      }
    }

    modeCardHtml = `
      ${wugeCardHtml}
      <div class="card">
        <h4 class="block-title">八字喜用與地支聯動</h4>
        ${chartTable}
        <ul class="bullet-list">${bzNotes || "<li>未填生辰：本次依音韻字形、避諱與實用度評分。</li>"}</ul>
      </div>
      ${zodiacCardHtml}
      ${astroCardHtml}`;
  } else {
    const fic = res.fiction_evaluation || {};
    const ficNotes = (fic.notes || []).map((n) => `<li>${escapeHtml(n)}</li>`).join("");
    modeCardHtml = `
      <div class="card">
        <h4 class="block-title">創作戲劇張力分析（傾向：${escapeHtml(ALIGNMENT_LABELS[fic.alignment] || fic.alignment)}）</h4>
        <ul class="bullet-list">${ficNotes || "<li>沒抓到明顯扣分問題。</li>"}</ul>
      </div>`;
  }

  const mouthLines = ph.mouth_pressure_tests || [];
  const speechHtml = mouthLines.map((line, idx) => `
    <div class="speech-item">
      <span>${escapeHtml(line)}</span>
      <button type="button" class="speak-btn" data-speak-idx="${idx}">試唸這句</button>
    </div>
  `).join("");

  let genderCardHtml = "";
  if (res.gender_profile) {
    const gp = res.gender_profile;
    const pct = Math.max(4, Math.min(96, Math.round((gp.spectrum_score + 100) / 2)));
    const charChips = (gp.char_breakdown || []).map((cb) => {
      const cls = cb.tendency === "偏男" ? "gender-tag-m" : cb.tendency === "偏女" ? "gender-tag-f" : "gender-tag-n";
      return `<li><span class="gender-pill ${cls}">${escapeHtml(cb.char)}・${escapeHtml(cb.tendency)}</span> ${escapeHtml(cb.reason)}</li>`;
    }).join("");
    const extraNotes = [
      ...(gp.suggestions || []).map((s) => `<li class="alert-warn">調整建議：${escapeHtml(s)}</li>`),
      ...(gp.metaphysics_notes || []).map((m) => `<li>${escapeHtml(m)}</li>`),
    ].join("");

    genderCardHtml = `
      <div class="card gender-card">
        <h4 class="block-title">
          <span>性別氣質光譜（目標：${escapeHtml(gp.target_gender)}）</span>
          <span class="tag">${escapeHtml(gp.fit_status)}</span>
        </h4>
        <div class="gender-spectrum-wrap">
          <div class="gender-spectrum-head">
            <strong>${escapeHtml(gp.spectrum_label)}</strong>
            <span class="form-hint">光譜指標 ${gp.spectrum_score > 0 ? `+${gp.spectrum_score}` : gp.spectrum_score}</span>
          </div>
          <div class="gender-spectrum-track" aria-label="性別氣質光譜">
            <span class="gender-spectrum-mid"></span>
            <span class="gender-spectrum-pin" style="left:${pct}%;"></span>
          </div>
          <div class="gender-spectrum-axis">
            <span>偏陰柔（女）</span>
            <span>中性平衡</span>
            <span>偏陽剛（男）</span>
          </div>
        </div>
        <p style="margin:10px 0 8px;font-size:14px;">${escapeHtml(gp.alignment_summary)}</p>
        <ul class="bullet-list">
          <li><strong>尾字聲調：</strong>${escapeHtml(gp.phonetic_note)}</li>
          ${charChips}
          ${extraNotes}
        </ul>
      </div>`;
  }

  const echoes = res.history_echoes || [];
  const historyHtml = echoes.length ? `
    <div class="card">
      <h4 class="block-title">歷史三千年同字回聲</h4>
      <ul class="bullet-list">
        ${echoes.map((h) => `
          <li>
            <strong>${escapeHtml(h.name)}</strong>（${escapeHtml(h.era_detail || h.dynasty)}${h.courtesy_name ? `，字${escapeHtml(h.courtesy_name)}` : ""}）：${escapeHtml(h.explanation)}
          </li>
        `).join("")}
      </ul>
    </div>` : "";

  container.innerHTML = `
    <div class="card">
      <div class="score-banner">
        <div>
          <div class="name-hero">
            <h3>${escapeHtml(res.full_name)}</h3>
            <span class="pinyin-tag">${escapeHtml(ph.pinyin || "")}｜平仄 ${escapeHtml(ph.pingze || "")}</span>
          </div>
          <p class="verdict-text ${isReject ? "warn" : ""}">${escapeHtml(sum.verdict || "")}</p>
        </div>
        <div class="grade-seal">
          <span class="grade-letter">${escapeHtml(gradeLetter)}</span>
          <span class="grade-num">${scoreVal ?? "-"} 分</span>
        </div>
      </div>
      <div class="char-grid">${charCards}</div>
    </div>

    <div class="card">
      <h4 class="block-title">
        <span>嘴邊四句口語壓測</span>
        <button type="button" class="speak-btn" id="speak-all-btn">全部連播</button>
      </h4>
      <p class="form-hint" style="margin-bottom:10px;">點按鈕直接用台灣國語唸出來，確認連讀時會不會變諧音笑話。</p>
      <div class="speech-list">${speechHtml}</div>
    </div>

    <div class="card">
      <h4 class="block-title">音律、諧音與避諱檢查</h4>
      <ul class="bullet-list">${alertItems.join("") || "<li>未發現明顯諧音或避諱地雷。</li>"}</ul>
    </div>

    ${genderCardHtml}
    ${modeCardHtml}
    ${historyHtml}
  `;

  container.querySelectorAll("[data-speak-idx]").forEach((btn) => {
    btn.addEventListener("click", () => speakText(mouthLines[Number(btn.dataset.speakIdx)]));
  });
  const speakAll = container.querySelector("#speak-all-btn");
  if (speakAll) speakAll.addEventListener("click", () => speakSequence(mouthLines));
}

/* ---------------- 分頁二・模式 A：故事角色取名所 ---------------- */
function syncFictionAstroVisibility() {
  const eraEl = document.getElementById("story-era");
  const wrap = document.getElementById("story-fic-astro-wrap");
  if (!eraEl || !wrap) return;
  const allowed = state.astrologyAllowedEras.has(eraEl.value);
  wrap.classList.toggle("hidden", !allowed);
  if (!allowed) {
    const sel = document.getElementById("story-fic-astro");
    if (sel) sel.value = "";
  }
}

function bindStoryForm() {
  const textEl = document.getElementById("story-text");

  document.getElementById("story-era").addEventListener("change", syncFictionAstroVisibility);
  syncFictionAstroVisibility();

  function setTier(tier) {
    document.getElementById("story-tier").value = tier;
    document.querySelectorAll("[data-tier]").forEach((b) => b.classList.toggle("active", b.dataset.tier === tier));
  }

  function setAlignments(values) {
    const wanted = new Set(values);
    document.querySelectorAll("#alignment-chips input").forEach((el) => {
      el.checked = wanted.has(el.value);
    });
  }

  document.querySelectorAll("[data-tier]").forEach((btn) => {
    btn.addEventListener("click", () => setTier(btn.dataset.tier));
  });

  const storyPresets = {
    wuxia_b: () => {
      document.getElementById("story-era").value = "宋遼金元／南宋武俠";
      syncFictionAstroVisibility();
      document.getElementById("story-fic-surname").value = "";
      setTier("B");
      document.getElementById("story-perspective").value = "both";
      document.getElementById("story-fic-gender").value = "男、36 歲";
      setAlignments(["good", "ironic", "bad"]);
      document.getElementById("story-cast").value = "沈孤雲,顧清安";
      textEl.value = "南宋北地鏢局出身，表面是笑臉迎人的藥鋪掌櫃，其實為了十年前的滅門舊案暗中佈局，最後跟仇人同歸於盡。";
    },
    humble_c: () => {
      document.getElementById("story-era").value = "宋遼金元／南宋武俠";
      syncFictionAstroVisibility();
      document.getElementById("story-fic-surname").value = "";
      setTier("C");
      document.getElementById("story-perspective").value = "both";
      document.getElementById("story-fic-gender").value = "男、24 歲";
      setAlignments(["humble", "tragic"]);
      document.getElementById("story-cast").value = "沈孤雲,顧清安";
      textEl.value = "災年被賣進大宅的粗使小廝，從小被主家隨口叫排行，逃荒落草後最恨別人再喊他原本的名字。";
    },
  };

  document.querySelectorAll("[data-story-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const fn = storyPresets[btn.dataset.storyPreset];
      if (fn) {
        fn();
        runGenerate(true);
      }
    });
  });

  function collectStoryPayload(demoMode = false) {
    const checkedAligns = [...document.querySelectorAll("#alignment-chips input:checked")].map((el) => el.value);
    const eraVal = document.getElementById("story-era").value;
    return {
      track: "fiction",
      demo_mode: demoMode,
      story: textEl.value.trim(),
      llm: state.llmConfig,
      era: eraVal,
      surname: document.getElementById("story-fic-surname").value.trim(),
      social_tier: document.getElementById("story-tier").value,
      perspective: document.getElementById("story-perspective").value,
      gender: document.getElementById("story-fic-gender").value.trim(),
      alignments: checkedAligns.length ? checkedAligns : ["good"],
      western_zodiac: state.astrologyAllowedEras.has(eraVal)
        ? document.getElementById("story-fic-astro").value
        : "",
      cast_names: document.getElementById("story-cast").value.trim(),
    };
  }

  async function runGenerate(demoMode) {
    const container = document.getElementById("story-result");
    const submitBtn = document.getElementById("story-submit");
    submitBtn.disabled = true;
    container.innerHTML = `<div class="card loading-card">${demoMode ? "正在載入範例並現場跑 Python 腳本驗收⋯⋯" : "正在請 AI 擬定候選名單，並逐組送進 Python 引擎驗收⋯⋯"}</div>`;

    try {
      const res = await apiRequest("/api/generate", {
        method: "POST",
        body: JSON.stringify(collectStoryPayload(demoMode)),
      });
      state.lastCopyablePrompt = res.copyable_prompt || "";
      renderStoryResult(res, container);
    } catch (err) {
      if (err.code === "llm_key_required") {
        container.innerHTML = `
          <div class="card">
            <h4 class="block-title">還沒設定 AI 直連</h4>
            <p style="font-size:14px;color:var(--ink-muted);margin-top:0;">${escapeHtml(err.message)}</p>
            <div class="action-row" style="margin-top:12px;">
              <button type="button" class="btn-primary" id="inline-open-llm">開啟進階直連設定</button>
              <button type="button" class="btn-secondary" id="inline-run-demo">改看免金鑰範例演示</button>
            </div>
          </div>`;
        container.querySelector("#inline-open-llm").addEventListener("click", () => openLLMModal());
        container.querySelector("#inline-run-demo").addEventListener("click", () => runGenerate(true));
      } else {
        container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
      }
    } finally {
      submitBtn.disabled = false;
    }
  }

  document.getElementById("story-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runGenerate(false);
  });

  document.getElementById("story-demo-btn").addEventListener("click", () => runGenerate(true));

  document.getElementById("story-copy-prompt-btn").addEventListener("click", async () => {
    const metaEl = document.getElementById("story-prompt-meta");
    try {
      const res = await apiRequest("/api/prompt-preview", {
        method: "POST",
        body: JSON.stringify(collectStoryPayload(false)),
      });
      await navigator.clipboard.writeText(res.prompt);
      const refs = (res.loaded_references || []).join("、");
      metaEl.textContent = `已複製完整 Skill 提示詞（共 ${res.char_count?.toLocaleString() || res.prompt.length} 字，載入手冊：${refs || "主規則"}）。貼去 ChatGPT／Gemini／Claude 拿到回覆後，直接貼進下方「步驟 2」跑腳本驗收。`;
      showToast("已複製完整 Skill 提示詞，可直接貼給慣用 AI。");
    } catch (err) {
      showToast(`複製失敗：${err.message}`);
    }
  });

  document.getElementById("story-verify-paste-btn").addEventListener("click", async () => {
    const pasted = document.getElementById("story-paste-input").value.trim();
    const container = document.getElementById("story-result");
    if (!pasted) {
      showToast("請先把 AI 回覆的 JSON 或候選名字貼到步驟 2 欄位。");
      return;
    }
    container.innerHTML = `<div class="card loading-card">正在逐組跑純 Python 腳本驗收音律、諧音、避諱與防撞⋯⋯</div>`;
    try {
      const res = await apiRequest("/api/verify-batch", {
        method: "POST",
        body: JSON.stringify({ ...collectStoryPayload(false), pasted_text: pasted }),
      });
      renderStoryResult(res, container);
    } catch (err) {
      container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
    }
  });
}

function renderStoryResult(res, container) {
  const isFiction = res.track === "fiction";
  const badgeText = res.mode === "demo"
    ? "免金鑰範例（分數與淘汰由純 Python 腳本即時實算）"
    : res.mode === "pasted_verify"
      ? "免金鑰兩步驗收（AI 發想結果已通過純 Python 腳本實測）"
      : `AI 生成（${res.provider} / ${res.model}）＋ 腳本實測驗收`;
  const refsTag = (res.loaded_references || []).length
    ? `<span class="tag">已載入 Skill 手冊：${escapeHtml(res.loaded_references.join("、"))}</span>`
    : "";

  const candCards = (res.candidates || []).map((c, idx) => {
    const ev = c.script_eval || {};
    const sum = ev.summary || {};
    const score = isFiction ? sum.dramatic_fit_score : sum.total_score;
    const alignClass = c.alignment === "bad" ? "tag-bad" : c.alignment === "ironic" ? "tag-ironic" : "";
    const alignLabel = isFiction ? (ALIGNMENT_LABELS[c.alignment] || c.alignment) : (c.style_tag || "精選");

    let extraHtml = "";
    if (isFiction) {
      const mx = c.address_matrix || {};
      extraHtml = `
        <div class="cand-grid">
          <div class="cand-box"><strong>表字</strong>${escapeHtml(c.courtesy_name || "無")}</div>
          <div class="cand-box"><strong>別號／小名／江湖渾名</strong>${escapeHtml(c.nickname_or_title || "無")}</div>
        </div>
        ${Object.keys(mx).length ? `
          <div>
            <div style="font-size:12px;font-weight:600;color:var(--ink-soft);margin-bottom:6px;">稱謂矩陣</div>
            <div class="matrix-grid">
              <div class="matrix-cell"><span>自稱</span>${escapeHtml(mx.self || "-")}</div>
              <div class="matrix-cell"><span>長輩／上司</span>${escapeHtml(mx.elders || "-")}</div>
              <div class="matrix-cell"><span>平輩</span>${escapeHtml(mx.peers || "-")}</div>
              <div class="matrix-cell"><span>至親私喚</span>${escapeHtml(mx.intimates || "-")}</div>
              <div class="matrix-cell"><span>仇家怒斥</span>${escapeHtml(mx.enemies || "-")}</div>
            </div>
          </div>` : ""}
      `;
    } else {
      extraHtml = `<div class="cand-box"><strong>典故核實</strong>${escapeHtml(c.classic_source || "現代詞義組合，未強行掛典")}</div>`;
    }

    const mouthTests = ev.mouth_pressure_tests || [];
    return `
      <article class="candidate-card">
        <div class="cand-head">
          <div class="cand-name-wrap">
            <span class="cand-name">${escapeHtml(c.full_name)}</span>
            <span class="pinyin-tag">${escapeHtml(ev.pinyin || "")}｜平仄 ${escapeHtml(ev.pingze || "")}</span>
          </div>
          <div class="tag-row">
            <span class="tag ${alignClass}">${escapeHtml(alignLabel)}</span>
            ${c.perspective_tag ? `<span class="tag">${escapeHtml(c.perspective_tag)}</span>` : ""}
            <span class="tag tag-score">腳本實測 ${score ?? "-"} 分</span>
            ${mouthTests.length ? `<button type="button" class="speak-btn" data-cand-speak="${idx}">試唸台詞</button>` : ""}
          </div>
        </div>
        <p style="margin:0;font-size:14px;">${escapeHtml(c.meaning || "")}</p>
        ${extraHtml}
        <div class="cand-grid">
          <div class="cand-box"><strong>亮點</strong>${escapeHtml(c.highlights || "-")}</div>
          <div class="cand-box"><strong>可商榷處</strong>${escapeHtml(c.tradeoffs || "-")}</div>
        </div>
      </article>
    `;
  }).join("");

  const rejList = (res.rejected || []).map((r) => `
    <div class="rejected-item">
      <div>
        <strong>${escapeHtml(r.full_name)}</strong>
        <div style="color:var(--ink-muted);margin-top:2px;">死因：${escapeHtml(r.reason)}</div>
      </div>
      <span class="rej-badge">${r.source === "script_guard" ? "Python 腳本攔截" : "創作自篩淘汰"}</span>
    </div>
  `).join("");

  container.innerHTML = `
    <div class="card">
      <div class="tag-row" style="margin-bottom:8px;">
        <span class="tag tag-score">${escapeHtml(badgeText)}</span>
        ${refsTag}
      </div>
      <p style="margin:0;font-size:14.5px;">${escapeHtml(res.framing_summary || "已完成候選產出與腳本驗收。")}</p>
    </div>

    ${candCards || `<div class="card"><p>這批候選全都踩到硬條件被刷掉了，請放寬條件或改寫描述後重試。</p></div>`}

    <div class="rejected-card">
      <h4 class="block-title" style="color:var(--seal-red);">淘汰區與死因（共 ${res.rejected?.length || 0} 組）</h4>
      ${rejList || "<p class='form-hint'>本次沒有觸發強制淘汰的候選。</p>"}
    </div>
  `;

  container.querySelectorAll("[data-cand-speak]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.candSpeak);
      const tests = res.candidates[idx]?.script_eval?.mouth_pressure_tests || [];
      if (tests.length) speakText(tests[0]);
    });
  });
}

/* ---------------- 分頁三：角色群聲學防撞雷達 ---------------- */
function bindCastForm() {
  const textarea = document.getElementById("cast-textarea");
  const presets = {
    wuxia: "沈孤雲\n顧清安\n謝孤煞\n林長安\n趙鐵山\n歐陽景行\n裴慎徽",
    modern: "林默\n陸沉\n陳子軒\n林子涵\n周書禾\n方柏宇",
  };

  document.querySelectorAll("[data-cast-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      textarea.value = presets[btn.dataset.castPreset] || "";
      document.getElementById("cast-form").requestSubmit();
    });
  });

  document.getElementById("cast-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const container = document.getElementById("cast-result");
    container.innerHTML = `<div class="card loading-card">正在掃描全體角色音律與撞字關係⋯⋯</div>`;
    try {
      const res = await apiRequest("/api/cast-check", {
        method: "POST",
        body: JSON.stringify({ names: textarea.value }),
      });
      renderCastResult(res, container);
    } catch (err) {
      container.innerHTML = `<div class="card"><p class="verdict-text warn">${escapeHtml(err.message)}</p></div>`;
    }
  });
}

function renderCastResult(res, container) {
  const collItems = (res.collisions || []).map((c) => `
    <li class="${c.severity === "high" ? "alert-danger" : "alert-warn"}">
      <strong>【${escapeHtml(c.type)}】${escapeHtml(c.pair.join(" ↔ "))}</strong>：${escapeHtml(c.detail)}
    </li>
  `).join("");

  const groupItems = (res.group_notes || []).map((n) => `<li class="alert-warn">${escapeHtml(n)}</li>`).join("");

  const memberRows = (res.members || []).map((m, idx) => {
    const flags = [
      ...(m.ai_cliche_alerts || []).map(() => `<span class="tag tag-bad">AI 套路感</span>`),
      ...(m.homophone_alerts || []).map(() => `<span class="tag tag-bad">諧音風險</span>`),
      m.collision_count > 0 ? `<span class="tag tag-ironic">撞音 ${m.collision_count} 次</span>` : `<span class="tag tag-score">辨識度佳</span>`,
    ].join(" ");
    return `
      <tr>
        <td><strong>${escapeHtml(m.full_name)}</strong></td>
        <td>${escapeHtml(m.pinyin_display)}</td>
        <td>${escapeHtml(m.pingze)}</td>
        <td>${flags}</td>
        <td><button type="button" class="speak-btn" data-cast-speak="${idx}">試唸</button></td>
      </tr>
    `;
  }).join("");

  container.innerHTML = `
    <div class="card">
      <div class="score-banner" style="margin-bottom:14px;">
        <div>
          <h3 style="margin:0;font-family:var(--font-serif);font-size:22px;">卡司辨識度體檢結果</h3>
          <p class="form-hint" style="margin-top:4px;">已完成 ${res.total_cast} 位角色兩兩音韻與用字交叉掃描</p>
        </div>
        <div class="grade-seal">
          <span class="grade-letter">${escapeHtml(res.grade)}</span>
          <span class="grade-num">${res.health_score} 分</span>
        </div>
      </div>
      <div class="stat-strip">
        <div class="stat-tile"><div class="num">${res.total_cast}</div><div class="lbl">掃描人數</div></div>
        <div class="stat-tile"><div class="num" style="color:var(--seal-red);">${res.high_collision_count}</div><div class="lbl">高風險撞車</div></div>
        <div class="stat-tile"><div class="num" style="color:var(--amber);">${res.medium_collision_count}</div><div class="lbl">尾音偏近</div></div>
        <div class="stat-tile"><div class="num" style="color:var(--ink);">${res.ai_cliche_count}</div><div class="lbl">AI 套路警示</div></div>
      </div>
    </div>

    <div class="card">
      <h4 class="block-title">碰撞與群體提醒</h4>
      <ul class="bullet-list">
        ${collItems}
        ${groupItems}
        ${!collItems && !groupItems ? `<li class="alert-ok">這組角色名單沒有撞字或嚴重撞音，唸起來辨識度清楚。</li>` : ""}
      </ul>
    </div>

    <div class="card">
      <h4 class="block-title">角色音律總表</h4>
      <table class="data-table">
        <thead><tr><th>角色</th><th>拼音</th><th>平仄</th><th>狀態</th><th>口語壓測</th></tr></thead>
        <tbody>${memberRows}</tbody>
      </table>
    </div>
  `;

  container.querySelectorAll("[data-cast-speak]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const m = res.members[Number(btn.dataset.castSpeak)];
      const line = (m.mouth_pressure_tests || [])[0] || m.full_name;
      speakText(line);
    });
  });
}

/* ---------------- AI 引擎設定抽屜 ---------------- */
function openLLMModal() {
  const modal = document.getElementById("llm-modal");
  document.getElementById("llm-provider").value = state.llmConfig.provider || "gemini";
  document.getElementById("llm-api-key").value = state.llmConfig.api_key || "";
  document.getElementById("llm-model").value = state.llmConfig.model || "gemini-2.5-flash";
  document.getElementById("llm-base-url").value = state.llmConfig.base_url || "";
  toggleBaseUrlField();
  document.getElementById("llm-test-result").textContent = "";
  modal.classList.remove("hidden");
}

function toggleBaseUrlField() {
  const prov = document.getElementById("llm-provider").value;
  document.getElementById("llm-base-url-wrap").classList.toggle("hidden", prov !== "compatible");
  const modelInput = document.getElementById("llm-model");
  if (!modelInput.value) {
    modelInput.value = prov === "openai" ? "gpt-4o-mini" : prov === "compatible" ? "qwen2.5:14b" : "gemini-2.5-flash";
  }
}

function bindLLMModal() {
  const modal = document.getElementById("llm-modal");
  document.getElementById("open-llm-modal").addEventListener("click", openLLMModal);
  document.getElementById("close-llm-modal").addEventListener("click", () => modal.classList.add("hidden"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });

  document.getElementById("llm-provider").addEventListener("change", () => {
    const prov = document.getElementById("llm-provider").value;
    document.getElementById("llm-model").value =
      prov === "openai" ? "gpt-4o-mini" : prov === "compatible" ? "qwen2.5:14b" : "gemini-2.5-flash";
    toggleBaseUrlField();
  });

  function readModalCfg() {
    return {
      provider: document.getElementById("llm-provider").value,
      api_key: document.getElementById("llm-api-key").value.trim(),
      model: document.getElementById("llm-model").value.trim(),
      base_url: document.getElementById("llm-base-url").value.trim(),
    };
  }

  document.getElementById("save-llm-btn").addEventListener("click", () => {
    saveLLMConfig(readModalCfg());
    modal.classList.add("hidden");
    showToast("直連設定已暫存在本分頁。");
  });

  document.getElementById("clear-llm-btn").addEventListener("click", () => {
    saveLLMConfig({ provider: "gemini", api_key: "", model: "gemini-2.5-flash", base_url: "" });
    document.getElementById("llm-api-key").value = "";
    document.getElementById("llm-test-result").textContent = "已清除本分頁儲存的金鑰。";
  });

  document.getElementById("test-llm-btn").addEventListener("click", async () => {
    const out = document.getElementById("llm-test-result");
    out.textContent = "正在測試連線⋯⋯";
    try {
      const res = await apiRequest("/api/llm/test", {
        method: "POST",
        body: JSON.stringify({ llm: readModalCfg() }),
      });
      out.textContent = `連線成功：${res.provider} / ${res.model}`;
      out.style.color = "var(--pine)";
    } catch (err) {
      out.textContent = `測試失敗：${err.message}`;
      out.style.color = "var(--seal-red)";
    }
  });
}

document.addEventListener("DOMContentLoaded", initApp);
