from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import httpx

from app.config import APP_VERSION, Settings
from app.osu.auth import (
    OsuApiError,
    OsuNotFound,
    RateLimiter,
    TokenProvider,
)
from app.osu.mods import Mods

API_ROOT = "https://osu.ppy.sh"
API_VERSION = "20220705"


class OsuClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http = httpx.AsyncClient(
            base_url=API_ROOT,
            timeout=httpx.Timeout(settings.request_timeout_seconds),
            headers={
                "Accept": "application/json",
                "x-api-version": API_VERSION,
                "User-Agent": f"osu-insight/{APP_VERSION} (local analysis)",
            },
        )
        self._tokens = TokenProvider(settings.osu_client_id, settings.osu_client_secret)
        self._limiter = RateLimiter(settings.rate_limit_per_minute)
        self._retries = max(1, settings.http_retries)

    @property
    def configured(self) -> bool:
        return self._tokens.configured

    def update_credentials(self, client_id: str, client_secret: str) -> None:
        """Apply credentials bound at runtime through the setup guide."""
        self._settings.osu_client_id = client_id
        self._settings.osu_client_secret = client_secret
        self._tokens = TokenProvider(client_id, client_secret)

    async def close(self) -> None:
        await self._http.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Any = None,
        json: Any = None,
        authenticated: bool = True,
    ) -> Any:
        refreshed = False
        last_error: Exception | None = None

        for attempt in range(self._retries):
            await self._limiter.acquire()
            headers: dict[str, str] = {}
            if authenticated:
                token = await self._tokens.get(self._http)
                headers["Authorization"] = f"Bearer {token}"

            try:
                response = await self._http.request(
                    method, path, params=params, json=json, headers=headers
                )
            except httpx.HTTPError as exc:
                last_error = exc
                await self._sleep(attempt)
                continue

            if response.status_code == 401 and authenticated and not refreshed:
                refreshed = True
                self._tokens.invalidate()
                continue

            if response.status_code == 404:
                raise OsuNotFound(f"osu! API 404: {path}")

            if response.status_code == 429 or 500 <= response.status_code < 600:
                last_error = OsuApiError(
                    f"osu! API {response.status_code}: {response.text[:200]}"
                )
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    try:
                        await asyncio.sleep(min(60.0, float(retry_after)))
                    except ValueError:
                        await self._sleep(attempt)
                else:
                    await self._sleep(attempt)
                continue

            if response.status_code >= 400:
                raise OsuApiError(
                    f"osu! API {response.status_code} on {path}: {response.text[:300]}"
                )

            return response.json()

        raise OsuApiError(f"请求失败（已重试 {self._retries} 次）：{path}") from last_error

    async def _sleep(self, attempt: int) -> None:
        await asyncio.sleep(min(30.0, (2**attempt) + random.random()))

    # -- endpoints ---------------------------------------------------------
    async def get_user(self, user: str | int) -> dict[str, Any]:
        ident = str(user)
        if ident.isdigit():
            path = f"/api/v2/users/{ident}/osu"
        else:
            path = f"/api/v2/users/{quote(ident, safe='@')}/osu"
        return await self._request("GET", path)

    async def get_performance_ranking(self, page: int, country: str | None = None) -> list[dict]:
        """Read one public osu!standard performance page, never crawl the leaderboard."""
        params = {"cursor[page]": max(1, min(page, 200))}
        if country:
            params["country"] = country
        data = await self._request("GET", "/api/v2/rankings/osu/performance", params=params)
        return (data.get("ranking") or []) if isinstance(data, dict) else []

    async def get_beatmapset(self, beatmapset_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/v2/beatmapsets/{int(beatmapset_id)}")

    async def get_country_ranking(self) -> list[dict]:
        """Country populations for locating alternative public boards with usable coverage."""
        data = await self._request("GET", "/api/v2/rankings/osu/country")
        return (data.get("ranking") or []) if isinstance(data, dict) else []

    async def get_best_scores(self, user_id: int, limit: int = 100) -> list[dict[str, Any]]:
        payload = await self._request(
            "GET",
            f"/api/v2/users/{user_id}/scores/best",
            params={"mode": "osu", "limit": max(1, min(100, limit)), "legacy_only": 0},
        )
        return payload if isinstance(payload, list) else []

    async def get_scores_page(
        self,
        user_id: int,
        score_type: str,
        *,
        limit: int = 100,
        offset: int = 0,
        include_fails: bool = False,
    ) -> list[dict[str, Any]]:
        """One page of ``scores/best`` or ``scores/recent``.

        The public API caps best at 200 entries and recent at 100, regardless
        of the requested limit; deeper offsets simply return an empty list.
        """
        params: dict[str, Any] = {
            "mode": "osu",
            "limit": max(1, min(100, limit)),
            "offset": max(0, offset),
            "legacy_only": 0,
        }
        if score_type == "recent" and include_fails:
            params["include_fails"] = 1
        payload = await self._request(
            "GET",
            f"/api/v2/users/{user_id}/scores/{score_type}",
            params=params,
        )
        return payload if isinstance(payload, list) else []

    async def get_scores_extended(
        self,
        user_id: int,
        *,
        best_pages: int = 2,
        recent_limit: int = 0,
        on_page: Callable[[list[dict]], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Best scores only (up to 200), de-duplicated by score id.

        Recent plays are intentionally excluded: they are a separate, much
        smaller window and would mix non-best attempts into the pool.
        """
        collected: list[dict[str, Any]] = []
        seen: set[Any] = set()

        def add(rows: list[dict[str, Any]]) -> None:
            for row in rows:
                score_id = row.get("id")
                key = score_id if score_id is not None else id(row)
                if key in seen:
                    continue
                seen.add(key)
                collected.append(row)

        for page in range(best_pages):
            rows = await self.get_scores_page(
                user_id, "best", limit=100, offset=page * 100
            )
            add(rows)
            if rows and on_page:
                on_page(list(collected))
            if len(rows) < 100:
                break

        if recent_limit > 0:
            rows = await self.get_scores_page(
                user_id,
                "recent",
                limit=min(100, recent_limit),
                include_fails=False,
            )
            add(rows)

        return collected

    async def get_beatmaps(self, ids: list[int]) -> list[dict[str, Any]]:
        if not ids:
            return []
        params = [("ids[]", str(i)) for i in ids]
        payload = await self._request("GET", "/api/v2/beatmaps", params=params)
        if isinstance(payload, dict):
            return payload.get("beatmaps") or []
        return payload if isinstance(payload, list) else []

    async def get_attributes(
        self, beatmap_id: int, mods: Mods, ruleset: str = "osu"
    ) -> dict[str, Any]:
        body = {"mods": mods.to_api(), "ruleset": ruleset}
        return await self._request(
            "POST", f"/api/v2/beatmaps/{beatmap_id}/attributes", json=body
        )

    async def get_me(self) -> dict[str, Any]:
        return await self._request("GET", "/api/v2/me/osu")
