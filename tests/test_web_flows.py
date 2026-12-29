"""Browser regressions. Run with the optional 'webtest' extra and Edge or Chromium."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from copy import deepcopy
from types import SimpleNamespace

import pytest
import uvicorn

from app import config, jobs, services
from app import setup as setup_state
from app.analysis.pipeline import analyze
from app.demo import load_demo_bundle
from app.main import app

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except playwright.Error as exc:
            if "Executable doesn't exist" not in str(exc):
                raise
            try:
                browser = pw.chromium.launch(headless=True, channel="msedge")
            except playwright.Error as edge:
                if "not found" not in str(edge) and "doesn't exist" not in str(edge):
                    raise
                pytest.skip("Install Playwright Chromium or Microsoft Edge")
        yield browser
        browser.close()


@pytest.fixture
def site(tmp_path, monkeypatch, browser):
    """Actual loopback server. No account, real score files or remote API calls."""
    monkeypatch.setattr(config.settings, "osu_client_id", "")
    monkeypatch.setattr(config.settings, "osu_client_secret", "")
    monkeypatch.setattr(config.settings, "onboarded", False)
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "preferences.json")
    for name in (
        "LOCAL_PLAYERS_DIR",
        "LOCAL_INDEX",
        "LOCAL_ANALYSIS",
        "LOCAL_OFFICIAL",
        "LOCAL_ALL",
        "LOCAL_PLAYER",
        "RECONCILE_DIR",
    ):
        monkeypatch.setattr(services, name, tmp_path / getattr(services, name).name)
    paths = {
        "lazer": {"path": str(tmp_path / "client.realm"), "available": False},
        "stable": {"path": str(tmp_path), "available": False},
    }
    monkeypatch.setattr(setup_state, "local_paths", lambda: paths)
    monkeypatch.setattr(services, "bridge_available", lambda: True)
    payload = analyze(load_demo_bundle(), engine_version="demo", algorithm_epoch="test", demo=True)
    submitted = []
    waiting = threading.Event()
    next_page = threading.Event()
    real_analysis = jobs.analyze_process

    async def verify(client_id, client_secret):
        return (client_id == "123" and client_secret == "test-secret", "invalid")

    async def analyze_player(db, settings, job_id, username, demo):
        submitted.append(username)
        if demo:
            return await real_analysis(db, settings, job_id, username, demo)
        if username == "Pending":
            db.update_job(job_id, status="running", progress=0.25, message="计算官方 pp 分量 20/220")
            header = {"username": username, "id": 42}
            pending = [
                {"title": f"Pending {i}", "beatmap_id": i, "mods": "HD", "acc": 96.5}
                for i in range(1, 30)
            ]
            db.publish_preview(job_id, {"user": header, "top_plays": pending, "raw_local": True})
            while not (waiting.is_set() or next_page.is_set()):
                await asyncio.sleep(0.02)
            ordered = [
                dict(p, pp=100 - i, position=i)
                for i, p in enumerate(pending[-4:] + pending[:-4], 1)
            ]
            db.publish_preview(job_id, {"user": header, "top_plays": ordered})
            while not waiting.is_set():
                await asyncio.sleep(0.02)
        if username == "Alice":
            db.update_job(job_id, status="running", progress=0.25, message="Alice")
            header = {**payload["user"], "username": username, "id": 42}
            db.publish_preview(job_id, {"user": header, "top_plays": payload["top_plays"][:4]})
            while not (waiting.is_set() or next_page.is_set()):
                await asyncio.sleep(0.02)
            db.publish_preview(job_id, {
                "user": header,
                "top_plays": payload["top_plays"],
                "skills3": payload["skills3"],
                "tag_frequencies": payload["tag_frequencies"],
                "tags_done": 6, "tags_total": 8,
            })
            while not waiting.is_set():
                await asyncio.sleep(0.02)
        data = deepcopy(payload)
        data["user"].update(username=username, id=42)
        data["meta"]["demo"] = False
        db.upsert_user(data["user"])
        db.save_analysis(42, "profile", "test", data)
        db.update_job(job_id, status="done", user_id=42, progress=1)

    def fake_import(db, job_id, player_id, mode):
        submitted.append(("local", player_id))
        players = [{"id": 1, "username": "One"}, {"id": 2, "username": "Two"}]
        for player in players:
            base = services.LOCAL_PLAYERS_DIR / str(player["id"])
            base.mkdir(exist_ok=True, parents=True)
            for mode in ("all", "official"):
                data = deepcopy(payload)
                data["user"].update(**player)
                data["meta"].update(local=True, demo=False, player=player, mode=mode)
                (base / f"{mode}.json").write_text(json.dumps(data), encoding="utf8")
        services.LOCAL_INDEX.write_text(json.dumps(players), encoding="utf8")
        db.update_job(job_id, status="done", progress=1)

    monkeypatch.setattr(setup_state, "verify_credentials", verify)
    monkeypatch.setattr(jobs, "analyze_process", analyze_player)
    monkeypatch.setattr(jobs, "run_local_import", fake_import)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        page = browser.new_page(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
        errors = []
        page.route("https://**", lambda route: route.abort())
        page.on("pageerror", lambda error: errors.append(error))
        page.set_default_timeout(6000)
        try:
            assert server.started
            page.goto(base)
            page.wait_for_selector("#setup-link")
            yield SimpleNamespace(
                page=page, base=base, submitted=submitted, finish=waiting, paths=paths,
                next_page=next_page,
            )
            assert not errors
        finally:
            waiting.set()
            page.close()
            server.should_exit = True
            thread.join(timeout=5)


def test_web_background_and_setup_continuation(site):
    page = site.page
    assert not page.locator("dialog[open]").count()
    page.fill("#user-input", "@")
    page.press("#user-input", "Enter")
    assert page.is_visible("#home") and not site.submitted
    page.fill("#user-input", "https://osu.ppy.sh/users/Alice/osu")
    page.press("#user-input", "Enter")
    page.click("#setup-link")
    page.fill("#setup-client-id", "123")
    page.fill("#setup-client-secret", "test-secret")
    page.press("#setup-client-secret", "Enter")
    page.wait_for_selector("#loading:visible")
    page.click("#background")
    assert page.input_value("#user-input").endswith("/Alice/osu")
    page.click("#analyze-btn")
    page.wait_for_selector("#loading:visible")
    page.click("#close-view")
    page.click("#demo-btn")
    page.wait_for_selector("#dashboard:visible")
    site.finish.set()
    page.click("#close-view")
    page.wait_for_selector('#activity button:has-text("查看结果")')
    assert page.is_visible("#home")
    assert site.submitted == ["Alice", "demo_player"]
    page.click('#activity button:has-text("查看结果")')
    assert page.inner_text("#player-name") == "Alice"
    assert page.input_value("#setup-client-secret") == ""
    assert page.get_attribute("#player-avatar", "href") == "https://osu.ppy.sh/users/42"
    assert page.locator("#player-name a").get_attribute("href") == "https://osu.ppy.sh/users/42"


def test_web_filter_sort_history_and_narrow_layout(site):
    page = site.page
    page.goto(site.base + "/?user=demo_player")
    page.wait_for_selector("#dashboard:visible")
    page.click("#mod-filter-btn")
    page.click('label:has(input[value="stable"])')
    row = page.locator('.mod-row[data-mod="HD"]')
    row.locator("label.out").click()
    row.locator("label.in").click()
    assert not row.locator("input[data-kind=out]").is_checked()
    page.click("#mod-apply")
    page.wait_for_selector("#mod-result-card:visible")
    assert page.locator("#mod-result-metrics .v").nth(2).inner_text() == "14"
    assert page.locator("#mod-result-card thead th").nth(4).inner_text() == "评分"
    assert page.locator("#mod-result-table .star-badge").first.is_visible()
    assert page.locator("#mod-result-table .grade-icon").first.is_visible()
    page.click("#mod-filter-btn")
    page.click("#mod-clear")
    page.keyboard.press("Escape")
    assert page.is_visible("#dashboard")
    page.click("#mod-filter-btn")
    assert row.locator("input[data-kind=in]").is_checked()
    assert page.locator('[value="stable"]').is_checked()
    page.click("#mod-cancel")
    page.keyboard.press("Control+f")
    page.fill("#map-search", "QUAVER Crescendo")
    assert page.inner_text("#map-count") == "4 / 32"
    page.click('[data-sort="pp"] button')
    assert page.locator('[data-sort="pp"]').get_attribute("aria-sort") == "ascending"
    assert page.locator("#top-table tr:visible").first.locator("td").first.inner_text() != "1"
    page.click("#close-view")
    page.go_back()
    page.wait_for_selector("#dashboard:visible")
    assert page.input_value("#map-search") == "QUAVER Crescendo"
    assert page.is_visible("#mod-result-card")
    page.go_forward()
    page.wait_for_selector("#home:visible")
    page.set_viewport_size({"width": 320, "height": 640})
    page.click('[data-key="previous"]')
    page.click("#top-jump")
    page.wait_for_selector('#top-plays .column-toggle[aria-expanded="false"]')
    assert page.locator("body").evaluate("el => el.scrollWidth") == 320
    assert page.locator("#top-plays .table-wrap").evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.is_visible('th[data-sort="pp"]')


def test_web_first_import_and_cached_return(site):
    page = site.page
    assert page.is_enabled("#local-btn")
    page.click("#local-btn")
    page.wait_for_selector("#error:visible")
    assert "client.realm" in page.inner_text("#error-msg")
    assert not site.submitted
    site.paths["lazer"]["available"] = True
    page.click("#error-retry")
    page.wait_for_selector("#local-banner:visible")
    assert site.submitted == [("local", None)]
    assert page.inner_text("#player-name") == "One"
    page.click("#mod-filter-btn")
    page.click("#mod-apply")
    page.wait_for_selector("#mod-result-card:visible")
    page.click('[data-mode="all"]')
    page.wait_for_selector('[data-mode="all"][aria-pressed="true"]')
    assert not page.is_visible("#mod-result-card")
    page.select_option("#local-player", value="2")
    page.wait_for_selector('#player-name:has-text("Two")')
    page.click("#close-view")
    page.click("#local-btn")
    page.wait_for_selector("#local-banner:visible")
    assert page.inner_text("#player-name") == "Two"
    assert site.submitted == [("local", None)]
    page.click("#player-refresh")
    page.wait_for_selector("#local-banner:visible")
    assert site.submitted[-1] == ("local", 2)
    page.select_option("#local-player", value="scan")
    page.wait_for_selector("#local-banner:visible")
    assert site.submitted[-1] == ("local", None)
    assert page.inner_text("#player-name") == "Two"


def test_web_poll_retry_reuses_job(site):
    page = site.page
    page.route(
        "**/api/v1/jobs/*", lambda route: route.fulfill(status=503, json={"detail": "offline"})
    )
    page.click("#demo-btn")
    page.wait_for_selector("#error:visible")
    assert "重新连接" in page.inner_text("#error-msg")
    page.unroute("**/api/v1/jobs/*")
    page.click("#error-retry")
    page.wait_for_selector("#dashboard:visible")
    assert site.submitted == ["demo_player"]


def test_web_setup_folds_credentials_and_handles_retry(site):
    page = site.page
    page.click("#local-btn")
    page.wait_for_selector("#error:visible")
    page.click("#error-setup")
    assert not page.is_visible("#setup-form")
    page.click("#api-toggle")
    page.fill("#setup-client-id", "123")
    page.fill("#setup-client-secret", "wrong")
    page.click("#setup-test")
    page.wait_for_selector("#setup-api-msg.setup-err")
    page.click("#api-toggle")
    assert not page.input_value("#setup-client-secret")
    page.keyboard.press("Escape")
    assert page.is_visible("#error")
    page.click("#error-home")
    assert not site.submitted


def test_web_filters_keep_rows_and_local_error_keeps_log(site):
    page = site.page
    page.click("#demo-btn")
    page.wait_for_selector("#dashboard:visible")
    page.keyboard.press("Control+f")
    original = page.locator("#top-table tr").first.element_handle()
    page.fill("#map-search", "missing-map-123456")
    assert page.is_visible("#map-empty")
    assert original.evaluate("el => el.isConnected")
    page.press("#map-search", "Escape")
    assert original.is_visible()
    page.click("#close-view")
    site.paths["lazer"]["available"] = True
    page.route(
        "**/api/v1/jobs/*",
        lambda route: route.fulfill(
            json={"status": "failed", "error": "test log " * 200, "message": "请关闭游戏并重试"}
        ),
    )
    page.click("#local-btn")
    page.wait_for_selector("#error:visible")
    assert page.inner_text("#error-msg") == "请关闭游戏并重试"
    assert not page.is_visible("#error-details pre")
    page.click("#error-details summary")
    assert page.locator("#error-details pre").text_content() == "test log " * 200


def test_web_peer_distribution_named_player_and_mobile_layout(site):
    page = site.page
    page.click("#demo-btn")
    page.wait_for_selector(".distribution")
    assert page.locator(".distribution").count() == 3
    assert page.eval_on_selector(
        ".comparison-line.aim strong", "el => getComputedStyle(el).color"
    ) == "rgb(255, 107, 107)"
    assert page.get_attribute('[data-compare="peers"]', "aria-pressed") == "true"
    assert page.get_attribute('[data-unit="pp"]', "aria-pressed") == "true"
    assert "100/100" in page.inner_text("#comparison-info")
    assert not page.is_visible("#compare-online")
    skills = page.inner_text("#mix-display")
    page.locator(".distribution").first.focus()
    page.keyboard.press("ArrowRight")
    assert "人" in page.inner_text(".comparison-line.aim .graph-tip")
    page.click('[data-unit="shares"]')
    assert page.inner_text(".comparison-line.aim strong") == "61.90%"
    for width in (1280, 768, 540, 390, 320):
        page.set_viewport_size({"width":width,"height":800})
        assert page.evaluate("document.body.scrollWidth") == width
        page.click('[data-unit="pp"]')
        page.click('[data-unit="shares"]')
        assert page.evaluate("""() => {
          const line = document.querySelector('.comparison-line.aim');
          const cell = line.querySelector('strong').getBoundingClientRect();
          const label = document.querySelector('.comparison-line.legend span:nth-child(3)').getBoundingClientRect();
          const axis = line.querySelector('b').getBoundingClientRect();
          const modes = document.querySelector('#mix-mode');
          return Math.abs(cell.right-label.right)<2 && Math.abs(cell.y-axis.y)<4 &&
            modes.clientHeight < 48 && modes.scrollWidth <= modes.clientWidth;
        }""")
    page.click("#compare-details summary")
    page.wait_for_selector("#compare-details button:has-text('Sample_100')")
    page.click("#compare-details button:has-text('Sample_100')")
    page.wait_for_selector("#comparison-info:has-text('Sample_100')")
    assert page.input_value("#compare-choices") == "100"
    page.wait_for_selector("#compare-choices option[value='1']", state="attached")
    page.select_option("#compare-choices", "1")
    page.wait_for_selector(".comparison-bars")
    assert "Sora" in page.inner_text("#comparison-info")
    assert page.inner_text("#mix-display") == skills
    assert not page.is_visible("#compare-name")
    page.click("#comparison-close")
    assert not page.is_visible("#comparison-body")
    page.click('[data-compare="peers"]')
    page.wait_for_selector(".distribution")
    page.click('[data-period="30"]')
    assert page.get_attribute('[data-period="30"]', "aria-pressed") == "true"
    page.fill("#map-search", "no match")
    page.click('th[data-sort="pp"]')
    pick = page.locator(".highlight").first
    title = pick.locator(".track-name b").inner_text()
    pick.click()
    assert page.input_value("#map-search") == ""
    assert page.inner_text("#top-table tr.highlighted .map-title") == title


def test_web_cached_named_compare_and_wrong_target(site):
    page = site.page
    page.click("#demo-btn")
    page.wait_for_selector(".distribution")
    data = analyze(load_demo_bundle(), engine_version="test", algorithm_epoch="test", demo=True)
    data["meta"].update(demo=False, source="api")
    data["skills3"].pop("proxy", None)
    data["top_plays"] = []
    for uid,name in [(33,"User1"),(34,"User2")]:
        data["user"].update(username=name,id=uid,avatar_url=None,cover_url=None,global_rank=uid)
        data["career"]["global_rank"] = uid
        app.state.db.upsert_user(data["user"])
        app.state.db.save_analysis(uid, "profile", "test", data)
    app.state.client.update_credentials("123", "test-secret")
    page.reload()
    page.wait_for_selector(".distribution")
    page.goto(site.base + "/#/player?user=User1")
    page.wait_for_selector("#player-name:has-text('User1')")
    page.wait_for_selector("#compare-online:visible")
    assert "1/100" in page.inner_text("#comparison-info")
    app.state.client.update_credentials("", "")
    page.click('[data-compare="player"]')
    page.fill("#compare-name","@User1")
    page.press("#compare-name","Enter")
    page.wait_for_selector("#compare-status:has-text('当前玩家')")
    assert not page.is_visible("#compare-online")
    page.fill("#compare-name","https://osu.ppy.sh/users/34/osu")
    page.click("#compare-go")
    page.wait_for_selector(".comparison-bars")
    assert "User2" in page.inner_text("#comparison-info")
    page.fill("#compare-name","NotSaved")
    assert not page.locator(".comparison-bars").count()
    page.press("#compare-name","Enter")
    page.wait_for_selector("#compare-online:visible")
    page.click("#compare-online")
    page.wait_for_selector("#compare-bind:visible")
    page.click("#compare-bind")
    assert page.is_visible("#setup-modal")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.wait_for_selector('[data-compare="peers"][aria-pressed="true"]')
    assert page.inner_text("#player-name") == "User1"


def test_web_progressive_profile_preserves_search_and_drafts(site):
    page = site.page
    reads = []
    page.on("request", lambda r: reads.append(r.url) if "/jobs/" in r.url else None)
    page.fill("#user-input", "Alice")
    page.press("#user-input", "Enter")
    page.click("#setup-link")
    page.fill("#setup-client-id", "123")
    page.fill("#setup-client-secret", "test-secret")
    page.press("#setup-client-secret", "Enter")
    page.wait_for_selector("#live-rows tr:nth-child(4)")
    assert page.inner_text("#live-user") == "Alice"
    assert page.get_attribute("#live-avatar", "href") == "https://osu.ppy.sh/users/42"
    assert page.locator("#live-user a").get_attribute("href") == "https://osu.ppy.sh/users/42"
    assert "IF FC" in page.locator("#live-rows tr td:last-child").first.get_attribute("data-tip")
    page.keyboard.press("Control+f")
    assert page.locator("#live-search").evaluate("el => el === document.activeElement")
    page.fill("#live-search", "quaver")
    assert page.locator("#live-rows tr:visible").count() > 0
    page.click("#background")
    assert not page.is_visible("#live")
    page.click("#activity button")
    assert page.input_value("#live-search") == "quaver"
    page.click("#setup-btn")
    page.click("#api-toggle")
    page.fill("#setup-client-id", "009")
    page.select_option("#ui-language", "en")
    assert page.input_value("#setup-client-id") == "009"
    assert page.inner_text("#setup-title") == "Settings"
    page.click("#setup-close")
    site.next_page.set()
    page.wait_for_selector("#live .tag-name")
    assert len(page.query_selector_all(".live-axis")) == 3
    assert page.input_value("#live-search") == "quaver"
    assert any("since=1" in u for u in reads)
    for width in (1250, 900, 760, 390, 320):
        page.set_viewport_size({"width": width, "height": 700})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert page.evaluate("document.querySelector('#live-wrap').scrollWidth <= document.querySelector('#live-wrap').clientWidth + 1")
    page.set_viewport_size({"width": 1250, "height": 800})
    page.focus("#live-search")
    site.finish.set()
    page.wait_for_selector("#dashboard:visible")
    assert page.input_value("#map-search") == "quaver"
    assert page.locator("#map-search").evaluate("el => el === document.activeElement")
    assert all("quaver" in text for text in page.locator("#top-table tr:visible").all_inner_texts())
    assert site.submitted == ["Alice"]


def test_web_term_tooltips_language_and_preserved_comparison(site):
    page = site.page
    page.click("#demo-btn")
    page.wait_for_selector(".distribution")
    icon = page.locator("#mods-bars .mod-icon").first
    icon.hover()
    page.wait_for_selector(".term-tip")
    assert "(" in page.inner_text(".term-tip")
    assert not icon.evaluate("img => img.closest('.bar-label').innerText.trim()")
    tag = page.locator("#tag-bars .tag-name").first
    tag.focus()
    assert "/" in page.inner_text(".term-tip")
    cn = tag.inner_text()
    assert "/" in cn  # raw related-tag text is shown in every language
    assert page.inner_text("#tags-card h2") == "Top 200 成绩玩家标签统计"
    page.click("#mod-filter-btn")
    page.locator("#mod-options .mod-icon").first.hover()
    page.wait_for_selector("#mod-modal .term-tip")
    assert not page.locator(".mod-abbr").count()
    page.locator("#mod-modal .mod-pick.in").first.click()
    page.click("#mod-apply")
    page.wait_for_selector("#mod-result-card:visible")
    page.click('[data-unit="shares"]')
    page.fill("#map-search", "HD")
    assert page.locator("#top-table tr:visible").count() == 0
    page.fill("#map-search", "quaver")
    assert 0 < page.locator("#top-table tr:visible").count() < page.locator("#top-table tr").count()
    page.click("#setup-btn")
    page.select_option("#ui-language", "en")
    page.click("#setup-close")
    assert page.is_visible("#mod-result-card")
    assert page.input_value("#map-search") == "quaver"
    assert page.get_attribute('[data-unit="shares"]', "aria-pressed") == "true"
    assert "/" in tag.inner_text()
    tag.focus()
    assert "\n" in page.inner_text(".term-tip")
    assert page.get_attribute("html", "lang") == "en"
    assert not page.locator("#dashboard").evaluate(
        r"el => /[\u3400-\u9fff]/.test(el.innerText)"
    )
    page.reload()
    page.wait_for_selector(".distribution")
    assert page.get_attribute("html", "lang") == "en"
    page.click("#setup-btn")
    page.select_option("#ui-language", "zh_TW")
    assert page.inner_text("#setup-title") == "設定"
    page.select_option("#ui-language", "zh_CN")
    page.click("#setup-close")
    assert tag.inner_text() == cn


def test_live_reordering_keeps_the_focused_map_and_unrated_plays(site):
    page = site.page
    page.fill("#user-input", "Pending")
    page.press("#user-input", "Enter")
    page.click("#setup-link")
    page.fill("#setup-client-id", "123")
    page.fill("#setup-client-secret", "test-secret")
    page.press("#setup-client-secret", "Enter")
    row = page.locator('#live-rows tr[data-id="13"]')
    assert row.locator("td").first.inner_text() == "—"
    assert row.locator("td").last.inner_text() == "—"
    row.locator("a").focus()
    top = row.evaluate("el => el.getBoundingClientRect().top")
    site.next_page.set()
    page.wait_for_function("""() => document.querySelector('#live-rows tr[data-id="13"] td').textContent === '17'""")
    assert row.locator("a").evaluate("el => el === document.activeElement")
    assert abs(top - row.evaluate("el => el.getBoundingClientRect().top")) < 2
    assert row.locator("td").last.inner_text() == "83"
    site.finish.set()
    page.wait_for_selector("#dashboard:visible")


def test_web_score_table_full_compact_and_language_change(site):
    page = site.page
    page.click("#demo-btn")
    page.wait_for_selector("#top-table tr")
    assert page.get_attribute("#player-avatar", "href") is None
    assert page.locator(".highlight .track-sr .star-badge").first.is_visible()
    assert page.locator(".highlight .track-sr .grade-icon").first.is_visible()
    table = page.locator("#top-plays")
    table.scroll_into_view_if_needed()
    toggle = table.locator(".column-toggle")
    first = table.locator("#top-table tr").first
    for width, language in ((1333, "zh_CN"), (1280, "en"), (1280, "zh_TW")):
        page.set_viewport_size({"width": width, "height": 820})
        page.click("#setup-btn")
        page.select_option("#ui-language", language)
        page.click("#setup-close")
        page.wait_for_selector('#top-plays .column-toggle[aria-expanded="true"]')
        assert table.locator("thead th:visible").count() == 16
        assert table.locator(".table-wrap").evaluate("e => e.scrollWidth <= e.clientWidth")
        assert "—" not in first.inner_text()
        first.locator(".pp-cell").click()
        assert not page.is_visible(".term-tip")
    page.set_viewport_size({"width": 1024, "height": 780})
    page.wait_for_selector('#top-plays .column-toggle[aria-expanded="false"]')
    assert table.locator('[data-sort="pp_fc"]').is_visible()
    assert not table.locator('[data-sort="pp_accuracy"]').is_visible()
    page.set_viewport_size({"width": 390, "height": 750})
    page.wait_for_selector('[data-sort="pp_fc"]', state="hidden")
    facts = first.locator(".score-facts")
    assert facts.is_visible() and "%" in facts.inner_text()
    assert "★" in facts.locator(".star-badge").inner_text()
    assert facts.locator(".mod-icon").first.is_visible()
    facts.locator(".mod-icon").first.click()
    assert "(HD)" in page.inner_text(".term-tip")
    first.locator(".pp-cell").click()
    assert not page.is_visible(".term-tip")
    toggle.click()
    assert not facts.is_visible()
    assert first.locator("td:nth-child(6) .mod-icon").first.is_visible()
    table.locator('[data-sort="pp_reading"] button').click()
    toggle.click()
    assert table.locator('[data-sort="pp_reading"][aria-sort="descending"]').is_visible()
    assert table.locator(".table-wrap").evaluate("e => e.scrollWidth <= e.clientWidth")


def test_web_top200_component_cells_have_no_tooltip(site):
    page = site.page
    page.click("#demo-btn")
    page.wait_for_selector("#top-table tr")
    plays = page.locator("#top-table .pp-cell")
    for width, height in ((1350, 900), (390, 815), (568, 315), (320, 640)):
        page.set_viewport_size({"width": width, "height": height})
        target = plays.nth(2)
        target.evaluate("el => el.scrollIntoView({block:'center'})")
        target.hover()
        page.wait_for_timeout(100)
        assert not page.is_visible(".term-tip")
        target.click()
        assert not page.is_visible(".term-tip")

