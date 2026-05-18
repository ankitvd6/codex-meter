# Codex Meter

Privacy-first usage analytics for OpenAI Codex on your own machine.

Codex Meter turns local Codex session logs into a clean dashboard for daily token usage, repository activity, pricing estimates, and simple usage questions. It is intentionally small: no cloud backend, no account scraping, no browser cookies, and no hidden telemetry.

## Why Codex Meter?

Codex is powerful, but local usage can be hard to understand once work spans many repos, long sessions, and multiple days. Codex Meter gives you a local ledger for that activity so you can answer practical questions quickly:

- How many tokens did I use today?
- Which repositories are using the most tokens?
- How much did the last 7 days or month-to-date roughly cost?
- Which session was the largest?
- Did one day use more than another?

## Highlights

- **Local-only by design**: reads `~/.codex/sessions` and stores summaries in SQLite on your machine.
- **No auth file access**: does not read `~/.codex/auth.json`.
- **No data upload**: session data stays on your laptop.
- **Accurate daily accounting**: converts cumulative `token_count` events into per-day deltas, so sessions spanning midnight are split correctly.
- **Repository breakdowns**: groups usage by the session working directory.
- **Pricing estimates**: shows selected-day, last-7-days, and month-to-date estimates using OpenAI API pricing, with a local fallback.
- **Rule-based analytics chat**: ask questions like `total tokens in last 3 days`, `top repos this month`, or `compare May 10 and May 13`.
- **Simple stack**: Python standard-library web server plus SQLite. No frontend build system required.

## Demo Flow

```bash
python3 -m codex_meter today
python3 -m codex_meter sessions
python3 -m codex_meter serve
```

Then open:

```text
http://127.0.0.1:9601
```

## How It Works

Codex Meter scans local Codex JSONL session files from:

```text
~/.codex/sessions/YYYY/MM/DD/*.jsonl
```

For each session, it reads `event_msg` records with `token_count` payloads. Codex token counts are cumulative inside a session, so Codex Meter subtracts the previous token snapshot from the current one and assigns that delta to the local calendar day of the event.

The resulting daily rows are stored in:

```text
~/.codex-meter/usage.db
```

Pricing cache is stored in:

```text
~/.codex-meter/pricing.json
```

## Commands

Show today's summary:

```bash
python3 -m codex_meter today
```

Show full JSON for a date:

```bash
python3 -m codex_meter today --date 2026-05-18 --json
```

Show session rows:

```bash
python3 -m codex_meter sessions
```

Scan a specific day into SQLite:

```bash
python3 -m codex_meter scan --date 2026-05-18
```

Start the dashboard:

```bash
python3 -m codex_meter serve
```

Use a custom port:

```bash
python3 -m codex_meter serve --port 9602
```

Use a custom sessions root or database:

```bash
python3 -m codex_meter --sessions-root ~/.codex/sessions --db ~/.codex-meter/usage.db today
```

## Dashboard

The dashboard shows:

- total tokens
- non-cached input tokens
- cached input tokens
- output tokens
- reasoning output tokens
- estimated cost
- last-7-days usage and pricing
- month-to-date pricing
- usage by repository
- usage by session
- a local analytics chat panel

The browser refreshes the dashboard every 30 seconds while it is open.

## Analytics Chat Examples

The chat panel is deterministic and local. It does not call an LLM.

Try:

```text
total tokens in last 3 days
top repos this month
top sessions today
highest usage day this month
compare May 10 and May 13
```

Pricing questions are intentionally handled by dashboard tiles today, not chat.

## Privacy Model

Codex Meter is built for people who want useful usage visibility without giving another tool broad account access.

It reads:

- local Codex session JSONL files under `~/.codex/sessions`
- its own SQLite database under `~/.codex-meter`
- its own pricing cache under `~/.codex-meter`

It does **not** read:

- `~/.codex/auth.json`
- browser cookies
- Keychain entries
- cloud provider credentials

It does **not** send your Codex session content to a server.

The pricing module may fetch public OpenAI pricing data and caches it locally. If that fetch fails, Codex Meter uses built-in fallback rates.

## Development

Run tests:

```bash
python3 -m pytest -q
```

Project layout:

```text
codex_meter/
  cli.py      command-line interface
  parser.py   Codex JSONL parser and daily token delta logic
  store.py    SQLite persistence and summaries
  pricing.py  pricing fetch/cache/estimate logic
  chat.py     local rule-based analytics questions
  web.py      local dashboard server and embedded UI
tests/
  test_*.py
```

## Roadmap Ideas

- Archived session support from `~/.codex/archived_sessions`
- Export CSV/JSON reports
- Optional menu-bar wrapper
- More pricing models and clearer model attribution
- Charts for daily trend and repository trend
- Screenshot assets for the README

## Open Source License

Codex Meter is released under the MIT License. See [LICENSE](LICENSE).

## Positioning

Codex Meter is best for developers who want a lightweight, inspectable, local-first Codex usage meter. It is not trying to be a full multi-provider quota manager. Its strength is that the data path is easy to understand: local Codex logs in, local dashboard out.
