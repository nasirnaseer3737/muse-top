"""Tool registry for Muse Top.

A tool is a named Python function with a short description. The agent
asks the LLM to emit ``CALL <name> <json-args>`` lines; the registry
executes them and returns the result as text. New tools register with
one decorator — see the built-ins at the bottom.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable


from .approval import Approver
from .briefing import build_briefing
from .call_log import CallLog, elapsed_ms, timed
from .email_draft import create_draft, list_drafts
from .files import read_file, write_file
from .history import History
from .leads import score_leads_file
from .outreach import draft_outreach_file
from .schedule import Scheduler
from .seo import audit_seo_url
from .social import draft_post, list_posts
from .web import fetch_url


@dataclass
class Tool:
    name: str
    description: str
    func: Callable[..., str]
    # True when the tool changes persistent state (files, memory, future
    # work). The registry asks the approver before running such a tool.
    needs_approval: bool = False


class ToolRegistry:
    def __init__(
        self, approver: Approver | None = None, logger: CallLog | None = None
    ) -> None:
        self._tools: dict[str, Tool] = {}
        # None = deny every gated call (safe default). Set one with
        # set_approver() or pass it to build_default_registry().
        self._approver = approver
        # None = no logging. Set one with set_logger() or pass it to
        # build_default_registry().
        self._logger = logger

    def set_approver(self, approver: Approver | None) -> None:
        """Set (or clear, with None) the approver for gated tools."""
        self._approver = approver

    def set_logger(self, logger: CallLog | None) -> None:
        """Set (or clear, with None) the tool-call log."""
        self._logger = logger

    def tool(self, name: str, description: str, needs_approval: bool = False):
        """Decorator to register a function as a tool."""

        def decorator(func: Callable[..., str]) -> Callable[..., str]:
            self._tools[name] = Tool(
                name=name,
                description=description,
                func=func,
                needs_approval=needs_approval,
            )
            return func

        return decorator

    def register(
        self,
        name: str,
        description: str,
        func: Callable[..., str],
        needs_approval: bool = False,
    ) -> None:
        self._tools[name] = Tool(
            name=name, description=description, func=func,
            needs_approval=needs_approval,
        )

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def describe(self) -> str:
        """Tool list formatted for inclusion in an LLM prompt.

        Gated tools are marked "(needs approval)" so the LLM — and the
        human reading the list — knows they ask before running.
        """
        if not self._tools:
            return "No tools available."
        lines = []
        for name in self.names():
            tool = self._tools[name]
            suffix = " (needs approval)" if tool.needs_approval else ""
            lines.append(f"- {tool.name}: {tool.description}{suffix}")
        return "\n".join(lines)

    def _is_approved(self, name: str, args: dict) -> bool:
        """Ask the approver; no approver, or a failing one, means denied."""
        if self._approver is None:
            return False
        try:
            return bool(self._approver(name, args))
        except Exception:  # noqa: BLE001 — a broken approver must never let a gated tool through
            return False

    def _log(self, name: str, args: dict, outcome: str, result: str, started: float) -> None:
        """Record one call in the log. A broken log never breaks the call."""
        if self._logger is None:
            return
        try:
            self._logger.log(name, args, outcome, result, elapsed_ms(started))
        except Exception:  # noqa: BLE001 — logging must never raise
            pass

    def call(self, name: str, args: dict | None = None) -> str:
        """Execute a tool by name. Unknown tools and errors return text, never raise.

        A tool marked needs_approval only runs when the approver says
        yes; otherwise it returns a "needs approval" message and the
        tool function is never called.

        Every call — run, denied, unknown or errored — is logged when
        a logger is set (see muse_top/call_log.py).
        """
        started = timed()
        tool = self._tools.get(name)
        if tool is None:
            result = f"Error: no tool named '{name}'."
            self._log(name, args or {}, "unknown_tool", result, started)
            return result
        args = args or {}
        if tool.needs_approval and not self._is_approved(name, args):
            result = f"Tool '{name}' needs approval — not run."
            self._log(name, args, "denied", result, started)
            return result
        try:
            result = tool.func(**args)
        except TypeError as exc:
            result = f"Error calling '{name}': bad arguments ({exc})."
            self._log(name, args, "error", result, started)
            return result
        except Exception as exc:  # noqa: BLE001 — tools must never crash the agent
            result = f"Error calling '{name}': {exc}."
            self._log(name, args, "error", result, started)
            return result
        result = str(result)
        self._log(name, args, "ok", result, started)
        return result


def build_default_registry(
    memory, config=None, history=None, approver: Approver | None = None,
    logger: CallLog | None = None,
) -> ToolRegistry:
    """Registry with the Day-1 built-in tools.

    Tools that change persistent state are marked needs_approval:
    ``remember_fact`` (memory), ``write_file`` (files), ``schedule``
    and ``cancel_task`` (future work). Draft tools (``draft_email``,
    ``draft_outreach``, ``draft_post``) stay ungated on purpose — they
    only create reviewable drafts and never send or post anything.
    With no approver, a gated tool is denied (safe default); pass an
    approver (or ``auto_approver``) to allow them.

    Every call is logged to the tool-call log (``config.calls_log_path``,
    ``~/.muse-top/calls.log`` by default, ``MUSE_TOP_CALLS_LOG_PATH`` to
    move it) unless an explicit ``logger`` is passed. With no config
    and no explicit logger, logging is off — that is the tests' path,
    so test calls never land in the real log.
    """
    if logger is None and config is not None:
        logger = CallLog(config.calls_log_path)
    registry = ToolRegistry(approver=approver, logger=logger)

    @registry.tool("get_current_time", "Returns the current date and time.")
    def _get_current_time() -> str:
        return datetime.now().strftime("%A, %d %B %Y, %H:%M %Z")

    @registry.tool(
        "web_fetch",
        "Fetch a web page and return its title + readable text. Args: url.",
    )
    def _web_fetch(url: str) -> str:
        timeout = getattr(config, "web_timeout_seconds", 15) if config else 15
        max_bytes = getattr(config, "web_max_bytes", 512_000) if config else 512_000
        return fetch_url(url, timeout_seconds=timeout, max_bytes=max_bytes)

    @registry.tool(
        "remember_fact",
        "Remember a fact. Args: key, value.",
        needs_approval=True,
    )
    def _remember_fact(key: str, value: str) -> str:
        memory.remember(key, value)
        return f"Remembered: {key} = {value}"

    @registry.tool("recall_fact", "Recall a remembered fact. Args: key.")
    def _recall_fact(key: str) -> str:
        value = memory.recall(key)
        if value is None:
            return f"No fact remembered for '{key}'."
        return f"{key} = {value}"

    @registry.tool(
        "read_file",
        "Read a text file inside the agent workspace. Args: path (relative to the workspace).",
    )
    def _read_file(path: str) -> str:
        workspace = getattr(config, "workspace_dir", None) if config else None
        if workspace is None:
            workspace = Path.home() / ".muse-top" / "workspace"
        max_bytes = getattr(config, "file_max_bytes", 64_000) if config else 64_000
        return read_file(workspace, path, max_bytes=max_bytes)

    @registry.tool(
        "write_file",
        "Write text to a file inside the agent workspace (creates folders). Args: path (relative to the workspace), content.",
        needs_approval=True,
    )
    def _write_file(path: str, content: str) -> str:
        workspace = getattr(config, "workspace_dir", None) if config else None
        if workspace is None:
            workspace = Path.home() / ".muse-top" / "workspace"
        return write_file(workspace, path, content)

    @registry.tool(
        "draft_email",
        "Build an email draft and save it — never sends. Args: to, subject, body, cc (optional), bcc (optional).",
    )
    def _draft_email(
        to, subject: str, body: str = "", cc=None, bcc=None
    ) -> str:
        drafts_dir = getattr(config, "drafts_dir", None) if config else None
        if drafts_dir is None:
            drafts_dir = Path.home() / ".muse-top" / "drafts"
        return create_draft(drafts_dir, to, subject, body, cc=cc, bcc=bcc)

    @registry.tool("list_drafts", "List saved email drafts (newest first).")
    def _list_drafts() -> str:
        drafts_dir = getattr(config, "drafts_dir", None) if config else None
        if drafts_dir is None:
            drafts_dir = Path.home() / ".muse-top" / "drafts"
        return list_drafts(drafts_dir)

    @registry.tool(
        "schedule",
        "Schedule a task for the agent to run later. Args: task, when (e.g. 'tomorrow 14:00', 'in 30 minutes', '2026-11-26 14:00').",
        needs_approval=True,
    )
    def _schedule(task: str, when: str) -> str:
        schedule_path = getattr(config, "schedule_path", None) if config else None
        if schedule_path is None:
            schedule_path = Path.home() / ".muse-top" / "schedule.json"
        return Scheduler(schedule_path).add(task, when)

    @registry.tool("list_tasks", "List scheduled tasks (soonest first).")
    def _list_tasks() -> str:
        schedule_path = getattr(config, "schedule_path", None) if config else None
        if schedule_path is None:
            schedule_path = Path.home() / ".muse-top" / "schedule.json"
        return Scheduler(schedule_path).render_list()

    @registry.tool(
        "cancel_task", "Cancel a scheduled task. Args: id.", needs_approval=True
    )
    def _cancel_task(id: str) -> str:
        schedule_path = getattr(config, "schedule_path", None) if config else None
        if schedule_path is None:
            schedule_path = Path.home() / ".muse-top" / "schedule.json"
        return Scheduler(schedule_path).cancel(id)

    @registry.tool(
        "score_leads",
        "Score a leads CSV in the workspace 0-100 (grades A-D, TCPA consent flag; no-consent leads are DO-NOT-CONTACT). Args: path (relative to the workspace), top (optional, default 5).",
    )
    def _score_leads(path: str, top: int = 5) -> str:
        workspace = getattr(config, "workspace_dir", None) if config else None
        if workspace is None:
            workspace = Path.home() / ".muse-top" / "workspace"
        max_bytes = getattr(config, "file_max_bytes", 64_000) if config else 64_000
        max_rows = getattr(config, "lead_max_rows", 500) if config else 500
        return score_leads_file(
            workspace, path, top=top, max_bytes=max_bytes, max_rows=max_rows
        )

    @registry.tool(
        "audit_seo",
        "Audit a URL's on-page SEO (title, meta description, H1, headings, image alt, canonical, social tags, schema, content, links, readability, keyword) and return a 0-100 score with grade A-F plus rule-based fixes. Args: url, keyword (optional).",
    )
    def _audit_seo(url: str, keyword: str = "") -> str:
        timeout = getattr(config, "web_timeout_seconds", 15) if config else 15
        max_bytes = getattr(config, "web_max_bytes", 512_000) if config else 512_000
        return audit_seo_url(url, keyword=keyword, timeout_seconds=timeout,
                             max_bytes=max_bytes)

    @registry.tool(
        "draft_outreach",
        "Draft a personalised outreach email for one prospect in a leads CSV and save it as a draft — never sends. No-consent prospects are DO-NOT-CONTACT (no draft). Args: path (relative to the workspace), row (optional 1-based row number) or email (optional) to pick the prospect.",
    )
    def _draft_outreach(path: str, row=None, email: str | None = None) -> str:
        workspace = getattr(config, "workspace_dir", None) if config else None
        if workspace is None:
            workspace = Path.home() / ".muse-top" / "workspace"
        drafts_dir = getattr(config, "drafts_dir", None) if config else None
        if drafts_dir is None:
            drafts_dir = Path.home() / ".muse-top" / "drafts"
        max_bytes = getattr(config, "file_max_bytes", 64_000) if config else 64_000
        max_rows = getattr(config, "lead_max_rows", 500) if config else 500
        sender_name = getattr(config, "sender_name", "Nasir Naseer") if config else "Nasir Naseer"
        whatsapp = getattr(config, "sender_whatsapp", "923339845505") if config else "923339845505"
        row_int = None
        if row is not None:
            try:
                row_int = int(row)
            except (TypeError, ValueError):
                return f"Error: row must be a number, got '{row}'."
        return draft_outreach_file(
            workspace, path, drafts_dir, row=row_int, email=email,
            sender_name=sender_name, whatsapp=whatsapp,
            max_bytes=max_bytes, max_rows=max_rows,
        )

    @registry.tool(
        "draft_post",
        "Draft a LinkedIn / X / Facebook post from a topic and save it as a draft — never posts. Args: topic, platform (linkedin, x or facebook), tone (optional: professional, friendly, bold, educational, funny), link (optional), hashtags (optional, comma-separated).",
    )
    def _draft_post(
        topic: str,
        platform: str,
        tone: str = "professional",
        link: str = "",
        hashtags=None,
    ) -> str:
        posts_dir = getattr(config, "posts_dir", None) if config else None
        if posts_dir is None:
            posts_dir = Path.home() / ".muse-top" / "posts"
        return draft_post(
            topic, platform, tone=tone, link=link, hashtags=hashtags,
            posts_dir=posts_dir,
        )

    @registry.tool("list_posts", "List saved social post drafts (newest first).")
    def _list_posts() -> str:
        posts_dir = getattr(config, "posts_dir", None) if config else None
        if posts_dir is None:
            posts_dir = Path.home() / ".muse-top" / "posts"
        return list_posts(posts_dir)

    @registry.tool(
        "daily_briefing",
        "Summarise the day: overdue and due-today tasks, tasks done today, "
        "what is coming up, remembered facts, recent conversation, and "
        "drafts waiting for review. Read-only — runs nothing.",
    )
    def _daily_briefing() -> str:
        schedule_path = getattr(config, "schedule_path", None) if config else None
        if schedule_path is None:
            schedule_path = Path.home() / ".muse-top" / "schedule.json"
        drafts_dir = getattr(config, "drafts_dir", None) if config else None
        if drafts_dir is None:
            drafts_dir = Path.home() / ".muse-top" / "drafts"
        posts_dir = getattr(config, "posts_dir", None) if config else None
        if posts_dir is None:
            posts_dir = Path.home() / ".muse-top" / "posts"
        hist = history
        if hist is None:
            hist = History(
                config.history_path if config else Path.home() / ".muse-top" / "history.json",
                getattr(config, "max_history_turns", 10) if config else 10,
            )
        return build_briefing(
            memory,
            Scheduler(schedule_path),
            hist,
            drafts_dir,
            posts_dir,
        )

    return registry


def parse_tool_call(line: str) -> tuple[str, dict] | None:
    """Parse a ``CALL <name> <json-args>`` line. Returns (name, args) or None."""
    line = line.strip()
    if not line.startswith("CALL "):
        return None
    rest = line[5:].strip()
    if not rest:
        return None
    name, _, arg_text = rest.partition(" ")
    arg_text = arg_text.strip()
    if not arg_text:
        return name, {}
    try:
        args = json.loads(arg_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(args, dict):
        return None
    return name, args
