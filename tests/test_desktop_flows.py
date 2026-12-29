"""Real Qt interactions using the bundled demo and deterministic job responses."""

from __future__ import annotations

import os
import time
from copy import deepcopy

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QPushButton

from app import config
from app.analysis import mod_filter
from app.analysis.pipeline import analyze
from app.demo import load_demo_bundle
from desktop import i18n, theme
from desktop.app import create_application
from desktop.main_window import MainWindow
from desktop.mod_dialog import ModFilterDialog
from desktop.navigation import player_name
from desktop.setup_dialog import SetupDialog


@pytest.fixture(scope="module")
def qt():
    return create_application(["interaction-tests"])


@pytest.fixture(scope="module")
def analysis():
    return analyze(load_demo_bundle(), engine_version="demo", algorithm_epoch="test", demo=True)


class FakeApi:
    def __init__(self, payload):
        self.settings = config.Settings(_env_file=None)
        self.api_configured = False
        self.payload = payload
        self.submitted = []
        self.jobs = {}
        self.players = []
        self.local_error = False
        self.fresh = False
        self.problem = None

    def meta(self):
        return {"api_configured": self.api_configured, "demo_available": True}

    def setup_status(self):
        return {
            "api_configured": self.api_configured,
            "version": "test",
            "settings_file": "settings.json",
            "lazer": {"path": "/client.realm", "available": True},
            "stable": {"path": "/stable", "available": False},
            "engine_ready": True,
        }

    def bind_api(self, client_id, secret):
        if client_id != "123" or secret != "test-secret":
            raise ValueError("invalid credentials")
        self.api_configured = True
        return {"ok": True}

    def local_players(self):
        return self.players

    def local_plan(self, mode, player):
        return {"fresh": self.fresh, "cached": self.fresh, "problem": self.problem}

    def local_payload(self, mode, player):
        if self.local_error:
            raise ValueError("missing results")
        profile = next(p for p in self.players if str(p["id"]) == player)
        result = deepcopy(self.payload)
        result["meta"].update(local=True, demo=False, mode=mode, player=profile)
        result["user"].update(profile)
        return result

    def start_local_import(self, player, mode):
        return self.submit(("local", player))

    def start_analysis(self, name, *, demo, refresh):
        return self.submit((name, demo))

    def submit(self, key):
        self.submitted.append(key)
        job_id = str(len(self.submitted))
        self.jobs[job_id] = {"status": "running", "progress": 0.3, "message": "准备中"}
        return {"job_id": job_id}

    def job(self, job_id):
        return self.jobs[job_id]

    def player_payload(self, name):
        data = deepcopy(self.payload)
        data["user"]["username"] = name
        return data

    def player_mod_filter(self, name, include, exclude, platform):
        return mod_filter.compute(
            self.payload["score_index"],
            include.split(","),
            exclude.split(","),
            platform=platform,
        )


@pytest.fixture
def window(qt, analysis, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    i18n.set_language("zh_CN")
    theme.set_theme("dark")
    qt.setStyleSheet(theme.qss())
    win = MainWindow(FakeApi(analysis))
    win.resize(1040, 675)
    win.show()
    win.activateWindow()
    qt.processEvents()
    yield win
    win.close()
    win.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt.processEvents()
    i18n.set_language("zh_CN")
    theme.set_theme("dark")
    qt.setStyleSheet(theme.qss())


def wait_until(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert condition()


def submit(win, user):
    win.user_input.setText(user)
    QTest.keyClick(win.user_input, Qt.Key.Key_Return)


def test_api_search_reads_cache_and_refresh_records_new_analysis(window):
    win = window
    win.api.api_configured = True
    calls = []

    def start(name, *, demo, refresh):
        calls.append((name, refresh))
        if not refresh:
            return {"job_id": None, "status": "cached", "user_id": "Alice"}
        return win.api.submit((name, demo))

    win.api.start_analysis = start
    win._analyze_api("Alice")
    assert calls == [("Alice", False)]
    assert win.stack.currentWidget() is win.dashboard_page
    assert win.current_user == "Alice"
    win._refresh_current()
    assert calls == [("Alice", False), ("Alice", True)]
    assert win.stack.currentWidget() is win.loading_page


def show_demo(win):
    win.demo_button.click()
    win.api.jobs["1"] = {"status": "done"}
    win._poll_job()
    QTest.qWait(30)
    assert win.stack.currentWidget() is win.dashboard_page


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" @Player Name ", "Player Name"),
        ("12345", "12345"),
        ("https://osu.ppy.sh/users/12345/osu?x=1#top", "12345"),
        ("osu.ppy.sh/u/Some%20Player", "Some Player"),
        ("@", ""),
        (" ", ""),
        ("https://example.org/u/3", ""),
        ("../bad", ""),
    ],
)
def test_player_input(raw, expected):
    assert player_name(raw) == expected


