"""The agent loop for Muse Top.

One turn:
1. Build a prompt from the user's message, remembered facts, tool list
   and recent history.
2. Ask the LLM. The LLM may answer directly, or emit ``CALL <name> <json>``
   lines to use tools.
3. Execute each requested tool, feed the results back to the LLM once,
   and return the final answer.
"""
from __future__ import annotations

from .approval import Approver, auto_approver
from .briefing import build_briefing
from .config import Config
from .history import History
from .llm import GeminiClient
from .memory import Memory
from .schedule import Scheduler
from .tools import ToolRegistry, build_default_registry, parse_tool_call

SYSTEM_PROMPT = """You are Muse Top, a helpful personal assistant.

You have these tools (call one per line, exactly like this):
CALL <tool_name> {{"arg": "value"}}

Tools:
{tools}

Facts you remember:
{facts}

Rules:
- If the user asks for the time or a fact, use the matching tool.
- If you call a tool, wait for its result before answering.
- Never invent a tool name. Never reveal API keys.
- Keep answers short and in the user's language.
"""


class Agent:
    def __init__(
        self,
        config: Config | None = None,
        llm: GeminiClient | None = None,
        memory: Memory | None = None,
        registry: ToolRegistry | None = None,
        history: History | None = None,
        approver: Approver | None = None,
    ) -> None:
        self.config = config or Config.from_env()
        self.memory = memory or Memory(self.config.memory_path)
        # Last N turns, loaded from disk so the conversation survives restarts.
        self.history = history or History(self.config.history_path, self.config.max_history_turns)
        if registry is None:
            # No explicit approver: auto-approve only when the config
            # says so (MUSE_TOP_AUTO_APPROVE / --yes); otherwise the
            # registry denies gated tools until one is set.
            if approver is None and self.config.auto_approve:
                approver = auto_approver
            registry = build_default_registry(
                self.memory, self.config, self.history, approver=approver
            )
        self.registry = registry
        self.llm = llm or GeminiClient(
            api_key=self.config.api_key,
            model=self.config.model,
            timeout_seconds=self.config.llm_timeout_seconds,
        )

    def _build_prompt(self, user_message: str) -> str:
        history_text = self.history.render()
        prompt = SYSTEM_PROMPT.format(
            tools=self.registry.describe(),
            facts=self.memory.render_for_prompt(),
        )
        if history_text:
            prompt += f"\nRecent conversation:\n{history_text}"
        prompt += f"\nUser: {user_message}\nAssistant:"
        return prompt

    def _run_tool_calls(self, reply: str) -> list[str]:
        """Execute every CALL line in the LLM reply; return their results."""
        results = []
        for line in reply.splitlines():
            parsed = parse_tool_call(line)
            if parsed is None:
                continue
            name, args = parsed
            results.append(f"Tool {name} result: {self.registry.call(name, args)}")
        return results

    def chat(self, user_message: str) -> str:
        message = user_message.strip()
        if not message:
            return "Please type a message."
        prompt = self._build_prompt(message)
        reply = self.llm.generate(prompt)

        tool_results = self._run_tool_calls(reply)
        if tool_results:
            follow_up = (
                prompt
                + f"\n{reply}\n\nTool results:\n"
                + "\n".join(tool_results)
                + "\nNow give the user your final short answer."
            )
            final = self.llm.generate(follow_up)
            # A mock LLM echoes the prompt; strip the tool-result block back out.
            reply = final if final.strip() else reply

        self.history.append("User", message)
        self.history.append("Assistant", reply)
        return reply

    def daily_briefing(self, now=None) -> str:
        """One summary of the day: tasks, memory, recent chat, drafts.

        Read-only — it never runs a task or changes anything.
        """
        scheduler = Scheduler(self.config.schedule_path)
        return build_briefing(
            self.memory,
            scheduler,
            self.history,
            self.config.drafts_dir,
            self.config.posts_dir,
            now=now,
        )

    def run_due_tasks(self, now=None) -> str:
        """Run every scheduled task whose time has come.

        Each due task is fed to the agent as a chat message; the task is
        then marked done with the reply recorded, so it never runs twice.
        Returns a short summary of what ran.
        """
        scheduler = Scheduler(self.config.schedule_path)
        due = scheduler.due(now=now)
        if not due:
            return "No tasks due."
        lines = [f"Running {len(due)} due task(s):"]
        for task in due:
            try:
                reply = self.chat(task["task"])
            except Exception as exc:  # noqa: BLE001 — a failed task must not block the rest
                reply = f"Error running task: {exc}."
            scheduler.mark_done(task["id"], reply, now=now)
            lines.append(f"- {task['id']}: {task['task']} → {reply[:200]}")
        return "\n".join(lines)
