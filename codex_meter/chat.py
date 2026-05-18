from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from codex_meter.store import TOKEN_COLUMNS, UsageStore, with_non_cached_input


EXAMPLE_QUESTIONS = (
    "Try: total tokens in last 3 days, top repos this month, top sessions today, "
    "highest usage day this month, or compare May 10 and May 13."
)

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


@dataclass(frozen=True)
class ChatQuery:
    intent: str
    start_day: str | None = None
    end_day: str | None = None
    compare_days: tuple[str, str] | None = None
    unsupported: bool = False


def parse_chat_query(message: str, selected_day: str) -> ChatQuery:
    try:
        anchor = _parse_day(selected_day)
    except ValueError:
        return ChatQuery("unsupported", unsupported=True)

    text = " ".join((message or "").strip().lower().split())
    if not text:
        return ChatQuery("unsupported", unsupported=True)
    if any(word in text for word in ("price", "pricing", "cost", "spend", "spent", "dollar", "usd")):
        return ChatQuery("unsupported_pricing", unsupported=True)

    compared = _parse_compare_days(text, anchor)
    if compared:
        return ChatQuery("compare_days", compare_days=compared)

    start_day, end_day = _parse_range(text, anchor)
    if "top" in text and _contains_any(text, ("repo", "repos", "repository", "repositories", "cwd", "project")):
        return ChatQuery("top_repositories", start_day=start_day, end_day=end_day)
    if "top" in text and _contains_any(text, ("session", "sessions", "chat", "chats")):
        return ChatQuery("top_sessions", start_day=start_day, end_day=end_day)
    if _contains_any(text, ("highest", "max", "maximum", "biggest", "most")) and _contains_any(text, ("day", "date", "usage")):
        return ChatQuery("highest_usage_day", start_day=start_day, end_day=end_day)
    if _contains_any(text, ("total", "usage", "tokens", "input", "cached", "output", "reasoning", "average", "avg")):
        return ChatQuery("range_total", start_day=start_day, end_day=end_day)

    return ChatQuery("unsupported", unsupported=True)


def answer_chat_query(store: UsageStore, message: str, selected_day: str) -> dict[str, Any]:
    query = parse_chat_query(message, selected_day)

    if query.intent == "unsupported_pricing":
        return _unsupported(
            "unsupported_pricing",
            "Pricing questions are not supported in chat yet. Use the dashboard pricing tiles for estimated spend.",
        )
    if query.unsupported:
        return _unsupported("unsupported", f"I can answer token usage analytics questions. {EXAMPLE_QUESTIONS}")

    if query.intent == "compare_days" and query.compare_days:
        return _answer_compare_days(store, query.compare_days)
    if query.start_day and query.end_day:
        if query.intent == "top_repositories":
            return _answer_top_repositories(store, query.start_day, query.end_day)
        if query.intent == "top_sessions":
            return _answer_top_sessions(store, query.start_day, query.end_day)
        if query.intent == "highest_usage_day":
            return _answer_highest_usage_day(store, query.start_day, query.end_day)
        if query.intent == "range_total":
            return _answer_range_total(store, query.start_day, query.end_day)

    return _unsupported("unsupported", f"I could not map that question to token analytics. {EXAMPLE_QUESTIONS}")


def query_days_to_refresh(message: str, selected_day: str) -> list[str]:
    query = parse_chat_query(message, selected_day)
    if query.compare_days:
        return list(query.compare_days)
    if query.start_day and query.end_day:
        return _iter_days(query.start_day, query.end_day)
    return [selected_day]


def _answer_range_total(store: UsageStore, start_day: str, end_day: str) -> dict[str, Any]:
    summary = store.range_summary(start_day, end_day)
    days = _iter_days(start_day, end_day)
    totals = summary["totals"]
    average = round(int(totals["total_tokens"]) / max(len(days), 1))
    answer = (
        f"From {start_day} to {end_day}, you used {format_number(totals['total_tokens'])} total tokens "
        f"across {summary['session_count']} sessions. Daily average: {format_number(average)} tokens."
    )
    return {
        "answer": answer,
        "intent": "range_total",
        "unsupported": False,
        "data": {
            "start_day": start_day,
            "end_day": end_day,
            "day_count": len(days),
            "session_count": summary["session_count"],
            "totals": totals,
            "average_daily_total_tokens": average,
        },
    }


def _answer_top_repositories(store: UsageStore, start_day: str, end_day: str) -> dict[str, Any]:
    repositories: dict[str, dict[str, Any]] = {}
    for session in store.range_summary(start_day, end_day)["sessions"]:
        cwd = session.get("cwd") or "(unknown)"
        row = repositories.setdefault(cwd, {"cwd": cwd, "session_count": 0, **_empty_totals()})
        row["session_count"] += 1
        _add_tokens(row, session)

    rows = sorted((with_non_cached_input(row) for row in repositories.values()), key=lambda row: row["total_tokens"], reverse=True)[:5]
    lead = rows[0] if rows else None
    answer = (
        f"Top repository from {start_day} to {end_day}: {lead['cwd']} with {format_number(lead['total_tokens'])} tokens."
        if lead
        else f"No repository usage found from {start_day} to {end_day}."
    )
    return {"answer": answer, "intent": "top_repositories", "unsupported": False, "data": {"start_day": start_day, "end_day": end_day, "repositories": rows}}