def test_home_validation_and_setup_continuation(window, qt):
    win = window
    assert qt.activeModalWidget() is None
    submit(win, "  @ ")
    assert win.stack.currentWidget() is win.home_page
    assert win.user_input.hasFocus()
    assert not win.api.submitted
    submit(win, "@Alice")
    assert win.setup_link.isVisible()
    assert win.user_input.text() == "@Alice"

    # Exercise the same continuation as clicking the link without blocking on
    # the real network. The fake provider validates the values on a worker.
    def fill():
        dlg = qt.activeModalWidget()
        dlg.client_id.setText("123")
        dlg.client_secret.setText("test-secret")
        dlg.save_button.click()
        QTimer.singleShot(2000, dlg, dlg.reject)

    QTimer.singleShot(20, fill)
    win.setup_link.click()
    assert win.api.submitted == [("Alice", False)]
    assert win.stack.currentWidget() is win.loading_page
    assert win.close_button.isVisible()


def test_setup_invalid_credentials_keep_dialog_available(window):
    dlg = SetupDialog(window, window.api)
    dlg.show()
    dlg.client_id.setText("bad")
    dlg.client_secret.setText("secret")
    dlg.save_button.click()
    assert not dlg._busy and "数字" in dlg.message.text()
    dlg.client_id.setText("123")
    dlg.save_button.click()
    assert not dlg.save_button.isEnabled()
    wait_until(lambda: not dlg._busy)
    assert dlg.isVisible() and "invalid credentials" in dlg.message.text()
    dlg.reject()
    assert not dlg.client_secret.text()


def test_background_completion_does_not_steal_focus_or_duplicate_work(window):
    win = window
    win.api.api_configured = True
    submit(win, "First")
    win.close_button.click()
    submit(win, "@first")
    assert len(win.api.submitted) == 1
    win.close_button.click()
    submit(win, "Second")
    win.api.jobs["1"] = {"status": "done"}
    win._poll_job()
    assert win.stack.currentWidget() is win.loading_page
    assert "Second" in win.loading_title.text()
    win._set_language("en")
    assert win.progress.value() == 30
    win.api.jobs["2"] = {"status": "done"}
    win._poll_job()
    assert win.current_user == "Second"
    win.close_button.click()
    assert win.user_input.text() == "Second"
    win.activity_buttons["api:first"].click()
    assert win.current_user == "First"
    assert len(win.api.submitted) == 2


def test_poll_reconnect_and_retry_are_different_actions(window, monkeypatch):
    win = window
    win.demo_button.click()
    with monkeypatch.context() as patch:

        def fail(_):
            raise OSError("temporary")

        patch.setattr(win.api, "job", fail)
        for _ in range(3):
            win._poll_job()
    assert win.stack.currentWidget() is win.error_page
    win.retry_button.click()
    assert len(win.api.submitted) == 1
    win.api.jobs["1"] = {"status": "failed", "error": "analysis stopped"}
    win._poll_job()
    assert win.error_label.text() == "analysis stopped"
    win.retry_button.click()
    assert len(win.api.submitted) == 2
    win.close_button.click()
    win.api.jobs["2"] = {"status": "done"}
    win._poll_job()
    assert win.stack.currentWidget() is win.home_page
    win.activity_buttons["demo"].click()
    assert win.current_user == "demo_player"


