"""On-demand skill comparisons shared by the desktop and HTTP front ends."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from app import services
from app.analysis.comparison import (
    MAX_PEERS,
    MIN_PEERS,
    MIN_PLAYS,
    compare,
    compatible,
    demo_examples,
    matches,
    nearest,
    rank_window,
    search_window,
    summarize,
    usable_peer,
)
from app.analysis.pp_components import enrich_bundle_pp_components
from app.analysis.skills3 import compute_skills3
from app.bridge import bridge_available
from app.config import Settings
from app.db import Database, utcnow
from app.demo import DEMO_USER_ID
from app.ingest import Bundle
from app.osu.auth import OsuAuthError, OsuError, OsuNotFound
from app.osu.client import OsuClient
from app.osu.identity import player_name
from app.osu.mods import canonical
from app.osu.parse import parse_score, parse_user
from app.osu.peer_search import PeerSearch, ranking_pages

log = logging.getLogger(__name__)
Notify = Callable[..., None]


class ComparisonRequest(BaseModel):
    source: Literal["api", "local", "demo"]
    player: str = Field(default="", max_length=20, pattern=r"^[0-9]*$")
    mode: Literal["official", "all"] = "official"
    stamp: str = Field(default="", max_length=64)
    kind: Literal["peers", "player"]
    target: str = Field(default="", max_length=300)
    online: bool = False


def _load_base(db: Database, req: ComparisonRequest) -> dict:
    if req.source == "demo":
        return services.player_payload(db, "demo_player")
    if not req.player or int(req.player) > 2**63 - 1:
        raise services.ServiceError("无效的玩家 ID")
    if req.source == "local":
        return services.local_payload(req.mode, req.player, refresh_tags=False)
    return services.player_payload(db, req.player)


def _with_cached_rank(db: Database, base: dict, user: dict) -> dict:
    """lazer imports lack rankings. Resolve only by exact osu! id, never by a guessed name."""
    if base["source"] == "local" and not base["rank"] and 0 < int(base["id"]) <= 2**63 - 1:
        found = db.find_user_by_id(int(base["id"]))
        if found and found["id"] != DEMO_USER_ID and (found.get("global_rank") or 0) > 0:
            base["rank"] = found["global_rank"]
            return found
    return user


def _pool(db: Database, base: dict) -> list[dict]:
    if base["source"] == "demo":
        return demo_examples(base["rank"] or 180)
    pool = []
    if base["scope"] == "official":
        for record in db.skill_snapshots():
            item = summarize(record)
            if item and item["source"] == "api":
                pool.append(item)
    for user in services.local_players():
        if not str(user.get("id", "")).isascii() or not str(user.get("id", "")).isdigit():
            continue
        try:
            local = services.local_payload(base["scope"], str(user["id"]), refresh_tags=False)
        except services.ServiceError:
            continue
        item = summarize(local)
        if item and item["source"] == "local":
            _with_cached_rank(db, item, local["user"])
            pool.append(item)
    return compatible(base, pool)


async def _best_plays(client: OsuClient, user: dict) -> list[dict]:
    raw = await client.get_scores_extended(int(user["id"]), best_pages=2, recent_limit=0)
    by_map = {}
    for item in raw:
        row = parse_score(item)
        bid = row.get("beatmap_id")
        if not bid or bid <= 0 or (row.get("pp") or 0) <= 0 or row["ruleset"] != "osu":
            continue
        if bid not in by_map or by_map[bid]["pp"] < row["pp"]:
            row["mods_sig"] = canonical(row["mods"]).sig
            by_map[bid] = row
    return sorted(by_map.values(), key=lambda row: row["pp"], reverse=True)


async def _calculate(
    client: OsuClient, user: dict, epoch: str, stop: threading.Event, map_client: httpx.Client,
    *, plays: list[dict] | None = None, map_progress=None, minimum: int = 1,
) -> dict | None:
    """Use the same pp components as a full profile, reusing any preview computation."""
    if stop.is_set():
        return None
    if plays is None:
        plays = await _best_plays(client, user)
    if len(plays) < minimum or stop.is_set():
        return None
    bundle = Bundle(user=user, scores=plays, beatmaps={}, attributes={})
    await asyncio.to_thread(
        enrich_bundle_pp_components, bundle, cancelled=stop.is_set, map_client=map_client,
        map_progress=map_progress,
    )
    skills = compute_skills3(bundle.scores)
    if not skills or stop.is_set():
        return None
    return {
        "user": {key: user.get(key) for key in ("id", "username", "pp", "global_rank", "country_code")},
        "skills3": skills,
        "career": {"best_map_count": len(plays)},
        "meta": {"source": "api", "algorithm_epoch": epoch, "generated_at": utcnow()},
    }


def _fresh(person: dict) -> bool:
    try:
        date = datetime.fromisoformat(person["date"])
        return 0 <= (datetime.now(UTC) - date).total_seconds() < 86400
    except (ValueError, TypeError):
        return False


def _peer_result(base: dict, pool: list[dict], info: dict) -> dict:
    if not base["rank"]:
        return {**info, "reason": "no_rank"}
    players = nearest(base, pool)
    exact = rank_window(base["rank"])
    bounds = search_window(base["rank"]) if base["scope"] == "official" else exact
    ranks = [p["rank"] for p in players]
    precise = sum(exact[0] <= r <= exact[1] for r in ranks)
    wider = precise < len(players)
    result = {
        **info,
        "window": (min(ranks), max(ranks)) if wider else exact,
        "flexible": bounds != exact,
        "expanded": wider,
        "exact_count": precise,
        "sample_regions": sorted({p["country"] for p in players if p.get("country")}),
        "rank": base["rank"],
        "count": len(players),
        "capacity": MAX_PEERS,
        "minimum": MIN_PEERS,
        "stale": bool(info["online"] and any(not _fresh(p) for p in players)),
    }
    if len(players) < MIN_PEERS:
        return {**result, "reason": "insufficient"}
    return {**result, **compare(base, players, group=True)}


def _preview_base(base: dict, top_plays: list[dict]) -> dict | None:
    """Only compare like-sized top lists. A preview never becomes a cached reference."""
    skills = compute_skills3(top_plays[:MIN_PLAYS])
    if not skills or skills["sample"] != MIN_PLAYS:
        return None
    return {**base, "sample": MIN_PLAYS, "available": MIN_PLAYS,
            "shares": skills["shares"], "pp": skills["pp"]}


async def _online(
    client: OsuClient,
    map_client: httpx.Client,
    db: Database,
    req: ComparisonRequest,
    base: dict,
    pool: list[dict],
    user: dict,
    info: dict,
    stop: threading.Event,
    notify: Notify,
    top_plays: list[dict] | None = None,
) -> dict:
    group = req.kind == "peers"
    if group:
        if not base["rank"]:
            notify("profile", 0, 1)
            user = parse_user(await client.get_user(base["id"]))
            if (
                str(user["id"]) != base["id"]
                or user["is_restricted"]
                or (user.get("global_rank") or 0) < 1
            ):
                return {**info, "reason": "no_rank", "online": False}
            if stop.is_set():
                return {"reason": "cancelled"}
            db.upsert_user(user)
            base["rank"] = user["global_rank"]
        pages, region = ranking_pages(base["rank"], user)
        notify("ranking", 0, 1)
        search = PeerSearch(client, base, stop)
        candidates = await search.find(pages, region)
        if stop.is_set():
            return {"reason": "cancelled"}
        info.update(searched=True, regions=search.regions, discovered=len(candidates))
        if search.partial:
            info["warning"] = "network"
        fresh = {(p["id"], p["rank"]) for p in nearest(base, pool) if _fresh(p)}
        people = [
            p for p in candidates[:MAX_PEERS]
            if (str(p["id"]), p["global_rank"]) not in fresh
        ]
        info["reused"] = min(MAX_PEERS, len(candidates)) - len(people)
    else:
        notify("profile", 0, 1)
        person = parse_user(await client.get_user(player_name(req.target)))
        if not person["id"] or person["is_restricted"]:
            return {**info, "reason": "not_found"}
        if matches(base, str(person["id"])) or matches(base, person["username"]):
            return {**info, "reason": "self"}
        people = [person]

    early_plays = {}
    preview = None
    if group and len(people) >= MIN_PEERS and len(nearest(base, pool)) < MIN_PEERS:
        short_base = _preview_base(base, top_plays or [])
        if short_base:
            early = []
            for index, person in enumerate(people[:MIN_PEERS], 1):
                if stop.is_set():
                    return {"reason": "cancelled"}
                snapshot = _peer_result(base, pool, info)
                notify("quick", index, MIN_PEERS, snapshot)
                try:
                    plays = await _best_plays(client, person)
                    early_plays[person["id"]] = plays
                    record = await _calculate(
                        client, person, base["epoch"], stop, map_client, plays=plays[:MIN_PLAYS],
                        minimum=MIN_PLAYS,
                        map_progress=lambda done, total, i=index, s=snapshot: notify(
                            "quick", i, MIN_PEERS, {**s, "maps": [done, total]}
                        ),
                    )
                except OsuAuthError:
                    raise
                except OsuError:
                    break
                item = summarize(record) if record else None
                if item and item["sample"] == MIN_PLAYS:
                    early.append(item)
            if len(early) >= MIN_PEERS:
                preview = _peer_result(short_base, early, {**info, "preview_size": MIN_PLAYS})
    found = []
    problem = ""
    skipped = 0
    for i, person in enumerate(people, 1):
        if stop.is_set():
            return {"reason": "cancelled"}
        snapshot = _peer_result(base, found + pool, info) if group else None
        if preview and snapshot["count"] < MIN_PEERS:
            snapshot = preview
        notify("calculate", i, len(people), snapshot)
        if stop.is_set():
            return {"reason": "cancelled"}
        try:
            record = await _calculate(
                client, person, base["epoch"], stop, map_client,
                plays=early_plays.pop(person["id"], None),
                minimum=MIN_PLAYS if group else 1,
                map_progress=lambda done, total, i=i, s=snapshot: notify(
                    "calculate", i, len(people), {**(s or {}), "maps": [done, total]}
                ),
            )
        except OsuAuthError:
            raise
        except OsuNotFound:
            if not group:
                raise
            skipped += 1
            continue
        except OsuError:
            if not group:
                raise
            # Retain completed work and avoid retrying a broken connection for 100 users.
            problem = "network"
            break
        item = summarize(record) if record else None
        if group and (not item or not usable_peer(item)):
            skipped += 1
            continue
        if item and not stop.is_set():
            db.save_skill_reference(int(item["id"]), record)
            found.append(item)

    if group:
        info.update(added=len(found), skipped=skipped)
        if problem:
            info["warning"] = problem
        return _peer_result(base, found + pool, info)
    if not found:
        return {**info, "reason": "missing_components"}
    return {**info, **compare(base, found, group=False)}


async def comparison_result(
    db: Database,
    settings: Settings,
    req: ComparisonRequest,
    stop: threading.Event,
    notify: Notify,
) -> dict:
    payload = _load_base(db, req)
    meta = payload.get("meta") or {}
    if req.stamp and req.stamp != meta.get("generated_at"):
        return {"reason": "changed"}
    base = summarize(payload)
    if not base or base["source"] != req.source:
        return {"reason": "missing_components"}
    group = req.kind == "peers"
    user = _with_cached_rank(db, base, payload["user"])
    can_look_up = (
        base["source"] == "local"
        and not base["rank"]
        and 0 < int(base["id"]) <= 2**63 - 1
        and int(base["id"]) != DEMO_USER_ID
    )
    pool = _pool(db, base)
    allow_online = base["scope"] == "official" and (not group or bool(base["rank"]) or can_look_up)
    result = {
        "kind": req.kind,
        "online": allow_online,
        "searched": False,
        "demo": base["scope"] == "demo",
    }
    if not group:
        result["choices"] = [
            {key: p[key] for key in ("id", "name", "total", "rank", "source")}
            for p in pool[: 5 if result["demo"] else 50]
        ]
        target = player_name(req.target)
        if not req.target.strip():
            return {**result, "reason": "select"}
        if not target:
            return {**result, "reason": "invalid"}
        if matches(base, target):
            return {**result, "reason": "self"}
    if req.online and allow_online:
        if not settings.api_configured:
            return {**result, "reason": "credentials"}
        if not bridge_available():
            return {**result, "reason": "engine"}
        if base["epoch"] != settings.algorithm_epoch:
            return {**result, "reason": "changed"}
        client = OsuClient(settings)
        try:
            # One small connection pool for the entire batch. Never send the API token
            # to the public map endpoint.
            with httpx.Client(limits=httpx.Limits(max_connections=3)) as maps:
                return await _online(client, maps, db, req, base, pool, user, result, stop, notify,
                                     payload.get("top_plays"))
        except OsuNotFound:
            return {**result, "reason": "not_found" if not group else "no_rank"}
        except OsuAuthError:
            return {**result, "reason": "credentials"}
        except OsuError:
            return {**result, "reason": "network"}
        finally:
            await client.close()
    if group:
        return _peer_result(base, pool, result)
    players = [p for p in pool if matches(p, target)][:1]
    if not players:
        return {**result, "reason": "demo_only" if result["demo"] else "uncached"}
    if all(p["id"] != players[0]["id"] for p in result["choices"]):
        result["choices"].insert(
            0, {k: players[0][k] for k in ("id", "name", "total", "rank", "source")}
        )
    return {**result, **compare(base, players, group=False)}


class ComparisonTasks:
    """Transient and cancelable. Don't put comparison results in the main profile jobs."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self.db, self.settings = db, settings
        self._lock = threading.Lock()
        self._tasks: dict[str, tuple[threading.Event, dict]] = {}
        self._network = threading.Lock()

    def start(self, req: ComparisonRequest) -> dict:
        key = uuid4().hex
        stop = threading.Event()
        with self._lock:
            if len(self._tasks) >= 32:
                for old in list(self._tasks):
                    if self._tasks[old][1]["status"] == "done":
                        del self._tasks[old]
                        break
                else:
                    raise services.ServiceError("比较任务繁忙，请稍后重试", 429)
            self._tasks[key] = stop, {"status": "running", "stage": "cache"}

        def update(data: dict) -> None:
            with self._lock:
                if not stop.is_set():
                    self._tasks[key] = stop, data

        def progress(stage, index, count, preview=None):
            update(
                {
                    "status": "running",
                    "stage": stage,
                    "index": index,
                    "count": count,
                    "preview": preview,
                }
            )

        def run():
            return asyncio.run(comparison_result(self.db, self.settings, req, stop, progress))

        def worker():
            try:
                if req.online:
                    with self._network:
                        if stop.is_set():
                            return
                        result = run()
                else:
                    result = run()
            except services.ServiceError:
                result = {"reason": "changed"}
            except Exception:
                log.exception("Skill comparison failed")
                result = {"reason": "failed"}
            update({"status": "done", "result": result})

        threading.Thread(target=worker, daemon=True, name="skill-comparison").start()
        return {"id": key}

    def read(self, key: str) -> dict:
        with self._lock:
            entry = self._tasks.get(key)
            return entry[1] if entry else {"status": "cancelled"}

    def cancel(self, key: str) -> None:
        with self._lock:
            entry = self._tasks.pop(key, None)
            if entry:
                entry[0].set()

    def shutdown(self) -> None:
        with self._lock:
            for stop, _ in self._tasks.values():
                stop.set()
            self._tasks.clear()
