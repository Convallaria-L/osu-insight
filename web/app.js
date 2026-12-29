/* osu-insight — no-build frontend. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const state = {
    meta: null,
    data: null,
    tasks: new Map(),
    active: null,
    resultHash: null,
    scroll: 0,
    localPlayers: [],
    localMode: "official",
    localPlayer: null,
    sortKey: "pp",
    sortDir: -1,
    reconcile: null,
    current: null,
    modSelection: { include: [], exclude: [], platform: "all" },
    modRequest: null,
    binding: false,
    pendingSearch: null,
    afterBind: null,
  };
  const STATUS_TEXT = { queued: "排队中", running: "分析中", done: "完成", failed: "失败" };

  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));

  const fmtInt = (n) =>
    n == null || Number.isNaN(Number(n)) ? "—" : Number(n).toLocaleString("en-US");

  const fmtPp = (n) =>
    n == null || Number.isNaN(Number(n))
      ? "—"
      : Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 });

  const fmtDate = (s) => (s ? String(s).slice(0, 10) : "—");

  const generatedTime = value => {
    const date = new Date(value);
    if (!value || Number.isNaN(date.valueOf())) return "";
    return date.toLocaleString("sv-SE", {dateStyle: "short", timeStyle: "short"});
  };

  async function api(path, options = {}) {
    const response = await fetch(path, {
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(45000),
      ...options,
    });
    let body = {};
    try {
      body = await response.json();
    } catch {
      body = {};
    }
    if (!response.ok) {
      const error = new Error(body.detail || `HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return body;
  }

  const ui = createInterface({$, esc});
  const {t, modIconsHtml, starBadge, grade} = ui;
  const profile = createProfile({
    $, api, ui, esc, fmtInt, fmtPp, generatedTime, rankHistoryPairs, jump, openSetupModal, filterMaps,
  });

  const live = createLiveView({$, esc, fmtInt, fmtPp, ui, remoteImage: profile.remoteImage});

  function setView(view) {
    ui.hideTip();
    if (view !== "loading") $("#live").classList.add("hidden");
    if (state.view === "dashboard" && view !== "dashboard") state.scroll = window.scrollY;
    state.view = view;
    for (const id of ["home", "loading", "error", "dashboard"]) {
      $("#" + id).classList.toggle("hidden", id !== view);
    }
    $("#close-view").classList.toggle("hidden", view === "home");
    $("#sections").classList.toggle("hidden", view !== "dashboard");
    window.scrollTo(0, 0);
    if (view === "dashboard") updateSections();
  }

  function navigate(hash, replace = false) {
    if (location.hash === hash && !location.search) return;
    history[replace ? "replaceState" : "pushState"](null, "", location.pathname + hash);
  }

  function showError(message, { retry, settings, cache, details } = {}) {
    state.active = null;
    setView("error");
    if (!details && (message.length > 220 || message.includes("\n"))) {
      details = message;
      message = t("请展开错误详情，检查数据后重试。");
    }
    state.errorText = message;
    $("#error-msg").textContent = t(message);
    $("#error-details").classList.toggle("hidden", !details);
    $("#error-details").open = false;
    $("#error-details pre").textContent = details || "";
    $("#error-retry").classList.toggle("hidden", !retry);
    $("#error-retry").onclick = retry || null;
    $("#error-setup").classList.toggle("hidden", !settings);
    $("#error-cache").classList.toggle("hidden", !cache);
    $("#error-cache").onclick = cache || null;
    $("#error-previous").classList.toggle("hidden", !state.data || Boolean(cache));
    $("#error button:not(.hidden)")?.focus();
  }

  let toastTimer = null;
  function toast(message) {
    const el = $("#toast");
    el.dataset.source = message;
    el.textContent = t(message);
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  function homeHint(message = "", resume = null) {
    state.pendingSearch = resume;
    const configured = state.meta?.api_configured;
    const hint = $("#home-hint");
    state.hintText = message;
    hint.textContent = t(message) || (configured
      ? t("已绑定 osu! API，可直接搜索玩家。")
      : t("在线搜索需要绑定 osu! API。本地分析和演示可直接使用。"));
    hint.classList.toggle("setup-err", Boolean(message));
    $("#setup-link").classList.toggle("hidden", Boolean(configured));
    $("#setup-link").textContent = resume ? t("绑定并继续") : t("绑定 API");
  }

  async function checkSetup() {
    const dialog = $("#setup-modal");
    try {
      const status = await api("/api/v1/setup");
      if (!dialog.open) return;
      $("#api-badge").textContent = status.api_configured ? t("已绑定") : t("未绑定");
      $("#api-badge").className = "setup-badge " + (status.api_configured ? "ok" : "warn");
      const rows = [
        ["lazer Realm", status.lazer.path, status.lazer.available],
        ["stable scores.db", status.stable.path, status.stable.available],
        [t("官方 pp 引擎"), status.engine_ready ? t("就绪") : t("不可用"), status.engine_ready],
      ];
      $("#setup-status").innerHTML = rows.map(([label, text, ok]) => `
        <div class="setup-row">
          <span class="setup-row-label">${esc(label)}</span>
          <span class="setup-row-text">${esc(text)}</span>
          <span class="setup-badge ${ok ? "ok" : "warn"}">${ok ? "OK" : t("未就绪")}</span>
        </div>`).join("");
      $("#setup-foot").textContent =
        t`版本 ${status.version} · 算法 ${status.algorithm_epoch} · 限流 ${status.rate_limit_per_minute}/min\n` +
        t`配置文件 ${status.settings_file}`;
    } catch (error) {
      $("#setup-status").textContent = error.message;
    }
  }

  function showCredentials(show) {
    $("#setup-form").classList.toggle("hidden", !show);
    $("#api-toggle").textContent = show ? t("收起") : state.meta?.api_configured ? t("更换凭据") : t("绑定 API");
    $("#api-toggle").setAttribute("aria-expanded", String(show));
    $("#setup-api-msg").textContent = "";
    if (!show) $("#setup-client-secret").value = "";
    else $("#setup-client-id").focus();
  }

  function openSetupModal(resume = null) {
    state.afterBind = resume || (state.view === "home" ? state.pendingSearch : null);
    $("#setup-api-msg").textContent = "";
    $("#setup-form").reset();
    $("#setup-modal").showModal();
    const localError = state.view === "error" && location.hash.startsWith("#/local");
    showCredentials(!state.meta?.api_configured && !localError);
    if (localError) $("#setup-check").focus();
    checkSetup();
  }

  function closeSetupModal() {
    if (state.binding) return;
    state.afterBind = null;
    $("#setup-client-secret").value = "";
    $("#setup-modal").close();
  }

  function setBinding(busy) {
    state.binding = busy;
    for (const control of document.querySelectorAll("#setup-form input, #setup-form button, #setup-close, #api-toggle")) {
      control.disabled = busy;
    }
    $("#setup-test").textContent = busy ? t("验证中…") : t("保存并测试");
  }

  async function bindApiCredentials(event) {
    event.preventDefault();
    if (state.binding) return;
    const id = $("#setup-client-id");
    const secret = $("#setup-client-secret");
    const clientId = id.value.trim();
    const clientSecret = secret.value.trim();
    const msg = $("#setup-api-msg");
    if (!/^\d+$/.test(clientId) || !clientSecret) {
      msg.textContent = !/^\d+$/.test(clientId) ? t("请输入数字 Client ID。") : t("请填写 Client Secret。");
      msg.className = "tiny setup-err";
      (!/^\d+$/.test(clientId) ? id : secret).focus();
      return;
    }
    setBinding(true);
    msg.textContent = t("正在向 osu! API 验证凭据…");
    msg.className = "tiny muted";
    try {
      await api("/api/v1/setup/api", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
      });
    } catch (error) {
      msg.textContent = t`绑定失败：${error.message}`;
      msg.className = "tiny setup-err";
      setBinding(false);
      secret.focus();
      secret.select();
      return;
    }
    const resume = state.afterBind;
    setBinding(false);
    closeSetupModal();
    if (state.meta) state.meta.api_configured = true;
    homeHint();
    toast("osu! API 绑定成功");
    await loadMeta().catch(error => toast(error.message));
    if (state.view === "home" || state.view === "dashboard") resume?.();
  }

  function renderHome(replace = false) {
    state.active = null;
    setView("home");
    navigate("#/", replace);
    updateActivity();
    $("#user-input").focus({preventScroll: true});
    $("#user-input").select();
  }

  function resumeResults() {
    if (!state.data) return;
    state.active = null;
    setView("dashboard");
    navigate(state.resultHash);
    window.scrollTo(0, state.scroll || 0);
    updateSections();
  }

  function parsePlayer(text) {
    const raw = String(text ?? "").trim();
    const profile = raw.match(/^(?:https?:\/\/)?osu\.ppy\.sh\/(?:users|u)\/([^/?#]+)(?:\/[^?#]*)?(?:[?#].*)?$/i);
    let name = raw;
    if (profile) {
      try { name = decodeURIComponent(profile[1]); } catch { return ""; }
    }
    name = name.replace(/^@+/, "").trim();
    if (!name || name.length > 64 || /^\.{1,2}$/.test(name) || /[\/\\?#:@\x00-\x1f]/.test(name)) return "";
    if (/^\d+$/.test(name) && BigInt(name) > 9223372036854775807n) return "";
    return name;
  }

  async function loadMeta() {
    const meta = await api("/api/v1/meta");
    state.meta = meta;
    $("#demo-btn").classList.toggle("hidden", meta.demo_available === false);
    state.localPlayers = meta.local_players || [];
    if (meta.local_available && !state.localPlayers.length) {
      state.localPlayers = await api("/api/v1/local/players");
    }
    populateLocalPlayers();
  }

  function populateLocalPlayers() {
    const select = $("#local-player");
    select.replaceChildren(...state.localPlayers.map(p => new Option(
      `${p.username} (${fmtInt(p.total_scores)}${p.stable_scores ? " · stable " + fmtInt(p.stable_scores) : ""})`,
      p.id
    )));
    if (state.localPlayers.some(p => String(p.id) === state.localPlayer)) select.value = state.localPlayer;
    if (state.localPlayers.length) select.add(new Option(t("重新扫描所有玩家…"), "scan"));
    select.classList.toggle("hidden", !state.localPlayers.length);
  }

  function taskTime(task) {
    const seconds = Math.floor((performance.now() - task.started) / 1000);
    const pad = n => String(n).padStart(2, "0");
    return `${pad(Math.floor(seconds / 60))}:${pad(seconds % 60)}`;
  }

  function updateActivity() {
    if (state.view !== "home") return;
    const area = $("#activity");
    const entries = new Map();
    for (const task of [...state.tasks.values()].reverse()) {
      const status = task.error ? t("查看错误") : task.result ? t("查看结果") : t`查看进度  ${taskTime(task)}`;
      const subject = task.title && task.subject === "本地成绩" ? t(task.subject) : task.subject;
      entries.set(task.key, [`${subject} · ${status}`, () => openTask(task)]);
    }
    if (state.data) entries.set("previous", [t`继续查看 ${state.current.user}`, resumeResults]);
    for (const item of [...area.children]) {
      if (!entries.has(item.dataset.key)) item.remove();
    }
    let index = 0;
    for (const [key, [text, action]] of entries) {
      let button = area.children[index++];
      if (button?.dataset.key !== key) {
        const next = document.createElement("button");
        next.type = "button";
        next.dataset.key = key;
        area.insertBefore(next, button || null);
        button = next;
      }
      button.textContent = text;
      button.onclick = action;
    }
    area.classList.toggle("hidden", entries.size === 0);
  }

  function showProgress(task) {
    const {progress, message, status} = task.job || {};
    const pct = Math.round(Math.max(0, Math.min(100, Number(progress || 0) * 100)));
    live.render(task);
    const busy = !pct;
    $("#loading-title").textContent = task.preview ? t("正在更新分析") :
      t(task.title) || t`正在分析玩家 ${task.subject}`;
    $("#loading-msg").textContent = t(message || STATUS_TEXT[status] || "准备中");
    $("#elapsed").textContent = (busy ? "" : `${pct}% · `) + taskTime(task);
    $(".progress").classList.toggle("busy", busy);
    if (busy) $(".progress").removeAttribute("aria-valuenow");
    else $(".progress").setAttribute("aria-valuenow", pct);
    $("#progress-bar").style.width = busy ? "35%" : `${pct}%`;
  }

  // Every request owns its timer and completion. Only the selected task may
  // change pages. A background completion just updates the home activity list.
  function openTask(task, replace = false) {
    state.active = task;
    navigate(task.hash, replace);
    if (!task.error && !task.result) {
      setView("loading");
      showProgress(task);
      return;
    }
    state.active = null;
    live.leave(task);
    if (!task.pollId || !task.error) state.tasks.delete(task.key);
    if (task.error) {
      showError(task.error, task);
      return;
    }
    const data = task.result;
    state.data = data;
    state.scroll = 0;
    state.sortKey = "pp";
    state.sortDir = -1;
    $("#map-search").value = task.liveQuery || "";
    render(data);
    if (state.current.kind === "local") {
      state.localMode = state.current.mode;
      state.resultHash = localHash(state.localMode, state.localPlayer);
    } else {
      state.resultHash = playerHash(state.current.user);
    }
    navigate(state.resultHash, true);
    if (task.liveQuery || task.liveAnchor || task.liveFocus) {
      jump("top-plays");
      const anchor = [...$("#top-table").rows].find(row =>
        !row.classList.contains("hidden") && row.dataset.id === task.liveAnchor);
      const wrap = $("#top-plays .table-wrap");
      if (anchor) wrap.scrollTop = anchor.offsetTop - $("thead", wrap).offsetHeight;
      if (task.liveFocus) $("#map-search").focus({preventScroll:true});
    }
    updateSections();
  }

  async function runTask(spec, execute) {
    const existing = state.tasks.get(spec.key);
    if (existing) return openTask(existing);
    const task = {...spec, started: performance.now()};
    state.tasks.set(task.key, task);
    openTask(task);
    const timer = setInterval(() => {
      if (state.active === task) showProgress(task);
      else updateActivity();
    }, 1000);
    try {
      task.result = await execute(task);
    } catch (error) {
      task.error = error.message || "任务失败";
      if (task.pollId) {
        // Losing a GET response is not a reason to create another import.
        const pollId = task.pollId;
        task.retry = () => {
          state.tasks.delete(task.key);
          return runTask({...spec, pollId}, execute);
        };
      }
    } finally {
      clearInterval(timer);
    }
    if (state.active === task) openTask(task, true);
    else updateActivity();
  }

  async function pollJob(task, jobId) {
    if (!jobId) throw new Error(t("找不到分析任务，请重试。"));
    task.pollId = jobId;
    let failures = 0;
    while (true) {
      try {
        const since = task.preview?.revision ? `?since=${task.preview.revision}` : "";
        task.job = await api(`/api/v1/jobs/${encodeURIComponent(jobId)}${since}`);
        if (task.job.preview) {
          // JSON decoding creates a new object even if only counts changed.
          const prior = task.preview?.user;
          if (prior && JSON.stringify(prior) === JSON.stringify(task.job.preview.user)) {
            task.job.preview.user = prior;
          }
          task.preview = task.job.preview;
        }
        failures = 0;
      } catch (error) {
        if (error.status === 404) {
          task.pollId = null;
          throw error;
        }
        if (++failures >= 3) throw new Error(t("暂时无法读取进度。重试会重新连接已有任务。"));
        task.job = {message: "暂时无法读取进度，正在重连…"};
      }
      if (state.active === task) showProgress(task);
      if (task.job.status === "done") return task.job;
      if (["failed", "cancelled"].includes(task.job.status)) {
        task.pollId = null;
        if (task.key === "local" && task.job.message && task.job.message !== "失败" && task.job.error) {
          task.details = task.job.error;
          throw new Error(task.job.message);
        }
        throw new Error(task.job.error || t("分析失败"));
      }
      await new Promise(resolve => setTimeout(resolve, task.preview ? 600 : 350));
    }
  }

  const playerHash = user => `#/player?user=${encodeURIComponent(user)}`;
  const localHash = (mode, player) => `#/local?mode=${mode}${player ? "&player=" + encodeURIComponent(player) : ""}`;

  function analyze(name, refresh = false) {
    const user = parsePlayer(name);
    const input = $("#user-input");
    if (!user) {
      if (state.view !== "home") renderHome(true);
      homeHint("请输入用户名、数字 ID 或 osu! 玩家主页链接。");
      input.focus();
      input.select();
      return;
    }
    const demo = ["demo", "demo_player"].includes(user.toLowerCase());
    if (!demo && !state.meta?.api_configured) {
      if (state.view !== "home") renderHome(true);
      homeHint("搜索这位玩家需要先绑定 osu! API。", () => analyze(user, refresh));
      $("#setup-link").focus();
      return;
    }
    homeHint();
    return runTask({
      key: demo ? "demo" : `api:${user.toLowerCase()}`,
      subject: user, hash: playerHash(user),
      retry: () => analyze(user, refresh), settings: !demo,
    }, async task => {
      const response = task.pollId ? {job_id: task.pollId} : await api(
        `/api/v1/players/${encodeURIComponent(user)}/analyze?demo=${demo}&refresh=${refresh}`,
        { method: "POST" }
      );
      const job = response.status === "cached" ? response : await pollJob(task, response.job_id);
      const resolved = demo ? "demo_player" : job.user_id || user;
      return api(`/api/v1/players/${encodeURIComponent(resolved)}`);
    });
  }

  function analyzeLocal(force = false, mode = state.localMode, selected = state.localPlayer) {
    homeHint();
    const profile = selected === "scan" ? null
      : state.localPlayers.find(p => String(p.id) === selected) || state.localPlayers[0];
    const player = profile?.id;
    const hash = localHash(mode, player);
    return runTask({
      key: "local", subject: profile?.username || "本地成绩", title: "分析本地成绩", hash,
      settings: true, retry: () => analyzeLocal(force, mode, selected),
    }, async task => {
      const params = new URLSearchParams({mode});
      if (player != null) params.set("player", player);
      if (!task.pollId) {
        const plan = await api(`/api/v1/local/plan?${params}`);
        if (!force && plan.cached) {
          task.retry = () => analyzeLocal(true, mode, selected);
          return api(`/api/v1/local?${params}`);
        }
        if (plan.cached) task.cache = () => loadLocal(mode, player);
        if (plan.problem === "missing_realm") {
          throw new Error(t("未找到 client.realm。请在桌面设置里选择 lazer 数据目录，或先登录 osu!lazer 并游玩。"));
        }
        if (plan.problem === "missing_engine") {
          throw new Error(t("未找到官方 pp 引擎。请使用完整桌面包，或先构建 osu-pp-bridge。"));
        }
        const endpoint = player != null && !plan.rescan
          ? `/api/v1/local/${encodeURIComponent(player)}/recompute` : "/api/v1/local/import";
        const response = await api(`${endpoint}?mode=${mode}`, {method: "POST"});
        task.pollId = response.job_id;
      }
      await pollJob(task, task.pollId);
      await loadMeta();
      const previous = String(player ?? state.localPlayer);
      const resolved = state.localPlayers.find(p => String(p.id) === previous)?.id ?? state.localPlayers[0]?.id;
      if (resolved == null) throw new Error(t("未找到本地玩家，请先在 osu!lazer 登录并游玩。"));
      params.set("player", resolved);
      return api(`/api/v1/local?${params}`);
    });
  }

  function loadLocal(mode, player = state.localPlayer) {
    const hash = localHash(mode, player);
    return runTask({
      key: hash, title: "读取本地成绩", subject: "本地成绩", hash,
      settings: true, retry: () => analyzeLocal(true, mode, player == null ? null : String(player)),
    }, () => api("/api/v1/local?" + hash.split("?")[1]));
  }

  function refreshCurrent() {
    if (state.current.kind === "local") analyzeLocal(true);
    else analyze(state.current.user, true);
  }

  function route() {
    if ($("#mod-modal").open) closeModModal();
    if ($("#setup-modal").open) closeSetupModal();
    const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
    const params = new URLSearchParams(query);
    const pending = [...state.tasks.values()].find(task => task.hash === location.hash);
    if (pending) return openTask(pending, true);
    if (state.data && location.hash === state.resultHash) return resumeResults();
    if (path === "local") {
      const mode = params.get("mode") === "all" ? "all" : "official";
      if (state.meta?.local_available) loadLocal(mode, params.get("player"));
      else {
        renderHome(true);
        homeHint("还没有本地结果。请先点击“分析本地成绩”。");
      }
    } else if (path === "player" && params.get("user")) {
      const user = params.get("user");
      $("#user-input").value = user;
      analyze(user, false);
    } else {
      renderHome(true);
    }
  }

  // --- mod filter -----------------------------------------------------------
  function modOptionsFromData(data) {
    if (Array.isArray(data.available_mods) && data.available_mods.length) {
      return data.available_mods.map((item) => ({ id: item.id, count: item.count }));
    }
    // Fallback for older cached payloads: derive from the visible Top 200.
    const counts = new Map();
    for (const play of data.score_index || data.top_plays || []) {
      const text = String(play.mods || "").toUpperCase();
      if (!text || text === "NM") continue;
      const parts = ui.parts(text);
      const buckets = new Set(parts.map(part => ["DT", "NC"].includes(part) ? "DT(NC)" : part));
      for (const bucket of buckets) counts.set(bucket, (counts.get(bucket) || 0) + 1);
    }
    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([id, count]) => ({ id, count }));
  }

  function modRowHtml(option) {
    const label = esc(option.id);
    return `
      <div class="mod-row" data-mod="${esc(option.id)}">
        <span class="mod-name">${modIconsHtml(option.id)}</span>
        <span class="mod-count">${option.count}</span>
        <label class="mod-pick in" title="${t`只统计包含 ${label} 的成绩`}">
          <input type="checkbox" data-kind="in" value="${esc(option.id)}" aria-label="${t`包含 ${label}`}">
          <span>✓</span>
        </label>
        <label class="mod-pick out" title="${t`只统计不包含 ${label} 的成绩`}">
          <input type="checkbox" data-kind="out" value="${esc(option.id)}" aria-label="${t`不包含 ${label}`}">
          <span>✗</span>
        </label>
      </div>`;
  }

  function openModModal() {
    if (!state.data) return;
    const options = modOptionsFromData(state.data);
    const saved = state.modSelection;
    $("#mod-options").innerHTML = options.length
      ? options.map(modRowHtml).join("")
      : `<span class="muted tiny">${t("当前没有可选模组，仍可按平台筛选。")}</span>`;
    for (const input of document.querySelectorAll("#mod-options input")) {
      const list = input.dataset.kind === "in" ? saved.include : saved.exclude;
      if (list.includes(input.value)) {
        input.checked = true;
        input.closest(".mod-row").classList.add("active");
      }
    }
    const counts = {...state.data.pool_platforms};
    if (!state.data.pool_platforms) {
      counts.stable = counts.lazer = 0;
      for (const play of state.data.score_index || state.data.top_plays || []) {
        if (play.pp > 0) counts[play.platform || (play.is_lazer ? "lazer" : "stable")]++;
      }
    }
    counts.all = Number(counts.stable || 0) + Number(counts.lazer || 0);
    for (const option of document.querySelectorAll('[name="platform"]')) {
      const key = option.value;
      const name = key === "all" ? t("全部") : t`仅 ${key}`;
      option.nextElementSibling.textContent = `${name} (${fmtInt(counts[key] || 0)})`;
      option.disabled = key !== "all" && !counts[key];
      option.checked = key === (counts[saved.platform] ? saved.platform : "all");
    }
    $("#mod-hint").textContent = "";
    $("#mod-modal").showModal();
    $('input[name="platform"]:checked').focus();
  }

  function resetModDraft() {
    for (const input of document.querySelectorAll("#mod-options input")) input.checked = false;
    for (const row of document.querySelectorAll("#mod-options .mod-row")) row.classList.remove("active");
    $('input[name="platform"][value="all"]').checked = true;
    $("#mod-hint").textContent = "";
  }

  function setFilterBusy(busy) {
    $("#mod-fields").disabled = $("#mod-clear").disabled = $("#mod-apply").disabled = busy;
    $("#mod-apply").textContent = busy ? t("筛选中…") : t("应用筛选");
  }

  function closeModModal() {
    state.modRequest?.abort();
    state.modRequest = null;
    setFilterBusy(false);
    $("#mod-modal").close();
  }

  function readModSelection() {
    const include = [];
    const exclude = [];
    for (const input of document.querySelectorAll("#mod-options input:checked")) {
      (input.dataset.kind === "in" ? include : exclude).push(input.value);
    }
    return { include, exclude, platform: $('input[name="platform"]:checked').value };
  }

  function modQueryPath({ include, exclude, platform }) {
    const current = state.current || {};
    if (current.kind === "local") {
      const params = new URLSearchParams({
        mode: current.mode || "official",
        include: include.join(","),
        exclude: exclude.join(","),
        platform: platform || "all",
      });
      if (current.player) params.set("player", current.player);
      return `/api/v1/local/mod-filter?${params.toString()}`;
    }
    const params = new URLSearchParams({
      include: include.join(","),
      exclude: exclude.join(","),
      platform: platform || "all",
    });
    return `/api/v1/players/${encodeURIComponent(current.user)}/mod-filter?${params.toString()}`;
  }

  async function applyModFilter(event) {
    event.preventDefault();
    if (state.modRequest) return;
    const request = new AbortController();
    state.modRequest = request;
    const selection = readModSelection();
    const source = state.data;
    setFilterBusy(true);
    $("#mod-hint").textContent = "";
    try {
      const result = await api(modQueryPath(selection), {
        signal: AbortSignal.any([request.signal, AbortSignal.timeout(45000)]),
      });
      if (state.modRequest !== request || state.data !== source) return;
      renderModResult(result);
      state.modSelection = selection;
      $("#mod-filter-btn").textContent = t("编辑筛选");
      closeModModal();
      jump("mod-result-card");
    } catch (error) {
      if (request.signal.aborted) return;
      $("#mod-hint").textContent = t`筛选失败，请重试。${error.message}`;
    } finally {
      if (state.modRequest === request) {
        state.modRequest = null;
        setFilterBusy(false);
      }
    }
  }

  function clearModResult() {
    state.modResult = null;
    state.modSelection = { include: [], exclude: [], platform: "all" };
    $("#mod-filter-btn").textContent = t("筛选成绩");
    $("#mod-result-card").classList.add("hidden");
    $('[data-target="mod-result-card"]').classList.add("hidden");
    updatePicker();
    $("#mod-result-chips").innerHTML = "";
    $("#mod-result-metrics").innerHTML = "";
    $("#mod-result-table").innerHTML = "";
    $("#mod-result-note").textContent = "";
  }

  function renderModResult(result) {
    state.modResult = result;
    const card = $("#mod-result-card");
    card.classList.remove("hidden");
    $('[data-target="mod-result-card"]').classList.remove("hidden");
    updatePicker();

    const pp = result.pp || {};
    const counts = result.counts || {};
    const include = result.include || [];
    const exclude = result.exclude || [];
    const platform = result.platform || "all";

    const chips = [];
    for (const mod of include) chips.push(`<span class="pill dt">${t("含")} ${modIconsHtml(mod)}</span>`);
    for (const mod of exclude) chips.push(`<span class="pill off">${t("不含")} ${modIconsHtml(mod)}</span>`);
    if (platform !== "all") {
      const cls = platform === "stable" ? "plat-stable" : "plat-lazer";
      chips.push(`<span class="pill ${cls}">${esc(platform)}</span>`);
    }
    if (!chips.length) chips.push(`<span class="pill ok">${t("全部成绩")}</span>`);
    $("#mod-result-chips").innerHTML = chips.join("");

    const item = (label, value, sub) => `
      <div class="metric">
        <div class="k">${esc(label)}</div>
        <div class="v">${esc(String(value))}</div>
        <div class="s">${esc(sub || "")}</div>
      </div>`;

    $("#mod-result-metrics").innerHTML = [
      item(t("筛选后表现分"), fmtPp(pp.total), `${fmtPp(pp.weighted)} + ${fmtPp(pp.bonus)} bonus`),
      item(t("加权和（每图最佳）"), fmtPp(pp.weighted), t`${counts.used ?? 0} 条计入`),
      item(t("匹配成绩"), fmtInt(counts.matched), t`共 ${fmtInt(counts.scores)} 条`),
      item(t("唯一谱面"), fmtInt(counts.unique_maps), t("去重后")),
    ].join("");

    const scope = state.data.meta?.demo ? t("演示成绩")
      : result.scope === "all-scored" ? t("本地计分成绩")
      : result.scope === "extended" ? t("官方最佳成绩") : t("已缓存的最佳成绩");
    $("#mod-result-note").textContent = t`基于${scope}，每张谱面只取最高 pp。筛选仅影响本表。`;

    const rows = result.top_plays || [];
    $("#mod-result-table").innerHTML = rows.length
      ? rows
          .map((play) => {
            const accClass = play.acc >= 99 ? "acc-good" : play.acc >= 97 ? "acc-mid" : "";
            const plat = play.platform || "lazer";
            const platClass = plat === "stable" ? "plat-stable" : "plat-lazer";
            const mapTitle =
              play.beatmap_id > 0
                ? `<a class="map-title" href="https://osu.ppy.sh/b/${play.beatmap_id}" target="_blank" rel="noreferrer">${esc(play.title)}</a>`
                : `<span class="map-title">${esc(play.title)}</span>`;
            return `<tr>
              <td class="num">${play.position}</td>
              <td>
                ${mapTitle}
                <div class="map-sub">${esc(play.artist)} · [${esc(play.version)}]</div>
              </td>
              <td><span class="pill ${platClass}">${esc(plat)}</span></td>
              <td class="num">${starBadge(play.sr)}</td>
              <td class="grade-cell">${grade(play.rank)}</td>
              <td>${modIconsHtml(play.mods)}</td>
              <td class="num ${accClass}">${play.acc != null ? Number(play.acc).toFixed(2) + "%" : "—"}</td>
              <td class="num pp-cell">${fmtPp(play.pp)}</td>
              <td class="num">${Math.round((play.weight || 0) * 100)}%</td>
              <td class="num">${fmtDate(play.ended_at)}</td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="9" class="muted">${t("没有符合筛选条件的成绩")}</td></tr>`;
  }

  function render(data, relabel = false) {
    if (!relabel) {
      setView("dashboard");
      clearModResult();
    }
    const isLocal = Boolean(data.meta?.local || data.meta?.source === "local-lazer");
    state.current = {
      kind: data.meta?.demo
        ? "demo"
        : data.meta?.local || data.meta?.source === "local-lazer"
          ? "local"
          : "api",
      user: data.user?.username || "",
      mode: data.meta?.mode === "all" ? "all" : "official",
      player: String(data.meta?.player?.id ?? state.localPlayer ?? ""),
    };
    const breakdown = prepareSkills3(data.skills3 || null, data);
    if (relabel) profile.relabel(breakdown);
    else profile.render(data, state.current, breakdown);
    renderSkills3(breakdown);
    renderMods(data.mods || [], data.mods_breakdown || []);
    renderTags(data);
    updatePicker();
    // API mode only displays the Top 200 panels; local keeps both all + Top 200.
    $("#sr-all-panel").classList.toggle("hidden", !isLocal);
    $("#pp-all-panel").classList.toggle("hidden", !isLocal);
    $("#sr-dist-grid").classList.toggle("single", !isLocal);
    $("#pp-dist-grid").classList.toggle("single", !isLocal);
    if (isLocal) renderDistribution(data.distributions?.sr || [], $("#sr-all-chart"), "★");
    renderDistribution(
      data.distributions?.sr_top200 || data.distributions?.sr_top100 || [],
      $("#sr-top100-chart"),
      "★"
    );
    if (isLocal) renderDistribution(data.distributions?.pp || [], $("#pp-all-chart"), "pp");
    renderDistribution(
      data.distributions?.pp_top200 || data.distributions?.pp_top100 || [],
      $("#pp-top100-chart"),
      "pp"
    );
    renderTopPlays(data.top_plays || []);
    renderWarnings(data.warnings || []);

    $("#player-refresh").classList.toggle("hidden", Boolean(data.meta?.demo));
    $("#local-banner").classList.toggle("hidden", !isLocal);
    $("#local-mode").classList.toggle("hidden", !isLocal);
    if (isLocal) {
      const mode = data.meta.mode === "all" ? "all" : "official";
      const playerId = String(data.meta.player?.id ?? state.localPlayer ?? "");
      if (playerId) {
        $("#local-player").value = playerId;
        state.localPlayer = playerId;
      }
      const stableInfo = data.meta.stable || {};
      const stableN = Number(stableInfo.scores || 0);
      const lazerN = Number(data.meta.lazer_scores ?? (data.meta.total_local_scores ?? 0) - stableN);
      // 计分/不计 must follow the active mode: official counts only pp-eligible
      // plays, "all" counts every computed play. The remainder = total - scored.
      const totalScores = Number(data.meta.total_local_scores ?? lazerN + stableN);
      const scoredCount = Number(
        data.career?.scored_count ?? data.meta.score_count ?? data.meta.pp_eligible ?? 0
      );
      const notCounted = Math.max(0, totalScores - scoredCount);
      $("#local-banner-text").textContent =
        t`lazer ${fmtInt(lazerN)} + stable ${fmtInt(stableN)} · 计分 ${fmtInt(scoredCount)} · ${fmtInt(notCounted)} 不计`;
      for (const button of document.querySelectorAll("#local-mode button")) {
        button.classList.toggle("active", button.dataset.mode === mode);
        button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
      }
    }

    if (!relabel) {
      $("#reconcile-panel").classList.add("hidden");
      state.reconcile = null;
      if (!isLocal && !data.meta?.demo) loadReconcile(data);
    } else if (state.reconcile) {
      renderReconcile(state.reconcile);
    }
    const m = data.meta || {};
    $("#footnote").textContent =
      t`生成于 ${m.generated_at || "—"} · 算法 epoch ${m.algorithm_epoch || "—"} · ` +
      t`引擎 ${m.engine_version || "—"} · 有效成绩 ${m.score_count ?? "—"} 条 · ` +
      t`属性覆盖 ${Math.round((m.attribute_coverage || 0) * 100)}%`;
  }

  function computeSkills3FromReport(rows) {
    const usable = (rows || []).filter(
      (row) =>
        row.pp_aim != null &&
        row.pp_speed != null &&
        row.pp_reading != null
    );
    if (!usable.length) return null;
    const top = [...usable]
      .sort((a, b) => Number(b.engine_pp ?? b.api_pp ?? 0) - Number(a.engine_pp ?? a.api_pp ?? 0))
      .slice(0, 200);
    const pp = { aim: 0, speed: 0, reading: 0 };
    let weightedTotal = 0;
    top.forEach((row, index) => {
      const weight = 0.95 ** index;
      pp.aim += weight * Math.max(0, Number(row.pp_aim) || 0);
      pp.speed += weight * Math.max(0, Number(row.pp_speed) || 0);
      pp.reading += weight * Math.max(0, Number(row.pp_reading) || 0);
      weightedTotal += weight * Math.max(0, Number(row.engine_pp ?? row.api_pp ?? 0));
    });
    const total = pp.aim + pp.speed + pp.reading;
    if (total <= 0) return null;
    const shares = {
      aim: pp.aim / total,
      speed: pp.speed / total,
      reading: pp.reading / total,
    };
    return {
      pp,
      total_pp: total,
      weighted_total_pp: weightedTotal,
      accuracy_pp: Math.max(0, weightedTotal - total),
      accuracy_source: "derived",
      shares,
      dominant: Object.keys(shares).reduce((a, b) => (shares[a] > shares[b] ? a : b)),
      sample: top.length,
    };
  }

  function prepareSkills3(skills, data) {
    // New payloads already carry pure axis pp + accuracy_pp + bonus_pp.  Older
    // caches stored the previous normalised values; restore their raw_pp and
    // derive the accuracy component from the Top 200 weighted total.
    if (!skills) return skills;
    let pp = skills.pp || {};
    if (skills.normalized && skills.raw_pp) pp = skills.raw_pp;
    let accuracy = skills.accuracy_pp;
    if (accuracy == null) {
      const sample = Math.min(200, Number(skills.sample) || 0);
      let weighted = 0;
      (data?.top_plays || []).slice(0, sample).forEach((play, index) => {
        weighted += (Number(play.pp) || 0) * 0.95 ** index;
      });
      accuracy = Math.max(
        0,
        weighted -
          (Number(pp.aim || 0) + Number(pp.speed || 0) + Number(pp.reading || 0))
      );
    }
    let bonus = skills.bonus_pp;
    if (bonus == null) bonus = data?.career?.bonus_pp ?? 0;
    return {
      ...skills,
      pp,
      accuracy_pp: accuracy,
      bonus_pp: Number(bonus) || 0,
      normalized: false,
    };
  }

  function renderSkills3(skills) {
    const box = $("#skill3");
    const legend = $("#skill3-legend");
    const note = $("#skill3-note");
    if (!skills?.shares) {
      box.innerHTML = `<div class="muted">${t("暂无官方 pp 分量")}</div>`;
      legend.innerHTML = "";
      note.textContent = t("需要官方引擎的 pp_aim / pp_speed / pp_reading 才能生成三元图。");
      return;
    }

    const shares = {
      aim: Number(skills.shares.aim) || 0,
      speed: Number(skills.shares.speed) || 0,
      reading: Number(skills.shares.reading) || 0,
    };
    const vertices = {
      aim: [180, 34],
      speed: [38, 250],
      reading: [322, 250],
    };
    const center = [180, 178];
    const point = [
      shares.aim * vertices.aim[0] + shares.speed * vertices.speed[0] + shares.reading * vertices.reading[0],
      shares.aim * vertices.aim[1] + shares.speed * vertices.speed[1] + shares.reading * vertices.reading[1],
    ];
    const names = {aim:t("瞄准"), speed:t("速度"), reading:t("读图")};
    const pct = (value) => `${Math.round(value * 100)}%`;

    const grid = [];
    for (const factor of [0.25, 0.5, 0.75]) {
      const scale = (vertex, c) => [
        c[0] + (vertex[0] - c[0]) * factor,
        c[1] + (vertex[1] - c[1]) * factor,
      ];
      const a = scale(vertices.aim, center);
      const s = scale(vertices.speed, center);
      const r = scale(vertices.reading, center);
      grid.push(
        `<polygon points="${a.join(",")} ${s.join(",")} ${r.join(",")}" fill="none" stroke="var(--line)" stroke-width="1"/>`
      );
    }

    const label = (text, x, y, pctValue, anchor = "middle") => `
      <text x="${x}" y="${y}" text-anchor="${anchor}" class="vertex">${text}</text>
      <text x="${x}" y="${y + 15}" text-anchor="${anchor}" class="vertex-pct" fill="var(--${text.toLowerCase()})">${pct(pctValue)}</text>`;

    box.innerHTML = `
      <svg viewBox="0 0 360 290" role="img" aria-label="${t("Aim Speed Reading 三元技能图")}">
        <polygon points="${vertices.aim.join(",")} ${vertices.speed.join(",")} ${vertices.reading.join(",")}"
          fill="rgba(255,102,170,0.055)" stroke="var(--aim)" stroke-opacity=".65" stroke-width="1.5"/>
        ${grid.join("")}
        <line x1="${center[0]}" y1="${center[1]}" x2="${point[0]}" y2="${point[1]}"
          stroke="var(--blue)" stroke-width="2" stroke-dasharray="4 3"/>
        <circle cx="${center[0]}" cy="${center[1]}" r="4" fill="#0e1017" stroke="var(--muted)" stroke-width="1.5"/>
        <circle cx="${point[0]}" cy="${point[1]}" r="7" fill="var(--pink)" stroke="#fff" stroke-width="1.5"/>
        <text x="${center[0]}" y="${center[1] + 22}" text-anchor="middle" class="center-label">CENTER</text>
        ${label("AIM", vertices.aim[0], vertices.aim[1] - 12, shares.aim)}
        ${label("SPEED", vertices.speed[0] + 3, vertices.speed[1] + 18, shares.speed, "start")}
        ${label("READING", vertices.reading[0] - 3, vertices.reading[1] + 18, shares.reading, "end")}
      </svg>`;

    const items = Object.entries(names).map(([axis, name]) => {
      const weight = skills.pp?.[axis];
      const value = weight == null ? "—" : fmtPp(weight) + " pp";
      return `<div class="skill-row ${axis}">
        <span class="skill-share" style="color:var(--${axis})">${name}-${(shares[axis]*100).toFixed(2)}%</span>
        <strong>${value}</strong></div>`;
    });
    items.push(`<div class="skill-row"><span class="skill-share">ACC</span>
      <strong>${skills.accuracy_pp == null ? "—" : fmtPp(skills.accuracy_pp) + " pp"}</strong></div>`);
    items.push(`<div class="skill-row"><span class="skill-share">Bonus</span>
      <strong>${skills.bonus_pp == null ? "—" : fmtPp(skills.bonus_pp) + " pp"}</strong></div>`);
    legend.innerHTML = items.join("");
    note.textContent = t`按 ${skills.sample ?? "—"} 条最佳成绩加权。三项占比不含准确率和奖励，分量相加不等于总 pp。` +
      (skills.proxy ? t("演示使用合成成绩。") : "");
  }

  function renderTags(data) {
    const tags = data.tag_frequencies || [];
    const container = $("#tag-bars");
    const card = $("#tags-card");
    if (!tags.length) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");

    const total = Number(data.tag_total ?? tags.length);
    const tagged = Number(data.tag_sample ?? total);
    // Denominator is maps that actually have tags.
    const base = tagged;
    const rows = tags.map((item) => {
      const count = Number(item.count);
      const share = Number.isFinite(count) && base > 0 ? count / base : Number(item.share) || 0;
      return { tag: item.tag, share };
    });
    container.innerHTML = ui.tagBars(rows);
    $("#tag-note").textContent = t`共 ${total} 张谱面，${tagged} 张有标签。占比按有标签的谱面计算。悬停查看原文和含义。`;
  }

  function rankHistoryPairs(data) {
    const history = (data.rank_history || []).map(Number);
    let dates = (data.rank_history_dates || []).map(String);
    if (dates.length !== history.length) {
      const generatedAt = data.meta?.generated_at ? new Date(data.meta.generated_at) : new Date();
      const end = Number.isNaN(generatedAt.getTime()) ? new Date() : generatedAt;
      dates = history.map((_, index) => {
        const day = new Date(end.getTime());
        day.setUTCDate(day.getUTCDate() - (history.length - 1 - index));
        return day.toISOString().slice(0, 10);
      });
    }
    return history
      .map((rank, index) => [dates[index] || String(index + 1), rank])
      .sort((a, b) => a[0].localeCompare(b[0]));
  }

  function renderDistribution(values, container, unit = "") {
    const numbers = values.map(Number).filter((v) => Number.isFinite(v));
    if (!numbers.length) {
      container.innerHTML = `<p class="muted tiny">${t("无数据")}</p>`;
      return;
    }

    const bins = 24;
    let min = Math.min(...numbers);
    let max = Math.max(...numbers);
    if (min === max) {
      min -= 1;
      max += 1;
    }
    const step = (max - min) / bins || 1;
    const counts = new Array(bins).fill(0);
    for (const value of numbers) {
      const index = Math.min(bins - 1, Math.max(0, Math.floor((value - min) / step)));
      counts[index] += 1;
    }

    const percentages = counts.map((count) => (count / numbers.length) * 100);
    const maxPct = Math.max(...percentages, 1);
    const yMax = Math.max(5, Math.ceil(maxPct / 5) * 5);

    const width = 620;
    const height = 230;
    const padL = 42;
    const padR = 16;
    const padT = 14;
    const padB = 30;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const xAt = (index) => padL + ((index + 0.5) / bins) * plotW;
    const yAt = (pct) => padT + (1 - pct / yMax) * plotH;
    const points = percentages.map((pct, index) => [xAt(index), yAt(pct)]);

    const linePath = (() => {
      if (points.length === 1) return `M ${points[0][0]} ${points[0][1]}`;
      let path = `M ${points[0][0].toFixed(1)} ${points[0][1].toFixed(1)}`;
      for (let i = 0; i < points.length - 1; i += 1) {
        const p0 = points[i - 1] || points[i];
        const p1 = points[i];
        const p2 = points[i + 1];
        const p3 = points[i + 2] || p2;
        const cp1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
        const cp2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
        path += ` C ${cp1[0].toFixed(1)} ${cp1[1].toFixed(1)}, ${cp2[0].toFixed(1)} ${cp2[1].toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
      }
      return path;
    })();
    const areaPath = `${linePath} L ${points[points.length - 1][0].toFixed(1)} ${(padT + plotH).toFixed(1)} L ${points[0][0].toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;

    const yTicks = 5;
    const yGrid = Array.from({ length: yTicks + 1 }, (_, i) => {
      const pct = (yMax / yTicks) * i;
      const y = yAt(pct);
      return `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#242836" stroke-width="1"/>
        <text x="${padL - 5}" y="${y + 3}" text-anchor="end" fill="#6f7689" font-size="9">${pct.toFixed(0)}%</text>`;
    }).join("");

    const xTicks = 6;
    const xGrid = Array.from({ length: xTicks }, (_, i) => {
      const ratio = i / (xTicks - 1);
      const value = min + (max - min) * ratio;
      const x = padL + ratio * plotW;
      return `<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT + plotH}" stroke="#1d202b" stroke-width="1"/>
        <text x="${x}" y="${height - 8}" text-anchor="middle" fill="#6f7689" font-size="9">${value.toFixed(1)}${unit}</text>`;
    }).join("");

    // --- median (vertical dashed line) and curve peak (x/y annotation) -------
    const sorted = [...numbers].sort((a, b) => a - b);
    const middle = Math.floor(sorted.length / 2);
    const median =
      sorted.length % 2
        ? sorted[middle]
        : (sorted[middle - 1] + sorted[middle]) / 2;
    const xAtValue = (value) => padL + ((value - min) / (max - min)) * plotW;
    const medianX = xAtValue(median);
    const medianAnchor = medianX > width / 2 ? "end" : "start";
    const medianLabelX = medianX + (medianAnchor === "end" ? -6 : 6);
    const halo = 'paint-order="stroke" stroke="#0b0d13" stroke-width="3" stroke-linejoin="round"';
    const medianSvg = `
      <line x1="${medianX.toFixed(1)}" y1="${padT}" x2="${medianX.toFixed(1)}" y2="${padT + plotH}"
        stroke="#ffb86b" stroke-width="1.5" stroke-dasharray="4 3"/>
      <text x="${medianLabelX.toFixed(1)}" y="${padT + plotH - 5}" text-anchor="${medianAnchor}"
        fill="#ffb86b" font-size="11" font-weight="700" ${halo}>${t("中位数")} ${median.toFixed(1)}${unit}</text>`;

    const peakPct = Math.max(...percentages);
    const peakIndex = percentages.indexOf(peakPct);
    const [peakX, peakY] = points[peakIndex];
    const peakValue = min + (peakIndex + 0.5) * step;
    const peakBelow = peakY < padT + 26;
    const peakLabelY = peakBelow ? peakY + 15 : peakY - 8;
    const peakLabelX = Math.min(Math.max(peakX, padL + 60), width - padR - 60);
    const peakSvg = `
      <circle cx="${peakX.toFixed(1)}" cy="${peakY.toFixed(1)}" r="3.8"
        fill="#ff66aa" stroke="#fff" stroke-width="1.4"/>
      <text x="${peakLabelX.toFixed(1)}" y="${peakLabelY.toFixed(1)}" text-anchor="middle"
        fill="#ff66aa" font-size="11" font-weight="700" ${halo}
      >${t("峰值")} ${peakValue.toFixed(1)}${unit} · ${peakPct.toFixed(1)}%</text>`;

    container.innerHTML = `
      <div class="chart-tip hidden"></div>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${t`${unit} 分布曲线`}">
        ${yGrid}${xGrid}
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#343849" stroke-width="1"/>
        <path d="${areaPath}" fill="rgba(102,204,255,0.13)"/>
        <path d="${linePath}" fill="none" stroke="#66ccff" stroke-width="2"/>
        <circle cx="${points[0][0]}" cy="${points[0][1]}" r="2.5" fill="#66ccff"/>
        <circle cx="${points[points.length - 1][0]}" cy="${points[points.length - 1][1]}" r="2.5" fill="#66ccff"/>
        ${medianSvg}
        ${peakSvg}
        <line class="hover-line" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}"
          stroke="#ff66aa" stroke-width="1" stroke-dasharray="3 3" visibility="hidden"/>
        <circle class="hover-dot" cx="0" cy="0" r="4" fill="#ff66aa" stroke="#fff"
          stroke-width="1.5" visibility="hidden"/>
      </svg>`;

    const svg = container.querySelector("svg");
    const tip = container.querySelector(".chart-tip");
    const hoverLine = container.querySelector(".hover-line");
    const hoverDot = container.querySelector(".hover-dot");

    container.onmousemove = (event) => {
      const rect = svg.getBoundingClientRect();
      const cursorX = ((event.clientX - rect.left) / rect.width) * width;
      const index = Math.max(
        0,
        Math.min(bins - 1, Math.round(((cursorX - padL) / plotW) * bins - 0.5))
      );
      const [px, py] = points[index];
      const xValue = min + (index + 0.5) * step;

      hoverLine.setAttribute("x1", px);
      hoverLine.setAttribute("x2", px);
      hoverLine.setAttribute("visibility", "visible");
      hoverDot.setAttribute("cx", px);
      hoverDot.setAttribute("cy", py);
      hoverDot.setAttribute("visibility", "visible");

      tip.textContent = `${xValue.toFixed(1)}${unit} · ${percentages[index].toFixed(1)}%`;
      tip.classList.remove("hidden");
      const tipWidth = tip.offsetWidth || 90;
      const tipHeight = tip.offsetHeight || 30;
      let tipX = event.clientX + 14;
      let tipY = event.clientY - tipHeight - 10;
      if (tipX + tipWidth > window.innerWidth - 8) tipX = event.clientX - tipWidth - 14;
      if (tipY < 8) tipY = event.clientY + 16;
      tip.style.left = `${Math.max(8, Math.min(tipX, window.innerWidth - tipWidth - 8))}px`;
      tip.style.top = `${Math.max(8, Math.min(tipY, window.innerHeight - tipHeight - 8))}px`;
    };
    container.onmouseleave = () => {
      tip.classList.add("hidden");
      hoverLine.setAttribute("visibility", "hidden");
      hoverDot.setAttribute("visibility", "hidden");
    };
  }

  function renderBars(container, items, labelKey, valueKey) {
    if (!items.length) {
      container.innerHTML = `<p class="muted tiny">${t("无数据")}</p>`;
      return;
    }
    const max = Math.max(...items.map((item) => Number(item[valueKey]) || 0), 0.001);
    container.innerHTML = items
      .map((item) => {
        const modTip = ui.parts(item[labelKey]).map(code => ui.name(code)).join("\n") +
          "\n" + Math.round((Number(item[valueKey]) || 0) * 100) + "%";
        return `
        <div class="bar-row" data-tip="${esc(modTip)}">
          <span class="bar-label">${modIconsHtml(item[labelKey])}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, ((Number(item[valueKey]) || 0) / max) * 100)}%"></div></div>
          <span class="bar-value">${Math.round((Number(item[valueKey]) || 0) * 100)}%</span>
        </div>`;
      })
      .join("");
  }

  function renderMods(mods, breakdown) {
    // Ignore CL (Classic): merge combinations (HDCL -> HD) and drop CL from
    // the single-mod breakdown. Works for older cached payloads too.
    const combined = new Map();
    for (const item of mods || []) {
      const name = String(item.mods || "NM").replace(/CL/g, "") || "NM";
      const entry = combined.get(name) || { mods: name, count: 0, share: 0 };
      entry.count += Number(item.count) || 0;
      entry.share += Number(item.share) || 0;
      combined.set(name, entry);
    }
    const comboRows = [...combined.values()]
      .sort((a, b) => b.share - a.share || b.count - a.count)
      .slice(0, 8);
    renderBars($("#mods-bars"), comboRows, "mods", "share");
    const singleRows = (breakdown || []).filter(
      (item) => String(item.mod || "").toUpperCase() !== "CL"
    );
    renderBars($("#mods-breakdown"), singleRows, "mod", "share");
  }

  function renderPpDiff(plays) {
    const note = $("#pp-diff-note");
    const diffs = plays
      .filter((p) => p.api_pp != null && p.engine_pp != null)
      .map((p) => Math.abs(Number(p.engine_pp) - Number(p.api_pp)))
      .filter((value) => Number.isFinite(value));
    const max = diffs.length ? Math.max(...diffs) : 0;
    if (max > 0.1) {
      note.textContent = t`重算 pp 与官方 pp 存在明显差异：最大 |Δ| ${max.toFixed(2)} pp（${diffs.length} 条有官方值）。`;
      note.classList.remove("hidden");
    } else {
      note.textContent = "";
      note.classList.add("hidden");
    }
  }

  // Filtering is a visibility change. Keep links, focus and the sorted rows intact.
  function filterMaps() {
    const terms = $("#map-search").value.toLowerCase().trim().split(/\s+/);
    const rows = $("#top-table").rows;
    let count = 0;
    for (const row of rows) {
      const match = terms.every(term => row.dataset.search.includes(term));
      row.classList.toggle("hidden", !match);
      if (match) count++;
    }
    $("#map-count").textContent = `${count} / ${rows.length}`;
    $("#map-empty").classList.toggle("hidden", count !== 0);
    $("#top-plays .table-wrap").scrollTop = 0;
  }

  // On phones move each existing group of mod icons below the map title.
  // This keeps hover, tap and keyboard support without duplicating images.
  const phoneScores = matchMedia("(max-width: 430px)");
  function placeScoreMods() {
    const embedded = phoneScores.matches && $("#top-plays").classList.contains("compact");
    for (const row of $("#top-table").rows) {
      const facts = row.cells[1].querySelector(".score-facts");
      const column = row.cells[5];
      const group = (embedded ? column : facts).querySelector(".mod-icons");
      if (group) (embedded ? facts : column).prepend(group);
    }
  }
  phoneScores.addEventListener("change", placeScoreMods);

  function renderTopPlays(plays) {
    const tbody = $("#top-table");
    for (const header of document.querySelectorAll("th[data-sort]")) {
      if (header.dataset.sort === state.sortKey) {
        header.dataset.dir = state.sortDir > 0 ? "asc" : "desc";
        header.setAttribute("aria-sort", state.sortDir > 0 ? "ascending" : "descending");
      } else {
        delete header.dataset.dir;
        header.removeAttribute("aria-sort");
      }
    }
    const ranked = plays.map((play, i) => play.position ? play : {...play, position: i + 1});
    const valueOf = play => {
      if (state.sortKey === "date") return Date.parse(play.ended_at || "");
      const value = state.sortKey === "pp" ? play.pp ?? play.engine_pp : play[state.sortKey];
      return value == null ? NaN : Number(value);
    };
    const sorted = ranked.sort((a, b) => {
      const x = valueOf(a), y = valueOf(b);
      if (!Number.isFinite(x) || !Number.isFinite(y)) {
        return Number(Number.isFinite(y)) - Number(Number.isFinite(x));
      }
      return (x - y) * state.sortDir;
    });

    tbody.innerHTML = sorted
      .map((p) => {
        const mods = p.mods || "NM";
        const accClass = p.acc >= 99 ? "acc-good" : p.acc >= 97 ? "acc-mid" : "";
        const combo = p.combo != null && p.max_combo
          ? `${fmtInt(p.combo)}<span class="map-sub">/${fmtInt(p.max_combo)}</span>`
          : fmtInt(p.combo);
        const totalPp = p.pp ?? p.engine_pp;
        const stars = ui.starBadge(p.sr);
        const accuracy = p.acc != null ? Number(p.acc).toFixed(2) + "%" : "—";
        const platform = p.platform || (p.is_lazer ? "lazer" : "stable");
        const platformClass = platform === "stable" ? "plat-stable" : "plat-lazer";
        const mapTitle =
          p.beatmap_id > 0
            ? `<a class="map-title" href="https://osu.ppy.sh/b/${p.beatmap_id}" target="_blank" rel="noreferrer">${esc(p.title)}</a>`
            : `<span class="map-title">${esc(p.title)}</span>`;

        const search = ui.searchText({...p, platform}, {includeMods: false});
        return `<tr data-position="${esc(p.position)}" data-id="${esc(p.beatmap_id)}" data-search="${esc(search)}">
          <td class="num">${esc(p.position)}</td>
          <td>
            ${mapTitle}
            <div class="map-sub">${esc(p.artist)} · [${esc(p.version)}]</div>
            <div class="score-facts">
              ${state.sortKey !== "sr" ? stars : ""}
              ${state.sortKey !== "acc" ? `<span class="${accClass}">${accuracy}</span>` : ""}
              ${p.miss && state.sortKey !== "miss" ? `<span class="miss-bad">${fmtInt(p.miss)} Miss</span>` : ""}
            </div>
          </td>
          <td><span class="pill ${platformClass}">${esc(platform)}</span></td>
          <td class="num">${stars}</td>
          <td class="grade-cell">${grade(p.rank)}</td>
          <td>${modIconsHtml(mods)}</td>
          <td class="num ${accClass}">${accuracy}</td>
          <td class="num pp-cell">${fmtPp(totalPp)}</td>
          <td class="num">${fmtPp(p.pp_aim)}</td>
          <td class="num">${fmtPp(p.pp_speed)}</td>
          <td class="num">${fmtPp(p.pp_reading)}</td>
          <td class="num">${fmtPp(p.pp_accuracy)}</td>
          <td class="num fc-cell">${fmtPp(p.pp_fc)}</td>
          <td class="num">${combo}</td>
          <td class="num ${p.miss ? "miss-bad" : ""}">${fmtInt(p.miss)}</td>
          <td class="num">${fmtDate(p.ended_at)}</td>
        </tr>`;
      })
      .join("");

    const sortedColumn = $('th[aria-sort]').cellIndex;
    sorted.forEach((play, i) => {
      const cells = tbody.rows[i].cells;
      cells[sortedColumn].classList.add("sorted-value");
    });
    if (phoneScores.matches) placeScoreMods();
    filterMaps();
    renderPpDiff(plays);
  }

  async function loadReconcile(data) {
    const username = data.user?.username;
    if (!username) {
      $("#reconcile-panel").classList.add("hidden");
      return;
    }
    try {
      const report = await api(`/api/v1/reconcile/${encodeURIComponent(username)}`);
      if (state.data !== data) return;

      const rows = new Map((report.rows || []).map((row) => [String(row.score_id), row]));
      for (const play of data.top_plays || []) {
        const row = rows.get(String(play.score_id));
        if (!row) continue;
        play.api_pp = row.api_pp ?? play.api_pp;
        play.engine_pp = row.engine_pp ?? play.engine_pp;
        play.pp_delta = row.delta ?? play.pp_delta;
        play.pp_aim = row.pp_aim ?? play.pp_aim;
        play.pp_speed = row.pp_speed ?? play.pp_speed;
        play.pp_reading = row.pp_reading ?? play.pp_reading;
        if (row.pp_accuracy != null) play.pp_accuracy = row.pp_accuracy;
        if (row.pp_fc != null) play.pp_fc = row.pp_fc;
      }
      state.reconcile = report;
      const skills3 = computeSkills3FromReport(report.rows || []);
      if (skills3 && !data.skills3) {
        skills3.bonus_pp = data.career?.bonus_pp ?? 0;
        renderSkills3(skills3);
      }
      const table = $("#top-plays .table-wrap");
      const top = table.scrollTop;
      renderTopPlays(data.top_plays || []);
      table.scrollTop = top;
      renderReconcile(report);
    } catch {
      if (state.data !== data) return;
      $("#reconcile-panel").classList.add("hidden");
      state.reconcile = null;
    }
  }

  function renderReconcile(report) {
    const summary = report.summary || {};
    const matched = summary.matched ?? 0;
    const count = summary.count ?? matched;
    const within = summary.within_0_1 ?? 0;
    const median = summary.median_abs_delta;
    const maximum = summary.max_abs_delta;

    // If the engine and the API agree, don't expose a Δ panel at all.
    if (!maximum || maximum <= 0.1) {
      $("#reconcile-panel").classList.add("hidden");
      return;
    }

    const item = (label, value, sub) => `
      <div class="metric">
        <div class="metric-label">${esc(label)}</div>
        <div class="metric-value">${esc(String(value))}</div>
        <div class="metric-sub">${esc(sub || "")}</div>
      </div>`;

    $("#reconcile-summary").innerHTML = [
      item(t("对账成绩"), `${matched}/${count}`, t("API 成绩")),
      item("≤ 0.1 pp", within, "matched"),
      item(t("中位 |Δ|"), median == null ? "—" : Number(median).toFixed(2), "pp"),
      item(t("最大 |Δ|"), maximum == null ? "—" : Number(maximum).toFixed(2), "pp"),
    ].join("");
    $("#reconcile-note").textContent =
      t`${report.user?.username || ""} · ${count} 条 API 成绩 · ` +
      t`${report.generated_at || ""} · 引擎 pp 已叠加到 Top Plays`;
    $("#reconcile-panel").classList.remove("hidden");
  }

  function renderWarnings(warnings) {
    const box = $("#warnings");
    if (!warnings.length) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    $("#warnings-list").innerHTML = warnings.map((w) => `<li>${esc(t(w))}</li>`).join("");
  }

  function jump(id) {
    const target = document.getElementById(id);
    if (id === "dashboard") window.scrollTo(0, 0);
    else if (target) target.scrollIntoView({block: "start"});
    updateSections();
  }

  function updatePicker() {
    const links = document.querySelectorAll("#sections [data-target]:not(.hidden)");
    $("#section-picker").replaceChildren(...[...links].map(link =>
      new Option(t`跳转 · ${link.textContent}`, link.dataset.target)
    ));
  }

  function updateSections() {
    if (state.view !== "dashboard") return;
    const links = [...document.querySelectorAll("#sections [data-target]:not(.hidden)")];
    const cutoff = $(".topbar").getBoundingClientRect().bottom + 28;
    let active = links[0];
    for (const link of links) {
      const section = document.getElementById(link.dataset.target);
      if (section.getBoundingClientRect().top <= cutoff) active = link;
    }
    if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) active = links.at(-1);
    for (const link of links) {
      if (link === active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    $("#section-picker").value = active.dataset.target;
    $("#top-jump").textContent = active.dataset.target === "top-plays" ? t("回概览") : "Top 200";
    const strip = $(".section-links");
    if (strip.scrollWidth > strip.clientWidth) {
      const box = strip.getBoundingClientRect();
      const current = active.getBoundingClientRect();
      if (current.left < box.left) strip.scrollLeft -= box.left - current.left;
      if (current.right > box.right) strip.scrollLeft += current.right - box.right;
    }
  }

  function handleKey(event) {
    if ($("dialog[open]") || event.isComposing || event.defaultPrevented) return;
    const mod = event.ctrlKey || event.metaKey;
    if (mod && event.key.toLowerCase() === "k") {
      event.preventDefault();
      renderHome();
    } else if (mod && event.key.toLowerCase() === "f" && state.view === "loading" && state.active?.preview) {
      event.preventDefault();
      $("#live-search").focus();
      $("#live-search").select();
    } else if (mod && event.key.toLowerCase() === "f" && state.view === "dashboard") {
      event.preventDefault();
      jump("top-plays");
      $("#map-search").focus({preventScroll: true});
      $("#map-search").select();
    } else if (event.key === "Escape") {
      event.preventDefault();
      if (event.target === $("#live-search") && event.target.value) {
        event.target.value = "";
        event.target.dispatchEvent(new Event("input"));
      } else if (event.target === $("#map-search") && event.target.value) {
        event.target.value = "";
        filterMaps();
      } else if (state.view === "dashboard" && profile.comparingPlayer()) {
        profile.close();
      } else if (state.view === "error" && state.data) resumeResults();
      else if (state.view === "home") homeHint();
      else renderHome();
    }
  }

  function bind() {
    $("#brand").addEventListener("click", event => {
      event.preventDefault();
      renderHome();
    });
    for (const id of ["close-view", "background", "error-home"]) {
      $("#" + id).addEventListener("click", () => renderHome());
    }
    window.addEventListener("hashchange", route);
    window.addEventListener("scroll", updateSections, {passive: true});
    new ResizeObserver(([entry]) => {
      document.documentElement.style.setProperty("--header", `${entry.target.offsetHeight}px`);
      updateSections();
    }).observe($(".topbar"));
    for (const link of document.querySelectorAll("#sections [data-target]")) {
      link.addEventListener("click", () => jump(link.dataset.target));
    }
    $("#section-picker").addEventListener("change", event => jump(event.target.value));
    $("#top-jump").addEventListener("click", () => jump($("#section-picker").value === "top-plays" ? "dashboard" : "top-plays"));
    for (const toggle of document.querySelectorAll(".column-toggle")) {
      const card = toggle.closest("article");
      const expand = expanded => {
        card.classList.toggle("compact", !expanded);
        if (card.id === "top-plays" && phoneScores.matches) placeScoreMods();
        toggle.textContent = expanded ? t("精简列") : t("全部列");
        toggle.setAttribute("aria-expanded", String(expanded));
        $(".table-wrap", card).scrollLeft = 0;
      };
      if (card.id === "top-plays") {
        const wrap = $(".table-wrap", card);
        let manual = false;
        new ResizeObserver(() => {
          if (manual || !wrap.clientWidth) return;
          const width = wrap.clientWidth;
          card.classList.toggle("keep-fc", width >= 850 && width < 1120);
          if (toggle.getAttribute("aria-expanded") !== String(width >= 1120)) expand(width >= 1120);
        }).observe(wrap);
        toggle.addEventListener("click", () => {
          manual = true;
          card.classList.remove("keep-fc");
          expand(card.classList.contains("compact"));
        });
      } else {
        const breakpoint = matchMedia("(min-width: 850px)");
        const adapt = () => expand(breakpoint.matches);
        adapt();
        breakpoint.addEventListener("change", adapt);
        toggle.addEventListener("click", () => expand(card.classList.contains("compact")));
      }
    }
    $("#player-search").addEventListener("submit", event => {
      event.preventDefault();
      analyze($("#user-input").value);
    });
    $("#user-input").addEventListener("input", () => homeHint());
    $("#demo-btn").addEventListener("click", () => analyze("demo_player"));
    $("#local-btn").addEventListener("click", () => analyzeLocal());
    $("#local-player").addEventListener("change", event => {
      const player = event.target.value;
      event.target.value = state.localPlayer;
      if (player === "scan") analyzeLocal(true, state.localMode, player);
      else loadLocal(state.localMode, player);
    });
    for (const button of document.querySelectorAll("#local-mode button")) {
      button.addEventListener("click", () => {
        if (button.dataset.mode !== state.localMode) loadLocal(button.dataset.mode);
      });
    }
    $("#error-previous").addEventListener("click", resumeResults);
    $("#error-setup").addEventListener("click", () => openSetupModal());
    $("#setup-btn").addEventListener("click", () => openSetupModal());
    $("#setup-link").addEventListener("click", () => openSetupModal(state.pendingSearch));
    $("#setup-close").addEventListener("click", closeSetupModal);
    $("#api-toggle").addEventListener("click", () => showCredentials($("#setup-form").classList.contains("hidden")));
    $("#setup-check").addEventListener("click", checkSetup);
    $("#setup-form").addEventListener("submit", bindApiCredentials);
    $("#player-refresh").addEventListener("click", refreshCurrent);
    $("#mod-filter-btn").addEventListener("click", openModModal);
    $("#mod-close").addEventListener("click", closeModModal);
    $("#mod-cancel").addEventListener("click", closeModModal);
    $("#mod-clear").addEventListener("click", resetModDraft);
    $("#mod-form").addEventListener("submit", applyModFilter);
    $("#mod-result-clear").addEventListener("click", () => {
      clearModResult();
      jump("dashboard");
      $("#mod-filter-btn").focus();
    });
    $("#mod-options").addEventListener("change", event => {
      const input = event.target;
      const row = input.closest(".mod-row");
      if (!row) return;
      if (input.checked) {
        for (const other of row.querySelectorAll("input")) {
          if (other !== input) other.checked = false;
        }
      }
      row.classList.toggle("active", Boolean(row.querySelector("input:checked")));
    });
    for (const [dialog, close] of [[$("#setup-modal"), closeSetupModal], [$("#mod-modal"), closeModModal]]) {
      dialog.addEventListener("cancel", event => {
        event.preventDefault();
        close();
      });
      dialog.addEventListener("click", event => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom) close();
      });
    }
    document.addEventListener("keydown", handleKey);
    $("#map-search").addEventListener("input", filterMaps);
    for (const header of document.querySelectorAll("th[data-sort]")) {
      const action = document.createElement("button");
      action.type = "button";
      action.append(...header.childNodes);
      header.replaceChildren(action);
      header.addEventListener("click", () => {
        const key = header.dataset.sort;
        if (state.sortKey === key) state.sortDir *= -1;
        else {
          state.sortKey = key;
          state.sortDir = key === "miss" ? 1 : -1;
        }
        renderTopPlays(state.data.top_plays || []);
      });
    }
  }

  function relabel() {
    const api = $("#api-toggle");
    if ($("#toast").dataset.source) $("#toast").textContent = t($("#toast").dataset.source);
    api.textContent = api.getAttribute("aria-expanded") === "true" ? t("收起") :
      state.meta?.api_configured ? t("更换凭据") : t("绑定 API");
    $("#setup-test").textContent = state.binding ? t("验证中…") : t("保存并测试");
    if ($("#setup-modal").open) checkSetup();
    if (state.active) showProgress(state.active);
    if (state.errorText) $("#error-msg").textContent = t(state.errorText);
    homeHint(state.hintText, state.pendingSearch);
    populateLocalPlayers();
    updateActivity();
    if (state.data) {
      const offsets = [...document.querySelectorAll(".table-wrap")].map(el => [el, el.scrollTop, el.scrollLeft]);
      render(state.data, true);
      if (state.modResult) renderModResult(state.modResult);
      for (const [el, top, left] of offsets) el.scrollTo(left, top);
      updateSections();
    }
    $("#mod-filter-btn").textContent = state.modResult ? t("编辑筛选") : t("筛选成绩");
    for (const toggle of document.querySelectorAll(".column-toggle")) {
      toggle.textContent = toggle.getAttribute("aria-expanded") === "true" ? t("精简列") : t("全部列");
    }
  }

  async function init() {
    try {
      const [catalog] = await Promise.all([api("/api/v1/ui"), loadMeta()]);
      ui.init(catalog, relabel);
      relabel();
    } catch (error) {
      showError(t`无法连接后端：${error.message}`, {retry: init});
      return;
    }
    homeHint();
    const params = new URLSearchParams(location.search);
    if (params.get("local") === "1" || params.get("user")) {
      navigate(params.get("local") === "1"
        ? localHash(params.get("mode") === "all" ? "all" : "official", params.get("player"))
        : playerHash(params.get("user")), true);
    }
    route();
  }

  history.scrollRestoration = "manual";
  bind();
  init();
})();
