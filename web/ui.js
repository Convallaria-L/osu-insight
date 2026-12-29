/* Localize interface strings only. Player names and beatmap titles stay untouched. */
"use strict";
function createInterface({$, esc}) {
  const key = "osu-insight-language";
  const select = $("#ui-language");
  const originals = [];
  let catalog = {}, patterns = [], language = "zh_CN";
  const hasChinese = text => /[\u3400-\u9fff]/.test(text);
  const interpolate = (text, values) => text.replace(/\{(\w+)\}/g, (token, name) => values[name] ?? token);
  const traditional = text => {
    for (const [from, to] of Object.entries(catalog.phrases || {})) text = text.replaceAll(from, to);
    return [...text].map(char => catalog.tw?.[char] ?? char).join("");
  };

  // Both t("Settings") and tagged templates keep substitutions out of lookup keys.
  function t(source, ...values) {
    const raw = Array.isArray(source)
      ? source.reduce((s, part, i) => s + (i ? `{${i-1}}` : "") + part, "")
      : String(source ?? "");
    const prefix = raw.match(/^(\d+\/\d+ · )(.+)$/);
    if (prefix && !values.length) return prefix[1] + t(prefix[2]);
    let text = raw;
    if (language === "zh_TW") text = traditional(raw);
    if (language === "en" && hasChinese(raw)) {
      if (catalog.en?.[raw]) text = catalog.en[raw];
      else {
        for (const [pattern, template] of patterns) {
          const match = raw.match(pattern);
          if (!match) continue;
          text = interpolate(template, {n:match[1], a:match[1], b:match[2], ...match.groups});
          break;
        }
      }
    }
    return values.length ? interpolate(text, values) : text;
  }

  // Run once, before the first API response can insert any user content.
  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode());) {
    const value = node.nodeValue;
    if (!hasChinese(value) || node.parentElement.closest("script,style,option[lang]")) continue;
    originals.push(() => { node.nodeValue = value.replace(value.trim(), () => t(value.trim())); });
  }
  for (const el of document.querySelectorAll("[title],[placeholder],[aria-label]")) {
    for (const attr of ["title", "placeholder", "aria-label"]) {
      const value = el.getAttribute(attr);
      if (value && hasChinese(value)) originals.push(() => el.setAttribute(attr, t(value)));
    }
  }
  function apply(code) {
    select.value = ["system","zh_CN","zh_TW","en"].includes(code) ? code : "zh_CN";
    language = select.value;
    if (language === "system") {
      const locale = (navigator.languages?.[0] || navigator.language || "en").toLowerCase().split("-");
      language = locale[0] !== "zh" ? "en" : locale.includes("hans") ? "zh_CN" :
        locale.some(part => ["hk","mo","hant","tw"].includes(part)) ? "zh_TW" : "zh_CN";
    }
    document.documentElement.lang = language.replace("_", "-");
    originals.forEach(relabel => relabel());
    hideTip();
  }
  function init(data, onChange) {
    catalog = data;
    patterns = (data.patterns || []).map(([pattern, template]) => [new RegExp(pattern), template]);
    let initial;
    try { initial = localStorage.getItem(key); } catch { /* Private browsing. */ }
    apply(initial);
    const update = () => { apply(select.value); onChange(); };
    select.onchange = () => {
      try { localStorage.setItem(key, select.value); } catch { /* This session still works. */ }
      update();
    };
    window.addEventListener("languagechange", () => { if (select.value === "system") update(); });
  }

  function parts(id) {
    const raw = String(id || "NM").trim().toUpperCase();
    if (raw === "DT(NC)") return ["DT", "NC"];
    const codes = raw.split(/[+\s,/|]+/).flatMap(chunk => chunk.match(/SV2|10K|[A-Z0-9]{2}|[A-Z0-9]/g) || []);
    return (codes.length ? codes : ["NM"]).map(k => ({V2:"SV2", RN:"RD"})[k] || k);
  }
  function name(code) {
    const pair = catalog.mods?.[code];
    if (!pair) return code;
    return `${pair[0]} (${code})` + (language === "en" ? "" : " · " + t(pair[1]));
  }
  function modIconsHtml(id, focus = true) {
    const icons = parts(id).map(code => {
      const label = esc(name(code));
      const known = catalog.mods?.[code] && !["NM","10K"].includes(code);
      const graphic = known
        ? `<img class="mod-icon" src="/static/icons/mods/${code}.png" alt="" loading="lazy">`
        : `<span class="mod-fallback">${esc(code)}</span>`;
      return `<span class="mod-symbol" role="img" ${focus ? 'tabindex="0"' : ''}
        aria-label="${label}" data-tip="${label}">${graphic}</span>`;
    });
    return `<span class="mod-icons">${icons.join("")}</span>`;
  }
  function searchText(p) {
    const mods = parts(p.mods).flatMap(code => [code, name(code), ...(catalog.mods?.[code] || [])]);
    return [p.title, p.artist, p.version, p.beatmap_id, p.mods || "NM", p.platform, ...mods].join(" ").toLowerCase();
  }
  function difficultyColor(stops, rating) {
    const i = stops.findIndex(([x]) => x >= rating);
    if (i < 0) return stops[stops.length - 1][1];
    if (i === 0) return stops[0][1];
    const [lo, a] = stops[i - 1], [hi, b] = stops[i];
    const weight = ((rating - lo) * 100 / (hi - lo)).toFixed(2);
    return `color-mix(in srgb, ${a}, ${b} ${weight}%)`;
  }
  function starBadge(value) {
    const sr = Number(value);
    if (value == null || !Number.isFinite(sr)) return "—";
    if (!catalog.stars) return sr.toFixed(2) + "★";
    const bg = sr < 0.1 ? "#aaa" : difficultyColor(catalog.stars.background, sr);
    const fg = sr < 6.5 ? "#000c" : sr < 9 ? "#ffd966" : difficultyColor(catalog.stars.text, sr);
    return `<span class="star-badge" style="background:${bg};color:${fg}">${sr.toFixed(2)}★</span>`;
  }

  const exactPp = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  function scorePpTip(play) {
    const pp = play.pp ?? play.engine_pp;
    const lines = [[t("总 pp"), pp], ["Aim pp", play.pp_aim], ["Speed pp", play.pp_speed],
      ["Reading pp", play.pp_reading], ["Acc pp", play.pp_accuracy]]
      .filter(([, value]) => value != null)
      .map(([label, value]) => label + "   " + exactPp.format(value));
    if (play.pp_fc != null) {
      const diff = play.pp_fc - pp;
      const delta = pp == null || Math.abs(diff) < 0.005 ? "" :
        "  (" + (diff > 0 ? "+" : "") + exactPp.format(diff) + ")";
      lines.push(t("IF FC 总 pp") + "   " + exactPp.format(play.pp_fc) + delta);
    }
    return lines.join("\n");
  }

  function tagHtml(tag) {
    const raw = String(tag || "").trim();
    const entry = catalog.tags?.[raw.toLowerCase()];
    let label = raw, tip = raw;
    if (entry) {
      if (language === "en") tip = raw + "\n" + entry[2];
      else {
        label = t(entry[0]);
        tip = `${label} · ${raw}\n${t(entry[1])}`;
      }
    }
    return `<span class="tag-name" tabindex="0" aria-label="${esc(tip)}" data-tip="${esc(tip)}">${esc(label)}</span>`;
  }

  function tagBars(tags) {
    const max = Math.max(...tags.map(item => Number(item.share) || 0), .001);
    return tags.map(({tag, share}) => {
      const width = Math.max(2, Number(share) / max * 100);
      return `<div class="tag-row">${tagHtml(tag)}
        <span class="tag-track"><span class="tag-fill" style="width:${width.toFixed(1)}%"></span></span>
        <span class="tag-value">${Math.round(share * 100)}%</span></div>`;
    }).join("");
  }

  // A dialog owns its own top layer. Keep the tooltip inside it when necessary.
  const tip = document.createElement("div");
  tip.className = "term-tip";
  tip.setAttribute("aria-hidden", "true");
  let anchor;
  function hideTip() { tip.remove(); anchor = null; }
  function showTip(node) {
    if (!node?.dataset.tip || node === anchor) return;
    anchor = node;
    tip.textContent = node.dataset.tip;
    (node.closest("dialog") || document.body).append(tip);
    positionTip();
  }
  function updatePpTip(cell, play) {
    const text = scorePpTip(play);
    if (cell.dataset.tip === text) return;
    if (text) {
      cell.dataset.tip = text;
      cell.tabIndex = 0;
      cell.setAttribute("aria-description", text);
      if (cell === anchor) {
        tip.textContent = text;
        positionTip();
      }
    } else if (cell.dataset.tip) {
      if (cell === anchor) hideTip();
      delete cell.dataset.tip;
      cell.removeAttribute("tabindex");
      cell.removeAttribute("aria-description");
    }
  }
  function positionTip() {
    if (!anchor) return;
    const box = anchor.getBoundingClientRect();
    if (!anchor.isConnected || box.bottom < 0 || box.top > window.innerHeight || !box.width) {
      hideTip();
      return;
    }
    const {width, height} = tip.getBoundingClientRect();
    const x = box.left + (box.width - width) / 2;
    const above = box.top - height - 8;
    const y = above >= 8 ? above : box.bottom + 8;
    tip.style.left = Math.max(8, Math.min(x, window.innerWidth - width - 8)) + "px";
    tip.style.top = Math.max(8, Math.min(y, window.innerHeight - height - 8)) + "px";
  }
  for (const event of ["pointerover", "focusin", "click"]) {
    document.addEventListener(event, e => {
      const node = e.target.closest?.("[data-tip]");
      if (node) showTip(node);
      else if (event === "click") hideTip();
    });
  }
  for (const event of ["pointerout","focusout"]) {
    document.addEventListener(event, e => {
      if (anchor?.contains(e.target) && !anchor.contains(e.relatedTarget)) hideTip();
    });
  }
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && anchor) { hideTip(); e.preventDefault(); }
  }, true);
  document.addEventListener("scroll", positionTip, true);
  document.addEventListener("close", hideTip, true);
  window.addEventListener("resize", hideTip);
  return {init, t, parts, name, modIconsHtml, searchText, starBadge, tagBars, updatePpTip, hideTip, language: () => language};
}
