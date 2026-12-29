"""Bounded lookups in osu!'s public rankings. Never extrapolate a player's global rank."""

from __future__ import annotations

from math import ceil

from app.analysis.comparison import MAX_PEERS, RANKING_LIMIT, name_key, rank_window, search_window
from app.osu.auth import OsuAuthError, OsuError, OsuNotFound
from app.osu.parse import parse_user

PAGE_SIZE = 50
EXTRA_BOARDS = 2
REQUESTS_PER_BOARD = 9


def ranking_pages(rank: int | None, user: dict) -> tuple[list[int], str | None]:
    """Use global positions, or the player's regional position as a search anchor."""
    if not rank:
        return [], None
    region = None
    position = rank
    if rank > RANKING_LIMIT:
        country = str(user.get("country_code") or "").upper()
        position = user.get("country_rank")
        if not (
            len(country) == 2
            and country.isascii()
            and country.isalpha()
            and type(position) is int
            and 1 <= position <= RANKING_LIMIT
        ):
            return [], None
        region = country
    start, end = rank_window(position)
    return list(
        range(ceil(start / PAGE_SIZE), ceil(min(end, RANKING_LIMIT) / PAGE_SIZE) + 1)
    ), region


def _other_boards(stats: list[dict], rank: int, skip: str | None):
    """Use active populations as a hint for which page to try, never as sample data."""
    sizes = {}
    for row in stats:
        code = str(row.get("code") or "").upper()
        n = row.get("active_users")
        if (
            len(code) == 2
            and code.isascii()
            and code.isalpha()
            and type(n) is int
            and n >= PAGE_SIZE
        ):
            sizes[code] = n
    total = sum(sizes.values())
    options = []
    for code, size in sizes.items():
        if code == skip:
            continue
        estimated = rank * size / total
        limit = min(size, RANKING_LIMIT)
        # Leave headroom for uneven skill distributions across regions.
        score = abs(estimated - RANKING_LIMIT * 0.65)
        if estimated > RANKING_LIMIT:
            score += RANKING_LIMIT
        options.append((score, code, ceil(limit / PAGE_SIZE), ceil(estimated / PAGE_SIZE)))
    return sorted(options)[:EXTRA_BOARDS]


class PeerSearch:
    """Look up public profiles before downloading any scores or beatmaps."""

    def __init__(self, client, base: dict, stop):
        self.client, self.stop = client, stop
        self.rank = base["rank"]
        self.low, self.high = search_window(self.rank)
        self.ids = {base["id"]}
        self.names = {name_key(base["name"])}
        self.ranks = {self.rank}
        self.people: list[dict] = []
        self.regions: list[str] = []
        self.partial = False

    async def page(self, page: int, region: str | None) -> list[int]:
        if self.stop.is_set():
            return []
        try:
            rows = await self.client.get_performance_ranking(page, region)
        except OsuNotFound:
            return []
        if region and region not in self.regions:
            self.regions.append(region)
        positions = []
        for offset, stats in enumerate(rows[:PAGE_SIZE]):
            raw = stats.get("user") or {}
            if raw.get("is_bot") or raw.get("is_restricted") or not raw.get("id"):
                continue
            user = parse_user({**raw, "statistics": stats})
            if region is None and "global_rank" not in stats:
                user["global_rank"] = (page - 1) * PAGE_SIZE + offset + 1
            rank = user["global_rank"]
            if not rank or rank < 1:
                continue
            positions.append(rank)
            if not self.low <= rank <= self.high or rank in self.ranks:
                continue
            uid, key = str(user["id"]), name_key(user["username"])
            if not user["id"] or not key or uid in self.ids or key in self.names:
                continue
            self.ids.add(uid)
            self.names.add(key)
            self.ranks.add(rank)
            user["country_code"] = user.get("country_code") or region
            self.people.append(user)
        return positions

    async def _search_board(self, code: str, last: int, guess: int) -> None:
        """Binary search a different regional ranking using actual global positions."""
        first, end = 1, last
        page = max(first, min(end, guess))
        visited = set()
        for _ in range(REQUESTS_PER_BOARD):
            if first > end or self.stop.is_set():
                return
            visited.add(page)
            ranks = await self.page(page, code)
            if not ranks or self.rank < min(ranks):
                end = page - 1
            elif self.rank > max(ranks):
                first = page + 1
            else:
                # The target falls on this page. Include neighbours only if the
                # edge is still in range. Stop at 3 local pages or the request cap.
                for candidate, edge in ((page - 1, min(ranks)), (page + 1, max(ranks))):
                    if (
                        1 <= candidate <= last
                        and candidate not in visited
                        and self.low <= edge <= self.high
                        and len(visited) < REQUESTS_PER_BOARD
                    ):
                        visited.add(candidate)
                        await self.page(candidate, code)
                return
            page = (first + end) // 2

    async def find(self, pages: list[int], region: str | None) -> list[dict]:
        try:
            for page in pages:
                if self.stop.is_set():
                    return []
                await self.page(page, region)
            if self.rank > RANKING_LIMIT and not self.stop.is_set():
                if self.low <= RANKING_LIMIT:
                    for page in range(ceil(self.low / PAGE_SIZE), RANKING_LIMIT // PAGE_SIZE + 1):
                        await self.page(page, None)
                if len(self.people) < MAX_PEERS and not self.stop.is_set():
                    countries = await self.client.get_country_ranking()
                    for _, code, last, guess in _other_boards(countries, self.rank, region):
                        if len(self.people) >= MAX_PEERS or self.stop.is_set():
                            break
                        await self._search_board(code, last, guess)
        except OsuAuthError:
            raise
        except OsuError:
            if not self.people:
                raise
            self.partial = True
        self.people.sort(key=lambda p: (abs(p["global_rank"] - self.rank), p["global_rank"]))
        return self.people
