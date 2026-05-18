import json
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from codex_meter.parser import parse_session_file, scan_session_day


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")


class ParserTests(unittest.TestCase):
    def test_parse_session_file_uses_latest_cumulative_token_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session_file = Path(tmp) / "rollout.jsonl"
            write_jsonl(
                session_file,
                [
                    {
                        "timestamp": "2026-05-05T08:00:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "session-1",
                            "timestamp": "2026-05-05T08:00:00Z",
                            "cwd": "/repo/a",
                            "model_provider": "oca",
                        },
                    },
                    {
                        "timestamp": "2026-05-05T08:01:00Z",
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "info": {
                                "total_token_usage": {
                                    "input_tokens": 100,
                                    "cached_input_tokens": 20,
                                    "output_tokens": 5,
                                    "reasoning_output_tokens": 2,
                                    "total_tokens": 105,
                                }
                            },
                        },
                    },
                    {
                        "timestamp": "2026-05-05T08:02:00Z",
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "info": {
                                "total_token_usage": {
                                    "input_tokens": 150,
                                    "cached_input_tokens": 40,
                                    "output_tokens": 7,
                                    "reasoning_output_tokens": 3,
                                    "total_tokens": 157,
                                }
                            },
                        },
                    },
                ],
            )

            parsed = parse_session_file(session_file)

            self.assertIsNotNone(parsed)
            assert parsed is not None
            self.assertEqual(parsed.session_id, "session-1")
            self.assertEqual(parsed.cwd, "/repo/a")
            self.assertEqual(parsed.input_tokens, 150)
            self.assertEqual(parsed.cached_input_tokens, 40)
            self.assertEqual(parsed.output_tokens, 7)
            self.assertEqual(parsed.reasoning_output_tokens, 3)
            self.assertEqual(parsed.total_tokens, 157)

    def test_scan_session_day_skips_files_without_token_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            day_dir = Path(tmp) / "2026" / "05" / "05"
            day_dir.mkdir(parents=True)
            write_jsonl(day_dir / "with-usage.jsonl", [
                {"type": "session_meta", "payload": {"id": "session-1", "cwd": "/repo/a"}},
                {
                    "timestamp": "2026-05-05T08:02:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 3,
                                "cached_input_tokens": 1,
                                "output_tokens": 2,
                                "reasoning_output_tokens": 0,
                                "total_tokens": 5,
                            }
                        },
                    },
                },
            ])
            write_jsonl(day_dir / "without-usage.jsonl", [{"type": "session_meta", "payload": {"id": "skip-me"}}])

            sessions = scan_session_day(Path(tmp), "2026-05-05")

            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0].session_id, "session-1")

    def test_scan_session_day_uses_latest_token_event_local_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            may_11_dir = Path(tmp) / "2026" / "05" / "11"
            may_11_dir.mkdir(parents=True)
            write_jsonl(may_11_dir / "continued-into-next-local-day.jsonl", [
                {
                    "timestamp": "2026-05-11T17:00:00Z",
                    "type": "session_meta",
                    "payload": {
                        "id": "session-continued",
                        "timestamp": "2026-05-11T17:00:00Z",
                        "cwd": "/repo/ircm-management-plane",
                    },
                },
                {
                    "timestamp": "2026-05-11T19:00:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 10,
                                "cached_input_tokens": 2,
                                "output_tokens": 1,
                                "reasoning_output_tokens": 0,
                                "total_tokens": 11,
                            }
                        },
                    },
                },
            ])

            may_11_sessions = scan_session_day(Path(tmp), "2026-05-11", ZoneInfo("Asia/Kolkata"))
            may_12_sessions = scan_session_day(Path(tmp), "2026-05-12", ZoneInfo("Asia/Kolkata"))

            self.assertEqual(may_11_sessions, [])
            self.assertEqual(len(may_12_sessions), 1)
            self.assertEqual(may_12_sessions[0].session_id, "session-continued")

    def test_scan_session_day_counts_only_token_deltas_for_local_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            may_4_dir = Path(tmp) / "2026" / "05" / "04"
            may_4_dir.mkdir(parents=True)
            write_jsonl(may_4_dir / "spans-days.jsonl", [
                {
                    "timestamp": "2026-05-04T17:00:00Z",
                    "type": "session_meta",
                    "payload": {"id": "session-spans-days", "timestamp": "2026-05-04T17:00:00Z", "cwd": "/repo/a"},
                },
                {
                    "timestamp": "2026-05-04T17:30:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 100,
                                "cached_input_tokens": 20,
                                "output_tokens": 10,
                                "reasoning_output_tokens": 3,
                                "total_tokens": 110,
                            }
                        },
                    },
                },
                {
                    "timestamp": "2026-05-04T19:00:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 150,
                                "cached_input_tokens": 25,
                                "output_tokens": 15,
                                "reasoning_output_tokens": 4,
                                "total_tokens": 165,
                            }
                        },
                    },
                },
            ])

            may_5_sessions = scan_session_day(Path(tmp), "2026-05-05", ZoneInfo("Asia/Kolkata"))

            self.assertEqual(len(may_5_sessions), 1)
            self.assertEqual(may_5_sessions[0].input_tokens, 50)
            self.assertEqual(may_5_sessions[0].cached_input_tokens, 5)
            self.assertEqual(may_5_sessions[0].output_tokens, 5)
            self.assertEqual(may_5_sessions[0].reasoning_output_tokens, 1)
            self.assertEqual(may_5_sessions[0].total_tokens, 55)

    def test_scan_session_day_does_not_backdate_later_usage_to_original_chat_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            may_10_dir = Path(tmp) / "2026" / "05" / "10"
            may_10_dir.mkdir(parents=True)
            write_jsonl(may_10_dir / "chat-a.jsonl", [
                {
                    "timestamp": "2026-05-10T05:00:00Z",
                    "type": "session_meta",
                    "payload": {"id": "chat-a", "timestamp": "2026-05-10T05:00:00Z", "cwd": "/repo/a"},
                },
                {
                    "timestamp": "2026-05-10T05:30:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 90_000,
                                "cached_input_tokens": 10_000,
                                "output_tokens": 10_000,
                                "reasoning_output_tokens": 1_000,
                                "total_tokens": 100_000,
                            }
                        },
                    },
                },
                {
                    "timestamp": "2026-05-13T05:30:00Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {
                                "input_tokens": 540_000,
                                "cached_input_tokens": 60_000,
                                "output_tokens": 60_000,
                                "reasoning_output_tokens": 6_000,
                                "total_tokens": 600_000,
                            }
                        },
                    },
                },
            ])

            may_10_sessions = scan_session_day(Path(tmp), "2026-05-10", ZoneInfo("Asia/Kolkata"))
            may_11_sessions = scan_session_day(Path(tmp), "2026-05-11", ZoneInfo("Asia/Kolkata"))
            may_12_sessions = scan_session_day(Path(tmp), "2026-05-12", ZoneInfo("Asia/Kolkata"))
            may_13_sessions = scan_session_day(Path(tmp), "2026-05-13", ZoneInfo("Asia/Kolkata"))

            self.assertEqual(len(may_10_sessions), 1)
            self.assertEqual(may_10_sessions[0].session_id, "chat-a")
            self.assertEqual(may_10_sessions[0].total_tokens, 100_000)
            self.assertEqual(may_11_sessions, [])
            self.assertEqual(may_12_sessions, [])
            self.assertEqual(len(may_13_sessions), 1)
            self.assertEqual(may_13_sessions[0].session_id, "chat-a")
            self.assertEqual(may_13_sessions[0].total_tokens, 500_000)


if __name__ == "__main__":
    unittest.main()