def test_pointer_sort_search_rank_and_keyboard_round_trip(window):
    win = window
    show_demo(win)
    assert win.isActiveWindow()
    # The filter action belongs to the Top 200 card, and the table search only
    # covers map/artist/difficulty metadata (not mods).
    assert win.map_search.placeholderText() == "搜索谱面、曲师或难度名"
    assert not win.nav.isAncestorOf(win.filter_button)
    assert win.filter_button.isVisible()
    win.map_search.setText("HD")
    assert win.map_count.text() == "0 / 32"
    win.map_search.clear()
    QTest.keyClick(win, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    QTest.qWait(30)
    assert win.map_search.hasFocus()
    header = win.top_table.horizontalHeader()
    x = header.sectionViewportPosition(7) + header.sectionSize(7) // 2
    point = header.viewport().rect().center()
    point.setX(x)
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert win._sort_dir == 1
    plays = win._sorted_top_plays()
    assert plays[0]["pp"] < plays[-1]["pp"]
    assert win.top_table.item(0, 0).text() == str(plays[0]["position"])
    win.map_search.setFocus()
    win.map_search.setText("no such beatmap")
    assert win.map_empty.isVisible()
    QTest.keyClick(win.map_search, Qt.Key.Key_Escape)
    assert not win.map_search.text()
    win.map_search.setText("QUAver Crescendo")
    assert win.map_count.text() == "4 / 32"
    win.columns_button.click()
    assert not win.top_table.isColumnHidden(11)
    QTest.keyClick(win, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    assert win.stack.currentWidget() is win.home_page
    win.activity_buttons["previous"].click()
    QTest.qWait(40)
    assert win.map_search.text() == "QUAver Crescendo"
    assert win._sort_dir == 1
    assert win.nav_buttons["top"].isChecked()


def test_mod_draft_apply_cancel_and_reset(window, qt):
    win = window
    show_demo(win)

    def apply():
        dlg = qt.activeModalWidget()
        dlg.platform_buttons["stable"].click()
        dlg._picks["HD"]["out"].click()
        dlg._picks["HD"]["in"].click()
        dlg.apply_button.click()
        QTimer.singleShot(2000, dlg, dlg.reject)

    QTimer.singleShot(10, apply)
    win.filter_button.click()
    assert win.filter_result["include"] == ["HD"]
    assert not win.filter_result["exclude"]
    assert win.filter_result["platform"] == "stable"
    assert win.filter_result["counts"]["matched"] == 14
    previous = win.filter_result
    draft = {}

    def cancel():
        dlg = qt.activeModalWidget()
        draft["restore"] = (
            dlg.platform_buttons["stable"].isChecked() and dlg._picks["HD"]["in"].isChecked()
        )
        dlg.clear_button.click()
        draft["reset"] = (
            dlg.platform_buttons["all"].isChecked() and not dlg._picks["HD"]["in"].isChecked()
        )
        dlg.reject()

    QTimer.singleShot(10, cancel)
    win.filter_button.click()
    assert all(draft.values()) and len(draft) == 2
    assert win.filter_result is previous
    win._toggle_theme()
    win._set_language("en")
    QTest.qWait(40)
    assert win.filter_result is previous and win.nav_buttons["filter"].isVisible()
    win._clear_filter()
    assert win.filter_result is None and not win.mod_include
    assert not win.nav_buttons["filter"].isVisible()


def test_failed_filter_keeps_draft_and_allows_platform_only(window):
    def error(*args):
        raise ValueError("read failed")

    dlg = ModFilterDialog(window, {"pool_platforms": {"stable": 1}}, query=error)
    dlg.show()
    assert not dlg.platform_buttons["lazer"].isEnabled()
    dlg.platform_buttons["stable"].click()
    dlg.apply_button.click()
    wait_until(lambda: dlg.message.isVisible())
    assert dlg.isVisible() and "read failed" in dlg.message.text()
    assert dlg.platform_buttons["stable"].isChecked()
    assert not dlg.platform_buttons["lazer"].isEnabled()
    dlg.query = lambda *args: {"counts": {"matched": 1}}
    dlg.apply_button.click()
    wait_until(lambda: not dlg.isVisible())
    assert dlg.result() == QDialog.DialogCode.Accepted


def test_local_preflight_first_import_and_scope_isolation(window):
    win = window
    win.api.problem = "missing_realm"
    win.local_button.click()
    assert win.stack.currentWidget() is win.error_page
    assert win.error_settings.isVisible() and not win.api.submitted
    win.api.problem = None
    win.retry_button.click()
    assert win.api.submitted == [("local", None)]
    win.api.players = [{"id": 1, "username": "One"}, {"id": 2, "username": "Two"}]
    win.api.jobs["1"] = {"status": "done"}
    win._poll_job()
    assert win.current_user == "One"
    win.mod_include = ["HD"]
    win.filter_result = {"include": ["HD"]}
    win.mode_group.buttons()[1].click()
    assert win.local_mode == "all"
    assert not win.mod_include and win.filter_result is None
    win.api.local_error = True
    win._switch_local_player(1)
    assert win.local_player == 1
    win.previous_button.click()
    assert win.current_user == "One" and win.player_combo.currentData() == 1
    win.api.local_error = False
    win._switch_local_player(1)
    assert win.current_user == "Two" and win.local_mode == "all"
    win.api.fresh = True
    win.close_button.click()
    win.local_button.click()
    assert win.current_user == "Two" and len(win.api.submitted) == 1
    win._refresh_current()
    assert win.api.submitted[-1] == ("local", 2)
    win.api.jobs["2"] = {"status": "failed", "message": "请重试", "error": "Traceback" * 200}
    win._poll_job()
    assert win.stack.currentWidget() is win.error_page
    assert win.error_label.text() == "请重试" and win.cache_button.isVisible()
    assert not win.error_detail_box.isVisible()
    win.details_toggle.click()
    assert win.error_detail_box.toPlainText() == "Traceback" * 200
    assert win.error_detail_box.isVisible()
    win.cache_button.click()
    assert win.current_user == "Two"
    win._switch_local_player(win.player_combo.count() - 1)
    assert win.api.submitted[-1] == ("local", None)


def test_local_folder_picker_cancel_and_change(window, monkeypatch):
    changed = []
    window.api.set_local_directory = lambda *args: changed.append(args)
    dlg = SetupDialog(window, window.api, local_first=True)
    dlg.show()
    assert dlg.api_form.isHidden() and dlg.save_button.isHidden()
    folder = next(
        b for b in dlg.findChildren(QPushButton) if b.accessibleName() == "lazer 选择目录"
    )
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: "")
    folder.click()
    assert not changed
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: "/new osu")
    folder.click()
    assert changed == [("lazer", "/new osu")]
    assert dlg.message.isVisible()
    dlg.api_toggle.click()
    assert dlg.api_form.isVisible() and dlg.save_button.isVisible()
    dlg.client_secret.setText("temporary")
    dlg.api_toggle.click()
    assert dlg.client_secret.text() == ""
    dlg.reject()


