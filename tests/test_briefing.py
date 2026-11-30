import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse_top.agent import Agent
from muse_top.briefing import build_briefing, count_saved_drafts
from muse_top.config import Config
from muse_top.history import History
from muse_top.memory import Memory
from muse_top.schedule import Scheduler
from muse_top.tools import build_default_registry


NOW = datetime(2026, 11, 30, 13, 47)  # Monday


def _make_draft(directory: Path, name: str, status: str = "draft") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "id": name,
        "status": status,
        "created_at": "2026-11-30T10:00:00",
        "to": ["a@example.com"],
        "subject": "Hello",
    }
    (directory / name).write_text(json.dumps(payload), encoding="utf-8")


class BriefingTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.memory = Memory(root / "memory.json")
        self.scheduler = Scheduler(root / "schedule.json")
        self.history = History(root / "history.json", max_turns=10)
        self.drafts_dir = root / "drafts"
        self.posts_dir = root / "posts"

    def tearDown(self):
        self.tmp.cleanup()

    def briefing(self, now=NOW):
        return build_briefing(
            self.memory,
            self.scheduler,
            self.history,
            self.drafts_dir,
            self.posts_dir,
            now=now,
        )

    def test_empty_state(self):
        text = self.briefing()
        self.assertIn("Daily briefing — Monday, 30 November 2026", text)
        self.assertIn("Nothing on the schedule today", text)
        self.assertIn("Nothing scheduled after today.", text)
        self.assertIn("No facts remembered yet.", text)
        self.assertIn("No conversation yet.", text)
        self.assertIn("No drafts waiting for review.", text)

    def test_overdue_task_listed(self):
        self.scheduler.add("call the plumber", "2026-11-29 09:00", now=NOW)
        text = self.briefing()
        self.assertIn("1 overdue task(s):", text)
        self.assertIn("call the plumber", text)
        self.assertIn("Sun 29 Nov, 09:00", text)

    def test_due_later_today_listed_separately(self):
        self.scheduler.add("post the digimits article", "2026-11-30 14:00", now=NOW)
        self.scheduler.add("old task", "2026-11-29 09:00", now=NOW)
        text = self.briefing()
        self.assertIn("1 task(s) due later today:", text)
        self.assertIn("14:00 | post the digimits article", text)
        self.assertIn("1 overdue task(s):", text)

    def test_future_tasks_go_to_coming_up(self):
        self.scheduler.add("review the quote", "2026-12-02 10:00", now=NOW)
        self.scheduler.add("send the invoice", "2026-12-01 09:00", now=NOW)
        text = self.briefing()
        self.assertIn("Nothing on the schedule today", text)
        self.assertIn("Tue 01 Dec, 09:00 | send the invoice", text)
        self.assertIn("Wed 02 Dec, 10:00 | review the quote", text)

    def test_coming_up_capped_with_more_count(self):
        for day in range(1, 6):
            self.scheduler.add(f"task {day}", f"2026-12-0{day} 09:00", now=NOW)
        text = self.briefing()
        self.assertIn("... and 2 more.", text)

    def test_completed_today_listed(self):
        self.scheduler.add("done job", "2026-11-30 09:00", now=NOW)
        task_id = self.scheduler.pending()[0]["id"]
        self.scheduler.mark_done(task_id, "finished", now=NOW)
        text = self.briefing()
        self.assertIn("1 task(s) already done today:", text)
        self.assertIn("done job", text)

    def test_completed_yesterday_not_listed(self):
        self.scheduler.add("old job", "2026-11-29 09:00", now=NOW)
        task_id = self.scheduler.pending()[0]["id"]
        self.scheduler.mark_done(
            task_id, "finished", now=datetime(2026, 11, 29, 10, 0)
        )
        text = self.briefing()
        self.assertNotIn("already done today", text)

    def test_completed_today_method(self):
        self.scheduler.add("job one", "2026-11-30 09:00", now=NOW)
        self.scheduler.add("job two", "2026-11-30 10:00", now=NOW)
        pending = self.scheduler.pending()
        self.scheduler.mark_done(pending[0]["id"], now=NOW)
        done = self.scheduler.completed_today(now=NOW)
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["task"], "job one")

    def test_memory_facts_included(self):
        self.memory.remember("client", "Acme Dental")
        self.memory.remember("rate", "$300 per website")
        text = self.briefing()
        self.assertIn("- client: Acme Dental", text)
        self.assertIn("- rate: $300 per website", text)

    def test_recent_user_messages_included(self):
        self.history.append("User", "remind me to check the leads")
        self.history.append("Assistant", "Done.")
        self.history.append("User", "what is due today?")
        text = self.briefing()
        self.assertIn("You: remind me to check the leads", text)
        self.assertIn("You: what is due today?", text)
        self.assertNotIn("Done.", text)

    def test_long_message_truncated(self):
        self.history.append("User", "x" * 200)
        text = self.briefing()
        self.assertIn("...", text)
        self.assertNotIn("x" * 200, text)

    def test_draft_counts(self):
        _make_draft(self.drafts_dir, "draft-20261130-100000-001.json")
        _make_draft(self.drafts_dir, "draft-20261130-100100-001.json")
        _make_draft(self.posts_dir, "post-draft-20261130-100000-001.json")
        text = self.briefing()
        self.assertIn("2 email draft(s) waiting for review.", text)
        self.assertIn("1 social post draft(s) waiting for review.", text)

    def test_count_skips_corrupt_and_non_draft_files(self):
        _make_draft(self.drafts_dir, "draft-20261130-100000-001.json")
        _make_draft(self.drafts_dir, "draft-20261130-100100-001.json", status="sent")
        (self.drafts_dir / "draft-20261130-100200-001.json").write_text(
            "{not json", encoding="utf-8"
        )
        self.assertEqual(
            count_saved_drafts(self.drafts_dir, "draft-*.json"), 1
        )

    def test_count_missing_dir_is_zero(self):
        self.assertEqual(
            count_saved_drafts(Path(self.tmp.name) / "nope", "draft-*.json"), 0
        )

    def test_tool_registered_and_callable(self):
        config = Config(
            data_dir=Path(self.tmp.name),
            drafts_dir=self.drafts_dir,
            posts_dir=self.posts_dir,
            schedule_path=Path(self.tmp.name) / "schedule.json",
        )
        registry = build_default_registry(
            self.memory, config, self.history
        )
        self.assertIn("daily_briefing", registry.names())
        self.memory.remember("client", "Acme Dental")
        result = registry.call("daily_briefing")
        self.assertIn("Daily briefing", result)
        self.assertIn("client: Acme Dental", result)

    def test_tool_without_history_still_works(self):
        config = Config(
            data_dir=Path(self.tmp.name),
            drafts_dir=self.drafts_dir,
            posts_dir=self.posts_dir,
            schedule_path=Path(self.tmp.name) / "schedule.json",
        )
        registry = build_default_registry(self.memory, config)
        result = registry.call("daily_briefing")
        self.assertIn("Daily briefing", result)

    def test_agent_daily_briefing(self):
        config = Config(
            data_dir=Path(self.tmp.name),
            drafts_dir=self.drafts_dir,
            posts_dir=self.posts_dir,
            schedule_path=Path(self.tmp.name) / "schedule.json",
        )
        agent = Agent(config=config)
        agent.memory.remember("niche", "plumbers")
        agent.history.append("User", "brief me")
        text = agent.daily_briefing(now=NOW)
        self.assertIn("Daily briefing — Monday, 30 November 2026", text)
        self.assertIn("niche: plumbers", text)
        self.assertIn("You: brief me", text)

    def test_briefing_is_read_only(self):
        self.scheduler.add("call Ali", "2026-11-30 15:00", now=NOW)
        before = list(self.scheduler.pending())
        self.briefing()
        after = list(self.scheduler.pending())
        self.assertEqual(before, after)
        self.assertFalse((self.drafts_dir).exists())
        self.assertFalse((self.posts_dir).exists())


if __name__ == "__main__":
    unittest.main()
