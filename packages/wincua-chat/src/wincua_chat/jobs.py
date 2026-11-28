"""In-memory chat jobs (HTTP POST returns immediately; UI polls)."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Literal

JobStatus = Literal["running", "done", "error"]


@dataclass
class ChatJob:
    id: str
    user_message: str
    status: JobStatus = "running"
    error: str | None = None
    steps: int = 0
    ok: bool = False
    messages: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None


class JobStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, ChatJob] = {}

    def create(self, user_message: str) -> ChatJob:
        job = ChatJob(id=secrets.token_urlsafe(12), user_message=user_message)
        with self._lock:
            self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> ChatJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def append_message(self, job_id: str, msg: dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.messages.append(msg)

    def finish(self, job_id: str, *, ok: bool, error: str | None, steps: int) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job.ok = ok
            job.error = error
            job.steps = steps
            job.finished_at = time.time()
            job.status = "done" if ok and not error else "error"


def effective_driver_allow(cfg: Any, cli_allow: list[str]) -> list[str]:
    """Merge CLI, driver, MCP, and sensible browser defaults for the MCP child."""
    driver = list(getattr(cfg.driver, "allow", None) or [])
    mcp_extra: list[str] = []
    raw = getattr(cfg, "raw", None) or {}
    if isinstance(raw.get("mcp"), dict):
        mcp_extra = list(raw["mcp"].get("allow") or [])
    defaults = [
        "calc.exe",
        "CalculatorApp.exe",
        "ApplicationFrameHost.exe",
        "msedge.exe",
        "chrome.exe",
    ]
    seen: set[str] = set()
    out: list[str] = []
    for entry in [*cli_allow, *driver, *mcp_extra, *defaults]:
        key = entry.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(entry.strip())
    return out