def test_new_folder_ignores_old_player_and_reloads_index(window):
    window.api.players = [{"id": 7, "username": "Old"}]
    window.api.local_plan = lambda *_: dict(fresh=False, cached=True, rescan=True, problem=None)
    window.local_button.click()
    # A stale cache is shown as-is; only the explicit refresh rescans.
    assert window.api.submitted == []
    window._refresh_current()
    assert window.api.submitted == [("local", None)]
    window.api.players = [{"id": 9, "username": "New"}]
    window.api.jobs["1"] = {"status": "done"}
    window._poll_job()
    assert window.current_user == "New" and window.local_player == 9


def test_sort_moves_existing_links_and_resizes_columns(window):
    win = window
    win.resize(900, 610)
    show_demo(win)
    assert win.top_table.isColumnHidden(11)
    assert win.top_table.horizontalScrollBar().maximum() == 0
    links = {
        win.top_table.item(i, 0).text(): win.top_table.cellWidget(i, 1)
        for i in range(win.top_table.rowCount())
    }
    win.map_search.setText("quaver")
    win._on_top_header_click(3)
    for i, row in enumerate(win._sorted_top_plays()):
        cell = win.top_table.cellWidget(i, 1)
        assert cell is links[str(row["position"])]
        assert not cell.findChild(QLabel).toolTip()
        assert win.top_table.isRowHidden(i) == ("quaver" not in win._map_index[i])
    win.resize(1500, 800)
    QTest.qWait(30)
    assert not win.top_table.isColumnHidden(11)
    win._on_top_header_click(11)
    win.columns_button.click()
    assert win.top_table.isColumnHidden(12)
    assert not win.top_table.isColumnHidden(11)


def test_filter_result_table_shows_official_sr_and_grade(window, analysis):
    from desktop import widgets

    table = window._make_filter_table({"top_plays": analysis["top_plays"][:2]})
    assert table.horizontalHeaderItem(3).text() == "SR"
    assert table.horizontalHeaderItem(4).text() == "评分"
    assert isinstance(table.itemDelegateForColumn(3), widgets.StarRatingDelegate)
    assert table.item(0, 3).data(Qt.ItemDataRole.UserRole) is not None
    assert not table.item(0, 4).icon().isNull()


