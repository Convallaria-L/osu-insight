"""Build demo/bundle.json with synthetic scores on eight ranked beatmaps.

Build osu-pp-bridge first. rosu-pp supplies beatmap metadata and a reproducible
set of synthetic plays. The bundled pp engine scores them offline at build time.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.bridge import bridge_command  # noqa: E402
from app.demo import DEMO_ENGINE  # noqa: E402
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


def score_demo(scores: list[dict], attributes: list[dict], files: dict[int, Path]) -> float:
    """Store the actual per-play result and FC estimate, with no local file paths."""
    batch = [
        {
            "beatmap_path": str(files[s["beatmap_id"]]),
            "beatmap_id": s["beatmap_id"],
            "mods_json": json.dumps(s["mods"]),
            "accuracy": s["accuracy"] / 100,
            "is_legacy": not s["is_lazer"],
            **{k: s[k] for k in ("n300", "n100", "n50", "nmiss", "max_combo", "total_score")},
        }
        for s in scores
    ]
    proc = subprocess.run(
        bridge_command([]), input=json.dumps({"scores": batch}), capture_output=True,
        encoding="utf8", timeout=120, check=True,
    )
    lookup = {(a["beatmap_id"], a["mods_sig"]): a for a in attributes}
    for play, result in zip(scores, json.loads(proc.stdout)["results"], strict=True):
        if result.get("error") or result["beatmap_id"] != play["beatmap_id"]:
            raise ValueError("Incomplete demo pp batch")
        for key in ("pp", "pp_aim", "pp_speed", "pp_reading", "pp_accuracy", "pp_fc"):
            play[key] = result[key]
        attrs = lookup[play["beatmap_id"], play["mods_sig"]]
        attrs["star_rating"] = result["stars"]
        for key in ("max_combo", "aim", "speed", "reading", "flashlight", "slider_factor"):
            attrs[key] = result[key]

    scores.sort(key=lambda s: s["pp"], reverse=True)
    for i, score in enumerate(scores):
        score["weight"] = round(0.95**i, 6)
    return round(sum(s["pp"] * 0.95**i for i, s in enumerate(scores)), 2)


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
    import rosu_pp_py as rosu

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
        if map_id == 129891:
            chosen = [
                ("HDDT", ["HD", "DT"]),
                ("HDHR", ["HD", "HR"]),
                ("NM", []),
                ("HR", ["HR"]),
            ]
        else:
            chosen = random.sample(MOD_SETS, k=4)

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
                    # Tags are stored once on the parent beatmap.
                    "beatmap": {
                        k: v for k, v in beatmaps[str(map_id)].items() if k != "related_tags"
                    },
                    "beatmapset": {
                        "artist": beatmaps[str(map_id)]["artist"],
                        "title": beatmaps[str(map_id)]["title"],
                        "creator": beatmaps[str(map_id)]["creator"],
                        "ranked_date": beatmaps[str(map_id)]["ranked_date"],
                        "tags": "",
                    },
                }
            )

    total_pp = score_demo(
        scores, attributes, {s["beatmap_id"]: DEMO_DIR / f"{s['beatmap_id']}.osu" for s in scores}
    )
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
        "maximum_combo": max(s["max_combo"] for s in scores),
        "is_restricted": False,
        "rank_history": history,
        "monthly_playcounts": [
            {"start_date": f"2025-{m:02d}-01", "count": random.randint(300, 1400)}
            for m in range(1, 13)
        ],
    }

    history[-1] = user["global_rank"]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": f"Synthetic scores on eight ranked maps, scored with {DEMO_ENGINE}.",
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
