import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse_top.approval import auto_approver
from muse_top.call_log import CallLog
from muse_top.config import Config
from muse_top.memory import Memory
from muse_top.tools import ToolRegistry, build_default_registry


def _read_entries(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


class TestCallLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "calls.log"
        self.log = CallLog(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_log_writes_valid_json_line_with_all_fields(self):
        self.log.log("web_fetch", {"url": "https://example.com"}, "ok",
                     "Title: Example Domain", 812.5)
        entries = _read_entries(self.path)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["tool"], "web_fetch")
        self.assertEqual(entry["args"], {"url": "https://example.com"})
        self.assertEqual(entry["outcome"], "ok")
        self.assertEqual(entry["result"], "Title: Example Domain")
        self.assertEqual(entry["duration_ms"], 812.5)
        # Timestamp parses as an ISO instant.
        datetime.fromisoformat(entry["ts"])

    def test_unknown_outcome_normalised_to_error(self):
        self.log.log("x", {}, "bogus-outcome", "r", 0)
        self.assertEqual(_read_entries(self.path)[0]["outcome"], "error")

    def test_long_arg_values_are_truncated(self):
        long_value = "a" * 500
        self.log.log("write_file", {"path": "note.txt", "content": long_value},
                     "ok", "done", 1)
        entry = _read_entries(self.path)[0]
        self.assertEqual(entry["args"]["path"], "note.txt")
        self.assertTrue(entry["args"]["content"].startswith("a" * 200))
        self.assertIn("truncated, 500 chars total", entry["args"]["content"])
        self.assertLess(len(entry["args"]["content"]), 300)

    def test_long_result_is_truncated(self):
        self.log.log("x", {}, "ok", "r" * 900, 1)
        result = _read_entries(self.path)[0]["result"]
        self.assertIn("truncated, 900 chars total", result)
        self.assertLess(len(result), 600)

    def test_non_string_args_pass_through(self):
        self.log.log("score_leads", {"path": "leads.csv", "top": 5}, "ok", "ok", 2)
        self.assertEqual(
            _read_entries(self.path)[0]["args"], {"path": "leads.csv", "top": 5}
        )

    def test_recent_returns_last_n_newest_last_and_skips_corrupt_lines(self):
        for i in range(5):
            self.log.log(f"tool{i}", {}, "ok", f"result {i}", i)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write("this is not json\n")
        self.log.log("tool5", {}, "ok", "result 5", 5)
        recent = self.log.recent(3)
        self.assertEqual([e["tool"] for e in recent], ["tool4", "tool5"][:2])
        self.assertEqual(len(recent), 2)
        self.assertEqual(recent[-1]["result"], "result 5")

    def test_recent_on_missing_log_returns_empty(self):
        self.assertEqual(CallLog(Path(self.tmp.name) / "nope.log").recent(), [])

    def test_count(self):
        self.assertEqual(self.log.count(), 0)
        self.log.log("a", {}, "ok", "", 0)
        self.log.log("b", {}, "ok", "", 0)
        self.assertEqual(self.log.count(), 2)

    def test_rotation_keeps_one_backup(self):
        # One backup generation only: older generations are discarded,
        # so only the newest entries survive once rotation kicks in.
        small = CallLog(self.path, max_bytes=200)
        for i in range(6):
            small.log("tool", {"i": i}, "ok", "x" * 50, 1)
        backup = Path(str(self.path) + ".1")
        self.assertTrue(backup.exists())
        self.assertTrue(self.path.exists())
        # The newest entry is in the current log, the previous one in
        # the backup; earlier generations were discarded on rotation.
        current = _read_entries(self.path)
        self.assertEqual(current[-1]["args"], {"i": 5})
        self.assertEqual(CallLog(backup).recent(1)[0]["args"], {"i": 4})

    def test_log_never_raises_when_path_is_a_directory(self):
        broken = CallLog(Path(self.tmp.name))  # the directory itself, not a file
        broken.log("x", {}, "ok", "r", 1)  # must not raise
        self.assertFalse(self.path.exists())

    def test_log_never_raises_when_parent_is_a_file(self):
        blocker = Path(self.tmp.name) / "blocker"
        blocker.write_text("not a dir")
        broken = CallLog(blocker / "calls.log")
        broken.log("x", {}, "ok", "r", 1)  # must not raise


class TestRegistryLogging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self.tmp.name) / "calls.log"
        self.logger = CallLog(self.log_path)
        self.registry = ToolRegistry(approver=auto_approver, logger=self.logger)
        self.registry.register("echo", "Echo text.", lambda text: f"echo:{text}")
        self.registry.register(
            "boom", "Always raises.", lambda: (_ for _ in ()).throw(RuntimeError("kaboom"))
        )
        self.registry.register(
            "gated", "Needs approval.", lambda: "ran", needs_approval=True
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_successful_call_logged_as_ok(self):
        self.assertEqual(self.registry.call("echo", {"text": "hi"}), "echo:hi")
        entry = _read_entries(self.log_path)[0]
        self.assertEqual(entry["tool"], "echo")
        self.assertEqual(entry["args"], {"text": "hi"})
        self.assertEqual(entry["outcome"], "ok")
        self.assertEqual(entry["result"], "echo:hi")
        self.assertGreaterEqual(entry["duration_ms"], 0)

    def test_unknown_tool_logged(self):
        self.assertIn("no tool named", self.registry.call("nope"))
        entry = _read_entries(self.log_path)[0]
        self.assertEqual(entry["tool"], "nope")
        self.assertEqual(entry["outcome"], "unknown_tool")

    def test_denied_gated_call_logged_without_running(self):
        denied = ToolRegistry(logger=self.logger)  # no approver: deny
        denied.register("gated", "Needs approval.", lambda: "ran", needs_approval=True)
        self.assertIn("needs approval", denied.call("gated"))
        entry = _read_entries(self.log_path)[0]
        self.assertEqual(entry["tool"], "gated")
        self.assertEqual(entry["outcome"], "denied")

    def test_bad_args_logged_as_error(self):
        self.assertIn("Error", self.registry.call("echo", {}))
        entry = _read_entries(self.log_path)[0]
        self.assertEqual(entry["outcome"], "error")
        self.assertIn("bad arguments", entry["result"])

    def test_raising_tool_logged_as_error(self):
        self.assertIn("kaboom", self.registry.call("boom"))
        entry = _read_entries(self.log_path)[0]
        self.assertEqual(entry["outcome"], "error")
        self.assertIn("kaboom", entry["result"])

    def test_no_logger_means_no_log_file_and_calls_still_work(self):
        registry = ToolRegistry(approver=auto_approver)
        registry.register("echo", "Echo.", lambda text: text)
        self.assertEqual(registry.call("echo", {"text": "ok"}), "ok")
        self.assertFalse(self.log_path.exists())

    def test_set_logger_none_disables_logging(self):
        self.registry.call("echo", {"text": "one"})
        self.registry.set_logger(None)
        self.registry.call("echo", {"text": "two"})
        self.assertEqual(len(_read_entries(self.log_path)), 1)


class TestDefaultRegistryLogging(unittest.TestCase):
    def test_build_default_registry_logs_to_config_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(data_dir=Path(tmp) / "data")
            config.calls_log_path = Path(tmp) / "data" / "calls.log"
            memory = Memory(Path(tmp) / "memory.json")
            registry = build_default_registry(memory, config=config,
                                              approver=auto_approver)
            registry.call("get_current_time")
            entries = _read_entries(config.calls_log_path)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["tool"], "get_current_time")
            self.assertEqual(entries[0]["outcome"], "ok")

    def test_build_default_registry_without_config_does_not_log(self):
        # No config, no explicit logger: logging stays off, so test
        # calls never land in the real ~/.muse-top/calls.log.
        memory = Memory(Path(tempfile.mkdtemp()) / "memory.json")
        registry = build_default_registry(memory, approver=auto_approver)
        self.assertIsNone(registry._logger)
        self.assertIn("2026", registry.call("get_current_time"))


class TestConfigCallsLog(unittest.TestCase):
    def test_default_calls_log_path(self):
        with mock.patch.dict(os.environ, {"HOME": "/tmp/fake-home"}, clear=True):
            config = Config.from_env()
            home = Path.home()
        self.assertEqual(config.calls_log_path, home / ".muse-top" / "calls.log")

    def test_env_override(self):
        env = {"MUSE_TOP_CALLS_LOG_PATH": "/tmp/mt-calls.log"}
        with mock.patch.dict(os.environ, env, clear=True):
            config = Config.from_env()
        self.assertEqual(config.calls_log_path, Path("/tmp/mt-calls.log"))

    def test_calls_log_path_follows_data_dir(self):
        env = {"MUSE_TOP_DATA_DIR": "/tmp/mt-data"}
        with mock.patch.dict(os.environ, env, clear=True):
            config = Config.from_env()
        self.assertEqual(config.calls_log_path, Path("/tmp/mt-data") / "calls.log")


if __name__ == "__main__":
    unittest.main()