def test_comparison_relation_colors_and_api_profile_links(window, analysis, monkeypatch):
    from desktop import profile, theme, widgets
    from desktop.artwork import Portrait
    from desktop.comparison import _relation_color

    assert _relation_color(2.0, 1.0) == theme.RED
    assert _relation_color(1.0, 2.0) == theme.GREEN
    assert _relation_color(1.0, 1.0) == theme.YELLOW

    sample = deepcopy(analysis)
    sample["meta"].update(demo=False, local=False, source="api")
    sample["user"].update(id=42)
    opened = []

    class Desktop:
        @staticmethod
        def openUrl(url):
            opened.append(url.toString())
            return True

    monkeypatch.setattr(profile, "QDesktopServices", Desktop)
    hero = profile.hero(sample, "api", window.art_cache, None)
    link = hero.findChild(widgets.LinkLabel)
    portrait = hero.findChild(Portrait)
    assert link is not None and portrait is not None
    link.clicked.emit()
    portrait.clicked.emit()
    assert opened == ["https://osu.ppy.sh/users/42", "https://osu.ppy.sh/users/42"]

    demo = profile.hero(analysis, "demo", window.art_cache, None)
    assert demo.findChild(widgets.LinkLabel) is None
    assert demo.findChild(Portrait).cursor().shape() == Qt.CursorShape.ArrowCursor


def test_comparison_is_default_and_keeps_the_players_summary(window, analysis, tmp_path):
    from PySide6.QtCore import QUrl

    from app.comparison import ComparisonTasks
    from app.db import Database
    from desktop.comparison import Distribution, PairBars
    from desktop.profile import Highlight, SkillRing

    db = Database(str(tmp_path / "comparison.db"))
    db.init()
    db.upsert_user(analysis["user"])
    db.save_analysis(analysis["user"]["id"], "profile", "test", analysis)
    window.api.comparisons = ComparisonTasks(db, window.api.settings)
    window.resize(900, 650)
    show_demo(window)
    panel = window.comparison
    wait_until(lambda: "job" not in panel.prefs)
    assert panel.isVisible() and panel.buttons["peers"].isChecked()
    assert window._sections["compare"] == panel
    window._jump("compare")
    assert window.nav_buttons["compare"].isChecked()
    assert panel.units["pp"].isChecked()
    assert "100/100" in panel.subtitle.text()
    assert not panel.more.isVisible()
    assert len(panel.findChildren(Distribution)) == 3
    ring = window.skill_summary.findChild(SkillRing)
    assert ring.isVisible()
    panel.units["shares"].click()
    assert panel.prefs["result"]["shares"][0]["base"] == 61.90
    panel.members.click()
    assert panel.listing.isVisible() and "Sample_100" in panel.listing.toPlainText()
    panel.listing.anchorClicked.emit(QUrl("peer:100"))
    wait_until(lambda: "job" not in panel.prefs)
    assert panel.kind == "player" and panel.choices.currentData() == "Sample_100"
    panel.choose(0)
    wait_until(lambda: "job" not in panel.prefs)
    panel.select("peers")
    wait_until(lambda: "job" not in panel.prefs)
    panel.hide_button.click()
    assert not panel.body.isVisible()
    panel.buttons["player"].click()
    wait_until(lambda: "job" not in panel.prefs)
    assert panel.choices.isVisible() and not panel.target.isVisible()
    panel.choose(1)
    wait_until(lambda: "job" not in panel.prefs)
    assert panel.prefs["result"]["members"][0]["name"] == "Sora"
    assert len(panel.findChildren(PairBars)) == 3
    assert window.skill_summary.findChild(SkillRing) == ring
    window._toggle_theme()
    assert window.comparison.buttons["player"].isChecked()
    assert window.comparison.units["shares"].isChecked()
    assert window.comparison.choices.currentData() == "Sora"
    QTest.qWait(30)
    window.comparison.buttons["player"].setFocus()
    QTest.keyClick(window.comparison.buttons["player"], Qt.Key.Key_Escape)
    wait_until(lambda: "job" not in window.comparison.prefs)
    assert window.comparison.kind == "peers"
    assert window.dash_scroll.horizontalScrollBar().maximum() == 0
    window.trend_preview.ranges[30].click()
    assert len(window.trend_preview.chart._points) == 31
    window.map_search.setText("nothing matches")
    pick = window.dashboard_page.findChildren(Highlight)[-1]
    pick.click()
    assert not window.map_search.text()
    row = window.top_table.currentRow()
    assert window.top_table.item(row, 0).position == pick.play["position"]


class DelayedComparisons:
    def __init__(self):
        self.pending = []
        self.cancelled = []

    def start(self, req):
        self.pending.append(req)
        return {"id": str(len(self.pending))}

    def read(self, key):
        return {"status": "running", "stage": "profile"}

    def cancel(self, key):
        self.cancelled.append(key)


