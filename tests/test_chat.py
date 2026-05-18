from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from codex_meter.chat import answer_chat_query, parse_chat_query
from codex_meter.parser import SessionUsage
from codex_meter.store import UsageStore


def usage(
    session_id: str,
    day: str,
    total_tokens: int,
    cwd: str = "/repo/a",
    updated_at: str | None = None,
) -> SessionUsage:
    return SessionUsage(
        session_id=session_id,
        file_path=f"/tmp/{session_id}.jsonl",
        started_at=f"{day}T08:00:00Z",
        updated_at=updated_at or f"{day}T08:01:00Z",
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


class ChatParserTests(unittest.TestCase):
    def test_parses_total_tokens_in_last_n_days_from_selected_date(self) -> None:
        query = parse_chat_query("what is my total tokens usage in last 3 days", "2026-05-13")

        self.assertEqual(query.intent, "range_total")
        self.assertEqual(query.start_day, "2026-05-11")
        self.assertEqual(query.end_day, "2026-05-13")

    def test_parses_yesterday_relative_to_selected_date(self) -> None:
        query = parse_chat_query("what was my usage yesterday", "2026-05-13")

        self.assertEqual(query.intent, "range_total")
        self.assertEqual(query.start_day, "2026-05-12")
        self.assertEqual(query.end_day, "2026-05-12")

    def test_parses_top_repos_this_month(self) -> None:
        query = parse_chat_query("top repos this month", "2026-05-13")

        self.assertEqual(query.intent, "top_repositories")
        self.assertEqual(query.start_day, "2026-05-01")
        self.assertEqual(query.end_day, "2026-05-13")

    def test_parses_compare_two_named_dates(self) -> None:
        query = parse_chat_query("compare May 10 and May 13", "2026-05-13")

        self.assertEqual(query.intent, "compare_days")
        self.assertEqual(query.compare_days, ("2026-05-10", "2026-05-13"))

    def test_parses_compare_yesterday_and_today(self) -> None:
        query = parse_chat_query("compare yesterday and today", "2026-05-13")

        self.assertEqual(query.intent, "compare_days")
        self.assertEqual(query.compare_days, ("2026-05-12", "2026-05-13"))

    def test_marks_unclear_questions_as_unsupported(self) -> None:
        query = parse_chat_query("why am I using so much", "2026-05-13")

        self.assertEqual(query.intent, "unsupported")
        self.assertTrue(query.unsupported)


class ChatAnswerTests(unittest.TestCase):
    def test_answers_total_tokens_for_inclusive_last_n_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.replace_day_sessions("2026-05-11", [usage("s1", "2026-05-11", 100)])
            store.replace_day_sessions("2026-05-13", [usage("s2", "2026-05-13", 300)])

            answer = answer_chat_query(store, "what is my total tokens usage in last 3 days", "2026-05-13")

            self.assertFalse(answer["unsupported"])
            self.assertEqual(answer["intent"], "range_total")
            self.assertEqual(answer["data"]["start_day"], "2026-05-11")
            self.assertEqual(answer["data"]["end_day"], "2026-05-13")
            self.assertEqual(answer["data"]["totals"]["total_tokens"], 400)
            self.assertEqual(answer["data"]["average_daily_total_tokens"], 133)

    def test_answers_top_repositories_ordered_by_total_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.replace_day_sessions("2026-05-12", [
                usage("s1", "2026-05-12", 100, "/repo/small"),
                usage("s2", "2026-05-12", 500, "/repo/big"),
                usage("s3", "2026-05-12", 200, "/repo/big"),
            ])

            answer = answer_chat_query(store, "show top repos this month", "2026-05-13")

            self.assertFalse(answer["unsupported"])
            self.assertEqual(answer["intent"], "top_repositories")
            self.assertEqual(answer["data"]["repositories"][0]["cwd"], "/repo/big")
            self.assertEqual(answer["data"]["repositories"][0]["total_tokens"], 700)

    def test_answers_top_sessions_ordered_by_total_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.replace_day_sessions("2026-05-13", [
                usage("small", "2026-05-13", 100, "/repo/a"),
                usage("big", "2026-05-13", 900, "/repo/b"),
            ])

            answer = answer_chat_query(store, "top sessions today", "2026-05-13")

            self.assertFalse(answer["unsupported"])
            self.assertEqual(answer["intent"], "top_sessions")
            self.assertEqual(answer["data"]["sessions"][0]["session_id"], "big")
            self.assertEqual(answer["data"]["sessions"][0]["total_tokens"], 900)

    def test_answers_highest_usage_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.replace_day_sessions("2026-05-11", [usage("s1", "2026-05-11", 100)])
            store.replace_day_sessions("2026-05-12", [usage("s2", "2026-05-12", 900)])

            answer = answer_chat_query(store, "highest usage day this month", "2026-05-13")

            self.assertFalse(answer["unsupported"])
            self.assertEqual(answer["intent"], "highest_usage_day")
            self.assertEqual(answer["data"]["day"], "2026-05-12")
            self.assertEqual(answer["data"]["total_tokens"], 900)

    def test_answers_day_comparison(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UsageStore(Path(tmp) / "usage.db")
            store.replace_day_sessions("2026-05-10", [usage("s1", "2026-05-10", 100)])
            store.replace_day_sessions("2026-05-13", [usage("s2", "2026-05-13", 500)])

            answer = answer_chat_query(store, "compare May 10 and May 13", "2026-05-13")

            self.assertFalse(answer["unsupported"])
            self.assertEqual(answer["intent"], "compare_days")
            self.assertEqual(answer["data"]["first"]["total_tokens"], 100)
            self.assertEqual(answer["data"]["second"]["total_tokens"], 500)
            self.assertEqual(answer["data"]["difference_tokens"], 400)

    def test_price_questions_are_not_supported_in_v1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            answer = answer_chat_query(UsageStore(Path(tmp) / "usage.db"), "what did this cost", "2026-05-13")

            self.assertTrue(answer["unsupported"])
            self.assertEqual(answer["intent"], "unsupported_pricing")
            self.assertIn("pricing tiles", answer["answer"])


if __name__ == "__main__":
    unittest.main()
