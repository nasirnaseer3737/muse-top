"""Approval gate for Muse Top tools.

Some tools change persistent state — writing a file, remembering a
fact, scheduling future work, cancelling a scheduled task. Those tools
are marked ``needs_approval`` and the registry asks an *approver*
before running them:

- no approver set  → denied (the safe default; a gated tool never
  runs unless somebody explicitly approves it);
- ``auto_approver`` → always approved (scripted / ``--yes`` runs);
- ``deny_approver`` → always denied;
- ``console_approver`` → asks the human on stdin (``y`` to allow).

An approver is a callable ``(tool_name, args) -> bool``. If it raises,
the call is treated as denied — a broken approver must never let a
gated tool through by accident.
"""
from __future__ import annotations

from typing import Callable

Approver = Callable[[str, dict], bool]


def auto_approver(name: str, args: dict) -> bool:
    """Approve every gated tool call (for scripted runs, e.g. ``--yes``)."""
    return True


def deny_approver(name: str, args: dict) -> bool:
    """Deny every gated tool call."""
    return False


def console_approver(
    name: str,
    args: dict,
    input_func: Callable[[str], str] = input,
    print_func: Callable[[str], None] = print,
) -> bool:
    """Ask the human on the console; only an explicit ``y``/``yes`` allows it.

    Anything else — ``n``, an empty answer, EOF (Ctrl-D) — denies.
    """
    print_func(f"Tool '{name}' needs approval. Args: {args}")
    try:
        answer = input_func("Allow it? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes")