def test_named_comparison_discards_late_results(window, analysis):
    api = window.api.comparisons = DelayedComparisons()
    window.api.reconcile = lambda player: None
    payload = deepcopy(analysis)
    payload["meta"].update(demo=False, source="api")
    payload["user"].update(username="Current", id=55, cover_url="", avatar_url="")
    payload["top_plays"] = []
    window._render_dashboard(payload)
    panel = window.comparison
    assert api.pending[0].kind == "peers" and not api.pending[0].online
    panel.buttons["player"].click()
    QTest.keyClicks(panel.target, "@Friend")
    panel.lookup()
    assert api.pending[-1].target == "@Friend" and not api.pending[-1].online
    panel.fetch()
    assert api.pending[-1].online
    panel.buttons["peers"].click()
    assert api.cancelled == ["1", "2", "3", "4"]
    assert not api.pending[-1].target and not api.pending[-1].online
    window.close()
    assert api.cancelled[-1] == "5"


def test_profile_art_is_optional_and_limited_to_official_hosts(qt, tmp_path, monkeypatch):
    from PySide6.QtCore import QBuffer, QIODevice

    from desktop import artwork

    monkeypatch.setattr(artwork, "ROOT", tmp_path)
    cache = artwork.ArtCache(None)
    pix = artwork.artwork("headphones", 96)
    assert pix.size().width() == 96 and not pix.isNull()
    data = QBuffer()
    assert data.open(QIODevice.OpenModeFlag.WriteOnly)
    assert pix.save(data, "PNG")
    addr = "https://a.ppy.sh/12345"
    file = cache._file(addr)
    file.parent.mkdir(parents=True)
    file.write_bytes(bytes(data.data()))
    assert not cache.load(addr).isNull()
    assert artwork._decode(b"not an image").isNull()
    assert artwork._decode(b"1"*(artwork.MAX_BYTES+1)).isNull()
    for bad in ["http://a.ppy.sh/1", "https://example.org/a.ppy.sh/1",
                "https://name@a.ppy.sh/1", "file:///C:/file.png", "https://a.ppy.sh:8080/2"]:
        assert cache.load(bad).isNull()
    assert not cache.pending


