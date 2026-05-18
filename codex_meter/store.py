from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from codex_meter.parser import SessionUsage


TOKEN_COLUMNS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


class UsageStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path.expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def upsert_sessions(self, day: str, sessions: list[SessionUsage]) -> None:
        with self._connect() as connection:
            self._upsert_sessions(connection, day, sessions)

    def replace_day_sessions(self, day: str, sessions: list[SessionUsage]) -> None:
        with self._connect() as connection:
            connection.execute("delete from sessions where day = ?", (day,))
            self._upsert_sessions(connection, day, sessions)

    def daily_summary(self, day: str) -> dict[str, Any]:
        with self._connect() as connection:
            totals = self._fetch_one(
                connection,
                f"""
                select
                    count(*) as session_count,
                    {", ".join(f"coalesce(sum({column}), 0) as {column}" for column in TOKEN_COLUMNS)}
                from sessions
                where day = ?
                """,
                (day,),
            )
            by_cwd = self._fetch_all(
                connection,
                """
                select
                    coalesce(cwd, '(unknown)') as cwd,
                    count(*) as session_count,
                    coalesce(sum(total_tokens), 0) as total_tokens,
                    coalesce(sum(input_tokens), 0) as input_tokens,
                    coalesce(sum(cached_input_tokens), 0) as cached_input_tokens,
                    coalesce(sum(output_tokens), 0) as output_tokens
                from sessions
                where day = ?
                group by coalesce(cwd, '(unknown)')
                order by total_tokens desc
                """,
                (day,),
            )
            sessions = self._fetch_all(
                connection,
                """
                select *
                from sessions
                where day = ?
                order by coalesce(started_at, updated_at, session_id)
                """,
                (day,),
            )

        return {
            "day": day,
            "session_count": totals.pop("session_count"),
            "totals": with_non_cached_input(totals),
            "by_cwd": [with_non_cached_input(row) for row in by_cwd],
            "sessions": [with_non_cached_input(row) for row in sessions],
        }

    def range_summary(self, start_day: str, end_day: str) -> dict[str, Any]:
        with self._connect() as connection:
            totals = self._fetch_one(
                connection,
                f"""
                select
                    count(*) as session_count,
                    {", ".join(f"coalesce(sum({column}), 0) as {column}" for column in TOKEN_COLUMNS)}
                from sessions
                where day between ? and ?
                """,
                (start_day, end_day),
            )
            sessions = self._fetch_all(
                connection,
                """
                select *
                from sessions
                where day between ? and ?
                order by coalesce(started_at, updated_at, session_id)
                """,
                (start_day, end_day),
            )

        return {
            "start_day": start_day,
            "end_day": end_day,
            "session_count": totals.pop("session_count"),
            "totals": with_non_cached_input(totals),
            "sessions": [with_non_cached_input(row) for row in sessions],
        }

    def _init_db(self) -> None:
        with self._connect() as connection:
            self._migrate_primary_key(connection)
            connection.execute(
                """
                create table if not exists sessions (
                    day text not null,
                    session_id text not null,
                    file_path text not null,
                    started_at text,
                    updated_at text,
                    cwd text,
                    model_provider text,
                    model text,
                    input_tokens integer not null,
                    cached_input_tokens integer not null,
                    output_tokens integer not null,
                    reasoning_output_tokens integer not null,
                    total_tokens integer not null,
                    file_mtime real not null,
                    primary key(day, session_id)
                )
                """
            )
            connection.execute("create index if not exists idx_sessions_day on sessions(day)")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _fetch_one(connection: sqlite3.Connection, query: str, params: tuple[Any, ...]) -> dict[str, Any]:
        row = connection.execute(query, params).fetchone()
        return dict(row) if row else {}

    @staticmethod
    def _fetch_all(connection: sqlite3.Connection, query: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [dict(row) for row in connection.execute(query, params).fetchall()]

    @staticmethod
    def _upsert_sessions(connection: sqlite3.Connection, day: str, sessions: list[SessionUsage]) -> None:
        connection.executemany(
            """
            insert into sessions (
                day, session_id, file_path, started_at, updated_at, cwd,
                model_provider, model, input_tokens, cached_input_tokens,
                output_tokens, reasoning_output_tokens, total_tokens, file_mtime
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(day, session_id) do update set
                file_path = excluded.file_path,
                started_at = excluded.started_at,
                updated_at = excluded.updated_at,
                cwd = excluded.cwd,
                model_provider = excluded.model_provider,
                model = excluded.model,
                input_tokens = excluded.input_tokens,
                cached_input_tokens = excluded.cached_input_tokens,
                output_tokens = excluded.output_tokens,
                reasoning_output_tokens = excluded.reasoning_output_tokens,
                total_tokens = excluded.total_tokens,
                file_mtime = excluded.file_mtime
            """,
            [
                (
                    day,
                    session.session_id,
                    session.file_path,
                    session.started_at,
                    session.updated_at,
                    session.cwd,
                    session.model_provider,
                    session.model,
                    session.input_tokens,
                    session.cached_input_tokens,
                    session.output_tokens,
                    session.reasoning_output_tokens,
                    session.total_tokens,
                    session.file_mtime,
                )
                for session in sessions
            ],
        )

    @staticmethod
    def _migrate_primary_key(connection: sqlite3.Connection) -> None:
        row = connection.execute("select sql from sqlite_master where type = 'table' and name = 'sessions'").fetchone()
        if not row:
            return

        sql = row["sql"] if isinstance(row, sqlite3.Row) else row[0]
        normalized = " ".join(sql.lower().split())
        if "primary key(day, session_id)" in normalized:
            return
        if "session_id text primary key" not in normalized:
            return

        connection.execute("alter table sessions rename to sessions_old")
        connection.execute(
            """
            create table sessions (
                day text not null,
                session_id text not null,
                file_path text not null,
                started_at text,
                updated_at text,
                cwd text,
                model_provider text,
                model text,
                input_tokens integer not null,
                cached_input_tokens integer not null,
                output_tokens integer not null,
                reasoning_output_tokens integer not null,
                total_tokens integer not null,
                file_mtime real not null,
                primary key(day, session_id)
            )
            """
        )
        connection.execute(
            """
            insert or replace into sessions (
                day, session_id, file_path, started_at, updated_at, cwd,
                model_provider, model, input_tokens, cached_input_tokens,
                output_tokens, reasoning_output_tokens, total_tokens, file_mtime
            )
            select
                day, session_id, file_path, started_at, updated_at, cwd,
                model_provider, model, input_tokens, cached_input_tokens,
                output_tokens, reasoning_output_tokens, total_tokens, file_mtime
            from sessions_old
            """
        )
        connection.execute("drop table sessions_old")


def with_non_cached_input(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    row["non_cached_input_tokens"] = max(int(row.get("input_tokens") or 0) - int(row.get("cached_input_tokens") or 0), 0)
    return row
