"""Cache osu! beatmap-page related tags for Top100 maps.

The beatmap page shows related tags such as:
    skillset/jumps, streams/flow aim, streams/bursts, skillset/alt

These are not the mapper-authored \".osu Tags\" field. The API exposes them as
`related_tags` on GET /beatmapsets/{id}. This script caches them for the maps
used by local/API analyses.

Usage:
    python scripts/fetch_related_tags.py
    python scripts/fetch_related_tags.py --from-local data/local_official.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.osu.related_tags import CACHE, extract_tags, load_cache, save_cache  # noqa: E402
from scripts.reconcile_api import api_get, get_token  # noqa: E402


def collect_ids(paths: list[Path]) -> set[int]:
    ids: set[int] = set()
    for path in paths:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for play in data.get("top_plays") or []:
            if play.get("beatmapset_id"):
                ids.add(int(play["beatmapset_id"]))
        for row in data.get("rows") or []:
            if row.get("beatmapset_id"):
                ids.add(int(row["beatmapset_id"]))
    return ids


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-local", type=Path, default=ROOT / "data" / "local_official.json")
    parser.add_argument("--from-api", type=Path, default=ROOT / "data" / "api_reconcile_38970666.json")
    parser.add_argument("--ids", default="", help="comma-separated beatmapset ids")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--sleep", type=float, default=1.05)
    args = parser.parse_args()

    if not settings.osu_client_id or not settings.osu_client_secret:
        print("ERROR: OSU_CLIENT_ID / OSU_CLIENT_SECRET missing", file=sys.stderr)
        return 2

    ids = collect_ids([args.from_local, args.from_api])
    if args.ids:
        ids.update(int(value) for value in args.ids.split(",") if value.strip().isdigit())
    if not ids:
        print("no beatmapset ids found", file=sys.stderr)
        return 2

    cache = load_cache()
    missing = sorted(item for item in ids if args.force or str(item) not in cache)
    print(f"beatmapsets: {len(ids)}; cached: {len(ids) - len(missing)}; fetch: {len(missing)}")
    if not missing:
        print(f"cache: {CACHE}")
        return 0

    token = get_token(settings.osu_client_id, settings.osu_client_secret)
    errors = 0
    for index, beatmapset_id in enumerate(missing, 1):
        try:
            data = api_get(token, f"/beatmapsets/{beatmapset_id}")
            tags = extract_tags(data)
            cache[str(beatmapset_id)] = tags
            save_cache(cache)
            print(f"[{index}/{len(missing)}] {beatmapset_id}: {len(tags)} tags")
        except Exception as exc:
            errors += 1
            print(f"[{index}/{len(missing)}] {beatmapset_id}: ERROR {exc}", file=sys.stderr)
        if index < len(missing):
            time.sleep(max(0.1, args.sleep))

    print(f"wrote: {CACHE}; errors: {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
