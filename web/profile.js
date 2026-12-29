/* The summary always describes this player, even while another player is loading. */
"use strict";
function createProfile({ $, api, esc, fmtInt, fmtPp, generatedTime, rankHistoryPairs, jump, openSetupModal, filterMaps }) {
  const axes = {aim: "瞄准", speed: "速度", reading: "读图"};
  const toggle = (selector, visible) => $(selector).classList.toggle("hidden", !visible);
  const chart = $("#trend-chart");
  const two = number => Number(number).toLocaleString("en-US", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  const message = {
    credentials: "在线对比需要先绑定 osu! API。",
    engine: "未找到 pp 引擎，请检查安装文件。",
    missing_components: "没有可比较的技能分量，请检查谱面和 pp 引擎。",
    changed: "分析已更新，请刷新当前玩家后再比较。",
    invalid: "请输入用户名、数字 ID 或 osu! 主页链接。",
    not_found: "未找到该玩家，或对方的成绩不可见。",
    network: "无法读取在线成绩，请检查网络后再试。",
    self: "这是当前玩家，请选择其他人。",
    demo_only: "演示模式下请选择示例玩家。分析真实玩家后可以查询其他账号。",
    failed: "对比未完成，请重试。",
    no_rank: "暂无全球排名，可以切换到指定玩家。",
    cancelled: "已停止对比。",
  };
  let model, source, series = [], seriesType, period = 0;
  let mode = "", unit = "pp", job = null, result = null, choices = [], selectedId = "";
  const updatePressed = (group, property, current) => {
    for (const button of $(group).querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset[property] === String(current)));
    }
  };

  function remoteImage(url, parent, replace = false) {
    try {
      const src = new URL(url);
      if (src.protocol !== "https:" || src.username || src.password || src.port ||
          !["a.ppy.sh", "assets.ppy.sh", "osu.ppy.sh", "b.ppy.sh"].includes(src.hostname)) return;
      const img = new Image();
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      const current = model;
      img.onload = () => {
        if (model === current && parent.isConnected) {
          if (replace) parent.replaceChildren(img);
          else parent.append(img);
        }
      };
      img.src = src.href;
    } catch { /* Keep the bundled art if a profile is missing its cover. */ }
  }

  function identity() {
    const u = model.user || {}, c = model.career || {}, meta = model.meta || {};
    const demo = source.kind === "demo", local = source.kind === "local";
    const avatar = $("#player-avatar");
    $("#cover-art").replaceChildren();
    avatar.textContent = (u.username || "?").slice(0, 2).toUpperCase();
    if (demo) avatar.innerHTML = '<img alt="" src="/static/art/headphones.svg">';
    if (source.kind === "api") {
      remoteImage(u.avatar_url, avatar, true);
      remoteImage(u.cover_url, $("#cover-art"), true);
    }
    $("#player-name").textContent = u.username || "—";
    $("#player-sub").textContent = demo ? "演示数据" : local ? "本地重算" : "osu! API";
    $("#player-sub").title = demo ? "真实谱面 · 合成成绩" : generatedTime(meta.generated_at);
    const headline = local ? c.pp_total_estimate ?? c.pp_recomputed ?? u.pp : u.pp;
    const metrics = [];
    if (!local && c.global_rank) {
      metrics.push(["全球排名", "#" + fmtInt(c.global_rank)]);
      if (c.country_rank) metrics.push(["地区排名" + (u.country_code ? " · " + u.country_code : ""), "#" + fmtInt(c.country_rank)]);
    } else {
      metrics.push(["游玩次数", fmtInt(c.play_count)], ["最高单曲 pp", fmtPp(c.top_play_pp)]);
    }
    if (c.accuracy != null) metrics.push(["准确率", Number(c.accuracy).toFixed(2) + "%"]);
    const pair = ([title, value]) => `<div><small>${esc(title)}</small><strong>${esc(value)}</strong></div>`;
    $("#profile-stats").innerHTML = `<div class="total-pp"><b id="player-pp">${fmtPp(headline)}</b> pp</div>` + metrics.map(pair).join("");
    $("#metrics").innerHTML = [
      ["游玩次数", fmtInt(c.play_count_total ?? c.play_count)], ["最高单曲 pp", fmtPp(c.top_play_pp)],
      ["最高 SR", c.max_sr ? c.max_sr + "★" : "—"], ["Top 20 平均 SR", c.avg_top_sr ? c.avg_top_sr + "★" : "—"],
    ].map(pair).join("");
    $("#recon").textContent = demo ? "合成示例" : local ? "本地重算" : c.pp_delta_pct == null ? "无法对账" :
      Math.abs(c.pp_delta_pct) < 1 ? "官方 pp 已对齐" : "对账偏差 " + Number(c.pp_delta_pct).toFixed(2) + "%";
    $("#model-note").textContent = `加权成绩 ${fmtPp(c.pp_recomputed)} pp　奖励 ${fmtPp(c.bonus_pp)} pp　重算 ${fmtPp(c.pp_total_estimate)} pp`;
  }

  function mix(skills) {
    const target = $("#mix-display");
    const shares = skills?.shares;
    toggle("#mix-details", Boolean(shares));
    if (!shares) {
      target.innerHTML = '<span class="muted">暂无可用的技能分量</span>';
      return;
    }
    const keys = Object.keys(axes);
    const leader = keys.reduce((a, b) => shares[a] >= shares[b] ? a : b);
    const aim = 100 * Number(shares.aim), speed = aim + 100 * Number(shares.speed);
    target.innerHTML = `<div class="skill-ring" aria-hidden="true">
      <div><svg viewBox="0 0 28 28" width="26" height="26"><circle cx="14" cy="14" r="10"/>
      <circle cx="14" cy="14" r="4"/><path d="M14 1v6M14 21v6M1 14h6M21 14h6"/></svg>${leader.toUpperCase()}</div></div>
      <div class="mix-legend">${keys.map(k => `<div><i class="${k}"></i>${axes[k]}<b>${two(shares[k]*100)}%</b></div>`).join("")}
      </div>`;
    const style = $(".skill-ring").style;
    style.setProperty("--a", aim + "%");
    style.setProperty("--s", speed + "%");
    style.setProperty("--lead", `var(--${leader})`);
    $("#mix-details").onclick = () => jump("skills");
  }

  function setupTrend() {
    seriesType = "rank";
    series = source.kind === "local" ? [] : rankHistoryPairs(model).filter(([,v]) => Number.isFinite(v) && v > 0);
    if (series.length < 2) {
      seriesType = "monthly";
      series = (model.monthly_pp || []).filter(p => p.month && p.pp != null).map(p => {
        const bonus = p.bonus_pp ?? (416.6667 * (1 - 0.995 ** Math.min(1000, Number(p.scores) || 0)));
        const weighted = Number(p.weighted_pp ?? p.pp);
        const total = p.bonus_pp == null ? weighted + bonus : Number(p.pp);
        return [p.month, total, `加权 ${two(weighted)} + 奖励 ${two(bonus)} · ${fmtInt(p.scores)} 张谱面`];
      });
    }
    if (series.length < 2) {
      seriesType = "plays";
      series = (model.top_plays || []).filter(p => p.pp != null).map(p => ["#" + p.position, Number(p.pp), p.title]);
    }
    $("#trend-title").textContent = {rank: "全球排名走势", monthly: "月度 Top200 pp", plays: "最佳成绩 pp 分布"}[seriesType];
    const ranges = seriesType === "rank" ? [30,90] : seriesType === "monthly" ? [6,12] : [];
    const items = ranges.filter(n => n < series.length - 1);
    period = items.at(-1) || 0;
    $("#trend-period").replaceChildren();
    if (period) {
      for (const n of [...items,0]) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.period = n;
        button.textContent = n === 0 ? "全部" : n + (seriesType === "rank" ? " 天" : " 个月");
        button.onclick = () => { period = n; drawTrend(); };
        $("#trend-period").append(button);
      }
    }
    drawTrend();
  }

  function drawTrend() {
    if (!chart.clientWidth || !model) return;
    updatePressed("#trend-period", "period", period);
    const rank = seriesType === "rank", points = period ? series.slice(-period - 1) : series;
    const delta = $("#trend-delta");
    delta.textContent = "";
    chart.onpointermove = chart.onpointerdown = chart.onpointerleave = null;
    if (points.length < 2) {
      chart.textContent = "暂时没有足够的数据绘制趋势";
      return;
    }
    const values = points.map(p => p[1]);
    const n = values.length - 1;
    const change = (values[n] - values[0]) * (rank ? -1 : 1);
    if (seriesType !== "plays") {
      delta.textContent = (change > 0 ? "↑ " : change < 0 ? "↓ " : "") + fmtPp(Math.abs(change)) + (rank ? " 名" : " pp");
      delta.classList.toggle("down", change < 0);
      delta.title = points[0][0] + " → " + points[n][0];
    }
    const w = chart.clientWidth, h = chart.clientHeight;
    const max = Math.max(...values), min = Math.min(...values);
    const spacing = Math.max(1, (max - min) / 3);
    const step = 10 ** Math.floor(Math.log10(spacing));
    const tick = [1,2,5,10].map(k => k*step).find(k => k >= spacing);
    let low = Math.floor(min/tick) * tick, high = Math.ceil(max/tick) * tick;
    if (low === high) { low = Math.max(0, low-tick); high += tick; }
    const left = Math.max(36, fmtInt(high).length * 7 + 18), right = w - 12;
    const x = i => left + i*(right-left)/n;
    const y = v => 10 + (rank ? (v-low) : (high-v)) / (high-low) * (h-34);
    const shade = rank ? "var(--aim)" : "var(--blue)";
    const path = values.map((v,i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
    const labels = [];
    for (let v=low; v <= high; v += tick) {
      if (rank && v < 1) continue;
      labels.push(`<path d="M${left} ${y(v)}H${right}" stroke="var(--line)" stroke-dasharray="4 4"/>
        <text y="${y(v)+4}" x="${left-7}" text-anchor="end">${rank ? "#" : ""}${fmtPp(v)}</text>`);
    }
    const ticks = Math.max(1,Math.min(Math.floor((right-left)/73),n,5));
    for (let k=0; k<=ticks; k++) {
      const i = Math.round(n*k/ticks), d = points[i][0];
      const text = rank ? d.slice(5).replace("-", "/") : d;
      labels.push(`<text y="${h-4}" text-anchor="${k===ticks?"end":k?"middle":"start"}" x="${x(i)}">${esc(text)}</text>`);
    }
    chart.innerHTML = `<svg width="100%" height="100%" role="img" aria-label="${esc($("#trend-title").textContent)}">
      <defs><linearGradient id="rankFill" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${shade}" stop-opacity=".29"/>
        <stop offset="1" stop-color="${shade}" stop-opacity=".01"/>
      </linearGradient></defs>
      ${labels.join("")}
      <path d="${path}V${h-24}H${left}Z" fill="url(#rankFill)"/>
      <path d="${path}" fill="none" stroke="${shade}" stroke-width="2.4" stroke-linejoin="round"/>
      <g class="graph-cursor"><circle r="8" opacity=".22" fill="${shade}"/>
        <circle r="4.5" fill="${shade}" stroke="var(--panel)" stroke-width="2"/></g>
      </svg><span class="graph-tip hidden"></span>`;
    const cursor = $(".graph-cursor", chart), tip = $(".graph-tip", chart);
    const move = i => cursor.setAttribute("transform", `translate(${x(i)} ${y(values[i])})`);
    move(n);
    chart.onpointermove = chart.onpointerdown = e => {
      const pixel = e.clientX - chart.getBoundingClientRect().left;
      const i = Math.min(n, Math.max(0, Math.round(n * (pixel-left) / (right-left))));
      move(i);
      tip.textContent = `${points[i][0]} · ${rank ? "#" + fmtInt(values[i]) : two(values[i]) + " pp"}${points[i][2] ? " · " + points[i][2] : ""}`;
      tip.classList.remove("hidden");
      tip.style.left = Math.max(0, Math.min(w-tip.offsetWidth,x(i)-tip.offsetWidth/2)) + "px";
      tip.style.top = Math.max(0, y(values[i]) > tip.offsetHeight+11 ? y(values[i])-tip.offsetHeight-10 : Math.min(y(values[i])+10,h-tip.offsetHeight)) + "px";
    };
    chart.onpointerleave = () => { tip.classList.add("hidden"); move(n); };
  }

  function highlight(plays) {
    const seen = new Set();
    const picks = plays.filter(p => {
      const key = p.beatmap_id || JSON.stringify([p.artist,p.title,p.version]);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }).slice(0,3);
    toggle("#highlights", plays.length > 0);
    $("#all-scores").textContent = `全部 ${plays.length} 条  ›`;
    $("#all-scores").onclick = () => jump("top-plays");
    const list = $("#highlight-list");
    list.replaceChildren();
    const covers = new Map([["FREEDOM DiVE","wave"], ["quaver","q"], ["Humiliation Supreme","flame"]]);
    for (const p of picks) {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "highlight";
      const art = covers.get(p.title) || ["wave","q","flame"][Math.abs(Number(p.beatmap_id) || 0)%3];
      const caption = `${p.title} · ${p.artist} [${p.version}]`;
      row.title = caption + " · 在 Top 200 中查看";
      row.innerHTML = `<span class="track-art"><img src="/static/art/${art}.svg" alt=""></span>
        <span class="track-name"><b>${esc(p.title)}</b><small>${esc(p.artist)} · ${esc(p.version)}</small></span>
        <span class="track-sr">${p.sr == null ? "—" : "★ " + two(p.sr)}</span>
        <span class="track-mods">${esc(p.mods || "NM")}</span>
        <span class="track-acc">${p.acc == null ? "—" : two(p.acc)+"%"}</span>
        <span class="track-pp">${fmtPp(p.pp)} <small>pp</small></span><span aria-hidden="true">›</span>`;
      row.onclick = () => {
        const hit = [...$("#top-table").rows].find(r => r.dataset.position === String(p.position));
        if (hit?.classList.contains("hidden")) {
          $("#map-search").value = "";
          filterMaps();
        }
        jump("top-plays");
        if (hit) {
          const wrap = $("#top-plays .table-wrap");
          wrap.scrollTop = hit.offsetTop - (wrap.clientHeight - hit.offsetHeight)/2;
          wrap.focus({preventScroll:true});
          hit.classList.add("highlighted");
          setTimeout(() => hit.classList.remove("highlighted"), 2000);
        }
      };
      list.append(row);
      if (source.kind === "api" && Number(p.beatmapset_id)>0) {
        remoteImage(`https://assets.ppy.sh/beatmaps/${Number(p.beatmapset_id)}/covers/list.jpg`, $(".track-art",row), true);
      }
    }
  }

  const field = $("#compare-name"), selector = $("#compare-choices");
  const status = $("#compare-status"), note = $("#compare-note");
  const endpoint = "/api/v1/comparisons";

  function release(ticket) {
    if (ticket?.id) {
      api(`${endpoint}/${ticket.id}`, {method: "DELETE"}).catch(() => {});
      ticket.id = null;
    }
  }

  function reset() {
    release(job);
    job = result = null;
    for (const el of ["#compare-grid", "#comparison-info", "#compare-note", "#compare-status"]) {
      $(el).replaceChildren();
    }
    for (const el of ["#compare-stop", "#compare-details", "#comparison-units", "#compare-online", "#compare-bind"]) {
      toggle(el, false);
    }
    $("#compare-details").open = false;
    $("#comparison").setAttribute("aria-busy", "false");
    $("#compare-go").disabled = !field.value.trim();
  }

  function collapse(hide) {
    toggle("#comparison-body", !hide);
    toggle("#comparison-units", !hide && Boolean(result?.members));
    $("#comparison-close").setAttribute("aria-expanded", String(!hide));
    $("#comparison-close").textContent = hide ? "展开" : "收起";
  }

  function choose(next) {
    collapse(false);
    if (mode === next && (job || result)) return;
    reset();
    mode = next;
    updatePressed("#mix-mode", "compare", mode);
    const player = mode === "player", demo = source.kind === "demo";
    toggle("#compare-form", player);
    toggle("#compare-name", !demo);
    toggle("#compare-go", !demo);
    toggle("#compare-choices", false);
    if (player && !demo) field.focus({preventScroll:true});
    run(false);
  }

  function fillChoices(list) {
    choices = list;
    const demo = source.kind === "demo";
    selector.replaceChildren(new Option(demo ? "选择示例玩家" : "已分析的玩家", ""));
    for (const p of list) {
      const extra = p.total ? " · " + fmtPp(p.total) + " pp" : "";
      selector.append(new Option(p.name + extra, p.id));
    }
    const selected = list.find(p => p.id === selectedId || p.name === field.value || p.id === field.value);
    selector.value = selected?.id || "";
    toggle("#compare-choices", Boolean(list.length));
  }

  function distribution(row, shares) {
    const {values, q1, q3, reference, base, histogram} = row;
    const {start, end, step, counts} = histogram;
    const pos = value => (100 * (value-start)/(end-start)).toFixed(3) + "%";
    const peak = Math.max(...counts);
    const bars = counts.map((n,i) => `<i style="left:${pos(start+i*step)};width:${100*Math.min(step,end-start-i*step)/(end-start)}%;height:${n ? 2 + 21*n/peak : 0}px"></i>`).join("");
    const title = "最低、下四分位、中位、上四分位、最高 " +
      [values[0], q1, reference, q3, values.at(-1)].map(two).join(" · ") + (shares ? "%" : " pp");
    return `<div class="distribution" role="img" tabindex="0" aria-label="${title}">
        ${bars}
        <span class="middle" style="left:${pos(q1)};width:${100*(q3-q1)/(end-start)}%"></span>
        <span class="median" style="left:${pos(reference)}"></span>
        <span class="my-dot" style="left:${pos(base)}"></span>
        <span class="graph-tip hidden" role="status"></span>
      </div>`;
  }

  function bindDistribution(graph, row, shares) {
    const {start, end, counts, step} = row.histogram;
    const bars = graph.querySelectorAll("i"), tip = $(".graph-tip", graph);
    const index = x => Math.max(0, Math.min(counts.length-1, Math.floor((x-start)/step)));
    let current = index(row.base);
    function show(i) {
      bars[current].classList.remove("pointed");
      current = i;
      bars[i].classList.add("pointed");
      const a = start + i*step, b = Math.min(a+step,end);
      const sign = i === counts.length-1 ? "≤" : "<";
      tip.textContent = `${two(a)} ≤ ${axes[row.axis]} ${sign} ${two(b)}${shares ? "%" : " pp"} · ${counts[i]} 人`;
      tip.classList.remove("hidden");
      const left = (i+.5)*step/(end-start) * graph.clientWidth - tip.offsetWidth/2;
      tip.style.left = Math.max(0, Math.min(graph.clientWidth-tip.offsetWidth,left)) + "px";
    }
    graph.onpointerdown = graph.onpointermove = e => {
      const box = graph.getBoundingClientRect();
      show(index(start + (end-start) * (e.clientX-box.left)/box.width));
    };
    graph.onfocus = () => show(current);
    graph.onblur = graph.onpointerleave = () => {
      bars[current].classList.remove("pointed");
      tip.classList.add("hidden");
    };
    graph.onkeydown = e => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        show(Math.max(0, Math.min(counts.length-1, current + (e.key === "ArrowRight" ? 1 : -1))));
      }
    };
  }

  function renderBars() {
    if (!result?.members) return;
    const group = mode === "peers", shares = unit === "shares";
    const rows = result[unit], {base, members} = result;
    const scale = Math.max(1, ...rows.flatMap(row => [row.base, row.reference]));
    const number = v => two(v) + (shares ? "%" : ' <small>pp</small>');
    updatePressed("#comparison-units","unit",unit);
    toggle("#comparison-units", !$("#comparison-body").classList.contains("hidden"));
    const titles = group ? ["技能","排名邻近玩家的分布","本人","中位数","中间 50%","高于人数"]
      : ["技能","本人 / 参考",base.name,members[0].name,shares?"差值（百分点）":"差值（pp）"];
    $("#compare-grid").classList.toggle("is-group", group);
    const hdr = `<div class="comparison-line legend">${titles.map(t => `<span title="${esc(t)}">${esc(t)}</span>`).join("")}</div>`;
    $("#compare-grid").innerHTML = hdr + rows.map(row => {
      const {axis,base,reference,delta,q1,q3,below} = row;
      const graph = group ? distribution(row,shares)
        : `<div class="comparison-bars" aria-hidden="true"><i style="width:${100*base/scale}%"></i>
        <i style="width:${100*reference/scale}%"></i></div>`;
      const interval = !group ? "" : shares ? `${two(q1)}–${two(q3)}%` : `${fmtPp(q1)}–${fmtPp(q3)} pp`;
      const last = group ? `<span class="interval">${interval}</span><span>${below} / ${result.count}</span>`
        : `<b>${delta > 0 ? "+" : ""}${two(delta)}</b>`;
      return `<div class="comparison-line ${axis}"><b>${axes[axis]}</b>${graph}
        <strong>${number(base)}</strong><span>${number(reference)}</span>${last}</div>`;
    }).join("");
    if (group) {
      $("#compare-grid").querySelectorAll(".distribution").forEach((el,i) => bindDistribution(el,rows[i],shares));
    }
    note.textContent = group
      ? "圆点是本人，竖线是中位数，色带表示中间 50% 的玩家。" +
        (result.count < 10 ? "样本较少，仅供参考。" : "") +
        (shares ? "占比只反映技能构成。" : "") +
        (result.online && (result.count < result.capacity || result.stale) && !job?.online ? "联网会下载缺失谱面，可随时停止。" : "")
      : "差值 = 本人 − 对方。" + (shares ? "占比反映技能构成，不能直接判断强弱。" : "按最佳成绩加权，不含准确率分量和奖励 pp。");
  }

  function rangeText(data) {
    if (!data.window) return "";
    const [low, high] = data.window;
    return (data.demo ? "合成示例 · " : "") +
      `全球 #${fmtInt(low)}–#${fmtInt(high)} · ${data.count}/${data.capacity} 人` +
      (data.region ? ` · 从 ${data.region} 区补充` : "");
  }

  function sampleDetails() {
    if (!result?.members || !$("#compare-details").open) return;
    const {base, members} = result;
    const group = mode === "peers";
    const rule = group ? "<p>按分析时的全球排名选取，排除本人。至少 20 条成绩，分量覆盖率不低于 80%。点玩家名可直接比较。</p>" : "";
    const header = "<tr><th>玩家</th><th>瞄准</th><th>速度</th><th>读图</th><th>总 pp</th><th>成绩数</th><th>来源</th></tr>";
    const rows = [base,...members].map((p,i) => {
      const date = generatedTime(p.date).slice(0,10);
      const origin = {api:"osu! API",local:"本地",demo:"示例"}[p.source];
      const rank = p.rank ? "#" + fmtInt(p.rank) + "　" : "";
      const name = !group || !i ? esc(p.name) : `<button type="button" class="inline" data-member="${i-1}">${esc(p.name)}</button>`;
      const skills = Object.keys(axes).map(k => unit === "pp" ? two(p[unit][k]) : two(p[unit][k]*100) + "%");
      return `<tr><td>${rank}${name}${i === 0 ? "（本人）" : ""}</td>
        ${skills.map(v=>`<td>${v}</td>`).join("")}<td>${p.total ? two(p.total) : "—"}</td>
        <td>${fmtInt(p.sample)} / ${fmtInt(p.available)}</td><td>${origin} ${esc(date)}</td></tr>`;
    }).join("");
    $("#compare-details div").innerHTML = rule + `<table><thead>${header}</thead><tbody>${rows}</tbody></table>`;
  }

  $("#compare-details").ontoggle = sampleDetails;
  $("#compare-details div").onclick = e => {
    const link = e.target.closest("[data-member]");
    if (!link || !result?.members || mode !== "peers") return;
    const person = result.members[Number(link.dataset.member)];
    field.value = person.name;
    selectedId = person.id;
    choose("player");
    $("#comparison").scrollIntoView({block:"nearest"});
  };

  function showResult(data) {
    result = data;
    status.textContent = "";
    const group = mode === "peers";
    if (!group && data.choices) fillChoices(data.choices);
    $("#comparison-info").textContent = rangeText(data);
    $("#compare-online").textContent = group ? "联网补充样本" : (data.members ? "更新对方成绩" : "联网查询");
    const cost = "最多读取 100 人的公开成绩并下载缺失谱面。首次计算耗时较长，可随时停止并保留进度。";
    $("#compare-online").title = group ? cost : "";
    if (data.reason === "insufficient") {
      status.textContent = `已找到 ${data.count} 位邻近玩家，至少需要 ${data.minimum} 位才能显示分布。`;
      note.textContent = data.online ? cost : data.rank > 10000 && source.mode === "official"
        ? "超出可查询的排行榜范围，只统计已有分析。" : "可以先分析排名相邻的玩家，或切换到指定玩家。";
    } else if (data.reason === "no_rank" && data.online) {
      status.textContent = "本地成绩没有全球排名，可用玩家 ID 联网匹配。";
      note.textContent = cost;
      $("#compare-online").textContent = "查询排名并比较";
    } else if (data.reason === "select") {
      note.textContent = data.demo ? "此处使用合成示例，选择一位玩家查看差异。" :
        (data.online ? "先查找已分析的玩家。需要下载成绩时会另行提示。" : "当前模式仅支持相同计分范围的本地玩家。");
    } else if (data.reason === "uncached") {
      status.textContent = data.online ? "尚未分析这位玩家，可联网获取其公开成绩。" :
        "未找到相同计分范围的本地记录，请先分析该玩家。";
    } else if (data.reason) {
      status.textContent = message[data.reason] || message.failed;
    } else {
      const {members} = data;
      if (!group) {
        $("#comparison-info").textContent = (data.demo ? "合成示例 · " : "") +
          `${members[0].name} · ${fmtPp(members[0].total)} pp`;
      }
      renderBars();
      toggle("#compare-details", true);
    }
    if (data.warning) status.textContent += message[data.warning] || message.failed;
    if (group && data.stale && data.count === data.capacity) $("#compare-online").textContent = "更新样本";
    const available = group ? (!data.members || data.count < data.capacity || data.stale) : data.members?.[0]?.source !== "local";
    toggle("#compare-online", data.online && available &&
      (!data.reason || ["insufficient","uncached","network","not_found","no_rank"].includes(data.reason)));
    toggle("#compare-bind", data.reason === "credentials");
  }

  async function run(online) {
    reset();
    const ticket = {online};
    toggle("#compare-stop", online);
    job = ticket;
    const payload = {
      source: source.kind,
      player: String(source.kind === "local" ? source.player : model.user?.id ?? ""),
      mode: source.mode, stamp: model.meta?.generated_at || "", kind: mode,
      target: mode === "player" ? selectedId || field.value.trim() : "", online,
    };
    $("#comparison").setAttribute("aria-busy", "true");
    $("#compare-go").disabled = true;
    status.textContent = online ? "正在连接 osu!…" : "正在查找已分析的玩家…";
    try {
      const key = await api(endpoint, {method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify(payload)});
      ticket.id = key.id;
      while (job === ticket) {
        const state = await api(`${endpoint}/${ticket.id}`);
        if (job !== ticket) return;
        if (state.status !== "running") {
          ticket.online = false;
          showResult(state.result || {reason:"cancelled"});
          return;
        }
        if (state.preview && state.preview.count !== ticket.count) {
          ticket.count = state.preview.count;
          $("#comparison-info").textContent = rangeText(state.preview);
          if (state.preview.members) {
            result = state.preview;
            renderBars();
          }
        }
        const stages = {ranking:"正在查找邻近排名…", profile:"正在读取玩家资料…",
          calculate:`正在计算技能分量 ${state.index} / ${state.count}…`};
        if (stages[state.stage]) status.textContent = stages[state.stage];
        await new Promise(resolve => setTimeout(resolve, online ? 500 : 110));
      }
    } catch {
      if (job === ticket) status.textContent = "对比请求失败，请检查本地服务后重试。";
    } finally {
      release(ticket);
      if (job === ticket) {
        job = null;
        toggle("#compare-stop", false);
        $("#comparison").setAttribute("aria-busy", "false");
        $("#compare-go").disabled = !field.value.trim();
      }
    }
  }

  for (const btn of $("#mix-mode").querySelectorAll("button")) {
    btn.onclick = () => choose(btn.dataset.compare);
  }
  for (const btn of $("#comparison-units").querySelectorAll("button")) {
    btn.onclick = () => { unit = btn.dataset.unit; renderBars(); sampleDetails(); };
  }
  selector.onchange = () => {
    const p = choices.find(p => p.id === selector.value);
    field.value = p?.name || "";
    selectedId = p?.id || "";
    run(false);
  };
  field.oninput = () => { reset(); selectedId = selector.value = ""; };
  $("#compare-form").onsubmit = e => {
    e.preventDefault();
    if (field.value.trim()) run(false);
  };
  $("#compare-online").onclick = () => run(true);
  $("#compare-bind").onclick = () => {
    const profile = model, before = mode;
    openSetupModal(() => { if (profile === model && before === mode) run(true); });
  };
  function close() {
    choose("peers");
    $('[data-compare="peers"]').focus({preventScroll:true});
  }
  $("#comparison-close").onclick = () => collapse(!$("#comparison-body").classList.contains("hidden"));
  $("#compare-stop").onclick = () => run(false);
  window.addEventListener("pagehide", () => {
    if (job?.id) {
      fetch(`${endpoint}/${job.id}`, {method:"DELETE", keepalive:true}).catch(() => {});
      job.id = null;
      job = null;
    }
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted && mode && $("#comparison").getAttribute("aria-busy") === "true") run(false);
  });
  new ResizeObserver(drawTrend).observe(chart);

  function render(data, current, breakdown) {
    reset();
    mode = "";
    model = data;
    source = current;
    unit = "pp";
    choices = [];
    selectedId = field.value = "";
    selector.replaceChildren();
    identity();
    mix(breakdown);
    setupTrend();
    highlight(data.top_plays || []);
    toggle("#comparison", Boolean(breakdown?.shares));
    toggle("#compare-jump", Boolean(breakdown?.shares));
    if (breakdown?.shares) choose("peers");
  }
  return {render, close, comparingPlayer: () => mode === "player"};
}