def test_loading_profile_keyboard_progress_and_completion(window, analysis, qt):
    win = window
    win.resize(900, 600)
    win.api.api_configured = True
    submit(win, "Alice")
    task = win._active_task
    assert not win.live.isVisible()
    payload = {"user": {**analysis["user"], "username": "Alice"}, "revision": 1}
    win.api.jobs["1"].update(preview=payload)
    win._poll_job()
    qt.processEvents()
    assert win.live.isVisible() and win.live.pending.isVisible()
    assert win.live.table.rowCount() == 0
    first_plays = analysis["top_plays"][:4]
    first_plays[-1] = {**first_plays[-1], "position": None, "pp": None}
    win.api.jobs["1"]["preview"] = {**payload, "revision": 2, "top_plays": first_plays}
    win._poll_job()
    QTest.qWait(50)
    assert win.live.table.rowCount() == 4
    assert win.live.table.item(3, 0).text() == win.live.table.item(3, 4).text() == "—"
    assert win.live.table.horizontalScrollBar().maximum() == 0
    assert "IF FC" in win.live.table.item(0, 4).toolTip()
    assert win.live.table.item(0, 2).toolTip() and "(" in win.live.table.item(0, 2).toolTip()
    QTest.keyClick(win, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert win.live.search.hasFocus()
    win.live.search.setText("quaver")
    assert task.live_query == "quaver" and win.live.table.isRowHidden(0)
    win._show_home()
    win.api.jobs["1"]["preview"] = {
        **payload, "revision": 3, "top_plays": analysis["top_plays"],
        "skills3": analysis["skills3"], "tag_frequencies": analysis["tag_frequencies"],
    }
    win._poll_job()
    assert win.stack.currentWidget() is win.home_page
    win._open_task(task)
    QTest.qWait(70)
    assert win.live.search.text() == "quaver"
    assert win.live.table.rowCount() == len(analysis["top_plays"])
    assert win.live.tags.isVisible() and win.live.detail.text().startswith("32 /")
    assert win.live.tags.geometry().bottom() < win.live.tags_card.height()
    win.live.search.setFocus()
    win.api.jobs["1"] = {"status": "done"}
    win._poll_job()
    QTest.qWait(80)
    assert win.stack.currentWidget() is win.dashboard_page
    assert win.map_search.text() == "quaver"
    assert win.map_search.hasFocus()
    assert not win.top_table.isRowHidden(1) and win.top_table.isRowHidden(0)
    assert len(win.api.submitted) == 1


def test_live_scroll_follows_map_across_reordering(window, analysis):
    win = window
    win.api.api_configured = True
    submit(win, "Alice")
    plays = [{**play, "beatmap_id": i + 120} for i, play in enumerate(analysis["top_plays"])]
    preview = {"user": analysis["user"], "revision": 1, "top_plays": plays}
    win.api.jobs["1"].update(preview=preview)
    win._poll_job()
    QTest.qWait(60)
    win.live.table.verticalScrollBar().setValue(5)
    assert win._active_task.live_anchor == 125
    win.api.jobs["1"]["preview"] = {**preview, "revision": 2, "top_plays": plays[3:] + plays[:3]}
    win._poll_job()
    QTest.qWait(40)
    assert win._active_task.live_anchor == 125
    win._show_home()


def test_language_picker_preserves_fields_and_translates_terms(window):
    from desktop.terms import mod_parts, mod_text, tag_text

    dialog = SetupDialog(window, window.api)
    dialog.open()
    dialog.client_id.setText("123")
    dialog.client_secret.setText("unsaved")
    assert mod_parts("HDDT") == ("HD", "DT")
    assert mod_parts("DT(NC)") == ("DT", "NC")
    assert mod_parts("SV2HD") == ("SV2", "HD")
    assert mod_parts("V2") == ("SV2",)
    assert tag_text("streams/bursts")[0] == "短串"
    assert "streams/bursts" in tag_text("streams/bursts")[1]
    assert "隐藏" in mod_text("HD")
    for code in ("en", "zh_TW", "system", "zh_CN"):
        dialog.language.setCurrentIndex(dialog.language.findData(code))
        assert dialog.client_id.text() == "123" and dialog.client_secret.text() == "unsaved"
        assert window.api.settings.language == code
        assert i18n.current_language() == i18n.resolve_language(code)
        if code == "en":
            assert mod_text("HD") == "Hidden (HD)"
            assert tag_text("streams/bursts")[0] == "streams/bursts"
            assert i18n.t_dynamic("2/4 · 准备谱面 11/20") == "2/4 · Preparing beatmaps 11/20"
    assert "unsaved" not in config.SETTINGS_FILE.read_text(encoding="utf8")
    dialog.reject()


def flush_replaced_widgets():
    # Force deletion of the old central widget, as in a real menu round trip.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QTest.qWait(25)


def choose_language(win, code):
    index = next(i for i, (key, _) in enumerate(i18n.LANGUAGES) if key == code)
    win.language_button.menu().actions()[index].trigger()
    flush_replaced_widgets()
    assert win.api.settings.language == code
    assert i18n.current_language() == i18n.resolve_language(code)


def test_hidden_dashboard_repeated_language_switch_and_resume(window):
    """A previous result can outlive several complete rebuilds of the window."""
    from shiboken6 import isValid

    win = window
    api = win.api.comparisons = DelayedComparisons()
    show_demo(win)
    old = win.comparison
    win._jump("top")
    win.map_search.setText("quaver")
    win._on_top_header_click(3)
    win._show_home()
    win.user_input.setText("draft")
    for code in ("en", "zh_TW", "system", "zh_CN"):
        choose_language(win, code)
        assert win.stack.currentWidget() is win.home_page
        assert win.user_input.text() == "draft"
        assert not isValid(old)
        assert win.comparison is None
        assert not api.cancelled and len(api.pending) == 1
    win.activity_buttons["previous"].click()
    flush_replaced_widgets()
    assert win.stack.currentWidget() is win.dashboard_page
    assert win.map_search.text() == "quaver" and win.map_count.text() == "4 / 32"
    assert win._sort_key == "sr" and win.nav_buttons["top"].isChecked()
    assert win.comparison.prefs["job"] == "1" and win.comparison.timer.isActive()
    assert not api.cancelled and len(api.pending) == 1
    choose_language(win, "en")
    assert win.comparison.timer.isActive() and win.map_search.text() == "quaver"
    win._show_home()
    choose_language(win, "zh_CN")
    win.close()
    assert api.cancelled == ["1"]


def test_settings_language_switch_with_previous_result_and_running_job(window, analysis):
    win = window
    api = win.api.comparisons = DelayedComparisons()
    show_demo(win)
    win._show_home()
    win.api.api_configured = True
    submit(win, "Next")
    win.api.jobs["2"]["preview"] = {
        "user": {"id": 123, "username": "Next"}, "revision": 1,
        "top_plays": analysis["top_plays"][:4],
    }
    win._poll_job()
    win.live.search.setText("quaver")

    def switch():
        dialog = QApplication.activeModalWidget()
        dialog.language.setCurrentIndex(dialog.language.findData("en"))
        dialog.reject()

    QTimer.singleShot(0, win, switch)
    win.settings_button.click()
    wait_until(lambda: win.comparison is None)
    flush_replaced_widgets()
    assert win._poll_timer.isActive() and win.live.search.text() == "quaver"
    assert win.live.isVisible() and i18n.current_language() == "en"
    assert not api.cancelled
    choose_language(win, "zh_TW")
    win.api.jobs["2"] = {"status": "done"}
    win._poll_job()
    flush_replaced_widgets()
    assert win.stack.currentWidget() is win.dashboard_page
    assert win.map_search.text() == "quaver" and win.current_user == "Next"
    assert api.cancelled == ["1"] and len(api.pending) == 2
    assert win.comparison.timer.isActive()
    win._show_error("失败", details="offline")
    choose_language(win, "zh_CN")
    win.previous_button.click()
    flush_replaced_widgets()
    assert win.stack.currentWidget() is win.dashboard_page
    assert win.comparison.prefs["job"] == "2" and len(api.pending) == 2


def test_top_plays_use_available_space_and_preserve_exact_values(window, analysis):
    win = window
    win.resize(1333, 945)
    show_demo(win)
    win._jump("top")
    assert win.top_table.horizontalHeaderItem(4).text() in ("评分", "Grade")
    assert not win.top_table.item(0, 4).icon().isNull()
    assert not win.columns_button.toolTip()
    for width, language in ((1333, "zh_CN"), (1280, "en"), (1280, "zh_TW")):
        win.resize(width, 720)
        if i18n.current_language() != language:
            choose_language(win, language)
        QTest.qWait(40)
        table = win.top_table
        assert [i for i in range(16) if table.isColumnHidden(i)] == []
        assert table.horizontalScrollBar().maximum() == 0
        assert table.columnWidth(1) >= 215
        play = analysis["top_plays"][0]
        for column, key in enumerate(
            ("pp", "pp_aim", "pp_speed", "pp_reading", "pp_accuracy", "pp_fc"), 7
        ):
            assert table.item(0, column).text() == f"{play[key]:,.0f}"
            assert not table.item(0, column).toolTip()
        assert table.item(0, 14).text() == "0"
        assert table.item(0, 15).text() == play["ended_at"][:10]
    win.resize(1040, 720)
    QTest.qWait(40)
    assert table.isColumnHidden(11) and not table.isColumnHidden(12)
    win.resize(900, 610)
    QTest.qWait(40)
    assert table.isColumnHidden(12)
    assert table.horizontalScrollBar().maximum() == 0
    win.columns_button.click()
    assert all(not table.isColumnHidden(i) for i in range(16))
    win._on_top_header_click(10)
    win.columns_button.click()
    assert not table.isColumnHidden(10) and table.isColumnHidden(12)
    assert table.horizontalScrollBar().maximum() == 0


def test_top_plays_distinguish_zeros_from_missing_data(window, analysis):
    sample = deepcopy(analysis)
    plays = sample["top_plays"]
    plays[0].update(combo=0, max_combo=111, miss=None, pp_accuracy=None, pp_fc=None)
    plays[1].update(combo=42, max_combo=None, miss=0, pp_accuracy=0.0)
    plays[2].update(combo=10131, max_combo=14265, title="A" * 64 + " <literal>",
                    artist="B" * 42, version="Difficulty " * 8)
    window.api.payload = sample
    show_demo(window)
    table = window.top_table
    assert table.item(0, 13).text() == "0/111" and table.item(1, 13).text() == "42"
    for col in (11, 14):
        assert table.item(0, col).text() == "—"
        assert table.item(1, col).text() == "0"
    assert all(not table.item(row, col).toolTip() for row in range(3) for col in range(7, 13))
    assert table.item(2, 13).text() == "10131/14265"
    assert table.item(2, 13).toolTip() == "10,131/14,265"
    title = table.cellWidget(2, 1).findChild(QLabel)
    assert "[Diff" in title.text() and "… " in title.text()
    assert not title.toolTip() and "<literal>" in title.accessibleName()
