"""Small, immutable snapshots for a running analysis. No raw API responses or credentials."""

from __future__ import annotations

from typing import Any

from app.analysis.pipeline import tag_statistics
from app.analysis.skills3 import compute_skills3
from app.db import Database
from app.osu.mods import canonical
from app.osu.parse import parse_score

USER_FIELDS = (
    "id",
    "username",
    "avatar_url",
    "cover_url",
    "country_code",
    "country_rank",
    "global_rank",
    "accuracy",
    "pp",
    "play_count",
    "rank_history",
)
PLAY_FIELDS = (
    "position",
    "beatmap_id",
    "beatmapset_id",
    "title",
    "artist",
    "version",
    "mods",
    "pp",
    "acc",
    "rank",
    "platform",
    "pp_aim",
    "pp_speed",
    "pp_reading",
    "pp_accuracy",
    "pp_fc",
)


def preview_plays(raw_scores: list[dict]) -> list[dict]:
    """The embedded mapset is sufficient to start reading the list before map downloads."""
    best = {}
    for raw in raw_scores:
        row = parse_score(raw)
        bid = row["beatmap_id"]
        if not bid or not row["beatmap"] or row["ruleset"] != "osu" or (row["pp"] or 0) <= 0:
            continue
        if bid in best and best[bid]["pp"] >= row["pp"]:
            continue
        bm = row["beatmap"]
        info = row["beatmapset"] or bm.get("beatmapset") or {}
        best[bid] = {
            "beatmap_id": bid,
            "beatmapset_id": bm.get("beatmapset_id") or info.get("id"),
            "title": info.get("title"),
            "artist": info.get("artist"),
            "version": bm.get("version"),
            "mods": canonical(row["mods"]).display_str,
            "pp": row["pp"],
            "acc": row["accuracy"],
            "rank": row["rank"],
            "platform": row["platform"],
        }
    ordered = sorted(best.values(), key=lambda p: p["pp"], reverse=True)
    return [dict(p, position=i) for i, p in enumerate(ordered[:200], 1)]


def compact_profile(saved: dict, *, cached: bool) -> dict:
    """Do not send raw scores, file paths, or score indexes with a preview."""
    user = saved.get("user") or {}
    summary = {key: user.get(key) for key in USER_FIELDS}
    if (saved.get("meta") or {}).get("local"):
        career = saved.get("career") or {}
        summary["pp"] = career.get("pp_total_estimate", career.get("pp", summary["pp"]))
        summary["top_play_pp"] = career.get("top_play_pp")
    return {
        "user": summary,
        "cached": cached,
        "top_plays": [
            {k: p.get(k) for k in PLAY_FIELDS} for p in (saved.get("top_plays") or [])[:200]
        ],
        "skills3": saved.get("skills3"),
        "tag_frequencies": saved.get("tag_frequencies") or [],
    }


class LiveProfile:
    def __init__(self, db: Database, key: str):
        self.db = db
        self.key = key
        self.state: dict[str, Any] = {}

    def update(self, **fields) -> None:
        self.state = {**self.state, **fields}
        self.db.publish_preview(self.key, self.state)

    def cached(self, saved: dict | None) -> None:
        if not saved or (saved.get("meta") or {}).get("demo"):
            return
        self.update(**compact_profile(saved, cached=True))

    def user(self, record: dict) -> None:
        # A renamed account can leave a stale username-to-ID association.
        if (self.state.get("user") or {}).get("id") != record.get("id"):
            self.state = {}
        self.update(user={k: record.get(k) for k in USER_FIELDS})

    def scores(self, rows: list[dict]) -> None:
        self.update(
            top_plays=preview_plays(rows),
            cached=False,
            skills3=None,
            tag_frequencies=[],
            pages=(len(rows) + 99) // 100,
        )

    def tags(self, cache: dict[str, list[str]], sets: list[int]) -> None:
        rows = self.state.get("top_plays") or []
        _, _, tags = tag_statistics(
            [
                {
                    "beatmap_id": p["beatmap_id"],
                    "related_tags": cache.get(str(p.get("beatmapset_id")), []),
                }
                for p in rows
            ]
        )
        self.update(
            tag_frequencies=tags, tags_done=sum(str(k) in cache for k in sets), tags_total=len(sets)
        )

    def components(self, scores: list[dict]) -> None:
        best = {}
        for play in sorted(scores, key=lambda p: p.get("pp") or 0, reverse=True):
            best.setdefault(play["beatmap_id"], play)
        current = []
        for play in self.state.get("top_plays", ()):
            score = best.get(play["beatmap_id"], {})
            components = {
                k: score.get(k) for k in ("pp_aim", "pp_speed", "pp_reading", "pp_accuracy", "pp_fc")
            }
            current.append({**play, **components})
        self.update(top_plays=current, skills3=compute_skills3(current))
