"""Tests for the terminal buffer, status polling, site listing and request checks."""
import io
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class TestTerminalBuffer(unittest.TestCase):
    def setUp(self):
        self.term = sm._TermSession()
        self.term.alive = True
        limit = patch.object(sm, "_ZM_TERM_MAX_BUF", 10)
        limit.start()
        self.addCleanup(limit.stop)

    def add(self, data):
        with self.term.cond:
            self.term._append_locked(data)

    def test_output_keeps_flowing_after_buffer_is_full(self):
        self.add(b"0123456789")
        _, cursor, _ = self.term.read_new(0, 0)
        self.add(b"NEW")
        data, nxt, _ = self.term.read_new(cursor, 0)
        self.assertEqual((data, nxt), (b"NEW", 13))

    def test_slow_reader_gets_oldest_retained_output(self):
        self.add(b"abcdefghijKLMNO")
        self.assertEqual(self.term.read_new(2, 0)[0], b"fghijKLMNO")

    def test_cursor_past_end_resyncs(self):
        self.add(b"abc")
        self.assertEqual(self.term.read_new(999, 0)[:2], (b"", 3))

    def test_negative_cursor_returns_tail(self):
        self.add(b"abcdef")
        self.assertEqual(self.term.read_new(-2, 0)[0], b"ef")

    def test_waiting_reader_is_woken(self):
        timer = threading.Timer(0.05, self.add, args=(b"hi",))
        timer.start()
        self.addCleanup(timer.cancel)
        self.assertEqual(self.term.read_new(0, 5)[0], b"hi")


class TestServiceStatuses(unittest.TestCase):
    def setUp(self):
        sm.DRY_RUN = False

    def test_one_subprocess_for_all_units(self):
        out = MagicMock(returncode=3, stdout="active\ninactive\nfailed\n")
        with patch("subprocess.run", return_value=out) as proc:
            result = sm.service_statuses(["a", "b", "c"])
        self.assertEqual(result, {"a": "running", "b": "stopped", "c": "stopped"})
        proc.assert_called_once()
        self.assertEqual(proc.call_args[0][0], ["systemctl", "is-active", "a", "b", "c"])

    def test_missing_systemctl_reports_stopped(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(sm.service_statuses(["a", "b"]), {"a": "stopped", "b": "stopped"})


class TestListSites(unittest.TestCase):
    def test_lists_only_conf_files_sorted_with_enabled_flag(self):
        with tempfile.TemporaryDirectory() as avail, tempfile.TemporaryDirectory() as enabled:
            for name in ("b.test.conf", "a.test.conf", "notes.txt"):
                open(os.path.join(avail, name), "w").close()
            open(os.path.join(enabled, "a.test.conf"), "w").close()
            with patch.object(sm, "get_site_meta", return_value=None):
                sites = sm._list_sites(avail, enabled, "nginx")
        self.assertEqual([s["domain"] for s in sites], ["a.test", "b.test"])
        self.assertEqual([s["enabled"] for s in sites], [True, False])
        self.assertEqual(sites[0]["docroot"], "/var/www/a.test")

    def test_missing_directory(self):
        self.assertEqual(sm._list_sites("/no/such/dir", "/no", "apache"), [])


class TestOriginCheck(unittest.TestCase):
    def test_allowed(self):
        self.assertTrue(sm._origin_allowed("", "box:8090"))
        self.assertTrue(sm._origin_allowed("http://box:8090", "box:8090"))

    def test_rejected(self):
        for origin in ("http://box:8090.evil.example", "http://evil.example/box:8090",
                       "null", "file://box:8090"):
            with self.subTest(origin=origin):
                self.assertFalse(sm._origin_allowed(origin, "box:8090"))


class TestSiteActionValidation(unittest.TestCase):
    def post(self, payload):
        body = json.dumps(payload).encode()
        handler = sm.WebUIHandler.__new__(sm.WebUIHandler)
        handler.headers = {"Content-Length": str(len(body))}
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        handler.send_response = handler.send_header = handler.end_headers = MagicMock()
        with patch.object(sm, "run") as run, patch("traceback.print_exc"):
            handler.handle_site_action_post()
        return json.loads(handler.wfile.getvalue()), run

    def test_path_traversal_rejected(self):
        for domain in ("../../etc/passwd", "a/b", ".hidden"):
            with self.subTest(domain=domain):
                reply, _ = self.post({"action": "get_vhost", "domain": domain})
                self.assertEqual(reply, {"success": False, "message": "Invalid domain name."})

    def test_unsafe_or_empty_db_password_never_reaches_mysql(self):
        for password in ("x'; DROP DATABASE mysql; --", "a\\", "$x", "", None):
            with self.subTest(password=password):
                reply, run = self.post(
                    {"action": "update_db_pass", "domain": "a.test", "db_pass": password})
                self.assertFalse(reply["success"])
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
