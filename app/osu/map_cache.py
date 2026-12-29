"""Local beatmap (.osu) resolution with concurrent downloads.

Resolution order:
    data/offline_maps/<id>.osu   (exported from lazer Realm, fully offline)
    stable Songs index           (optional, passed in by the caller)
    data/lazer_maps/<id>.osu     (download cache)
    https://osu.ppy.sh/osu/<id>  (only when allow_download is true)

Downloads run in a small thread pool because a first-time analysis of a new
player can miss the whole Top100; sequential fetches took ~100 seconds.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from uuid import uuid4

import httpx

from app.config import APP_VERSION, ROOT

OFFLINE_MAPS = ROOT / "data" / "offline_maps"
MAP_CACHE = ROOT / "data" / "lazer_maps"
USER_AGENT = f"osu-insight/{APP_VERSION} (beatmap cache)"

DEFAULT_WORKERS = max(1, int(os.environ.get("OSU_INSIGHT_MAP_WORKERS", "6")))
MIN_OSU_BYTES = 500
DOWNLOAD_ATTEMPTS = 3


def cached_map(beatmap_id: int, index: dict[str, str] | None = None) -> Path | None:
    """Return an already-available .osu without touching the network."""
    offline = OFFLINE_MAPS / f"{beatmap_id}.osu"
    if offline.exists() and offline.stat().st_size > MIN_OSU_BYTES:
        return offline

    if index:
        stable = index.get(str(beatmap_id))
        if stable:
            path = Path(stable)
            if path.exists():
                return path

    download = MAP_CACHE / f"{beatmap_id}.osu"
    if download.exists() and download.stat().st_size > MIN_OSU_BYTES:
        return download
    return None


def download_map(beatmap_id: int, *, client: httpx.Client | None = None) -> Path | None:
    """Fetch one .osu into the download cache. Never raises.

    The website can transiently return 429/5xx or drop a connection when a
    fresh API analysis downloads many maps. Retry a few times with backoff so
    one failed map does not silently lose its pp components and modded SR.
    """
    target = MAP_CACHE / f"{beatmap_id}.osu"
    content: bytes | None = None
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            request = client.get if client is not None else httpx.get
            response = request(
                f"https://osu.ppy.sh/osu/{beatmap_id}",
                timeout=30,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
            status = int(response.status_code)
            if status == 429 or 500 <= status < 600:
                if attempt < DOWNLOAD_ATTEMPTS:
                    delay = 0.8 * attempt
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            delay = min(10.0, float(retry_after))
                        except ValueError:
                            pass
                    time.sleep(delay)
                    continue
                return None
            response.raise_for_status()
            content = response.content
            break
        except (httpx.TimeoutException, httpx.TransportError):
            if attempt < DOWNLOAD_ATTEMPTS:
                time.sleep(0.8 * attempt)
                continue
            return None
        except Exception:
            return None

    if not content or len(content) <= MIN_OSU_BYTES:
        return None

    MAP_CACHE.mkdir(parents=True, exist_ok=True)
    # Two background analyses can be resolving the same map simultaneously.
    temp = target.with_suffix(f".{uuid4().hex}.part")
    try:
        temp.write_bytes(content)
        temp.replace(target)
    except OSError:
        return cached_map(beatmap_id)
    finally:
        temp.unlink(missing_ok=True)
    return target


def resolve_maps(
    beatmap_ids: list[int] | set[int],
    *,
    index: dict[str, str] | None = None,
    allow_download: bool = True,
    workers: int = DEFAULT_WORKERS,
    cancelled: Callable[[], bool] | None = None,
    client: httpx.Client | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[int, Path]:
    """Resolve many beatmap ids, downloading the missing ones concurrently."""
    resolved: dict[int, Path] = {}
    pending: list[int] = []

    for beatmap_id in {int(value) for value in beatmap_ids if value}:
        found = cached_map(beatmap_id, index)
        if found:
            resolved[beatmap_id] = found
        elif allow_download:
            pending.append(beatmap_id)

    total = len(resolved) + len(pending)
    if progress:
        progress(len(resolved), total)
    if not pending:
        return resolved

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pending)))) as pool:
        def resolve_one(beatmap_id):
            if cancelled and cancelled():
                return None
            if client is not None:
                return download_map(beatmap_id, client=client)
            return download_map(beatmap_id)

        futures = {pool.submit(resolve_one, beatmap_id): beatmap_id for beatmap_id in pending}
        for remaining, future in enumerate(as_completed(futures), 1):
            beatmap_id = futures[future]
            try:
                path = future.result()
            except Exception:  # noqa: BLE001 - one bad map must not kill the batch
                path = None
            if path:
                resolved[beatmap_id] = path
            if progress and not (cancelled and cancelled()):
                progress(total - len(pending) + remaining, total)

    return resolved
