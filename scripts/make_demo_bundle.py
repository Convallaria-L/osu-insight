"""Build demo/bundle.json from real .osu files + rosu-pp.

The demo is intentionally *not* a real player: it uses the 2025-10 pp algorithm
(rosu-pp 4.0.2) and synthetic scores on real ranked beatmaps.  It exists so the
UI and the whole analysis pipeline can be exercised without OAuth credentials.

Run:  .venv\\Scripts\\python.exe scripts\\make_demo_bundle.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import rosu_pp_py as rosu

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.osu.mods import canonical  # noqa: E402

DEMO_DIR = ROOT / "data" / "demo"
OUT = ROOT / "demo" / "bundle.json"

MAP_IDS = [2785319, 915210, 412288, 2348869, 129891, 5119288, 252002, 774965]
MOD_SETS = [
    ("NM", []),
    ("HD", ["HD"]),
    ("HR", ["HR"]),
    ("HDHR", ["HD", "HR"]),
    ("DT", ["DT"]),
    ("HDDT", ["HD", "DT"]),
]

random.seed(20261113)

# Keep rosu-pp's raw numbers: with these 8 high-star maps the demo profile is a
# synthetic top player (~14k pp), which keeps the 12* HDDT top play coherent.
DEMO_PP_SCALE = 1.0


def download(beatmap_id: int) -> Path:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    path = DEMO_DIR / f"{beatmap_id}.osu"
    if path.exists() and path.stat().st_size > 1000:
        return path
    response = httpx.get(
        f"https://osu.ppy.sh/osu/{beatmap_id}",
        timeout=30,
        headers={"User-Agent": "osu-insight-demo/0.1"},
        follow_redirects=True,
    )
    response.raise_for_status()
    path.write_bytes(response.content)
    return path


def metadata(text: str) -> dict[str, str]:
    section = ""
    meta: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
            continue
        if section == "Metadata" and ":" in stripped:
            key, value = stripped.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta


def last_object_seconds(text: str) -> int:
    in_objects = False
    last_ms = 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_objects = stripped == "[HitObjects]"
            continue
        if not in_objects or not stripped or stripped.startswith("//"):
            continue
        parts = stripped.split(",")
        if len(parts) >= 3:
            try:
                last_ms = max(last_ms, int(parts[2]))
            except ValueError:
                continue
    return max(30, last_ms // 1000 + 5)


def effective_ar_od(base_ar: float, base_od: float, acronyms: list[str]) -> tuple[float, float]:
    ar, od = base_ar, base_od
    if "HR" in acronyms:
        ar, od = min(10.0, ar * 1.4), min(10.0, od * 1.4)
    if "EZ" in acronyms:
        ar, od = ar * 0.5, od * 0.5
    return round(ar, 2), round(od, 2)


def reading_value(stars: float, ar: float, acronyms: list[str]) -> float:
    value = 0.30 * stars + max(0.0, 9.8 - ar) * 0.25
    if "HD" in acronyms:
        value += 0.9
    if "FL" in acronyms:
        value += 1.2
    return round(value, 2)


def counts_for_accuracy(total: int, accuracy: float, misses: int) -> tuple[int, int, int, int]:
    """Solve for n100 with n50=0, given total objects and miss count."""
    remaining = max(0, total - misses)
    n100 = int(round(1.5 * total * (1.0 - accuracy / 100.0) - 1.5 * misses))
    n100 = max(0, min(remaining, n100))
    n300 = max(0, remaining - n100)
    return n300, n100, 0, misses


def rank_letter(accuracy: float, misses: int) -> str:
    if misses == 0 and accuracy >= 100.0:
        return "X"
    if accuracy >= 95.0:
        return "S"
    if accuracy >= 90.0:
        return "A"
    if accuracy >= 80.0:
        return "B"
    return "C"


def main() -> None:
    tag_file = ROOT / "data" / "related_tags.json"
    tags = json.loads(tag_file.read_text(encoding="utf8")) if tag_file.is_file() else {}
    beatmaps: dict[str, dict] = {}
    attributes: list[dict] = []
    scores: list[dict] = []

    for map_id in MAP_IDS:
        path = download(map_id)
        text = path.read_text(encoding="utf-8", errors="replace")
        meta = metadata(text)
        beatmap = rosu.Beatmap(path=str(path))
        if beatmap.is_suspicious():
            print(f"skip suspicious map {map_id}")
            continue

        nm = rosu.Difficulty().calculate(beatmap)
        max_combo = int(nm.max_combo or 0)
        hit_length = last_object_seconds(text)
        total_objects = int(beatmap.n_circles + beatmap.n_sliders + beatmap.n_spinners)
        base_ar, base_od = float(beatmap.ar), float(beatmap.od)

        set_id = int(meta["BeatmapSetID"]) if meta.get("BeatmapSetID", "").isdigit() else None
        beatmaps[str(map_id)] = {
            "id": map_id,
            "beatmapset_id": set_id,
            "related_tags": tags.get(str(set_id), []),
            "mode": "osu",
            "status": "ranked",
            "artist": meta.get("Artist") or "Unknown",
            "title": meta.get("Title") or f"Beatmap {map_id}",
            "creator": meta.get("Creator") or "Unknown",
            "version": meta.get("Version") or "",
            "star_rating": round(nm.stars, 2),
            "bpm": round(float(beatmap.bpm), 2),
            "ar": round(base_ar, 2),
            "od": round(base_od, 2),
            "cs": round(float(beatmap.cs), 2),
            "hp": round(float(beatmap.hp), 2),
            "drain_time": hit_length,
            "total_length": hit_length + 12,
            "max_combo": max_combo,
            "count_circles": int(beatmap.n_circles),
            "count_sliders": int(beatmap.n_sliders),
            "count_spinners": int(beatmap.n_spinners),
            "ranked_date": "2016-01-01T00:00:00+00:00",
            "tags": "",
        }

        # Vary the mod mix across maps so the distribution chart is not four
        # identical 25% slices.  Freedom Dive is pinned to HDDT so the demo
        # always has one headline play.
        pool = [
            ("NM", []),
            ("HD", ["HD"]),
            ("HR", ["HR"]),
            ("HDHR", ["HD", "HR"]),
            ("DT", ["DT"]),
            ("HDDT", ["HD", "DT"]),
        ]
        if map_id == 129891:
            chosen = [
                ("HDDT", ["HD", "DT"]),
                ("HDHR", ["HD", "HR"]),
                ("NM", []),
                ("HR", ["HR"]),
            ]
        else:
            chosen = random.sample(pool, k=4)

        for label, acronyms in chosen:
            mods = canonical(acronyms)
            diff = (
                nm
                if not acronyms
                else rosu.Difficulty(mods=mods.bitmask).calculate(beatmap)
            )
            attrs = {
                "beatmap_id": map_id,
                "mods_sig": mods.sig,
                "star_rating": round(diff.stars, 2),
                "max_combo": int(diff.max_combo or max_combo),
                "aim": round(float(diff.aim or 0.0), 2),
                "speed": round(float(diff.speed or 0.0), 2),
                "reading": reading_value(
                    diff.stars,
                    effective_ar_od(base_ar, base_od, acronyms)[0],
                    acronyms,
                ),
                "flashlight": round(float(diff.flashlight or 0.0), 2),
                "slider_factor": round(float(diff.slider_factor or 0.95), 3),
                "speed_note_count": round(float(diff.speed_note_count or 0.0), 1),
                "ar": effective_ar_od(base_ar, base_od, acronyms)[0],
                "od": effective_ar_od(base_ar, base_od, acronyms)[1],
            }
            attributes.append(attrs)

            # synthetic score
            stars = diff.stars
            accuracy = 99.6 - max(0.0, stars - 5.0) * 0.35 + random.uniform(-0.45, 0.25)
            accuracy = round(max(96.2, min(99.85, accuracy)), 2)
            misses = 0
            if stars > 6.8 and random.random() < 0.25:
                misses = random.choice([1, 2])
            combo_ratio = 1.0 if misses == 0 else random.uniform(0.86, 0.95)
            combo = max(1, int((diff.max_combo or max_combo) * combo_ratio))

            n300, n100, n50, nmiss = counts_for_accuracy(total_objects, accuracy, misses)
            real_acc = (300 * n300 + 100 * n100 + 50 * n50) / (300 * total_objects) * 100
            real_acc = round(real_acc, 2)

            perf = rosu.Performance(
                mods=mods.bitmask,
                accuracy=real_acc,
                misses=nmiss,
                combo=combo,
                lazer=False,
            ).calculate(beatmap)
            pp = round(float(perf.pp), 2)

            days_ago = random.randint(3, 640)
            ended = datetime(2026, 11, 1, tzinfo=timezone.utc) - timedelta(
                days=days_ago, hours=random.randint(0, 23)
            )
            score_id = 9_100_000 + len(scores)
            is_lazer = len(scores) % 7 == 0

            scores.append(
                {
                    "id": score_id,
                    "user_id": 9_990_001,
                    "beatmap_id": map_id,
                    "ruleset": "osu",
                    "mods": [{"acronym": acr} for acr in acronyms] or [],
                    "mods_sig": mods.sig,
                    "pp": pp,
                    "accuracy": real_acc,
                    "max_combo": combo,
                    "n300": n300,
                    "n100": n100,
                    "n50": n50,
                    "nmiss": nmiss,
                    "nkatu": 0,
                    "ngeki": 0,
                    "rank": rank_letter(real_acc, nmiss),
                    "total_score": int(900_000 + pp * 250 + random.randint(0, 5000)),
                    "is_perfect_combo": bool(nmiss == 0 and combo >= (diff.max_combo or max_combo)),
                    "is_lazer": is_lazer,
                    "ended_at": ended.isoformat(timespec="seconds"),
                    "weight": 0.0,
                    "beatmap": beatmaps[str(map_id)],
                    "beatmapset": {
                        "artist": beatmaps[str(map_id)]["artist"],
                        "title": beatmaps[str(map_id)]["title"],
                        "creator": beatmaps[str(map_id)]["creator"],
                        "ranked_date": beatmaps[str(map_id)]["ranked_date"],
                        "tags": "",
                    },
                }
            )

    # weights + profile pp
    scores.sort(key=lambda s: s["pp"], reverse=True)
    for score in scores:
        score["pp"] = round(float(score["pp"]) * DEMO_PP_SCALE, 2)
    for index, score in enumerate(scores):
        score["weight"] = round(0.95**index, 6)
    total_pp = sum(s["pp"] * s["weight"] for s in scores)

    avg_acc = sum(s["accuracy"] for s in scores) / max(1, len(scores))
    history = []
    for i in range(120):
        progress = i / 119
        value = 480 - 300 * progress + random.uniform(-12, 12)
        history.append(max(1, int(value)))

    user = {
        "id": 9_990_001,
        "username": "demo_player",
        "country_code": "CN",
        "avatar_url": None,
        "cover_url": None,
        "pp": round(total_pp, 2),
        "global_rank": 180,
        "country_rank": 6,
        "accuracy": round(avg_acc, 2),
        "play_count": 48_210,
        "play_time": 1_842_000,
        "level": 108.4,
        "total_hits": 2_100_000,
        "maximum_combo": 2_345,
        "is_restricted": False,
        "rank_history": history,
        "monthly_playcounts": [
            {"start_date": f"2025-{m:02d}-01", "count": random.randint(300, 1400)}
            for m in range(1, 13)
        ],
    }

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": (
            "Demo bundle: real .osu files, rosu-pp 4.0.2 (2025-10 algorithm), "
            "synthetic scores. Not a real player."
        ),
        "user": user,
        "beatmaps": beatmaps,
        "scores": scores,
        "attributes": attributes,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"wrote {OUT} | maps={len(beatmaps)} scores={len(scores)} "
        f"attrs={len(attributes)} pp={user['pp']:.2f}"
    )


if __name__ == "__main__":
    main()
