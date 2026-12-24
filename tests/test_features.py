"""Tests for certificates, the web password and the new commands."""
import base64
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

from test_helpers import sm


class Base(unittest.TestCase):
    def setUp(self):
        self.patch("builtins.print")

    def patch(self, target, *args, **kwargs):
        p = patch(target, *args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def set(self, name, value):
        p = patch.object(sm, name, value)
        self.addCleanup(p.stop)
        p.start()
        return value


class TestCertificates(Base):
    def setUp(self):
        super().setUp()
        self.set("DRY_RUN", False)
        self.run_mock = self.set("run", MagicMock(return_value=MagicMock(returncode=0, stdout="")))
        self.set("_ensure_packages", lambda: True)
        self.front = self.set("_prepare_front_door", MagicMock(return_value=True))
        self.known = {"a.example.com"}
        self.set("_resolves", lambda name: name in self.known)

    def certbot(self):
        return next(c.args[0] for c in self.run_mock.call_args_list if c.args[0][0] == "certbot")

    def test_apache_sites_use_the_nginx_plugin(self):
        self.assertTrue(sm.issue_certificate("a.example.com", "me@example.com", "apache"))
        self.assertIn("--nginx", self.certbot())
        self.assertNotIn("--apache", self.certbot())

    def test_www_is_requested_only_when_it_resolves(self):
        sm.issue_certificate("a.example.com", "me@example.com")
        self.assertNotIn("www.a.example.com", self.certbot())
        self.run_mock.reset_mock()
        self.known.add("www.a.example.com")
        sm.issue_certificate("a.example.com", "me@example.com")
        self.assertIn("www.a.example.com", self.certbot())

    def test_bad_input_or_missing_dns_never_calls_certbot(self):
        for domain, email in (("bad domain", "me@example.com"), ("a.example.com", ""),
                              ("nodns.example.com", "me@example.com")):
            with self.subTest(domain=domain, email=email):
                self.assertFalse(sm.issue_certificate(domain, email))
        self.run_mock.assert_not_called()


class TestWebPassword(Base):
    def setUp(self):
        super().setUp()
        self.set("stored_hash", lambda: sm._hash_password("correct-horse"))
        fixed = sm._hash_password("correct-horse")
        self.set("stored_hash", lambda: fixed)
        sm._VERIFIED.clear()
        sm._FAILURES.clear()

    def header(self, password, user="admin"):
        return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    def test_check(self):
        self.assertEqual(sm.check(self.header("correct-horse"), "ip"), 200)
        for header in ("", "Basic !!!", self.header("wrong"), self.header("correct-horse", "root")):
            with self.subTest(header=header):
                self.assertEqual(sm.check(header, "ip"), 401)

    def test_repeated_guesses_are_blocked(self):
        for _ in range(sm.MAX_FAILURES):
            sm.check(self.header("wrong"), "ip")
        self.assertEqual(sm.check(self.header("another"), "ip"), 429)

    def test_every_method_and_static_file_needs_the_password(self):
        server = sm._WebServer(("127.0.0.1", 0), sm.WebUIHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        for method, path in (("GET", "/"), ("HEAD", "/"), ("GET", "/api/session"),
                             ("POST", "/api/terminal/input")):
            with self.subTest(method=method, path=path):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(urllib.request.Request(base + path, method=method), timeout=5)
                self.assertEqual(caught.exception.code, 401)
        request = urllib.request.Request(
            base + "/api/session", headers={"Authorization": self.header("correct-horse")})
        self.assertEqual(urllib.request.urlopen(request, timeout=5).status, 200)


class TestDryRun(Base):
    def test_enabling_a_site_changes_nothing(self):
        self.set("DRY_RUN", True)
        link = self.patch("os.symlink")
        sm.nginx_enable_site("a.example.com")
        link.assert_not_called()


class TestCommands(Base):
    def test_version(self):
        out = self.patch("builtins.print")
        with patch("sys.argv", ["x", "--version"]):
            sm.main()
        out.assert_called_with(f"Zervermanager {sm.SCRIPT_VERSION}")

    def test_restore_rejects_unknown_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.set("BACKUP_DIR", tmp)
            self.assertFalse(sm.extract_backup("../../etc"))


if __name__ == "__main__":
    unittest.main()
