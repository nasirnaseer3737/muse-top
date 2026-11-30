"""Daily briefing for Muse Top — stdlib only.

One command that pulls the day together: what is due today, what is
overdue, what is coming up, what the agent remembers, what was talked
about recently, and how many email / social drafts are waiting for a
human to review. Read-only — it never runs a task, sends anything, or
changes a file.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .schedule import Scheduler, parse_when

_MAX_HISTORY_LINES = 3
_MAX_MESSAGE_CHARS = 120
_MAX_UPCOMING = 3


def count_saved_drafts(directory: Path, pattern: str) -> int:
    """Count saved draft files (valid JSON, status ``"draft"``).

    Corrupt files and files with any other status are skipped, not
    counted — a broken file is not a draft waiting for review.
    """
    directory = Path(directory)
    if not directory.exists():
        return 0
    count = 0
    for path in directory.glob(pattern):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(data, dict) and data.get("status") == "draft":
            count += 1
    return count


def _format_task(task: dict) -> str:
    when = parse_when(task["when"])
    when_text = when.strftime("%H:%M") if when else task["when"]
    return f"- {when_text} | {task['task']}"


def build_briefing(
    memory,
    scheduler: Scheduler,
    history,
    drafts_dir: Path,
    posts_dir: Path,
    now: datetime | None = None,
) -> str:
    """Build the daily briefing text from the agent's current state.

    ``memory`` needs ``.all()`` (a dict of facts); ``history`` needs
    ``.turns()`` (a list of ``(role, text)`` pairs, oldest first).
    """
    now = now or datetime.now()
    today = now.date()
    lines = [f"Daily briefing — {now.strftime('%A, %d %B %Y')}"]

    # --- Today: overdue, due today, completed today ------------------
    pending = scheduler.pending()
    overdue = []
    due_today = []
    upcoming = []
    for task in pending:
        when = parse_when(task["when"])
        if when is None:
            continue
        if when <= now:
            overdue.append(task)
        elif when.date() == today:
            due_today.append(task)
        else:
            upcoming.append(task)
    done_today = scheduler.completed_today(now=now)

    lines.append("")
    lines.append("Today:")
    if not overdue and not due_today and not done_today:
        lines.append("- Nothing on the schedule today — a clear day.")
    if overdue:
        lines.append(f"- {len(overdue)} overdue task(s):")
        for task in overdue:
            when = parse_when(task["when"])
            when_text = (
                when.strftime("%a %d %b, %H:%M") if when else task["when"]
            )
            lines.append(f"  - {when_text} | {task['task']}")
    if due_today:
        lines.append(f"- {len(due_today)} task(s) due later today:")
        for task in due_today:
            lines.append(f"  {_format_task(task)}")
    if done_today:
        lines.append(f"- {len(done_today)} task(s) already done today:")
        for task in done_today:
            lines.append(f"  - {task['task']}")

    # --- Coming up ----------------------------------------------------
    lines.append("")
    lines.append("Coming up:")
    if not upcoming:
        lines.append("- Nothing scheduled after today.")
    else:
        for task in upcoming[:_MAX_UPCOMING]:
            when = parse_when(task["when"])
            when_text = (
                when.strftime("%a %d %b, %H:%M") if when else task["when"]
            )
            lines.append(f"- {when_text} | {task['task']}")
        if len(upcoming) > _MAX_UPCOMING:
            lines.append(f"- ... and {len(upcoming) - _MAX_UPCOMING} more.")

    # --- Remembered facts ---------------------------------------------
    lines.append("")
    lines.append("Remembered:")
    facts = memory.all() if hasattr(memory, "all") else {}
    if not facts:
        lines.append("- No facts remembered yet.")
    else:
        for key in sorted(facts):
            lines.append(f"- {key}: {facts[key]}")

    # --- Recent conversation ------------------------------------------
    lines.append("")
    lines.append("Recent conversation:")
    user_messages = [
        text for role, text in history.turns() if role == "User"
    ][-_MAX_HISTORY_LINES:]
    if not user_messages:
        lines.append("- No conversation yet.")
    else:
        for text in user_messages:
            snippet = " ".join(text.split())
            if len(snippet) > _MAX_MESSAGE_CHARS:
                snippet = snippet[: _MAX_MESSAGE_CHARS - 3].rstrip() + "..."
            lines.append(f"- You: {snippet}")

    # --- Drafts waiting for a human -----------------------------------
    email_count = count_saved_drafts(drafts_dir, "draft-*.json")
    post_count = count_saved_drafts(posts_dir, "post-draft-*.json")
    lines.append("")
    lines.append("Waiting for you:")
    if not email_count and not post_count:
        lines.append("- No drafts waiting for review.")
    else:
        if email_count:
            lines.append(
                f"- {email_count} email draft(s) waiting for review."
            )
        if post_count:
            lines.append(
                f"- {post_count} social post draft(s) waiting for review."
            )

    return "\n".join(lines)
