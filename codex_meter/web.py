from __future__ import annotations

import json
import errno
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from codex_meter.chat import answer_chat_query, query_days_to_refresh
from codex_meter.parser import scan_session_day
from codex_meter.pricing import with_pricing
from codex_meter.store import UsageStore


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Codex Meter Usage</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230f766e'/%3E%3Cpath d='M18 20h28v6H18zm0 12h28v6H18zm0 12h18v6H18z' fill='white'/%3E%3Ccircle cx='47' cy='47' r='7' fill='%23d8f3ef'/%3E%3C/svg%3E">
  <style>
    :root {
      color-scheme: light;
      --bg: #f7f8fb;
      --panel: #ffffff;
      --text: #17202a;
      --muted: #64748b;
      --line: #d9e1ec;
      --accent: #0f766e;
      --accent-soft: #d8f3ef;
      --warn: #b45309;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }
    header {
      background: #ffffff;
      border-bottom: 1px solid var(--line);
      padding: 18px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }
    h1 { margin: 0; font-size: 22px; font-weight: 750; }
    main { max-width: 1480px; margin: 0 auto; padding: 24px; }
    .dashboard-shell {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 360px;
      gap: 18px;
      align-items: start;
    }
    .dashboard-content { min-width: 0; }
    .toolbar { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    input, button {
      height: 36px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #ffffff;
      color: var(--text);
      font: inherit;
      padding: 0 10px;
    }
    button {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
      cursor: pointer;
      font-weight: 650;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      min-width: 92px;
      transition: background 160ms ease, border-color 160ms ease, opacity 160ms ease, transform 160ms ease;
    }
    button:hover { transform: translateY(-1px); }
    button:disabled {
      cursor: wait;
      opacity: 0.78;
      transform: none;
    }
    .spinner {
      width: 14px;
      height: 14px;
      border: 2px solid rgba(255, 255, 255, 0.45);
      border-top-color: #ffffff;
      border-radius: 50%;
      display: none;
      animation: spin 700ms linear infinite;
    }
    button.is-loading .spinner { display: inline-block; }
    @keyframes spin {
      to { transform: rotate(360deg); }
    }
    .status { color: var(--muted); font-size: 13px; margin-top: 10px; }
    .metrics {
      display: grid;
      grid-template-columns: repeat(6, minmax(150px, 1fr));
      gap: 12px;
      margin: 20px 0;
      transition: opacity 180ms ease, filter 180ms ease;
    }
    .metrics.is-loading {
      opacity: 0.62;
      filter: saturate(0.88);
    }
    .metric, .panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
    }
    .metric {
      padding: 16px;
      min-width: 0;
      transition: border-color 200ms ease, box-shadow 200ms ease, transform 200ms ease;
    }
    .metrics.is-loading .metric {
      animation: metricPulse 900ms ease-in-out infinite alternate;
    }
    .metric.is-changed {
      border-color: rgba(15, 118, 110, 0.52);
      box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.12);
      transform: translateY(-1px);
    }
    @keyframes metricPulse {
      from { box-shadow: 0 0 0 rgba(15, 118, 110, 0); }
      to { box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.08); }
    }
    .metric-label { color: var(--muted); font-size: 13px; margin-bottom: 8px; }
    .metric-value { font-size: 24px; font-weight: 780; overflow-wrap: anywhere; }
    .metric-note { color: var(--muted); font-size: 12px; line-height: 1.35; margin-top: 6px; overflow-wrap: anywhere; }
    .price-lines { display: grid; gap: 3px; }
    .price-lines div { display: flex; justify-content: space-between; gap: 8px; }
    .layout {
      display: grid;
      grid-template-columns: minmax(0, 1fr);
      gap: 16px;
    }
    .panel { overflow: hidden; }
    .panel h2 {
      font-size: 16px;
      margin: 0;
      padding: 14px 16px;
      border-bottom: 1px solid var(--line);
      background: #fbfcfe;
    }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th, td { padding: 10px 12px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
    th { color: var(--muted); font-size: 12px; font-weight: 700; text-transform: uppercase; }
    td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
    .cwd { max-width: 520px; overflow-wrap: anywhere; }
    .empty { padding: 18px; color: var(--muted); }
    .active { color: var(--accent); font-weight: 700; }
    .idle { color: var(--warn); font-weight: 700; }
    .chat-panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      min-height: 560px;
      max-height: calc(100vh - 132px);
      display: flex;
      flex-direction: column;
      position: sticky;
      top: 18px;
      overflow: hidden;
    }
    .chat-header {
      padding: 14px 16px;
      border-bottom: 1px solid var(--line);
      background: #fbfcfe;
    }
    .chat-header h2 { font-size: 16px; margin: 0; }
    .chat-subtitle { color: var(--muted); font-size: 12px; line-height: 1.35; margin-top: 4px; }
    .chat-messages {
      display: grid;
      gap: 10px;
      overflow-y: auto;
      padding: 14px;
      flex: 1;
      align-content: start;
    }
    .chat-message {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px 12px;
      line-height: 1.45;
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    .chat-message.user {
      background: var(--accent-soft);
      border-color: rgba(15, 118, 110, 0.28);
    }
    .chat-message.assistant { background: #ffffff; }
    .chat-examples {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      padding: 0 14px 12px;
    }
    .chat-example {
      height: 30px;
      min-width: 0;
      color: var(--accent);
      background: #ffffff;
      border-color: rgba(15, 118, 110, 0.28);
      font-size: 12px;
      font-weight: 650;
    }
    .chat-form {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 8px;
      padding: 12px;
      border-top: 1px solid var(--line);
      background: #fbfcfe;
    }
    .chat-form input { width: 100%; }
    .chat-form button { min-width: 66px; }
    @media (max-width: 860px) {
      header { align-items: flex-start; flex-direction: column; }
      main { padding: 16px; }
      .dashboard-shell { grid-template-columns: 1fr; }
      .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .chat-panel {
        position: static;
        min-height: 440px;
        max-height: none;
      }
      table { font-size: 13px; }
      th:nth-child(2), td:nth-child(2), th:nth-child(5), td:nth-child(5) { display: none; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Codex Meter Usage</h1>
      <div class="status" id="status">Loading local sessions...</div>
    </div>
    <div class="toolbar">
      <input id="day" type="date">
      <button id="refresh"><span class="spinner" aria-hidden="true"></span><span id="refresh-label">Refresh</span></button>
    </div>
  </header>
  <main>
    <div class="dashboard-shell">
      <div class="dashboard-content">
        <section class="metrics" id="metrics">
          <div class="metric"><div class="metric-label">Total</div><div class="metric-value" id="total">0</div></div>
          <div class="metric">
            <div class="metric-label">Non-Cached Input</div>
            <div class="metric-value" id="non-cached-input">0</div>
            <div class="metric-note" id="input-note">total input: 0</div>
          </div>
          <div class="metric"><div class="metric-label">Cached</div><div class="metric-value" id="cached">0</div></div>
          <div class="metric"><div class="metric-label">Output</div><div class="metric-value" id="output">0</div></div>
          <div class="metric"><div class="metric-label">Reasoning</div><div class="metric-value" id="reasoning">0</div></div>
          <div class="metric">
            <div class="metric-label">Estimated Price</div>
            <div class="metric-value" id="price">$0.00</div>
            <div class="metric-note price-lines" id="price-note"></div>
          </div>
          <div class="metric">
            <div class="metric-label">Last 7 Days Tokens</div>
            <div class="metric-value" id="last-7-total">0</div>
            <div class="metric-note" id="last-7-note"></div>
          </div>
          <div class="metric">
            <div class="metric-label">Last 7 Days Price</div>
            <div class="metric-value" id="last-7-price">$0.00</div>
            <div class="metric-note price-lines" id="last-7-price-note"></div>
          </div>
          <div class="metric">
            <div class="metric-label">Month To Date Price</div>
            <div class="metric-value" id="mtd-price">$0.00</div>
            <div class="metric-note price-lines" id="mtd-price-note"></div>
          </div>
        </section>
        <section class="layout">
          <div class="panel">
            <h2>Repository Breakdown</h2>
            <div id="cwd-table"></div>
          </div>
          <div class="panel">
            <h2>Sessions</h2>
            <div id="session-table"></div>
          </div>
        </section>
      </div>
      <aside class="chat-panel" id="chat-panel">
        <div class="chat-header">
          <h2>Ask Usage</h2>
          <div class="chat-subtitle">Ask token questions using the selected date as context.</div>
        </div>
        <div class="chat-messages" id="chat-messages"></div>
        <div class="chat-examples">
          <button class="chat-example" type="button">total tokens in last 3 days</button>
          <button class="chat-example" type="button">top repos this month</button>
          <button class="chat-example" type="button">highest usage day this month</button>
        </div>
        <form class="chat-form" id="chat-form">
          <input id="chat-input" type="text" autocomplete="off" placeholder="Ask about token usage">
          <button id="chat-send" type="submit">Send</button>
        </form>
      </aside>
    </div>
  </main>
  <script>
    const fmt = new Intl.NumberFormat();
    const dayInput = document.getElementById("day");
    const metricsGrid = document.getElementById("metrics");
    const refreshButton = document.getElementById("refresh");
    const refreshLabel = document.getElementById("refresh-label");
    const chatForm = document.getElementById("chat-form");
    const chatInput = document.getElementById("chat-input");
    const chatMessages = document.getElementById("chat-messages");
    const chatSend = document.getElementById("chat-send");
    let loading = false;
    let chatLoading = false;
    const today = localDateString(new Date());
    dayInput.value = today;
    refreshButton.addEventListener("click", load);
    chatForm.addEventListener("submit", submitChat);
    document.querySelectorAll(".chat-example").forEach(button => {
      button.addEventListener("click", () => {
        chatInput.value = button.textContent;
        submitChat();
      });
    });
    setInterval(load, 30000);
    appendChatMessage("assistant", "Ask me things like “total tokens in last 3 days”, “top repos this month”, or “compare May 10 and May 13”.");
    load();

    async function load() {
      if (loading) return;
      setLoading(true);
      try {
        const response = await fetch(`/api/summary?date=${encodeURIComponent(dayInput.value)}`);
        const data = await response.json();
        const totals = data.totals;
        animateNumber("total", totals.total_tokens);
        animateNumber("non-cached-input", totals.non_cached_input_tokens);
        document.getElementById("input-note").textContent = `(total input: ${fmt.format(totals.input_tokens)})`;
        animateNumber("cached", totals.cached_input_tokens);
        animateNumber("output", totals.output_tokens);
        animateNumber("reasoning", totals.reasoning_output_tokens);
        renderPrice(data.pricing);
        renderRanges(data.ranges || {});
        document.getElementById("status").textContent =
          `${data.day}: ${data.session_count} sessions. Updated ${new Date().toLocaleTimeString()}.`;
        renderCwd(data.by_cwd);
        renderSessions(data.sessions);
      } finally {
        setLoading(false);
      }
    }

    function renderCwd(rows) {
      if (!rows.length) {
        document.getElementById("cwd-table").innerHTML = `<div class="empty">No Codex usage found for this day.</div>`;
        return;
      }
      document.getElementById("cwd-table").innerHTML = table(
        ["Repository", "Sessions", "Total", "Input", "Output"],
        rows.map(row => [
          `<span class="cwd">${escapeHtml(row.cwd)}</span>`,
          row.session_count,
          fmt.format(row.total_tokens),
          `${fmt.format(row.non_cached_input_tokens)} (${fmt.format(row.input_tokens)})`,
          fmt.format(row.output_tokens),
        ]),
        [false, true, true, true, true]
      );
    }

    function renderSessions(rows) {
      if (!rows.length) {
        document.getElementById("session-table").innerHTML = `<div class="empty">No sessions yet.</div>`;
        return;
      }
      document.getElementById("session-table").innerHTML = table(
        ["Started", "Status", "Repository", "Total", "Output"],
        rows.map(row => [
          shortTime(row.started_at),
          status(row.file_mtime),
          `<span class="cwd">${escapeHtml(row.cwd || "(unknown)")}</span>`,
          fmt.format(row.total_tokens),
          fmt.format(row.output_tokens),
        ]),
        [false, false, false, true, true]
      );
    }

    function renderPrice(pricing) {
      renderPriceInto("price", "price-note", pricing);
    }

    function renderRanges(ranges) {
      const last7 = ranges.last_7_days || {};
      const mtd = ranges.month_to_date || {};
      animateNumber("last-7-total", (last7.totals || {}).total_tokens || 0);
      document.getElementById("last-7-note").textContent = rangeLabel(last7);
      renderPriceInto("last-7-price", "last-7-price-note", last7.pricing);
      renderPriceInto("mtd-price", "mtd-price-note", mtd.pricing);
    }

    function renderPriceInto(valueId, noteId, pricing) {
      const estimates = (pricing && pricing.estimates) || [];
      if (!estimates.length) {
        document.getElementById(valueId).textContent = "$0.00";
        document.getElementById(noteId).textContent = "No pricing estimate available.";
        return;
      }
      document.getElementById(valueId).textContent = money(estimates[0].usd);
      document.getElementById(noteId).innerHTML = estimates.map(estimate =>
        `<div><span>${escapeHtml(estimate.model)}</span><strong>${money(estimate.usd)}</strong></div>`
      ).join("");
    }

    async function submitChat(event) {
      if (event) event.preventDefault();
      const message = chatInput.value.trim();
      if (!message || chatLoading) return;

      appendChatMessage("user", message);
      chatInput.value = "";
      setChatLoading(true);
      try {
        const response = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message, selected_date: dayInput.value }),
        });
        const data = await response.json();
        appendChatMessage("assistant", data.answer || "I could not answer that yet.");
      } catch (error) {
        appendChatMessage("assistant", "I could not reach the local chat endpoint. Try refreshing the page.");
      } finally {
        setChatLoading(false);
      }
    }

    function appendChatMessage(role, text) {
      const message = document.createElement("div");
      message.className = `chat-message ${role}`;
      message.textContent = text;
      chatMessages.appendChild(message);
      chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    function setChatLoading(value) {
      chatLoading = value;
      chatInput.disabled = value;
      chatSend.disabled = value;
      chatSend.textContent = value ? "..." : "Send";
    }

    function table(headers, rows, numeric) {
      return `<table><thead><tr>${headers.map((h, index) => `<th class="${numeric[index] ? "num" : ""}">${h}</th>`).join("")}</tr></thead>` +
        `<tbody>${rows.map(row => `<tr>${row.map((cell, index) => `<td class="${numeric[index] ? "num" : ""}">${cell}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    }

    function status(mtime) {
      const ageSeconds = Date.now() / 1000 - mtime;
      return ageSeconds < 300 ? `<span class="active">Active</span>` : `<span class="idle">Idle</span>`;
    }

    function shortTime(value) {
      if (!value) return "";
      return new Date(value).toLocaleString();
    }

    function escapeHtml(value) {
      return String(value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[char]));
    }

    function money(value) {
      return `$${Number(value || 0).toFixed(1)}`;
    }

    function setLoading(value) {
      loading = value;
      refreshButton.disabled = value;
      refreshButton.classList.toggle("is-loading", value);
      refreshButton.setAttribute("aria-busy", String(value));
      refreshLabel.textContent = value ? "Refreshing" : "Refresh";
      metricsGrid.classList.toggle("is-loading", value);
    }

    function animateNumber(id, nextValue) {
      const element = document.getElementById(id);
      const previousValue = readFormattedNumber(element.textContent);
      const next = Number(nextValue || 0);
      if (previousValue === next) {
        element.textContent = fmt.format(next);
        return;
      }

      const metric = element.closest(".metric");
      metric.classList.add("is-changed");
      window.setTimeout(() => metric.classList.remove("is-changed"), 650);

      const start = performance.now();
      const duration = 520;
      function tick(now) {
        const progress = Math.min((now - start) / duration, 1);
        const eased = 1 - Math.pow(1 - progress, 3);
        element.textContent = fmt.format(Math.round(previousValue + (next - previousValue) * eased));
        if (progress < 1) {
          requestAnimationFrame(tick);
        } else {
          element.textContent = fmt.format(next);
        }
      }
      requestAnimationFrame(tick);
    }

    function readFormattedNumber(value) {
      return Number(String(value || "0").replace(/[^0-9.-]/g, "")) || 0;
    }

    function rangeLabel(range) {
      if (!range.start_day || !range.end_day) return "";
      return `${range.start_day} to ${range.end_day}`;
    }

    function localDateString(value) {
      const year = value.getFullYear();
      const month = String(value.getMonth() + 1).padStart(2, "0");
      const day = String(value.getDate()).padStart(2, "0");
      return `${year}-${month}-${day}`;
    }
  </script>
</body>
</html>
"""


class DashboardPortInUseError(RuntimeError):
    pass


def dashboard_range_windows(selected_day: str) -> dict[str, tuple[str, str]]:
    end = datetime.strptime(selected_day, "%Y-%m-%d").date()
    return {
        "last_7_days": ((end - timedelta(days=6)).isoformat(), end.isoformat()),
        "month_to_date": (end.replace(day=1).isoformat(), end.isoformat()),
    }


def iter_days(start_day: str, end_day: str) -> list[str]:
    start = datetime.strptime(start_day, "%Y-%m-%d").date()
    end = datetime.strptime(end_day, "%Y-%m-%d").date()
    days = []
    current = start
    while current <= end:
        days.append(current.isoformat())
        current += timedelta(days=1)
    return days


def refresh_days(store: UsageStore, sessions_root: Path, days: list[str]) -> None:
    for day in sorted(set(days)):
        sessions = scan_session_day(sessions_root.expanduser(), day)
        store.replace_day_sessions(day, sessions)


def build_dashboard_summary(store: UsageStore, sessions_root: Path, selected_day: str) -> dict:
    windows = dashboard_range_windows(selected_day)
    days_to_refresh = [selected_day]
    for start_day, end_day in windows.values():
        days_to_refresh.extend(iter_days(start_day, end_day))
    refresh_days(store, sessions_root, days_to_refresh)

    summary = store.daily_summary(selected_day)
    summary["ranges"] = {
        name: store.range_summary(start_day, end_day)
        for name, (start_day, end_day) in windows.items()
    }
    return with_pricing(summary)


def build_dashboard_server(
    host: str,
    port: int,
    sessions_root: Path,
    db_path: Path,
    default_day: str | None = None,
) -> ThreadingHTTPServer:
    store = UsageStore(db_path)
    day = default_day or date.today().isoformat()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send(200, INDEX_HTML, "text/html; charset=utf-8")
                return

            if parsed.path == "/api/summary":
                query = parse_qs(parsed.query)
                selected_day = query.get("date", [day])[0]
                self._send_json(build_dashboard_summary(store, sessions_root, selected_day))
                return

            self._send(404, "Not found", "text/plain; charset=utf-8")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api/chat":
                self._send(404, "Not found", "text/plain; charset=utf-8")
                return

            body = self._read_json()
            if body is None:
                self._send_json(
                    {"answer": "Invalid JSON request.", "intent": "bad_request", "data": {}, "unsupported": True},
                    400,
                )
                return

            message = str(body.get("message") or "").strip()
            selected_day = str(body.get("selected_date") or day)
            try:
                datetime.strptime(selected_day, "%Y-%m-%d")
            except ValueError:
                self._send_json(
                    {"answer": "Use a valid selected_date in YYYY-MM-DD format.", "intent": "bad_request", "data": {}, "unsupported": True},
                    400,
                )
                return

            refresh_days(store, sessions_root, query_days_to_refresh(message, selected_day))
            self._send_json(answer_chat_query(store, message, selected_day))

        def log_message(self, format: str, *args: object) -> None:
            return

        def _read_json(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length)
                return json.loads(raw.decode("utf-8") or "{}")
            except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
                return None

        def _send_json(self, body: dict, status: int = 200) -> None:
            self._send(status, json.dumps(body), "application/json; charset=utf-8")

        def _send(self, status: int, body: str, content_type: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    try:
        return ThreadingHTTPServer((host, port), Handler)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            raise DashboardPortInUseError(
                f"Port already in use: http://{host}:{port}. "
                f"Stop the existing server or run with a different port, for example: "
                f"python3 -m codex_meter serve --port {port + 1}"
            ) from error
        raise


def serve_dashboard(host: str, port: int, sessions_root: Path, db_path: Path, default_day: str | None = None) -> None:
    try:
        server = build_dashboard_server(host, port, sessions_root, db_path, default_day)
    except DashboardPortInUseError as error:
        raise SystemExit(str(error)) from None

    print(f"Codex Meter dashboard: http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("")
    finally:
        server.server_close()
