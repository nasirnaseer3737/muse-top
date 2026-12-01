import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse_top.agent import Agent
from muse_top.approval import (
    auto_approver,
    console_approver,
    deny_approver,
)
from muse_top.config import Config
from muse_top.memory import Memory
from muse_top.tools import ToolRegistry, build_default_registry


class FakeLLM:
    """Returns canned replies in order, whatever the prompt."""

    def __init__(self, replies):
        self.replies = list(replies)

    def generate(self, prompt):
        if self.replies:
            return self.replies.pop(0)
        return "done."


def make_registry(tmpdir, approver=None):
    config = Config(
        api_key="",
        data_dir=Path(tmpdir) / "data",
        workspace_dir=Path(tmpdir) / "workspace",
    )
    Path(tmpdir, "workspace").mkdir(exist_ok=True)
    memory = Memory(config.memory_path)
    return build_default_registry(memory, config, approver=approver), config


class TestApprovalGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_gated_tool_denied_without_approver(self):
        registry, _ = make_registry(self.tmp.name)
        result = registry.call(
            "write_file", {"path": "note.txt", "content": "should not land"}
        )
        self.assertIn("needs approval", result)
        self.assertFalse((Path(self.tmp.name) / "workspace" / "note.txt").exists())

    def test_gated_tool_runs_when_approver_says_yes(self):
        registry, _ = make_registry(self.tmp.name, approver=auto_approver)
        result = registry.call(
            "write_file", {"path": "note.txt", "content": "approved"}
        )
        self.assertIn("Wrote", result)
        self.assertEqual(
            (Path(self.tmp.name) / "workspace" / "note.txt").read_text(), "approved"
        )

    def test_gated_tool_blocked_when_approver_says_no(self):
        registry, _ = make_registry(self.tmp.name, approver=deny_approver)
        result = registry.call("remember_fact", {"key": "city", "value": "Lahore"})
        self.assertIn("needs approval", result)
        self.assertIsNone(
            Memory(Path(self.tmp.name) / "data" / "memory.json").recall("city")
        )

    def test_approver_receives_tool_name_and_args(self):
        seen = []

        def spy(name, args):
            seen.append((name, args))
            return True

        registry, _ = make_registry(self.tmp.name, approver=spy)
        registry.call("schedule", {"task": "call Ali", "when": "tomorrow 14:00"})
        self.assertEqual(
            seen,
            [("schedule", {"task": "call Ali", "when": "tomorrow 14:00"})],
        )

    def test_raising_approver_denies_and_does_not_crash(self):
        def boom(name, args):
            raise RuntimeError("approver exploded")

        registry, _ = make_registry(self.tmp.name, approver=boom)
        result = registry.call(
            "write_file", {"path": "note.txt", "content": "x"}
        )
        self.assertIn("needs approval", result)
        self.assertFalse((Path(self.tmp.name) / "workspace" / "note.txt").exists())

    def test_ungated_tools_run_without_approver(self):
        registry, _ = make_registry(self.tmp.name)
        self.assertIn("2026", registry.call("get_current_time"))
        # Draft tools only create reviewable drafts — deliberately ungated.
        result = registry.call(
            "draft_email",
            {"to": "a@example.com", "subject": "hi", "body": "hello"},
        )
        self.assertIn("Draft saved", result)

    def test_describe_marks_gated_tools(self):
        registry, _ = make_registry(self.tmp.name)
        by_name = {}
        for line in registry.describe().splitlines():
            by_name[line[2:].split(":", 1)[0]] = line
        for gated in ("remember_fact", "write_file", "schedule", "cancel_task"):
            self.assertIn("(needs approval)", by_name[gated])
        for ungated in ("read_file", "get_current_time", "draft_email",
                        "list_tasks", "draft_post"):
            self.assertNotIn("(needs approval)", by_name[ungated])

    def test_custom_tool_can_be_gated(self):
        registry = ToolRegistry()
        registry.register("shout", "Uppercase text.", lambda text: text.upper(),
                          needs_approval=True)
        self.assertIn("needs approval", registry.call("shout", {"text": "hi"}))
        registry.set_approver(auto_approver)
        self.assertEqual(registry.call("shout", {"text": "hi"}), "HI")

    def test_set_approver_can_clear_the_gate(self):
        registry, _ = make_registry(self.tmp.name, approver=auto_approver)
        registry.set_approver(None)
        self.assertIn(
            "needs approval",
            registry.call("write_file", {"path": "n.txt", "content": "x"}),
        )


