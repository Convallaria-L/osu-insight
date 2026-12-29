/* A preview belongs to one running job, never to the saved report. */
"use strict";
function createLiveView({$, esc, fmtInt, fmtPp, ui, remoteImage}) {
  const {t, modIconsHtml, searchText, tagBars} = ui;
  const wrap = $("#live-wrap"), input = $("#live-search"), rows = $("#live-rows");
  let owner, shown, lastList, lastUser, lastOnline, lastLanguage;

  function filter() {
    const terms = input.value.trim().toLowerCase().split(/\s+/);
    let n = 0;
    for (const row of rows.rows) {
      row.hidden = !terms.every(term => row.dataset.search.includes(term));
      if (!row.hidden) n++;
    }
    input.disabled = !rows.rows.length;
    $("#live-count").textContent = input.value ? `${n} / ${rows.rows.length}` : n || "";
    $("#live-empty").classList.toggle("hidden", Boolean(n));
    $("#live-empty").textContent = rows.rows.length ? t("没有符合条件的成绩") : t("正在读取最佳成绩…");
  }
  input.oninput = () => {
    if (owner) owner.liveQuery = input.value;
    filter();
    wrap.scrollTop = 0;
  };
  wrap.onscroll = () => {
    if (owner && wrap.clientHeight) owner.liveScroll = wrap.scrollTop;
  };

  function identity(user, cached, raw, online) {
    $("#live-badge").textContent = raw ? t("lazer 原始记录 · 重算中") : cached ? t("上次结果") : t("实时预览");
    if (lastUser === user && lastOnline === online) return;
    lastUser = user;
    lastOnline = online;
    const avatar = $("#live-avatar"), art = $("#live-cover");
    const profileUrl = online && user.id
      ? `https://osu.ppy.sh/users/${encodeURIComponent(user.id)}` : "";
    if (profileUrl) {
      avatar.href = profileUrl;
      avatar.target = "_blank";
      avatar.rel = "noopener noreferrer";
    } else {
      avatar.removeAttribute("href");
      avatar.removeAttribute("target");
      avatar.removeAttribute("rel");
    }
    avatar.textContent = (user.username || "?").slice(0, 2).toUpperCase();
    art.replaceChildren();
    const guard = () => user === lastUser;
    remoteImage(user.avatar_url, avatar, true, guard);
    remoteImage(user.cover_url, art, true, guard);
    const name = user.username || "—";
    if (profileUrl) {
      $("#live-user").innerHTML =
        `<a href="${esc(profileUrl)}" target="_blank" rel="noopener noreferrer">${esc(name)}</a>`;
    } else {
      $("#live-user").textContent = name;
    }
    const pairs = [];
    if (user.global_rank) pairs.push([t("全球排名"), "#" + fmtInt(user.global_rank)]);
    if (user.country_rank) pairs.push([t("地区排名") + (user.country_code ? " · " + user.country_code : ""), "#" + fmtInt(user.country_rank)]);
    if (user.accuracy != null) pairs.push([t("准确率"), Number(user.accuracy).toFixed(2) + "%"]);
    $("#live-stats").innerHTML = (user.pp != null ? `<b>${fmtPp(user.pp)} <small>pp</small></b>` : "") +
      pairs.map(([label, value]) => `<div><small>${esc(label)}</small>${esc(value)}</div>`).join("");
  }

  function firstVisible() {
    if (!wrap.scrollTop || !wrap.clientHeight) return null;
    const edge = wrap.getBoundingClientRect().top + $("thead", wrap).offsetHeight;
    return [...rows.rows].find(row => !row.hidden && row.getBoundingClientRect().bottom > edge);
  }

  function list(plays) {
    // Component and tag updates have no effect on visible table cells. Avoid
    // replacing focused rows or resetting the scroll position on these updates.
    const signature = JSON.stringify(plays.map(p => [p.position, p.beatmap_id, p.title,
      p.artist, p.version, p.mods, p.acc, p.pp, p.platform]));
    if (signature === lastList) return;
    const focused = rows.contains(document.activeElement) ? document.activeElement : null;
    const anchor = focused?.closest("tr") || (lastList && firstVisible());
    const offset = anchor && anchor.getBoundingClientRect().top;
    const tabIndex = focused && [...anchor.querySelectorAll("a,[tabindex]")].indexOf(focused);
    lastList = signature;
    const top = owner.liveScroll || 0;
    rows.innerHTML = plays.map(p => {
      const label = esc(p.title || "#" + p.beatmap_id);
      const map = Number(p.beatmap_id) > 0
        ? `<a href="https://osu.ppy.sh/b/${Number(p.beatmap_id)}" target="_blank" rel="noreferrer">${label}</a>`
        : label;
      return `<tr data-search="${esc(searchText(p, {includeMods: false}))}" data-id="${esc(p.beatmap_id)}">
        <td>${esc(p.position ?? "—")}</td><td>${map}<small>${esc([p.artist,p.version].filter(Boolean).join(" · "))}</small></td>
        <td>${modIconsHtml(p.mods)}</td><td>${p.acc == null ? "—" : Number(p.acc).toFixed(2)+"%"}</td>
        <td>${fmtPp(p.pp)}</td></tr>`;
    }).join("");
    filter();
    wrap.scrollTop = top;
    if (anchor) {
      const same = [...rows.rows].find(row => !row.hidden && row.dataset.id === anchor.dataset.id);
      if (same) {
        wrap.scrollTop += same.getBoundingClientRect().top - offset;
        if (focused) {
          const targets = same.querySelectorAll("a,[tabindex]");
          (targets[tabIndex] || targets[0] || wrap).focus({preventScroll:true});
        }
      } else if (focused) {
        wrap.focus({preventScroll:true});
      }
    }
  }

  function render(task) {
    const data = task.preview;
    const active = Boolean(data?.user);
    $("#live").classList.toggle("hidden", !active);
    $("#loading").classList.toggle("has-preview", active);
    if (owner !== task || lastLanguage !== ui.language()) {
      owner = task;
      lastLanguage = ui.language();
      shown = lastUser = lastOnline = lastList = null;
      input.value = owner.liveQuery || "";
      input.placeholder = t("搜索谱面、曲师或难度名");
      input.title = t("搜索谱面、曲师或难度名") + " · Ctrl+F";
    }
    if (!active || data === shown) return;
    shown = data;
    identity(data.user, data.cached, data.raw_local, task.key.startsWith("api:"));
    const plays = data.top_plays || [];
    list(plays);
    const skills = data.skills3;
    plays.forEach((play, i) => ui.updatePpTip(rows.rows[i].cells[4], play));
    $("#live-sample").textContent = plays.length ? `${skills?.sample || 0} / ${plays.length}` : "";
    $("#live-skills").innerHTML = skills?.shares
      ? `<div class="live-mix" aria-hidden="true" style="--a:${Number(skills.shares.aim)*100}%;--r:${100-Number(skills.shares.reading)*100}%"></div>` +
        [["aim",t("瞄准")], ["speed",t("速度")], ["reading",t("读图")]].map(([axis,title]) =>
        `<div class="live-axis"><span style="color:var(--${axis})">${title}</span>
          <b>${(100*Number(skills.shares[axis])).toFixed(2)}%</b></div>`).join("")
      : `<p class="muted tiny">${t("算完首批谱面后显示")}</p>`;
    $("#live-sets").textContent = data.tags_total ? `${data.tags_done} / ${data.tags_total}` : "";
    $("#live-tags").innerHTML = data.tag_frequencies?.length
      ? tagBars(data.tag_frequencies)
      : `<p class="muted tiny">${data.tags_total && data.tags_done === data.tags_total
        ? t("暂无谱面标签") : t("正在读取谱面标签…")}</p>`;
  }
  function leave(task) {
    if (owner !== task) return;
    task.liveAnchor = firstVisible()?.dataset.id;
    task.liveFocus = input === document.activeElement;
    owner = lastUser = shown = lastList = null;
    rows.replaceChildren();
    input.value = "";
  }
  return {render, leave};
}
