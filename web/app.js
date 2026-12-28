/* osu-insight — no-build frontend. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const state = {
    meta: null,
    data: null,
    poll: null,
    localPlayers: [],
    localMode: "official",
    localPlayer: null,
    sortKey: "pp",
    sortDir: -1,
    lastAction: null,
    reconcile: null,
    current: null,
    modFilter: [],
    modSelection: { include: [], exclude: [] },
    setup: null,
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

  const fmtTime = (seconds) => {
    if (!seconds) return "—";
    return `${fmtInt(Math.round(Number(seconds) / 3600))} 小时`;
  };

  async function api(path, options = {}) {
    const response = await fetch(path, {
      headers: { Accept: "application/json" },
      ...options,
    });
    let body = {};
    try {
      body = await response.json();
    } catch {
      body = {};
    }
    if (!response.ok) {
      throw new Error(body.detail || `HTTP ${response.status}`);
    }
    return body;
  }

  function setView(view) {
    state.view = view;
    for (const id of ["home", "loading", "error", "dashboard"]) {
      const el = $("#" + id);
      if (el) el.classList.toggle("hidden", id !== view);
    }
    const close = $("#close-view");
    if (close) close.classList.toggle("hidden", view !== "dashboard");
  }

  function updateLoading(pct, message) {
    const value = Math.max(2, Math.min(100, Number(pct || 0) * 100));
    $("#progress-bar").style.width = `${value}%`;
    $("#loading-msg").textContent = message || "处理中";
  }

  function showError(message) {
    setView("error");
    $("#error-msg").textContent = message;
  }

  let toastTimer = null;
  function toast(message) {
    const el = $("#toast");
    el.textContent = message;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  // --- first-run setup guide ------------------------------------------------
  function setupBadge(ok) {
    return `<span class="setup-badge ${ok ? "ok" : "warn"}">${ok ? "OK" : "未就绪"}</span>`;
  }

  function renderSetup(status) {
    const apiText = status.api_configured
      ? "已绑定 — 可以搜索任意玩家"
      : "未绑定 — 只能分析本地成绩";
    const rows = [
      ["osu! API", apiText, status.api_configured],
      ["lazer Realm", status.lazer.available ? status.lazer.path : `未找到（${status.lazer.path}）`, status.lazer.available],
      ["stable scores.db", status.stable.available ? status.stable.path : `未找到（${status.stable.path}）${status.stable.songs ? "，Songs 目录存在" : ""}`, status.stable.available],
      ["官方 pp 引擎", status.engine_ready ? "就绪" : "不可用", status.engine_ready],
    ];
    $("#setup-status").innerHTML = rows
      .map(
        ([label, text, ok]) => `
        <div class="setup-row">
          <span class="setup-row-label">${esc(label)}</span>
          <span class="setup-row-text">${esc(text)}</span>
          ${setupBadge(ok)}
        </div>`
      )
      .join("");
    $("#setup-local").innerHTML = `
      <div class="setup-path"><span>lazer</span><code>${esc(status.lazer.path)}</code>${setupBadge(status.lazer.available)}</div>
      <div class="setup-path"><span>stable</span><code>${esc(status.stable.path)}</code>${setupBadge(status.stable.available)}</div>`;
    $("#setup-foot").textContent =
      `版本 ${status.version} · 数据目录 ${status.home}${status.frozen ? " · 桌面版" : ""} · 配置文件 ${status.settings_file}`;
  }

  async function openSetupModal() {
    try {
      state.setup = await api("/api/v1/setup");
    } catch (error) {
      toast(error.message);
      return;
    }
    renderSetup(state.setup);
    $("#setup-client-id").value = "";
    $("#setup-client-secret").value = "";
    const msg = $("#setup-api-msg");
    msg.textContent = state.setup.api_configured
      ? "当前 API 已绑定；如需更换可重新填写。"
      : "还未绑定：填入 osu! OAuth 应用的 Client ID / Client Secret。";
    msg.className = "tiny muted";
    const button = $("#setup-test");
    button.disabled = false;
    button.textContent = "保存并测试";
    $("#setup-skip").disabled = false;
    $("#setup-modal").classList.remove("hidden");
    $("#setup-client-id").focus();
  }

  function closeSetupModal() {
    $("#setup-modal").classList.add("hidden");
  }

  async function bindApiCredentials() {
    const clientId = $("#setup-client-id").value.trim();
    const clientSecret = $("#setup-client-secret").value.trim();
    const msg = $("#setup-api-msg");
    if (!clientId || !clientSecret) {
      msg.textContent = "请填写 Client ID 和 Client Secret";
      msg.className = "tiny setup-err";
      return;
    }
    const button = $("#setup-test");
    button.disabled = true;
    button.textContent = "验证中…";
    msg.textContent = "正在向 osu! API 验证凭据…";
    msg.className = "tiny muted";
    try {
      await api("/api/v1/setup/api", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
      });
      msg.textContent = "✓ API 绑定成功，现在可以搜索任意玩家了。";
      msg.className = "tiny setup-ok";
      await loadMeta();
      state.setup = await api("/api/v1/setup");
      renderSetup(state.setup);
      toast("osu! API 绑定成功");
      setTimeout(() => {
        if (!$("#setup-modal").classList.contains("hidden")) closeSetupModal();
      }, 900);
    } catch (error) {
      msg.textContent = `绑定失败：${error.message}`;
      msg.className = "tiny setup-err";
    } finally {
      button.disabled = false;
      button.textContent = "保存并测试";
    }
  }

  async function skipSetup() {
    const button = $("#setup-skip");
    button.disabled = true;
    try {
      await api("/api/v1/setup/onboarded", { method: "POST" });
      toast("可以稍后在右上角「设置」里绑定 API");
      closeSetupModal();
    } catch (error) {
      toast(error.message);
    } finally {
      button.disabled = false;
    }
  }

  function renderHome() {
    setView("home");
    history.replaceState(null, "", "#/");
    const input = $("#user-input");
    if (input) input.value = "";
    const localBtn = $("#local-btn");
    if (localBtn) {
      const players = state.localPlayers || [];
      localBtn.disabled = !players.length;
      localBtn.title = players.length
        ? `合并分析 lazer + stable 成绩（${players.map((p) => p.username).join(" / ")}）`
        : "未找到本地成绩（client.realm / scores.db）";
    }
  }

  // "分析本地成绩": re-read lazer Realm + stable scores.db, merge, recompute pp.
  async function analyzeLocal() {
    const players = state.localPlayers || [];
    const playerId = players.length ? state.localPlayer || players[0].id : null;
    state.lastAction = () => analyzeLocal();
    setView("loading");
    updateLoading(0.04, "合并读取 lazer 与 stable 成绩…");
    try {
      // No local import yet (fresh install): discover every lazer player first.
      const endpoint = playerId
        ? `/api/v1/local/${encodeURIComponent(playerId)}/recompute`
        : "/api/v1/local/import";
      const response = await api(endpoint, { method: "POST" });
      await pollLocalJob(response.job_id, "official", playerId ? String(playerId) : null);
    } catch (error) {
      if (state.view === "loading") showError(error.message);
    }
  }

  function route() {
    const raw = (window.location.hash || "").replace(/^#\/?/, "");
    const [path, queryString] = raw.split("?");
    const params = new URLSearchParams(queryString || "");

    if (!path) {
      renderHome();
      return;
    }
    if (path === "local") {
      if (!state.meta?.local_available) {
        toast("还没有本地分析结果，点击主页的「分析本地成绩」");
        renderHome();
        return;
      }
      loadLocal(
        params.get("mode") === "all" ? "all" : "official",
        params.get("player")
      );
      return;
    }
    if (path === "player") {
      const user = params.get("user");
      if (user) {
        $("#user-input").value = user;
        analyze(user, user === "demo_player", true);
        return;
      }
      if (state.data && state.current?.kind !== "local") {
        setView("dashboard");
        return;
      }
      renderHome();
      return;
    }
    renderHome();
  }

  async function loadMeta() {
    state.meta = await api("/api/v1/meta");
    const m = state.meta;
    const apiState = m.api_configured ? "API 已配置" : "API 未配置";
    $("#meta-line").textContent = `算法 ${m.algorithm_epoch} · 限流 ${m.rate_limit_per_minute}/min · ${apiState}`;
    if (m.local_available) {
      try {
        const players = await api("/api/v1/local/players");
        state.localPlayers = Array.isArray(players) ? players : [];
        populateLocalPlayers();
      } catch {
        state.localPlayers = [];
      }
    }
  }

  function populateLocalPlayers() {
    const select = $("#local-player");
    select.innerHTML = state.localPlayers
      .map(
        (p) =>
          `<option value="${esc(p.id)}">${esc(p.username)} (${fmtInt(p.total_scores)}${
            p.stable_scores ? ` · stable ${fmtInt(p.stable_scores)}` : ""
          })</option>`
      )
      .join("");
    select.classList.toggle("hidden", state.localPlayers.length <= 1);
  }

  function pollJob(jobId, name, demo) {
    return new Promise((resolve, reject) => {
      let tries = 0;
      const tick = async () => {
        try {
          const job = await api(`/api/v1/jobs/${jobId}`);
          updateLoading(job.progress, job.message || STATUS_TEXT[job.status] || job.status);
          if (job.status === "done") {
            if (state.view === "loading") await loadPlayer(name, demo);
            resolve();
            return;
          }
          if (job.status === "failed") {
            if (state.view === "loading") reject(new Error(job.error || "分析失败"));
            else resolve();
            return;
          }
          tries += 1;
          if (tries > 900) {
            reject(new Error("分析超时（超过 12 分钟）"));
            return;
          }
          state.poll = setTimeout(tick, 800);
        } catch (error) {
          reject(error);
        }
      };
      tick();
    }).finally(() => {
      if (state.poll) {
        clearTimeout(state.poll);
        state.poll = null;
      }
    });
  }

  async function analyze(name, demo = false, refresh = false) {
    const user = String(name || "").trim();
    if (!user) {
      toast("先输入一个 osu! 用户名");
      $("#user-input").focus();
      return;
    }
    state.lastAction = () => analyze(user, demo, refresh);
    setView("loading");
    updateLoading(0.02, "创建任务…");
    try {
      const response = await api(
        `/api/v1/players/${encodeURIComponent(user)}/analyze?demo=${demo ? "true" : "false"}&refresh=${refresh ? "true" : "false"}`,
        { method: "POST" }
      );
      if (response.status === "cached") {
        await loadPlayer(user, demo);
        return;
      }
      await pollJob(response.job_id, user, demo);
    } catch (error) {
      if (state.view === "loading") showError(error.message);
    }
  }

  async function loadPlayer(name, demo = false) {
    const data = await api(`/api/v1/players/${encodeURIComponent(name)}`);
    state.data = data;
    render(data);
    const user = data.user?.username || name;
    window.history.replaceState(
      null,
      "",
      `#/player?user=${encodeURIComponent(user)}`
    );
    if (demo) {
      $("#demo-banner").classList.remove("hidden");
    }
  }

  async function loadLocal(mode = "official", playerId = null) {
    const player = playerId || state.localPlayer || $("#local-player").value || null;
    state.lastAction = () => loadLocal(mode, player);
    setView("loading");
    updateLoading(0.1, mode === "all" ? "读取全部本地成绩…" : "读取本地 lazer 分析…");
    try {
      const query = new URLSearchParams({ mode: mode === "all" ? "all" : "official" });
      if (player) query.set("player", String(player));
      const data = await api(`/api/v1/local?${query.toString()}`);
      state.data = data;
      state.localMode = mode === "all" ? "all" : "official";
      state.localPlayer = String(data.meta?.player?.id ?? player ?? "");
      render(data);
      const hash = new URLSearchParams({ mode: state.localMode });
      if (state.localPlayer) hash.set("player", state.localPlayer);
      window.history.replaceState(null, "", `#/local?${hash.toString()}`);
    } catch (error) {
      if (state.view === "loading") showError(error.message);
    }
  }

  function pollLocalJob(jobId, mode, player) {
    return new Promise((resolve, reject) => {
      let tries = 0;
      const tick = async () => {
        try {
          const job = await api(`/api/v1/jobs/${jobId}`);
          updateLoading(job.progress, job.message || STATUS_TEXT[job.status] || job.status);
          if (job.status === "done") {
            if (state.view === "loading") {
              if (!player) {
                await loadMeta();
                const first = (state.localPlayers || [])[0];
                if (!first) {
                  reject(new Error("没有找到本地 lazer 玩家：请确认已登录过 osu!lazer"));
                  return;
                }
                player = first.id;
                state.localPlayer = String(first.id);
              }
              await loadLocal(mode, player);
            }
            resolve();
            return;
          }
          if (job.status === "failed") {
            if (state.view === "loading") reject(new Error(job.error || "本地重算失败"));
            else resolve();
            return;
          }
          tries += 1;
          if (tries > 2400) {
            reject(new Error("本地重算超时（超过 40 分钟）"));
            return;
          }
          state.poll = setTimeout(tick, 1000);
        } catch (error) {
          reject(error);
        }
      };
      tick();
    }).finally(() => {
      if (state.poll) {
        clearTimeout(state.poll);
        state.poll = null;
      }
    });
  }

  // --- mod filter -----------------------------------------------------------
  function modOptionsFromData(data) {
    if (Array.isArray(data.available_mods) && data.available_mods.length) {
      return data.available_mods.map((item) => ({ id: item.id, count: item.count }));
    }
    // Fallback for older cached payloads: derive from the visible Top 200.
    const counts = new Map();
    for (const play of data.top_plays || []) {
      const text = String(play.mods || "").toUpperCase();
      if (!text || text === "NM") continue;
      const parts = text.match(/[A-Z]{2,3}/g) || [];
      const buckets = new Set(parts.map((part) => (part === "NC" ? "DT(NC)" : part)));
      for (const bucket of buckets) counts.set(bucket, (counts.get(bucket) || 0) + 1);
    }
    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([id, count]) => ({ id, count }));
  }

  function modIconsHtml(id) {
    // DT(NC) is a merged bucket: show the icons of both speed mods.
    const icons = String(id) === "DT(NC)" ? ["DT", "NC"] : [String(id)];
    return icons
      .map(
        (acronym) =>
          `<img class="mod-icon" src="/static/icons/mods/${encodeURIComponent(acronym)}.png" alt="" loading="lazy" onerror="this.remove()">`
      )
      .join("");
  }

  function modRowHtml(option) {
    return `
      <div class="mod-row" data-mod="${esc(option.id)}">
        <span class="mod-name"><span class="mod-abbr">${esc(option.id)}</span>${modIconsHtml(option.id)}</span>
        <span class="mod-count">${option.count}</span>
        <label class="mod-pick in" title="只统计包含 ${esc(option.id)} 的成绩">
          <input type="checkbox" data-kind="in" value="${esc(option.id)}" aria-label="包含 ${esc(option.id)}">
          <span>✓</span>
        </label>
        <label class="mod-pick out" title="只统计不包含 ${esc(option.id)} 的成绩">
          <input type="checkbox" data-kind="out" value="${esc(option.id)}" aria-label="不包含 ${esc(option.id)}">
          <span>✗</span>
        </label>
      </div>`;
  }

  function openModModal() {
    if (!state.data) {
      toast("先分析一个玩家");
      return;
    }
    const options = modOptionsFromData(state.data);
    if (!options.length) {
      toast("当前数据里没有 mod 可选");
      return;
    }
    const saved = state.modSelection || { include: [], exclude: [] };
    $("#mod-options").innerHTML = options.map((option) => modRowHtml(option)).join("");
    for (const input of document.querySelectorAll("#mod-options input")) {
      const list = input.dataset.kind === "in" ? saved.include : saved.exclude;
      if (list.includes(input.value)) {
        input.checked = true;
        input.closest(".mod-row")?.classList.add("active");
      }
    }
    $("#mod-hint").textContent =
      `共 ${options.length} 个模组可选：✓ 表示只统计包含、✗ 表示只统计不包含，` +
      `两个都不选表示都可以；全部不选 = 全部成绩。`;
    $("#mod-modal").classList.remove("hidden");
  }

  function closeModModal() {
    $("#mod-modal").classList.add("hidden");
    closePlatformModal();
  }

  function closePlatformModal() {
    $("#platform-modal").classList.add("hidden");
  }

  function readModSelection() {
    const include = [];
    const exclude = [];
    for (const input of document.querySelectorAll("#mod-options input:checked")) {
      (input.dataset.kind === "in" ? include : exclude).push(input.value);
    }
    return { include, exclude };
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

  function openPlatformModal() {
    state.modSelection = readModSelection();
    const pool = state.data?.pool_platforms || null;
    const fallback = { stable: 0, lazer: 0 };
    for (const play of state.data?.top_plays || []) {
      const plat = play.platform || (play.is_lazer ? "lazer" : "stable");
      fallback[plat] = (fallback[plat] || 0) + 1;
    }
    const stable = Number(pool?.stable ?? fallback.stable ?? 0);
    const lazer = Number(pool?.lazer ?? fallback.lazer ?? 0);
    const total = stable + lazer;
    const config = [
      ["stable", "仅 stable", stable],
      ["lazer", "仅 lazer", lazer],
      ["all", "全部", total],
    ];
    for (const [key, label, n] of config) {
      const btn = $(`#platform-modal [data-platform="${key}"]`);
      btn.textContent = `${label}（${fmtInt(n)}）`;
      btn.disabled = n <= 0;
    }
    $("#platform-modal").classList.remove("hidden");
  }

  async function applyModFilter(platform) {
    const selection = state.modSelection || readModSelection();
    const button = $(`#platform-modal [data-platform="${platform}"]`);
    if (button) button.disabled = true;
    try {
      const result = await api(modQueryPath({ ...selection, platform }));
      state.modSelection = selection;
      renderModResult(result);
      closePlatformModal();
      closeModModal();
      const card = $("#mod-result-card");
      if (card && !card.classList.contains("hidden")) {
        card.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (error) {
      toast(error.message);
    } finally {
      if (button) button.disabled = false;
    }
  }

  function clearModResult() {
    state.modSelection = { include: [], exclude: [] };
    $("#mod-result-card").classList.add("hidden");
    $("#mod-result-chips").innerHTML = "";
    $("#mod-result-metrics").innerHTML = "";
    $("#mod-result-table").innerHTML = "";
    $("#mod-result-note").textContent = "";
  }

  function renderModResult(result) {
    const card = $("#mod-result-card");
    card.classList.remove("hidden");

    const pp = result.pp || {};
    const counts = result.counts || {};
    const include = result.include || [];
    const exclude = result.exclude || [];
    const platform = result.platform || "all";
    const platLabel = platform === "all" ? "全部平台" : platform === "stable" ? "仅 stable" : "仅 lazer";

    const chips = [];
    for (const mod of include) chips.push(`<span class="pill dt">含 ${esc(mod)}${modIconsHtml(mod)}</span>`);
    for (const mod of exclude) chips.push(`<span class="pill off">不含 ${esc(mod)}${modIconsHtml(mod)}</span>`);
    if (platform !== "all") {
      const cls = platform === "stable" ? "plat-stable" : "plat-lazer";
      chips.push(`<span class="pill ${cls}">${esc(platform)}</span>`);
    }
    if (!chips.length) chips.push('<span class="pill ok">全部成绩</span>');
    $("#mod-result-chips").innerHTML = chips.join("");

    const item = (label, value, sub) => `
      <div class="metric">
        <div class="k">${esc(label)}</div>
        <div class="v">${esc(String(value))}</div>
        <div class="s">${esc(sub || "")}</div>
      </div>`;

    const bonusNote =
      pp.bonus_source === "derived"
        ? `bonus ${fmtPp(pp.bonus)}（按官方总分反推）`
        : `bonus ${fmtPp(pp.bonus)}（N=${fmtInt(counts.unique_maps)}）`;
    $("#mod-result-metrics").innerHTML = [
      item("筛选后表现分", fmtPp(pp.total), `${fmtPp(pp.weighted)} + ${bonusNote} = ${fmtPp(pp.total)}`),
      item("加权和（每图最佳）", fmtPp(pp.weighted), `${counts.used ?? 0} 条计入`),
      item("匹配成绩", fmtInt(counts.matched), `共 ${fmtInt(counts.scores)} 条`),
      item("唯一谱面", fmtInt(counts.unique_maps), "去重后"),
    ].join("");

    const scopeNote =
      result.scope === "top100-only"
        ? "（旧缓存只有 Top100；点刷新可采集 best 200）"
        : result.scope === "extended"
          ? `（已采集官方 best 200，共 ${fmtInt(result.counts?.scores)} 条；不含最近游玩）`
          : "";
    const rules = [];
    if (include.length) rules.push(`包含 ${include.join(" + ")}`);
    if (exclude.length) rules.push(`不包含 ${exclude.join(" + ")}`);
    const target = rules.length ? `同时满足「${rules.join("、")}」` : "全部计分";
    $("#mod-result-note").textContent =
      `仅统计${target}的成绩，平台：${platLabel}${scopeNote}；` +
      `每图最佳成绩参与 0.95^i 加权，bonus 按命中唯一谱面数计算（416.6667 × (1 − 0.995^N)）。`;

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
              <td class="num">${play.sr != null ? Number(play.sr).toFixed(2) : "—"}★</td>
              <td><span class="pill ${play.mods === "NM" ? "nm" : ""}">${esc(play.mods || "NM")}</span></td>
              <td class="num ${accClass}">${play.acc != null ? Number(play.acc).toFixed(2) + "%" : "—"}</td>
              <td class="num pp-cell">${fmtPp(play.pp)}</td>
              <td class="num">${Math.round((play.weight || 0) * 100)}%</td>
              <td class="num">${fmtDate(play.ended_at)}</td>
            </tr>`;
          })
          .join("")
      : '<tr><td colspan="9" class="muted">没有符合筛选条件的成绩</td></tr>';
  }

  function setRefreshBusy(busy) {
    const button = $("#player-refresh");
    if (!button) return;
    button.disabled = busy;
    button.classList.toggle("spinning", busy);
  }

  async function refreshCurrent() {
    const current = state.current;
    if (!current) {
      toast("先分析一个玩家");
      return;
    }
    setRefreshBusy(true);
    try {
      if (current.kind === "local") {
        if (!current.player) {
          toast("缺少本地玩家 id");
          return;
        }
        setView("loading");
        updateLoading(0.05, "提交本地重算任务…");
        const response = await api(`/api/v1/local/${current.player}/recompute`, {
          method: "POST",
        });
        await pollLocalJob(response.job_id, current.mode, current.player);
        toast("本地成绩已重新计算");
        return;
      }

      setView("loading");
      await analyze(current.user, current.kind === "demo", true);
      toast("已重新计算");
    } catch (error) {
      showError(error.message);
    } finally {
      setRefreshBusy(false);
    }
  }

  function render(data) {
    setView("dashboard");
    clearModResult();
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
    renderPlayer(data);
    renderMetrics(data);
    renderSkills3(prepareSkills3(data.skills3 || null, data));
    renderMods(data.mods || [], data.mods_breakdown || []);
    renderTags(data);
    // Monthly Top200 pp is a local-only chart (API mode no longer shows it).
    $("#monthly-card").classList.toggle("hidden", !isLocal);
    if (isLocal) renderMonthlyPp(data.monthly_pp || []);
    renderTrend(data, isLocal);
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
    renderTopPlays(data.top_plays || [], isLocal);
    renderWarnings(data.warnings || []);

    $("#demo-banner").classList.toggle("hidden", !data.meta?.demo);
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
        `lazer ${fmtInt(lazerN)} + stable ${fmtInt(stableN)} · 计分 ${fmtInt(scoredCount)} · ${fmtInt(notCounted)} 不计 · ` +
        `${mode === "all" ? "包含全部成绩" : "仅官方计分"} · ${data.meta.engine_version ?? ""}`;
      for (const button of document.querySelectorAll("#local-mode button")) {
        button.classList.toggle("active", button.dataset.mode === mode);
      }
    }

    if (isLocal || data.meta?.demo) {
      $("#reconcile-panel").classList.add("hidden");
      state.reconcile = null;
    } else {
      loadReconcile(data);
    }
    const m = data.meta || {};
    $("#footnote").textContent =
      `生成于 ${m.generated_at || "—"} · 算法 epoch ${m.algorithm_epoch || "—"} · ` +
      `引擎 ${m.engine_version || "—"} · 有效成绩 ${m.score_count ?? "—"} 条 · ` +
      `属性覆盖 ${Math.round((m.attribute_coverage || 0) * 100)}%`;
  }

  function renderPlayer(data) {
    const user = data.user || {};
    const avatar = $("#player-avatar");
    if (user.avatar_url) {
      avatar.innerHTML = `<img src="${esc(user.avatar_url)}" alt="">`;
    } else {
      avatar.textContent = String(user.username || "?").slice(0, 2).toUpperCase();
    }
    $("#player-name").textContent = user.username || "—";

    const rank = data.meta?.local
      ? "本地成绩"
      : user.global_rank
        ? `全球 #${fmtInt(user.global_rank)}`
        : "";
    const country = user.country_code && !data.meta?.local ? ` · ${user.country_code}` : "";
    $("#player-sub").textContent = `${rank}${country} · ${fmtInt(user.play_count)} plays`;

    const career = data.career || {};
    // Local mode never has an account-wide pp, so show the estimated total
    // (Top100 weighted sum + bonus pp) to stay comparable with the API number.
    const headlinePp = data.meta?.local
      ? career.pp_total_estimate ?? career.pp_recomputed ?? user.pp
      : user.pp;
    $("#player-pp").textContent = fmtPp(headlinePp);

    const delta = career.pp_delta_pct;
    const recon = $("#recon");
    if (data.meta?.local) {
      recon.textContent = "本地重算";
      recon.className = "recon";
    } else if (delta == null) {
      recon.textContent = "无法对账";
      recon.className = "recon";
    } else if (Math.abs(delta) < 1.0) {
      recon.textContent = "官方 pp 已对齐";
      recon.className = "recon ok";
    } else {
      recon.textContent = `对账偏差 Δ${delta.toFixed(2)}%`;
      recon.className = "recon warn";
    }
  }

  function renderMetrics(data) {
    const c = data.career || {};
    const items = [
      ["全球排名", c.global_rank ? `#${fmtInt(c.global_rank)}` : "—",
        c.country_rank ? `国家 #${fmtInt(c.country_rank)}` : ""],
      ["准确率",
        c.accuracy != null ? `${Number(c.accuracy).toFixed(2)}%` : "—",
        data.meta?.local
          ? "每图最佳成绩按 0.95^i 加权平均（与官方总准确率同口径）"
          : "资料页 hit_accuracy（官方口径）"],
      ["游玩次数", fmtInt(c.play_count_total ?? c.play_count),
        `计分成绩 ${fmtInt(c.scored_count ?? c.score_count)} 条`],
      ["最高单曲 pp", fmtPp(c.top_play_pp), `Top20 平均 ${c.avg_top_sr ?? "—"}★`],
      ["表现分", fmtPp(c.pp_total_estimate), ""],
      ["最高 SR", c.max_sr ? `${c.max_sr}★` : "—", `有效成绩 ${fmtInt(c.score_count)} 条`],
    ];
    if (c.global_rank == null) {
      items.shift();
    }
    // 表现分 = 每图最佳加权和 + bonus（官方公式）；API 的 bonus 由官方总分反推。
    const bonusNote =
      c.bonus_source === "derived"
        ? `bonus ${fmtPp(c.bonus_pp)}（N≈${fmtInt(c.bonus_n)}，按官方总分反推）`
        : `bonus ${fmtPp(c.bonus_pp)}（N=${fmtInt(c.bonus_n)}）`;
    const ppBreakdown = `${fmtPp(c.pp_recomputed)} + ${bonusNote} = ${fmtPp(c.pp_total_estimate)}`;
    const ppIndex = c.global_rank == null ? 3 : 4;
    items[ppIndex] = ["表现分", fmtPp(c.pp_total_estimate), ppBreakdown];
    $("#metrics").innerHTML = items
      .map(
        ([k, v, s]) => `
        <div class="metric">
          <div class="k">${esc(k)}</div>
          <div class="v">${esc(v)}</div>
          <div class="s">${esc(s)}</div>
        </div>`
      )
      .join("");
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
      box.innerHTML = '<div class="muted">暂无官方 pp 分量</div>';
      legend.innerHTML = "";
      note.textContent = "需要官方引擎的 pp_aim / pp_speed / pp_reading 才能生成三元图。";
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
    const dx = point[0] - center[0];
    const dy = point[1] - center[1];
    const dominant = skills.dominant || "aim";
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
        `<polygon points="${a.join(",")} ${s.join(",")} ${r.join(",")}" fill="none" stroke="#2a2e3d" stroke-width="1"/>`
      );
    }

    const label = (text, x, y, pctValue, anchor = "middle") => `
      <text x="${x}" y="${y}" text-anchor="${anchor}" class="vertex">${text}</text>
      <text x="${x}" y="${y + 15}" text-anchor="${anchor}" class="vertex-pct">${pct(pctValue)}</text>`;

    box.innerHTML = `
      <svg viewBox="0 0 360 290" role="img" aria-label="Aim Speed Reading 三元技能图">
        <polygon points="${vertices.aim.join(",")} ${vertices.speed.join(",")} ${vertices.reading.join(",")}"
          fill="rgba(255,102,170,0.055)" stroke="#4a2d40" stroke-width="1.5"/>
        ${grid.join("")}
        <line x1="${center[0]}" y1="${center[1]}" x2="${point[0]}" y2="${point[1]}"
          stroke="var(--blue)" stroke-width="2" stroke-dasharray="4 3"/>
        <circle cx="${center[0]}" cy="${center[1]}" r="4" fill="#0e1017" stroke="var(--muted)" stroke-width="1.5"/>
        <circle cx="${point[0]}" cy="${point[1]}" r="7" fill="var(--pink)" stroke="#fff" stroke-width="1.5"/>
        <text x="${point[0] + 10}" y="${point[1] - 8}" class="offset-label">+${dominant.toUpperCase()}</text>
        <text x="${center[0]}" y="${center[1] + 22}" text-anchor="middle" class="center-label">CENTER</text>
        ${label("AIM", vertices.aim[0], vertices.aim[1] - 12, shares.aim)}
        ${label("SPEED", vertices.speed[0] + 3, vertices.speed[1] + 18, shares.speed, "start")}
        ${label("READING", vertices.reading[0] - 3, vertices.reading[1] + 18, shares.reading, "end")}
      </svg>`;

    const extraLegend = [
      ["ACC PP", skills.accuracy_pp],
      ["BONUS", skills.bonus_pp],
    ]
      .map(
        ([labelText, value]) => `<div class="item">
          <div class="k"><span class="axis">${labelText}</span>${
            value != null ? `<span class="pp">· ${Math.round(Number(value))} pp</span>` : ""
          }</div>
          <div class="v"></div>
        </div>`
      )
      .join("");
    legend.innerHTML = [
      ...["aim", "speed", "reading"].map((axis) => {
        const labelText = axis.toUpperCase();
        const ppValue = skills.pp?.[axis] != null ? `${Math.round(skills.pp[axis])} pp` : "";
        return `<div class="item">
          <div class="k"><span class="axis">${labelText}</span>${ppValue ? `<span class="pp">· ${ppValue}</span>` : ""}</div>
          <div class="v">${pct(shares[axis])}</div>
        </div>`;
      }),
      extraLegend,
    ].join("");

    const deltaText = ["aim", "speed", "reading"]
      .map((axis) => {
        const delta = Math.round((shares[axis] - 1 / 3) * 100);
        return `${axis.toUpperCase()} ${delta >= 0 ? "+" : ""}${delta}`;
      })
      .join(" / ");
    note.textContent =
      `Top200 ${skills.sample ?? "—"} 条 · 0.95^i 加权 · 相对中心 ${deltaText}（百分点） · ` +
      `偏向 ${dominant.toUpperCase()}` +
      " · AIM / SPEED / READING 为纯三轴分量；ACC PP 与 BONUS 单列，不计入三元图" +
      " · 官方总 pp = Norm(1.1, Aim/Speed/Accuracy/Reading) × 1.12 + bonus，单项相加不等于总 pp" +
      (skills.proxy ? " · 演示数据用难度代理" : "");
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
    // Denominator is ALL Top 200 maps; maps without tags still count.
    const base = Number(data.tag_base ?? total) || 0;
    const rows = tags.map((item) => {
      const count = Number(item.count);
      const share = Number.isFinite(count) && base > 0 ? count / base : Number(item.share) || 0;
      return { tag: item.tag, share };
    });
    const max = Math.max(...rows.map((item) => item.share) || 0, 0.001);
    container.innerHTML = rows
      .map((item) => {
        const width = Math.max(2, (item.share / max) * 100);
        return `
        <div class="tag-row">
          <span class="tag-name" title="${esc(item.tag)}">${esc(item.tag)}</span>
          <span class="tag-track"><span class="tag-fill" style="width:${width.toFixed(1)}%"></span></span>
          <span class="tag-value">${Math.round(item.share * 100)}%</span>
        </div>`;
      })
      .join("");

    $("#tag-note").textContent =
      `Top200 ${total} 张图 · 含 related_tags ${tagged} 张；` +
      `占比 = 含该 tag 的图数 / Top200 总图数（空 tags 计入分母）。`;
  }

  function renderMonthlyPp(series) {
    const container = $("#monthly-chart");
    if (!series.length) {
      container.innerHTML = '<p class="muted tiny">暂无可用成绩日期</p>';
      return;
    }

    const width = 900;
    const height = 250;
    const padL = 52;
    const padR = 18;
    const padT = 16;
    const padB = 30;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    const monthlyTotal = (item) => {
      const base = Number(item.pp) || 0;
      if (item.bonus_pp != null) return base;
      // Old cached series stored only the weighted sum; add the official bonus.
      const maps = Math.min(1000, Number(item.scores) || 0);
      return base + 416.6667 * (1 - 0.995 ** maps);
    };
    const values = series.map(monthlyTotal);
    const rawMin = Math.min(...values);
    const rawMax = Math.max(...values);
    const span = rawMax - rawMin || 1;
    const yMin = Math.max(0, rawMin - span * 0.15);
    const yMax = rawMax + span * 0.15;

    const xAt = (index) =>
      series.length === 1
        ? padL + plotW / 2
        : padL + (index / (series.length - 1)) * plotW;
    const yAt = (value) => padT + (1 - (value - yMin) / (yMax - yMin)) * plotH;

    const points = values.map((value, index) => [xAt(index), yAt(value)]);
    const line = points
      .map((point, index) => `${index ? "L" : "M"}${point[0].toFixed(1)},${point[1].toFixed(1)}`)
      .join(" ");
    const area = `${line} L${points[points.length - 1][0].toFixed(1)},${padT + plotH} L${points[0][0].toFixed(1)},${padT + plotH} Z`;

    const yTicks = 4;
    const yGrid = Array.from({ length: yTicks + 1 }, (_, index) => {
      const value = yMin + ((yMax - yMin) / yTicks) * index;
      const y = yAt(value);
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${width - padR}" y2="${y.toFixed(1)}" stroke="#242836" stroke-width="1"/>
        <text x="${padL - 6}" y="${(y + 3).toFixed(1)}" text-anchor="end" fill="#6f7689" font-size="9">${Math.round(value)}</text>`;
    }).join("");

    const labelEvery = Math.max(1, Math.ceil(series.length / 8));
    const xLabels = series
      .map((item, index) => {
        if (index % labelEvery !== 0 && index !== series.length - 1) return "";
        return `<text x="${xAt(index).toFixed(1)}" y="${height - 8}" text-anchor="middle" fill="#6f7689" font-size="9">${esc(item.month)}</text>`;
      })
      .join("");

    const dots = points
      .map(
        (point, index) =>
          `<circle cx="${point[0].toFixed(1)}" cy="${point[1].toFixed(1)}" r="2.6" fill="#66ccff">
             <title>${esc(series[index].month)}: ${values[index].toFixed(1)} pp（${series[index].scores ?? 0} 张图）</title>
           </circle>`
      )
      .join("");

    container.innerHTML = `
      <div class="chart-tip hidden"></div>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="月度 Top200 pp">
        ${yGrid}${xLabels}
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#343849" stroke-width="1"/>
        <path d="${area}" fill="rgba(102,204,255,0.12)"/>
        <path d="${line}" fill="none" stroke="#66ccff" stroke-width="2"/>
        ${dots}
        <line class="hover-line" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}"
          stroke="#ff66aa" stroke-width="1" stroke-dasharray="3 3" visibility="hidden"/>
        <circle class="hover-dot" cx="0" cy="0" r="4" fill="#ff66aa" stroke="#fff"
          stroke-width="1.5" visibility="hidden"/>
      </svg>`;

    const svg = container.querySelector("svg");
    const tip = container.querySelector(".chart-tip");
    const hoverLine = container.querySelector(".hover-line");
    const hoverDot = container.querySelector(".hover-dot");

    const nearestIndex = (cursorX) => {
      let best = 0;
      let bestDistance = Infinity;
      points.forEach((point, index) => {
        const distance = Math.abs(point[0] - cursorX);
        if (distance < bestDistance) {
          bestDistance = distance;
          best = index;
        }
      });
      return best;
    };

    container.onmousemove = (event) => {
      const rect = svg.getBoundingClientRect();
      const cursorX = ((event.clientX - rect.left) / rect.width) * width;
      const index = nearestIndex(cursorX);
      const [px, py] = points[index];

      hoverLine.setAttribute("x1", px);
      hoverLine.setAttribute("x2", px);
      hoverLine.setAttribute("visibility", "visible");
      hoverDot.setAttribute("cx", px);
      hoverDot.setAttribute("cy", py);
      hoverDot.setAttribute("visibility", "visible");

      const item = series[index];
      const maps = Math.min(1000, Number(item.scores) || 0);
      const bonus =
        item.bonus_pp != null
          ? Number(item.bonus_pp)
          : 416.6667 * (1 - 0.995 ** maps);
      const weighted =
        item.weighted_pp != null
          ? Number(item.weighted_pp)
          : Number(item.pp) || 0;
      tip.textContent =
        `${item.month} · ${values[index].toFixed(1)} pp` +
        `（加权 ${weighted.toFixed(1)} + bonus ${bonus.toFixed(1)}，${item.scores ?? 0} 张图）`;
      tip.classList.remove("hidden");
      const localX = event.clientX - rect.left;
      const localY = event.clientY - rect.top;
      const tipWidth = tip.offsetWidth || 90;
      tip.style.left = `${Math.min(Math.max(4, localX + 12), rect.width - tipWidth - 4)}px`;
      tip.style.top = `${Math.max(4, localY - 28)}px`;
    };
    container.onmouseleave = () => {
      tip.classList.add("hidden");
      hoverLine.setAttribute("visibility", "hidden");
      hoverDot.setAttribute("visibility", "hidden");
    };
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

  function renderTrend(data, isLocal = false) {
    const pairs = rankHistoryPairs(data);
    const card = $("#trend-card");
    if (isLocal || pairs.length < 2) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    renderRankChart(pairs.map((pair) => pair[1]), $("#trend-chart"), pairs.map((pair) => pair[0]));
  }

  function renderDistribution(values, container, unit = "") {
    const numbers = values.map(Number).filter((v) => Number.isFinite(v));
    if (!numbers.length) {
      container.innerHTML = '<p class="muted tiny">无数据</p>';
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
        fill="#ffb86b" font-size="11" font-weight="700" ${halo}>中位数 ${median.toFixed(1)}${unit}</text>`;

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
      >峰值 ${peakValue.toFixed(1)}${unit} · ${peakPct.toFixed(1)}%</text>`;

    container.innerHTML = `
      <div class="chart-tip hidden"></div>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${unit} 分布曲线">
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
      const localX = event.clientX - rect.left;
      const localY = event.clientY - rect.top;
      const tipWidth = tip.offsetWidth || 90;
      tip.style.left = `${Math.min(Math.max(4, localX + 12), rect.width - tipWidth - 4)}px`;
      tip.style.top = `${Math.max(4, localY - 28)}px`;
    };
    container.onmouseleave = () => {
      tip.classList.add("hidden");
      hoverLine.setAttribute("visibility", "hidden");
      hoverDot.setAttribute("visibility", "hidden");
    };
  }

  function renderBars(container, items, labelKey, valueKey) {
    if (!items.length) {
      container.innerHTML = '<p class="muted tiny">无数据</p>';
      return;
    }
    const max = Math.max(...items.map((item) => Number(item[valueKey]) || 0), 0.001);
    container.innerHTML = items
      .map(
        (item) => `
        <div class="bar-row">
          <span class="bar-label">${esc(item[labelKey])}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, ((Number(item[valueKey]) || 0) / max) * 100)}%"></div></div>
          <span class="bar-value">${Math.round((Number(item[valueKey]) || 0) * 100)}%</span>
        </div>`
      )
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

  function renderRankChart(history, container, dates = []) {
    const parsed = history.map((value, index) => ({
      value: Number(value),
      date: dates[index] || String(index + 1),
    }));
    const points = parsed.filter((point) => Number.isFinite(point.value) && point.value > 0);
    const values = points.map((point) => point.value);
    const labels = points.map((point) => point.date);
    if (values.length < 2) {
      container.innerHTML = '<p class="muted tiny">无排名历史</p>';
      return;
    }
    const w = 560;
    const h = 170;
    const padX = 10;
    const padY = 16;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    const x = (i) => padX + (i / (values.length - 1)) * (w - padX * 2);
    const y = (v) => padY + ((v - min) / span) * (h - padY * 2);

    const line = values
      .map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`)
      .join(" ");
    const area = `${line} L${x(values.length - 1).toFixed(1)},${h - padY} L${x(0).toFixed(1)},${h - padY} Z`;

    container.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="排名走势">
        <defs>
          <linearGradient id="rankFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="rgba(255,102,170,0.30)"/>
            <stop offset="100%" stop-color="rgba(255,102,170,0)"/>
          </linearGradient>
        </defs>
        <path d="${area}" fill="url(#rankFill)"/>
        <path d="${line}" fill="none" stroke="#ff66aa" stroke-width="2"/>
        <text x="${padX}" y="11" fill="#99a1b7" font-size="9">#${fmtInt(min)} (best)</text>
        <text x="${w - padX}" y="11" fill="#6f7689" font-size="9" text-anchor="end">最近</text>
        ${Array.from({ length: Math.min(4, labels.length) }, (_, tick) => {
          const index = Math.round((tick * (labels.length - 1)) / Math.max(1, Math.min(4, labels.length) - 1));
          const anchor = tick === 0 ? "start" : tick === Math.min(4, labels.length) - 1 ? "end" : "middle";
          return `<text x="${x(index).toFixed(1)}" y="${h - 2}" fill="#6f7689" font-size="9" text-anchor="${anchor}">${esc(labels[index])}</text>`;
        }).join("")}
      </svg>`;
  }

  function renderPpDiff(plays) {
    const note = $("#pp-diff-note");
    const diffs = plays
      .filter((p) => p.api_pp != null && p.engine_pp != null)
      .map((p) => Math.abs(Number(p.engine_pp) - Number(p.api_pp)))
      .filter((value) => Number.isFinite(value));
    const max = diffs.length ? Math.max(...diffs) : 0;
    if (max > 0.1) {
      note.textContent = `重算 pp 与官方 pp 存在明显差异：最大 |Δ| ${max.toFixed(2)} pp（${diffs.length} 条有官方值）；表格仍按总 pp 排序。`;
      note.classList.remove("hidden");
    } else {
      note.textContent = "";
      note.classList.add("hidden");
    }
  }

  function renderTopPlays(plays, isLocal = false) {
    const tbody = $("#top-table");
    for (const header of document.querySelectorAll("th[data-sort]")) {
      if (header.dataset.sort === state.sortKey) {
        header.dataset.dir = state.sortDir > 0 ? "asc" : "desc";
      } else {
        delete header.dataset.dir;
      }
    }
    if (!plays.length) {
      tbody.innerHTML = '<tr><td colspan="15" class="muted">无数据</td></tr>';
      renderPpDiff([]);
      return;
    }

    const valueOf = (p) => {
      switch (state.sortKey) {
        case "sr":
          return Number(p.sr) || 0;
        case "acc":
          return Number(p.acc) || 0;
        case "miss":
          return Number(p.miss) || 0;
        case "date":
          return Date.parse(p.ended_at || "") || 0;
        case "pp":
        default:
          return Number(p.pp) || 0;
      }
    };
    const sorted = [...plays].sort((a, b) => (valueOf(a) - valueOf(b)) * state.sortDir);

    tbody.innerHTML = sorted
      .map((p) => {
        const mods = p.mods || "NM";
        const modClass = mods === "NM" ? "nm" : mods.includes("DT") || mods.includes("NC") ? "dt" : "";
        const accClass = p.acc >= 99 ? "acc-good" : p.acc >= 97 ? "acc-mid" : "";
        const combo =
          p.combo && p.max_combo
            ? `${fmtInt(p.combo)}<span class="map-sub">/${fmtInt(p.max_combo)}</span>`
            : "—";
        const totalPp = p.pp ?? p.engine_pp;
        const component = (value) => (value != null ? Math.round(Number(value)) : "—");
        const platform = p.platform || (p.is_lazer ? "lazer" : "stable");
        const platformClass = platform === "stable" ? "plat-stable" : "plat-lazer";
        const mapTitle =
          p.beatmap_id > 0
            ? `<a class="map-title" href="https://osu.ppy.sh/b/${p.beatmap_id}" target="_blank" rel="noreferrer">${esc(p.title)}</a>`
            : `<span class="map-title">${esc(p.title)}</span>`;

        return `<tr>
          <td class="num">${p.position}</td>
          <td>
            ${mapTitle}
            <div class="map-sub">${esc(p.artist)} · [${esc(p.version)}]</div>
          </td>
          <td><span class="pill ${platformClass}">${esc(platform)}</span></td>
          <td class="num">${p.sr != null ? Number(p.sr).toFixed(2) : "—"}★</td>
          <td><span class="pill ${modClass}">${esc(mods)}</span></td>
          <td class="num ${accClass}">${p.acc != null ? Number(p.acc).toFixed(2) + "%" : "—"}</td>
          <td class="num pp-cell">${totalPp != null ? Math.round(totalPp) : "—"}</td>
          <td class="num">${component(p.pp_aim)}</td>
          <td class="num">${component(p.pp_speed)}</td>
          <td class="num">${component(p.pp_reading)}</td>
          <td class="num">${component(p.pp_accuracy)}</td>
          <td class="num">${p.pp_fc != null ? Math.round(Number(p.pp_fc)) : "—"}</td>
          <td class="num">${combo}</td>
          <td class="num ${p.miss ? "miss-bad" : ""}">${p.miss ?? 0}</td>
          <td class="num">${fmtDate(p.ended_at)}</td>
        </tr>`;
      })
      .join("");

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
      if (skills3) {
        skills3.bonus_pp = data.career?.bonus_pp ?? 0;
        renderSkills3(skills3);
      }
      renderTopPlays(data.top_plays || [], false);
      renderReconcile(report);
    } catch {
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
      item("对账成绩", `${matched}/${count}`, "API 成绩"),
      item("≤ 0.1 pp", within, "matched"),
      item("中位 |Δ|", median == null ? "—" : Number(median).toFixed(2), "pp"),
      item("最大 |Δ|", maximum == null ? "—" : Number(maximum).toFixed(2), "pp"),
    ].join("");
    $("#reconcile-note").textContent =
      `${report.user?.username || ""} · ${count} 条 API 成绩 · ` +
      `${report.generated_at || ""} · 引擎 pp 已叠加到 Top Plays`;
    $("#reconcile-panel").classList.remove("hidden");
  }

  function renderWarnings(warnings) {
    const box = $("#warnings");
    if (!warnings.length) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    $("#warnings-list").innerHTML = warnings.map((w) => `<li>${esc(w)}</li>`).join("");
  }

  function bind() {
    $("#brand").addEventListener("click", (event) => {
      event.preventDefault();
      renderHome();
    });
    $("#close-view").addEventListener("click", () => renderHome());
    window.addEventListener("hashchange", () => route());
    $("#analyze-btn").addEventListener("click", () => analyze($("#user-input").value, false, true));
    $("#user-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter") analyze($("#user-input").value, false, true);
    });
    $("#local-btn").addEventListener("click", () => analyzeLocal());
    $("#local-player").addEventListener("change", (event) => {
      loadLocal(state.localMode || "official", event.target.value);
    });
    for (const button of document.querySelectorAll("#local-mode button")) {
      button.addEventListener("click", () => loadLocal(button.dataset.mode));
    }
    $("#error-retry").addEventListener("click", () => state.lastAction?.());
    $("#setup-btn").addEventListener("click", () => openSetupModal());
    $("#setup-close").addEventListener("click", () => closeSetupModal());
    $("#setup-test").addEventListener("click", () => bindApiCredentials());
    $("#setup-skip").addEventListener("click", () => skipSetup());
    $("#setup-modal").addEventListener("click", (event) => {
      if (event.target.id === "setup-modal") closeSetupModal();
    });
    $("#player-refresh").addEventListener("click", () => refreshCurrent());
    $("#mod-filter-btn").addEventListener("click", () => openModModal());
    $("#mod-close").addEventListener("click", () => closeModModal());
    $("#mod-clear").addEventListener("click", () => {
      for (const input of document.querySelectorAll("#mod-options input")) {
        input.checked = false;
      }
      for (const row of document.querySelectorAll("#mod-options .mod-row")) {
        row.classList.remove("active");
      }
    });
    $("#mod-apply").addEventListener("click", () => openPlatformModal());
    $("#mod-result-clear").addEventListener("click", () => clearModResult());
    $("#mod-options").addEventListener("change", (event) => {
      const input = event.target;
      if (!input.matches('input[type="checkbox"]')) return;
      const row = input.closest(".mod-row");
      if (!row) return;
      // ✓ and ✗ for the same mod are mutually exclusive.
      if (input.checked) {
        for (const other of row.querySelectorAll('input[type="checkbox"]')) {
          if (other !== input) other.checked = false;
        }
      }
      row.classList.toggle(
        "active",
        [...row.querySelectorAll('input[type="checkbox"]')].some((box) => box.checked)
      );
    });
    $("#mod-modal").addEventListener("click", (event) => {
      if (event.target.id === "mod-modal") closeModModal();
    });
    $("#platform-close").addEventListener("click", () => closePlatformModal());
    $("#platform-modal").addEventListener("click", (event) => {
      if (event.target.id === "platform-modal") closePlatformModal();
    });
    for (const button of document.querySelectorAll("#platform-modal [data-platform]")) {
      button.addEventListener("click", () => applyModFilter(button.dataset.platform));
    }
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (!$("#setup-modal").classList.contains("hidden")) {
        closeSetupModal();
      } else if (!$("#platform-modal").classList.contains("hidden")) {
        closePlatformModal();
      } else if (!$("#mod-modal").classList.contains("hidden")) {
        closeModModal();
      }
    });
    for (const header of document.querySelectorAll("th[data-sort]")) {
      header.addEventListener("click", () => {
        const key = header.dataset.sort;
        if (state.sortKey === key) {
          state.sortDir *= -1;
        } else {
          state.sortKey = key;
          state.sortDir = -1;
        }
        if (state.data) {
          renderTopPlays(state.data.top_plays || [], Boolean(state.data.meta?.local));
        }
      });
    }
  }

  async function init() {
    bind();
    try {
      await loadMeta();
    } catch (error) {
      showError(`无法连接后端：${error.message}`);
      return;
    }

    // Deep links keep working through the old query string.
    const params = new URLSearchParams(window.location.search);
    if (params.get("local") === "1" || params.get("user")) {
      const next = params.get("local") === "1"
        ? `#/local?mode=${params.get("mode") === "all" ? "all" : "official"}${params.get("player") ? `&player=${params.get("player")}` : ""}`
        : `#/player?user=${encodeURIComponent(params.get("user") || "")}`;
      window.history.replaceState(null, "", next);
    }

    if ((window.location.hash || "").replace(/^#\/?/, "")) {
      route();
    } else {
      renderHome();
    }

    // First run: guide the user through binding the osu! API (and show the
    // detected lazer / stable paths). Only once per home; reopen from 「设置」.
    try {
      const setup = await api("/api/v1/setup");
      state.setup = setup;
      if (!setup.api_configured && !setup.onboarded) {
        openSetupModal();
      }
    } catch {
      /* setup status is optional; the app still works locally */
    }
  }

  init();
})();
