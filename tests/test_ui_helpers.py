from __future__ import annotations


def test_star_rating_bubble_colours_follow_official_spectrum():
    from desktop.widgets import StarRatingDelegate

    # Examples from the request: ~6★ purple background + black text,
    # 9★ black background + yellow text.
    assert StarRatingDelegate.background_for(6.0).name() == "#b04cc0"
    assert StarRatingDelegate.text_for(6.0).name() == "#000000"
    assert StarRatingDelegate.text_for(6.0).alpha() == round(255 * 0.75)
    assert StarRatingDelegate.background_for(9.0).name() == "#000000"
    # Official current osu.Game: Orange1 (6.5-8.99), text gradient from 9.0.
    assert StarRatingDelegate.text_for(6.4).name() == "#000000"
    assert StarRatingDelegate.text_for(6.5).name() == "#ffd966"
    assert StarRatingDelegate.text_for(8.99).name() == "#ffd966"
    assert StarRatingDelegate.text_for(9.0).name() == "#f6f05c"
    assert StarRatingDelegate.text_for(9.9).name() == "#ff8068"
    assert StarRatingDelegate.text_for(10.6).name() == "#ff4e6f"
    assert StarRatingDelegate.text_for(11.5).name() == "#c645b8"
    assert StarRatingDelegate.text_for(12.4).name() == "#6563de"
    assert StarRatingDelegate.text_for(15.0).name() == "#6563de"
    assert StarRatingDelegate.background_for(10.0).name() == "#000000"
    # Spectrum samples: 2★ cyan-green, 5★ pink-red, 8★ dark blue.
    assert StarRatingDelegate.background_for(2.0).name() == "#4fffd5"
    assert StarRatingDelegate.background_for(5.0).name() == "#f94d77"
    assert StarRatingDelegate.background_for(8.0).name() == "#12106d"


def test_bridge_subprocess_hides_console_window(monkeypatch):
    from scripts import import_lazer

    captured: dict = {}

    class Result:
        returncode = 0
        stdout = '{"results": []}'
        stderr = ""

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return Result()

    monkeypatch.setattr(import_lazer, "bridge_command", lambda args: ["bridge", *args])
    monkeypatch.setattr(import_lazer.subprocess, "run", fake_run)
    assert import_lazer.run_bridge(["input.json"]) == {"results": []}
    assert captured["creationflags"] == import_lazer.NO_WINDOW

def test_extract_related_tags_dedupes_names():
    from app.osu.related_tags import extract_tags

    raw = {
        "related_tags": [
            {"name": "skillset/jumps"},
            {"name": " skillset/jumps "},
            {"name": "streams/flow aim"},
            {"name": ""},
        ]
    }
    assert extract_tags(raw) == ["skillset/jumps", "streams/flow aim"]
    assert extract_tags([{"name": "a"}, {"name": "b"}, {"name": "a"}]) == ["a", "b"]

def test_prepare_home_merges_related_tags_seed(tmp_path):
    from run_app import _merge_tag_cache

    seed = tmp_path / "seed.json"
    target = tmp_path / "data" / "related_tags.json"
    seed.write_text('{"1": ["a"], "2": ["b"], "3": ["c"]}', encoding="utf-8")
    target.parent.mkdir(parents=True)
    target.write_text('{"1": ["old"], "2": [], "9": ["keep"]}', encoding="utf-8")
    _merge_tag_cache(seed, target)
    import json

    merged = json.loads(target.read_text(encoding="utf-8"))
    assert merged == {"1": ["old"], "2": ["b"], "3": ["c"], "9": ["keep"]}

