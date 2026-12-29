"""Optional, short-lived progress channel for the windowless local importer.

The importer runs in a separate process. A console is not guaranteed on Windows,
so the parent supplies a private temporary directory for this invocation only.
Only the latest stage and the currently displayed player's preview are retained.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from threading import Event, Thread, Timer

from app.live import compact_profile

_CHANNEL = "OSU_INSIGHT_IMPORT_CHANNEL"
_MODE = "OSU_INSIGHT_IMPORT_MODE"


class ImportProgress:
    def __init__(self) -> None:
        raw = os.environ.get(_CHANNEL)
        self.path = Path(raw) / "current.json" if raw else None
        self.mode = "all" if os.environ.get(_MODE) == "all" else "official"
        self.index = 0
        self.total = 1
        self.sequence = 0
        self.preview = None
        self.preview_revision = 0

    def player(self, index: int, total: int) -> None:
        self.index, self.total = index, total
        self.report(0, "读取本地成绩")

    def report(self, fraction: float, message: str, preview: dict | None = None) -> None:
        if not self.path:
            return
        # Keep the most active player's report on screen as other accounts run.
        if preview is not None and self.index == 0:
            self.preview = preview
            self.preview_revision += 1
        if self.total > 1:
            message = f"{self.index + 1}/{self.total} · {message}"
        self.sequence += 1
        state = {
            "seq": self.sequence,
            "progress": 0.08 + 0.90 * ((self.index + fraction) / self.total),
            "message": message,
            "revision": self.preview_revision,
            "preview": self.preview,
        }
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf8")
            tmp.replace(self.path)
        except OSError:
            # Reporting is optional, including when the parent has closed.
            pass

    def profile(self, data: dict, fraction: float, message: str, **more) -> None:
        if not self.path:
            return
        self.report(fraction, message, {**compact_profile(data, cached=False), **more})


def stream_scores(command, expected: int, on_batch, *, timeout: float = 3600) -> dict:
    """Collect ordered batches without holding a second full JSON string in memory."""
    rows = []
    expired = Event()
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        [*command, "--stream"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=errors,
        text=True,
        encoding="utf8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        def expire():
            expired.set()
            process.kill()

        timer = Timer(timeout, expire)
        timer.daemon = True
        timer.start()
        try:
            for line in process.stdout:
                if not line.strip():
                    continue
                # Older bridges ignore the flag and print a single indented document.
                if line.strip() == "{":
                    line += process.stdout.read()
                batch = json.loads(line)["results"]
                if not isinstance(batch, list) or len(rows) + len(batch) > expected:
                    raise ValueError("invalid pp batch length")
                start = len(rows)
                rows.extend(batch)
                on_batch(start, batch)
            code = process.wait()
        except BaseException:
            process.kill()
            raise
        finally:
            timer.cancel()
            timer.join()
            if expired.is_set():
                raise subprocess.TimeoutExpired(command, timeout)

        if code not in (0, 1) or len(rows) != expected:
            errors.seek(0)
            detail = errors.read(1200).decode("utf-8", errors="replace")
            raise RuntimeError(f"bridge failed ({code}), {len(rows)}/{expected} scores: {detail}")
    return {"results": rows}


def run_import(command, *, mode, progress, publish, **kwargs) -> subprocess.CompletedProcess:
    """Forward changing snapshots while retaining subprocess timeout and error handling."""
    try:
        channel = tempfile.TemporaryDirectory(prefix="osu-insight-", ignore_cleanup_errors=True)
    except OSError:
        return subprocess.run(command, check=False, **kwargs)
    with channel as folder:
        env = {**os.environ, _CHANNEL: folder, _MODE: mode}
        path = Path(folder) / "current.json"
        finished = Event()

        def forward():
            last = revision = 0
            while True:
                stopping = finished.wait(0.25)
                try:
                    data = json.loads(path.read_text(encoding="utf8"))
                    if data["seq"] > last:
                        last = data["seq"]
                        progress(data["progress"], data["message"])
                        if data["revision"] > revision:
                            revision = data["revision"]
                            publish(data["preview"])
                except (OSError, ValueError, KeyError):
                    pass
                if stopping:
                    break

        worker = Thread(target=forward, name="local-analysis-progress", daemon=True)
        worker.start()
        try:
            return subprocess.run(command, check=False, env=env, **kwargs)
        finally:
            finished.set()
            worker.join()
