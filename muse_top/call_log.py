"""Tool-call log for Muse Top.

Every tool call the registry runs is appended as one JSON object per
line to ``~/.muse-top/calls.log`` (tune with ``MUSE_TOP_CALLS_LOG_PATH``),
so the agent's work can be audited after the fact: what it ran, with
which arguments, whether it succeeded, and how long it took.

A log entry looks like::

    {"ts": "2026-12-02T13:47:00.123456+00:00", "tool": "web_fetch",
     "args": {"url": "https://example.com"}, "outcome": "ok",
     "result": "Title: Example Domain ...", "duration_ms": 812}

Outcomes: ``ok`` (ran and returned), ``error`` (raised / bad arguments),
``denied`` (a gated tool the approver refused) and ``unknown_tool``
(no tool by that name — nothing ran).

Safety rules, same as the rest of the agent:

- logging never raises and never breaks a tool call — any I/O problem
  is silently swallowed;
- long argument values and long results are truncated, so one huge
  ``write_file`` call cannot flood the log;
- the log rotates when it passes 1 MiB: the old file is kept as
  ``calls.log.1`` (one backup generation only).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_MAX_ARG_CHARS = 200
DEFAULT_MAX_RESULT_CHARS = 500
DEFAULT_MAX_BYTES = 1_048_576  # 1 MiB

OUTCOMES = ("ok", "error", "denied", "unknown_tool")


def _truncate(value: Any, limit: int) -> Any:
    """Truncate a long string value; anything else passes through unchanged."""
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"…(truncated, {len(value)} chars total)"
    return value


def _truncate_args(args: dict, limit: int) -> dict:
    return {str(key): _truncate(value, limit) for key, value in args.items()}


class CallLog:
    """Append-only JSON-lines log of tool calls."""

    def __init__(
        self,
        path: Path,
        max_arg_chars: int = DEFAULT_MAX_ARG_CHARS,
        max_result_chars: int = DEFAULT_MAX_RESULT_CHARS,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        self.path = Path(path)
        self.max_arg_chars = max_arg_chars
        self.max_result_chars = max_result_chars
        self.max_bytes = max_bytes

    def log(
        self,
        name: str,
        args: dict | None,
        outcome: str,
        result: str = "",
        duration_ms: float = 0.0,
    ) -> None:
        """Append one entry. Never raises — a broken log must never break a tool call."""
        try:
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "tool": name,
                "args": _truncate_args(args or {}, self.max_arg_chars),
                "outcome": outcome if outcome in OUTCOMES else "error",
                "result": _truncate(str(result), self.max_result_chars),
                "duration_ms": round(float(duration_ms), 1),
            }
            line = json.dumps(entry, default=str) + "\n"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._rotate_if_needed(len(line))
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(line)
        except Exception:  # noqa: BLE001 — logging must never raise
            pass

    def _rotate_if_needed(self, incoming_bytes: int) -> None:
        """Move the current log to ``calls.log.1`` once it passes max_bytes."""
        try:
            if not self.path.exists():
                return
            if self.path.stat().st_size + incoming_bytes <= self.max_bytes:
                return
            backup = self.path.with_name(self.path.name + ".1")
            if backup.exists():
                backup.unlink()
            self.path.rename(backup)
        except Exception:  # noqa: BLE001 — logging must never raise
            pass

    def recent(self, n: int = 10) -> list[dict]:
        """Return the last ``n`` entries as dicts (newest last).

        Corrupt lines are skipped. An unreadable or missing log returns [].
        """
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            return []
        entries: list[dict] = []
        for line in lines[-n:]:
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                entries.append(parsed)
        return entries

    def count(self) -> int:
        """Number of entries in the log (corrupt lines counted too)."""
        try:
            return sum(1 for _ in self.path.read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError):
            return 0


def timed() -> float:
    """Start a timer for measuring a tool call (monotonic clock)."""
    return time.monotonic()


def elapsed_ms(started: float) -> float:
    """Milliseconds since ``timed()`` was called."""
    return (time.monotonic() - started) * 1000.0
