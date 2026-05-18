import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from codex_meter.web import DashboardPortInUseError, INDEX_HTML, build_dashboard_server, dashboard_range_windows


class WebTests(unittest.TestCase):
    def test_dashboard_range_windows_use_selected_day(self) -> None:
        ranges = dashboard_range_windows("2026-05-06")

        self.assertEqual(ranges["last_7_days"], ("2026-04-30", "2026-05-06"))
        self.assertEqual(ranges["month_to_date"], ("2026-05-01", "2026-05-06"))

    def test_dashboard_includes_refresh_animation_hooks(self) -> None:
        self.assertIn('id="refresh-label"', INDEX_HTML)
        self.assertIn('class="spinner"', INDEX_HTML)
        self.assertIn('class="metrics" id="metrics"', INDEX_HTML)
        self.assertIn("animateNumber", INDEX_HTML)
        self.assertIn("setLoading(", INDEX_HTML)

    def test_dashboard_includes_chat_sidebar_hooks(self) -> None:
        self.assertIn('id="chat-panel"', INDEX_HTML)
        self.assertIn('id="chat-form"', INDEX_HTML)
        self.assertIn('id="chat-input"', INDEX_HTML)
        self.assertIn('id="chat-messages"', INDEX_HTML)
        self.assertIn('/api/chat', INDEX_HTML)

    def test_chat_endpoint_returns_json_answer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = build_dashboard_server("127.0.0.1", 0, Path(tmp) / "sessions", Path(tmp) / "usage.db", "2026-05-13")
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                body = post_json(server, {"message": "total tokens in last 3 days", "selected_date": "2026-05-13"})
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

        self.assertEqual(body["intent"], "range_total")
        self.assertFalse(body["unsupported"])
        self.assertIn("answer", body)
        self.assertEqual(body["data"]["start_day"], "2026-05-11")

    def test_chat_endpoint_returns_safe_response_for_bad_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = build_dashboard_server("127.0.0.1", 0, Path(tmp) / "sessions", Path(tmp) / "usage.db", "2026-05-13")
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                body = post_raw(server, b"{bad json")
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

        self.assertTrue(body["unsupported"])
        self.assertEqual(body["intent"], "bad_request")

    def test_chat_endpoint_returns_safe_response_for_empty_message_and_invalid_date(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = build_dashboard_server("127.0.0.1", 0, Path(tmp) / "sessions", Path(tmp) / "usage.db", "2026-05-13")
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                empty = post_json(server, {"message": "", "selected_date": "2026-05-13"})
                invalid_date = post_json(server, {"message": "total tokens", "selected_date": "bad-date"})
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

        self.assertTrue(empty["unsupported"])
        self.assertEqual(empty["intent"], "unsupported")
        self.assertTrue(invalid_date["unsupported"])
        self.assertEqual(invalid_date["intent"], "bad_request")

    def test_build_dashboard_server_reports_port_in_use(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            port = occupied.getsockname()[1]

            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(DashboardPortInUseError) as raised:
                    build_dashboard_server(
                        "127.0.0.1",
                        port,
                        Path(tmp) / "sessions",
                        Path(tmp) / "usage.db",
                        "2026-05-06",
                    )

        self.assertIn(f"127.0.0.1:{port}", str(raised.exception))


if __name__ == "__main__":
    unittest.main()


def post_json(server, payload: dict) -> dict:
    return post_raw(server, json.dumps(payload).encode("utf-8"))


def post_raw(server, payload: bytes) -> dict:
    port = server.server_address[1]
    request = Request(
        f"http://127.0.0.1:{port}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        return json.loads(error.read().decode("utf-8"))
