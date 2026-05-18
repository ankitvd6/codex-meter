import tempfile
import unittest
from pathlib import Path

from codex_meter.parser import SessionUsage
from codex_meter.store import UsageStore


def usage(session_id: str, total_tokens: int, cwd: str = "/repo/a") -> SessionUsage:
    return SessionUsage(
        session_id=session_id,
        file_path=f"/tmp/{session_id}.jsonl",
        started_at="2026-05-05T08:00:00Z",
        updated_at="2026-05-05T08:01:00Z",
        cwd=cwd,
        model_provider="oca",
        model=None,
        input_tokens=total_tokens - 10,
        cached_input_tokens=20,
        output_tokens=10,
        reasoning_output_tokens=2,
        total_tokens=total_tokens,
        file_mtime=1.0,
    )


class StoreTests(unittest.TestCase):
    def test_upsert_replaces_session_and_daily_summary_counts_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.upsert_sessions("2026-05-05", [usage("s1", 100), usage("s2", 50, "/repo/b")])
            store.upsert_sessions("2026-05-05", [usage("s1", 120)])

            summary = store.daily_summary("2026-05-05")

            self.assertEqual(summary["session_count"], 2)
            self.assertEqual(summary["totals"]["total_tokens"], 170)
            self.assertEqual(summary["totals"]["non_cached_input_tokens"], 110)
            self.assertEqual(summary["totals"]["output_tokens"], 20)
            self.assertEqual(summary["by_cwd"][0]["cwd"], "/repo/a")
            self.assertEqual(summary["by_cwd"][0]["total_tokens"], 120)
            self.assertEqual(summary["by_cwd"][0]["non_cached_input_tokens"], 90)

    def test_range_summary_sums_inclusive_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.upsert_sessions("2026-04-30", [usage("outside", 999)])
            store.upsert_sessions("2026-05-01", [usage("s1", 100)])
            store.upsert_sessions("2026-05-05", [usage("s2", 50)])

            summary = store.range_summary("2026-05-01", "2026-05-05")

            self.assertEqual(summary["start_day"], "2026-05-01")
            self.assertEqual(summary["end_day"], "2026-05-05")
            self.assertEqual(summary["session_count"], 2)
            self.assertEqual(summary["totals"]["total_tokens"], 150)
            self.assertEqual(summary["totals"]["non_cached_input_tokens"], 90)

    def test_replace_day_sessions_removes_stale_sessions_for_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.upsert_sessions("2026-05-11", [usage("stale", 999), usage("keep", 100)])

            store.replace_day_sessions("2026-05-11", [usage("keep", 120)])

            summary = store.daily_summary("2026-05-11")
            self.assertEqual(summary["session_count"], 1)
            self.assertEqual(summary["sessions"][0]["session_id"], "keep")
            self.assertEqual(summary["totals"]["total_tokens"], 120)

    def test_same_session_can_be_counted_on_multiple_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.replace_day_sessions("2026-05-05", [usage("same-session", 100)])
            store.replace_day_sessions("2026-05-06", [usage("same-session", 50)])

            may_5 = store.daily_summary("2026-05-05")
            may_6 = store.daily_summary("2026-05-06")

            self.assertEqual(may_5["session_count"], 1)
            self.assertEqual(may_5["totals"]["total_tokens"], 100)
            self.assertEqual(may_6["session_count"], 1)
            self.assertEqual(may_6["totals"]["total_tokens"], 50)


if __name__ == "__main__":
    unittest.main()
