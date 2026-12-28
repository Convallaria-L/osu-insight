from __future__ import annotations

import asyncio
import time

import httpx


class OsuError(RuntimeError):
    pass


class OsuAuthError(OsuError):
    pass


class OsuNotFound(OsuError):
    pass


class OsuApiError(OsuError):
    pass


class TokenProvider:
    """Client-credentials token with a small safety margin before expiry."""

    TOKEN_URL = "https://osu.ppy.sh/oauth/token"

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return bool(self._client_id and self._client_secret)

    def invalidate(self) -> None:
        self._token = None

    async def get(self, http: httpx.AsyncClient) -> str:
        async with self._lock:
            if self._token and time.monotonic() < self._expires_at:
                return self._token
            if not self.configured:
                raise OsuAuthError(
                    "未配置 OSU_CLIENT_ID / OSU_CLIENT_SECRET。"
                    "请在 osu! 账号设置中注册 OAuth 应用，并写入 .env。"
                )
            response = await http.post(
                self.TOKEN_URL,
                data={
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "grant_type": "client_credentials",
                    "scope": "public",
                },
                headers={"Accept": "application/json"},
                timeout=30.0,
            )
            if response.status_code >= 400:
                raise OsuAuthError(
                    f"获取 access token 失败（HTTP {response.status_code}）："
                    f"{response.text[:200]}"
                )
            data = response.json()
            token = data.get("access_token")
            if not token:
                raise OsuAuthError("token 响应中没有 access_token")
            expires_in = int(data.get("expires_in") or 86400)
            self._token = token
            self._expires_at = time.monotonic() + max(60, expires_in - 300)
            return token


class RateLimiter:
    """Global async limiter that enforces a minimum interval between requests."""

    def __init__(self, per_minute: int = 60) -> None:
        self._interval = 60.0 / max(1, per_minute)
        self._lock = asyncio.Lock()
        self._next_at = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._next_at - now
            if wait > 0:
                await asyncio.sleep(wait)
                now = time.monotonic()
            self._next_at = now + self._interval
