import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from data.source_scheduler import due_sources, update_source_state, read_state, write_state

class SourceSchedulerTests(unittest.TestCase):
    def test_first_run_sources_are_due_and_disabled_sources_are_skipped(self):
        sources = [{"source_id":"A","enabled":"true"},{"source_id":"B","enabled":"false"}]
        self.assertEqual([x["source_id"] for x in due_sources(sources, {})], ["A"])

    def test_refresh_interval_prevents_unnecessary_collection(self):
        now = datetime(2026,12,15,tzinfo=timezone.utc)
        source = {"source_id":"A"}
        state = {}
        update_source_state(state, source, "success", 60, now=now)
        self.assertEqual(due_sources([source], state, now + timedelta(minutes=30)), [])
        self.assertEqual(due_sources([source], state, now + timedelta(minutes=61)), [source])

    def test_failures_apply_exponential_cooldown_and_persist(self):
        now = datetime(2026,12,15,tzinfo=timezone.utc)
        source = {"source_id":"A"}
        state = {}
        update_source_state(state, source, "failed", 60, "429", now=now)
        self.assertEqual(state["A"]["consecutive_failures"], "1")
        self.assertEqual(due_sources([source], state, now + timedelta(minutes=10)), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.csv"
            write_state(path, state)
            self.assertEqual(read_state(path)["A"]["last_error"], "429")

if __name__ == "__main__":
    unittest.main()
