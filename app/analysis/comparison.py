"""Compare per-player skill components using global ranks from the same ruleset."""

from __future__ import annotations

import math
from random import Random
from statistics import quantiles
from typing import Any

from app.analysis.skills3 import AXES3, TOP_LIMIT

MIN_PEERS = 3
MAX_PEERS = 100
MIN_PLAYS = 20
MIN_COVERAGE = 0.8
# The official performance ranking only exposes the first 200 pages of 50.
RANKING_LIMIT = 10_000


def rank_window(rank: int) -> tuple[int, int]:
    """An inclusive window with 100 other positions, including at the top of the board."""
    if rank < 1:
        raise ValueError("A global rank is required")
    first = max(1, rank - MAX_PEERS // 2)
    return first, first + MAX_PEERS


def search_window(rank: int) -> tuple[int, int]:
    """Keep exact neighbours where available. Cap wider searches at 1% globally."""
    if rank <= RANKING_LIMIT:
        return rank_window(rank)
    margin = rank // 100
    return rank - margin, rank + margin


def demo_examples(rank: int = 180) -> list[dict]:
    """Deterministic fictional profiles. Never passed to a real comparison or cache."""
    random = Random(730)
    names = ("Sora", "Mika", "Kumo", "Rin", "Haru")
    first, last = rank_window(rank)
    positions = sorted(
        (r for r in range(first, last + 1) if r != rank), key=lambda r: abs(r - rank)
    )
    players = []
    for i, other in enumerate(positions):
        # Fictional variations around the bundled demo's scale. Its three
        # weighted components exclude the accuracy and bonus components.
        total = 15891 + (rank - other) * 5
        component_total = total * 0.875
        aim = round(max(0.38, min(0.73, random.gauss(0.575, 0.052))), 4)
        reading = round(max(0.04, min(0.22, random.gauss(0.112, 0.02))), 4)
        shares = dict(zip(AXES3, (aim, round(1 - aim - reading, 4), reading)))
        players.append(
            {
                "id": str(i + 1),
                "name": names[i] if i < len(names) else f"Sample_{i + 1:03d}",
                "rank": other,
                "total": total,
                "shares": shares,
                "pp": {k: round(v * component_total, 2) for k, v in shares.items()},
                "sample": 32,
                "available": 32,
                "scope": "demo",
                "source": "demo",
                "epoch": "demo",
                "date": "",
            }
        )
    return players


def name_key(value: str) -> str:
    return value.replace("_", " ").strip().casefold()


def matches(player: dict, query: str) -> bool:
    if query.isascii() and query.isdigit():
        return int(query) == int(player["id"])
    return name_key(query) == name_key(player["name"])


def same_player(a: dict, b: dict) -> bool:
    return a["id"] == b["id"] or name_key(a["name"]) == name_key(b["name"])


def summarize(payload: dict[str, Any]) -> dict | None:
    """Use only comparable three-way pp. Reject incomplete or invalid caches."""
    try:
        meta = payload["meta"]
        local = bool(meta.get("local") or meta.get("source") in {"local", "local-lazer"})
        demo = bool(meta.get("demo"))
        skills = payload.get("skills3") or {}
        if not demo and skills.get("proxy"):
            return None
        user = payload["user"]
        identity = (meta.get("player") if local else None) or user
        uid = str(identity.get("id"))
        name = str(identity.get("username") or "").strip()
        if not uid.isascii() or not uid.isdigit() or not name:
            return None
        career = payload.get("career") or {}
        total = career.get("pp_total_estimate") if local else user.get("pp")
        if total is None:
            total = career.get("pp_total_estimate") or user.get("pp") or 0
        total = float(total)
        if not math.isfinite(total) or total < 0:
            return None
        raw = skills.get("raw_pp") if skills.get("normalized") else skills.get("pp")
        axes = {a: float(raw[a]) for a in AXES3}
        if not all(math.isfinite(v) and v >= 0 for v in axes.values()):
            return None
        denom = sum(axes.values())
        sample = int(skills["sample"])
        if not 0 < sample <= TOP_LIMIT or not 0 < denom < math.inf:
            return None
        shares = {k: round(v / denom, 4) for k, v in axes.items()}
        # Preserve the exact displayed values when the unrounded component totals
        # led to a slightly different last decimal in the original analysis.
        original = skills.get("shares") or {}
        if isinstance(original, dict) and all(
            isinstance(original.get(k), (int, float))
            and 0 <= original[k] <= 1
            and abs(original[k] - shares[k]) <= 0.00011
            for k in AXES3
        ):
            shares = {k: round(original[k], 4) for k in AXES3}
        rank = user.get("global_rank") or career.get("global_rank")
        if type(rank) is not int or rank < 1:
            rank = None
        count = int(career.get("best_map_count") or len(payload.get("top_plays") or []) or sample)
        return {
            "id": uid,
            "name": name,
            "total": round(total, 2),
            "rank": rank,
            "country": str(user.get("country_code") or "").upper(),
            "pp": axes,
            "shares": shares,
            "sample": sample,
            "available": min(TOP_LIMIT, max(sample, count)),
            "scope": "demo"
            if demo
            else ("all" if local and meta.get("mode") == "all" else "official"),
            "source": "demo" if demo else ("local" if local else "api"),
            "epoch": "demo" if demo else str(meta.get("algorithm_epoch") or ""),
            "date": str(meta.get("generated_at") or meta.get("stored_at") or ""),
        }
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


def compatible(base: dict, candidates: list[dict]) -> list[dict]:
    """Keep one latest, compatible record per user. An online alias isn't a peer."""
    actual = [
        p
        for p in candidates
        if p["scope"] == base["scope"] and p["epoch"] == base["epoch"] and not same_player(base, p)
    ]
    seen_ids, seen_names = set(), set()
    result = []
    for p in sorted(actual, key=lambda x: x["date"], reverse=True):
        uid, key = p["id"], name_key(p["name"])
        duplicate = uid in seen_ids or key in seen_names
        seen_ids.add(uid)
        seen_names.add(key)
        if not duplicate:
            result.append(p)
    return result


def usable_peer(player: dict) -> bool:
    return player["sample"] >= max(MIN_PLAYS, MIN_COVERAGE * player["available"])


def nearest(base: dict, candidates: list[dict]) -> list[dict]:
    """Prefer the closest global positions. A regional position never replaces a global rank."""
    rank = base.get("rank")
    if not rank:
        return []
    low, high = search_window(rank) if base["scope"] == "official" else rank_window(rank)
    ranks = {rank}
    players = []
    for p in compatible(base, candidates):
        if not p.get("rank") or p["rank"] in ranks or not low <= p["rank"] <= high:
            continue
        if not usable_peer(p):
            continue
        ranks.add(p["rank"])
        players.append(p)
    players.sort(key=lambda p: (abs(p["rank"] - rank), p["rank"]))
    return sorted(players[:MAX_PEERS], key=lambda p: p["rank"])


def _histograms(rows: list[dict], *, percent: bool) -> None:
    """Use identical bin boundaries on all three axes, in hundredths to avoid boundary drift."""
    points = [round(v * 100) for r in rows for v in (r["base"], *r["values"])]
    low, high = min(points), max(points)
    target_bins = max(5, round(3 * math.sqrt(len(rows[0]["values"]))))
    raw = max(1, (high - low) / target_bins)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(
        math.ceil(i * magnitude)
        for i in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)
        if i * magnitude >= raw
    )
    start = max(0, (low // step - 1) * step)
    end = (high // step + 2) * step
    if percent:
        end = min(end, 10000)
    for row in rows:
        counts = [0] * math.ceil((end - start) / step)
        for value in row["values"]:
            index = (round(value * 100) - start) // step
            counts[min(index, len(counts) - 1)] += 1
        row["histogram"] = {
            "start": start / 100,
            "end": end / 100,
            "step": step / 100,
            "counts": counts,
        }


def compare(base: dict, players: list[dict], *, group: bool) -> dict:
    """Summarize players, not scores. Never convert a composition into a skill rating."""
    if not players or (group and len(players) < MIN_PEERS) or (not group and len(players) != 1):
        raise ValueError("Invalid reference size")
    result = {}
    for field, scale in (("shares", 100), ("pp", 1)):
        rows = []
        for k in AXES3:
            a = round(base[field][k] * scale, 2)
            values = sorted(round(p[field][k] * scale, 2) for p in players)
            row = {"axis": k, "base": a}
            if group:
                q1, b, q3 = (round(v, 2) for v in quantiles(values, n=4, method="inclusive"))
                row.update(q1=q1, q3=q3, values=values, below=sum(v < a for v in values))
            else:
                b = values[0]
            row.update(reference=b, delta=round(a - b, 2))
            rows.append(row)
        if group:
            _histograms(rows, percent=field == "shares")
        result[field] = rows
    return {"kind": "peers" if group else "player", "base": base, "members": players, **result}
