from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any


TOKEN_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


@dataclass(frozen=True)
class SessionUsage:
    session_id: str
    file_path: str
    started_at: str | None
    updated_at: str | None
    cwd: str | None
    model_provider: str | None
    model: str | None
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    reasoning_output_tokens: int
    total_tokens: int
    file_mtime: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def scan_session_day(sessions_root: Path, day: str, local_timezone: timezone | None = None) -> list[SessionUsage]:
    tz = local_timezone or datetime.now().astimezone().tzinfo
    sessions = []
    for session_file in sorted(sessions_root.glob("*/*/*/*.jsonl")):
        session = parse_session_file_for_day(session_file, day, tz)
        if session:
            sessions.append(session)
    return sorted(sessions, key=lambda session: session.started_at or session.updated_at or session.file_path)


def candidate_utc_day_dirs(sessions_root: Path, local_day: str, local_timezone: timezone) -> list[Path]:
    local_date = datetime.strptime(local_day, "%Y-%m-%d").date()
    start = datetime.combine(local_date, time.min, tzinfo=local_timezone).astimezone(timezone.utc).date()
    end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=local_timezone).astimezone(timezone.utc).date()
    days = []
    current = start
    while current <= end:
        days.append(sessions_root / current.strftime("%Y") / current.strftime("%m") / current.strftime("%d"))
        current += timedelta(days=1)
    return days


def session_local_day(session: SessionUsage, local_timezone: timezone) -> str | None:
    timestamp = session.updated_at or session.started_at
    if not timestamp:
        return None
    return timestamp_local_day(timestamp, local_timezone)


def timestamp_local_day(timestamp: str, local_timezone: timezone) -> str:
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(local_timezone).date().isoformat()


def parse_session_file(path: Path) -> SessionUsage | None:
    meta: dict[str, Any] = {}
    last_token_event: dict[str, Any] | None = None

    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if record.get("type") == "session_meta" and not meta:
                    meta = record.get("payload") or {}
                    continue

                payload = record.get("payload") or {}
                if record.get("type") == "event_msg" and payload.get("type") == "token_count":
                    usage = ((payload.get("info") or {}).get("total_token_usage") or {})
                    if usage:
                        last_token_event = record
    except OSError:
        return None

    if not last_token_event:
        return None

    payload = last_token_event.get("payload") or {}
    info = payload.get("info") or {}
    usage = info.get("total_token_usage") or {}
    session_id = str(meta.get("id") or path.stem)

    return SessionUsage(
        session_id=session_id,
        file_path=str(path),
        started_at=meta.get("timestamp"),
        updated_at=last_token_event.get("timestamp"),
        cwd=meta.get("cwd"),
        model_provider=meta.get("model_provider"),
        model=meta.get("model"),
        input_tokens=int(usage.get("input_tokens") or 0),
        cached_input_tokens=int(usage.get("cached_input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        reasoning_output_tokens=int(usage.get("reasoning_output_tokens") or 0),
        total_tokens=int(usage.get("total_tokens") or 0),
        file_mtime=path.stat().st_mtime,
    )


def parse_session_file_for_day(path: Path, day: str, local_timezone: timezone) -> SessionUsage | None:
    meta: dict[str, Any] = {}
    totals = {field: 0 for field in TOKEN_FIELDS}
    previous_usage = {field: 0 for field in TOKEN_FIELDS}
    first_event_at: str | None = None
    last_event_at: str | None = None

    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if record.get("type") == "session_meta" and not meta:
                    meta = record.get("payload") or {}
                    continue

                payload = record.get("payload") or {}
                if record.get("type") != "event_msg" or payload.get("type") != "token_count":
                    continue

                usage = ((payload.get("info") or {}).get("total_token_usage") or {})
                if not usage:
                    continue

                current_usage = {field: int(usage.get(field) or 0) for field in TOKEN_FIELDS}
                event_day = timestamp_local_day(record.get("timestamp") or "", local_timezone)
                if event_day == day:
                    for field in TOKEN_FIELDS:
                        totals[field] += max(current_usage[field] - previous_usage[field], 0)
                    first_event_at = first_event_at or record.get("timestamp")
                    last_event_at = record.get("timestamp")
                previous_usage = current_usage
    except (OSError, ValueError):
        return None

    if not last_event_at or totals["total_tokens"] == 0:
        return None

    session_id = str(meta.get("id") or path.stem)
    return SessionUsage(
        session_id=session_id,
        file_path=str(path),
        started_at=first_event_at or meta.get("timestamp"),
        updated_at=last_event_at,
        cwd=meta.get("cwd"),
        model_provider=meta.get("model_provider"),
        model=meta.get("model"),
        input_tokens=totals["input_tokens"],
        cached_input_tokens=totals["cached_input_tokens"],
        output_tokens=totals["output_tokens"],
        reasoning_output_tokens=totals["reasoning_output_tokens"],
        total_tokens=totals["total_tokens"],
        file_mtime=path.stat().st_mtime,
    )
