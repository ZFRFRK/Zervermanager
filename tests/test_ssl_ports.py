"""Apache must release 80/443 to nginx, and a failed nginx start must be reported."""
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class TestPorts(unittest.TestCase):
    def test_indented_listen_lines_are_moved_once(self):
        conf = "Listen 80\n<IfModule ssl_module>\n\tListen 443\n</IfModule>\n"
        moved = sm.move_listen_ports(conf)
        self.assertIn("Listen 8080", moved)
        self.assertIn("\tListen 8443", moved)
        self.assertEqual(sm.move_listen_ports(moved), moved)

    def test_vhosts_move_with_the_ports(self):
        text = "<VirtualHost *:80>\n<VirtualHost _default_:443>\n<VirtualHost *:8080>\n"
        self.assertEqual(sm.move_vhost_ports(text),
                         "<VirtualHost *:8080>\n<VirtualHost _default_:8443>\n<VirtualHost *:8080>\n")

    def test_failed_start_is_not_a_success(self):
        def run(cmd):
            out = 'LISTEN 0 511 *:80 *:* users:(("apache2",pid=1))\n' if cmd[0] == "ss" else ""
            return MagicMock(returncode=1 if cmd[1] == "restart" else 0, stdout=out, stderr="bind failed")
        with patch.object(sm, "run", run), patch.object(sm, "validate_nginx", lambda: (True, "")), \
                patch("builtins.print") as printed:
            self.assertFalse(sm.start_nginx())
        self.assertIn("apache2", " ".join(str(c) for c in printed.call_args_list))


class TestTermsText(unittest.TestCase):
    def test_no_placeholders_left(self):
        self.assertNotRegex(sm.TERMS_TEXT, r"\[[A-Z ]+\]")


if __name__ == "__main__":
    unittest.main()
