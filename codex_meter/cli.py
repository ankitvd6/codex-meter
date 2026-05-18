from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from codex_meter.parser import scan_session_day
from codex_meter.store import UsageStore
from codex_meter.web import serve_dashboard


DEFAULT_SESSIONS_ROOT = Path.home() / ".codex" / "sessions"
DEFAULT_DB_PATH = Path.home() / ".codex-meter" / "usage.db"


def main() -> None:
    parser = argparse.ArgumentParser(prog="codex-meter", description="Track local Codex token usage from session JSONL files.")
    parser.add_argument("--sessions-root", type=Path, default=DEFAULT_SESSIONS_ROOT)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)

    subparsers = parser.add_subparsers(dest="command", required=True)

    today_parser = subparsers.add_parser("today", help="Print today's local Codex token usage.")
    today_parser.add_argument("--date", default=date.today().isoformat())
    today_parser.add_argument("--json", action="store_true", help="Print full JSON summary.")

    sessions_parser = subparsers.add_parser("sessions", help="Print today's sessions.")
    sessions_parser.add_argument("--date", default=date.today().isoformat())

    scan_parser = subparsers.add_parser("scan", help="Scan a day into the local SQLite database.")
    scan_parser.add_argument("--date", default=date.today().isoformat())

    serve_parser = subparsers.add_parser("serve", help="Start the local dashboard.")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=9601)
    serve_parser.add_argument("--date", default=date.today().isoformat())

    args = parser.parse_args()
    store = UsageStore(args.db)

    if args.command == "scan":
        sessions = refresh_day(store, args.sessions_root, args.date)
        print(f"Scanned {len(sessions)} sessions for {args.date} into {args.db}")
        return

    if args.command == "today":
        refresh_day(store, args.sessions_root, args.date)
        summary = store.daily_summary(args.date)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print_summary(summary)
        return

    if args.command == "sessions":
        refresh_day(store, args.sessions_root, args.date)
        summary = store.daily_summary(args.date)
        print_sessions(summary)
        return

    if args.command == "serve":
        serve_dashboard(args.host, args.port, args.sessions_root, args.db, args.date)
        return


def refresh_day(store: UsageStore, sessions_root: Path, day: str) -> list:
    sessions = scan_session_day(sessions_root.expanduser(), day)
    store.replace_day_sessions(day, sessions)
    return sessions


def print_summary(summary: dict) -> None:
    totals = summary["totals"]
    print(f"{summary['day']}: {format_number(totals['total_tokens'])} tokens across {summary['session_count']} sessions")
    print("")
    print(f"Input:      {format_number(totals['input_tokens'])}")
    print(f"Cached:     {format_number(totals['cached_input_tokens'])}")
    print(f"Output:     {format_number(totals['output_tokens'])}")
    print(f"Reasoning:  {format_number(totals['reasoning_output_tokens'])}")


def print_sessions(summary: dict) -> None:
    for session in summary["sessions"]:
        cwd = session.get("cwd") or "(unknown)"
        print(f"{format_number(session['total_tokens']).rjust(12)}  {session.get('started_at') or ''}  {cwd}")


def format_number(value: int) -> str:
    return f"{value:,}"
