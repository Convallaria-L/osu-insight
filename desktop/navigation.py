"""Navigation state independent of short-lived Qt widgets."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic
from urllib.parse import unquote


def player_name(text: str) -> str:
    """Accept a display name, ID, @handle or an osu! profile URL."""
    text = text.strip()
    profile = re.fullmatch(
        r"(?:https?://)?osu\.ppy\.sh/(?:users|u)/([^/?#]+)(?:/[^?#]*)?(?:[?#].*)?",
        text,
        re.I,
    )
    name = unquote(profile[1]) if profile else text
    name = name.lstrip("@").strip()
    if (
        not name
        or len(name) > 64
        or name in {".", ".."}
        or re.search(r"[/\\?#:@\x00-\x1f]", name)
        or (name.isdigit() and (not name.isascii() or int(name) > 2**63 - 1))
    ):
        return ""
    return name


@dataclass
class AnalysisTask:
    """A running job can be detached from the current view, then reopened."""

    job_id: str
    key: str
    title: str
    subject: str
    load: Callable[[dict], dict]
    retry: Callable[[], None]
    cache: Callable[[], None] | None = None
    started: float = field(default_factory=monotonic)
    job: dict = field(default_factory=dict)
    poll_failures: int = 0

    @property
    def finished(self) -> bool:
        return self.job.get("status") in {"done", "failed", "cancelled", "disconnected"}

    @property
    def elapsed(self) -> str:
        minutes, seconds = divmod(int(monotonic() - self.started), 60)
        return f"{minutes:02}:{seconds:02}"