def _answer_top_sessions(store: UsageStore, start_day: str, end_day: str) -> dict[str, Any]:
    rows = sorted(store.range_summary(start_day, end_day)["sessions"], key=lambda row: row["total_tokens"], reverse=True)[:5]
    lead = rows[0] if rows else None
    answer = (
        f"Top session from {start_day} to {end_day}: {lead['session_id']} with {format_number(lead['total_tokens'])} tokens."
        if lead
        else f"No session usage found from {start_day} to {end_day}."
    )
    return {"answer": answer, "intent": "top_sessions", "unsupported": False, "data": {"start_day": start_day, "end_day": end_day, "sessions": rows}}


def _answer_highest_usage_day(store: UsageStore, start_day: str, end_day: str) -> dict[str, Any]:
    rows = []
    for day in _iter_days(start_day, end_day):
        summary = store.daily_summary(day)
        rows.append({"day": day, "session_count": summary["session_count"], **summary["totals"]})
    highest = max(rows, key=lambda row: row["total_tokens"], default={"day": start_day, "total_tokens": 0, "session_count": 0})
    answer = (
        f"Highest usage day from {start_day} to {end_day}: {highest['day']} "
        f"with {format_number(highest['total_tokens'])} tokens."
    )
    return {"answer": answer, "intent": "highest_usage_day", "unsupported": False, "data": highest | {"start_day": start_day, "end_day": end_day, "days": rows}}


def _answer_compare_days(store: UsageStore, days: tuple[str, str]) -> dict[str, Any]:
    first_day, second_day = days
    first = store.daily_summary(first_day)["totals"]
    second = store.daily_summary(second_day)["totals"]
    difference = int(second["total_tokens"]) - int(first["total_tokens"])
    direction = "more" if difference >= 0 else "fewer"
    answer = (
        f"{second_day} used {format_number(abs(difference))} {direction} tokens than {first_day}. "
        f"{first_day}: {format_number(first['total_tokens'])}. {second_day}: {format_number(second['total_tokens'])}."
    )
    return {
        "answer": answer,
        "intent": "compare_days",
        "unsupported": False,
        "data": {
            "first_day": first_day,
            "second_day": second_day,
            "first": first,
            "second": second,
            "difference_tokens": difference,
        },
    }


def _parse_range(text: str, anchor: datetime) -> tuple[str, str]:
    last_match = re.search(r"\blast\s+(\d{1,3})\s+days?\b", text)
    if last_match:
        count = max(int(last_match.group(1)), 1)
        return _iso(anchor - timedelta(days=count - 1)), _iso(anchor)
    if "yesterday" in text:
        day = anchor - timedelta(days=1)
        return _iso(day), _iso(day)
    if "today" in text:
        return _iso(anchor), _iso(anchor)
    if "this month" in text or "month to date" in text or "month-to-date" in text or "mtd" in text:
        return _iso(anchor.replace(day=1)), _iso(anchor)

    dates = _extract_dates(text, anchor)
    if len(dates) == 1:
        return dates[0], dates[0]

    return _iso(anchor), _iso(anchor)


def _parse_compare_days(text: str, anchor: datetime) -> tuple[str, str] | None:
    if not _contains_any(text, ("compare", "versus", " vs ", "difference", "diff")):
        return None
    dates = _extract_dates(text, anchor)
    if len(dates) >= 2:
        return dates[0], dates[1]
    relative_dates = []
    if "yesterday" in text:
        relative_dates.append(_iso(anchor - timedelta(days=1)))
    if "today" in text:
        relative_dates.append(_iso(anchor))
    if len(relative_dates) >= 2:
        return relative_dates[0], relative_dates[1]
    return None


def _extract_dates(text: str, anchor: datetime) -> list[str]:
    dates: list[str] = []
    for match in re.finditer(r"\b(20\d{2}-\d{2}-\d{2})\b", text):
        try:
            dates.append(_iso(_parse_day(match.group(1))))
        except ValueError:
            continue
    month_pattern = r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})\b"
    for match in re.finditer(month_pattern, text):
        month = MONTHS[match.group(1)]
        day = int(match.group(2))
        try:
            dates.append(datetime(anchor.year, month, day).date().isoformat())
        except ValueError:
            continue
    return list(dict.fromkeys(dates))


def _parse_day(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d")


def _iso(value: datetime) -> str:
    return value.date().isoformat()


def _iter_days(start_day: str, end_day: str) -> list[str]:
    start = _parse_day(start_day)
    end = _parse_day(end_day)
    days = []
    current = start
    while current <= end:
        days.append(_iso(current))
        current += timedelta(days=1)
    return days


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def _empty_totals() -> dict[str, int]:
    return {column: 0 for column in TOKEN_COLUMNS}


def _add_tokens(target: dict[str, Any], source: dict[str, Any]) -> None:
    for column in TOKEN_COLUMNS:
        target[column] += int(source.get(column) or 0)


def _unsupported(intent: str, answer: str) -> dict[str, Any]:
    return {"answer": answer, "intent": intent, "unsupported": True, "data": {}}


def format_number(value: int) -> str:
    return f"{int(value):,}"
