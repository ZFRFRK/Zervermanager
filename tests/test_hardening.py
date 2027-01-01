"""Request limits, upload handling, failed commands and unsafe input."""
import http.client, io, json, socketserver, threading, unittest, zipfile
from unittest import mock

from zm import core, webserver


class TestHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), webserver.WebUIHandler)
        cls.server.daemon_threads = True
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.host = f"127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def post(self, path, body=b"{}", headers=None):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        conn.request("POST", path, body, headers or {})
        reply = conn.getresponse()
        return reply.status, reply.read().decode()

    def test_cross_origin_post_is_rejected(self):
        status, _ = self.post("/api/nothing", headers={"Origin": "http://evil.example"})
        self.assertEqual(status, 403)

    def test_fonts_are_cached(self):
        conn = http.client.HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", "/fonts/JetBrainsMonoNerdFont-Regular.woff2")
        reply = conn.getresponse()
        reply.read()
        self.assertIn("max-age", reply.getheader("Cache-Control", ""))

    def test_bad_json_gets_400(self):
        self.assertEqual(self.post("/api/manage/service", b"{oops")[0], 400)

    def test_oversized_body_gets_413(self):
        headers = {"Content-Length": str(50 * 1024 * 1024)}
        self.assertEqual(self.post("/api/manage/service", b"", headers)[0], 413)

    def test_failed_commands_are_not_reported_as_success(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="boom")
        cases = (("service", {"service": "nginx", "action": "start"}),
                 ("firewall", {"action": "allow", "port": "80"}))
        for name, payload in cases:
            with self.subTest(name), mock.patch.object(core, "run", return_value=failed):
                _, text = self.post(f"/api/manage/{name}", json.dumps(payload))
                self.assertIn('"success": false', text)

    def test_option_like_service_name_is_not_run(self):
        with mock.patch.object(core, "run") as run:
            self.post("/api/manage/service", json.dumps({"service": "--all", "action": "stop"}))
            run.assert_not_called()

    def test_upload_uses_private_directory(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("index.html", "hi")
        status, text = self.post("/api/upload_site", data.getvalue())
        self.assertEqual(status, 200)
        self.assertNotIn("/tmp/zerver_uploads", json.loads(text[text.index("{"):])["path"])