class TestConsoleApprover(unittest.TestCase):
    def test_yes_allows(self):
        self.assertTrue(
            console_approver("write_file", {}, input_func=lambda _: "y",
                             print_func=lambda _: None)
        )
        self.assertTrue(
            console_approver("write_file", {}, input_func=lambda _: "YES",
                             print_func=lambda _: None)
        )

    def test_no_or_empty_denies(self):
        for answer in ("n", "", "maybe"):
            self.assertFalse(
                console_approver("write_file", {}, input_func=lambda _, a=answer: a,
                                 print_func=lambda _: None)
            )

    def test_eof_denies(self):
        def eof(_):
            raise EOFError

        self.assertFalse(
            console_approver("write_file", {}, input_func=eof,
                             print_func=lambda _: None)
        )


class TestAgentApproval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _make_agent(self, replies, approver=None):
        config = Config(
            api_key="",
            data_dir=Path(self.tmp.name) / "data",
            workspace_dir=Path(self.tmp.name) / "workspace",
        )
        Path(self.tmp.name, "workspace").mkdir(exist_ok=True)
        return Agent(
            config=config,
            llm=FakeLLM(replies),
            memory=Memory(config.memory_path),
            approver=approver,
        )

    def test_agent_blocks_gated_tool_without_approver(self):
        agent = self._make_agent(
            ['CALL write_file {"path": "n.txt", "content": "x"}', "Noted."],
        )
        agent.chat("write a note")
        self.assertFalse((Path(self.tmp.name) / "workspace" / "n.txt").exists())

    def test_agent_runs_gated_tool_with_approver(self):
        agent = self._make_agent(
            ['CALL write_file {"path": "n.txt", "content": "x"}', "Done."],
            approver=auto_approver,
        )
        agent.chat("write a note")
        self.assertEqual(
            (Path(self.tmp.name) / "workspace" / "n.txt").read_text(), "x"
        )

    def test_agent_auto_approve_config_allows_gated_tools(self):
        with mock.patch.dict(os.environ, {"MUSE_TOP_AUTO_APPROVE": "1"}):
            config = Config.from_env()
        self.assertTrue(config.auto_approve)
        config.data_dir = Path(self.tmp.name) / "data"
        config.workspace_dir = Path(self.tmp.name) / "workspace"
        Path(self.tmp.name, "workspace").mkdir(exist_ok=True)
        agent = Agent(
            config=config,
            llm=FakeLLM(
                ['CALL remember_fact {"key": "city", "value": "Islamabad"}',
                 "Remembered."]
            ),
            memory=Memory(config.memory_path),
        )
        agent.chat("remember my city is Islamabad")
        self.assertEqual(agent.memory.recall("city"), "Islamabad")

    def test_auto_approve_env_parsing(self):
        for value, expected in (("1", True), ("true", True), ("yes", True),
                                ("0", False), ("no", False), ("", False)):
            with mock.patch.dict(os.environ, {"MUSE_TOP_AUTO_APPROVE": value}):
                self.assertEqual(Config.from_env().auto_approve, expected,
                                 f"MUSE_TOP_AUTO_APPROVE={value!r}")
        with mock.patch.dict(os.environ):
            os.environ.pop("MUSE_TOP_AUTO_APPROVE", None)
            self.assertFalse(Config.from_env().auto_approve)


if __name__ == "__main__":
    unittest.main()
