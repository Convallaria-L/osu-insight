"""Navigation state independent of short-lived Qt widgets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic

from app.osu.identity import player_name

__all__ = ["AnalysisTask", "player_name"]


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
    live_query: str = ""
    live_scroll: int = 0
    live_anchor: int | None = None

    @property
    def finished(self) -> bool:
        return self.job.get("status") in {"done", "failed", "cancelled", "disconnected"}

    @property
    def elapsed(self) -> str:
        minutes, seconds = divmod(int(monotonic() - self.started), 60)
        return f"{minutes:02}:{seconds:02}"
