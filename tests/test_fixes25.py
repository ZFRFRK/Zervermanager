"""Interfaces, web network actions, HTTPS front doors and the DKIM PID file."""
import json
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


def reply(stdout="", code=0):
    return MagicMock(returncode=code, stdout=stdout, stderr="")


class TestNetwork(unittest.TestCase):
    def setUp(self):
        links = [{"ifname": "lo"}, {"ifname": "enp2s0", "operstate": "DOWN"},
                 {"ifname": "docker0"}, {"ifname": "eth0", "addr_info": [
                     {"family": "inet", "local": "10.0.0.5", "prefixlen": 24}]}]

        def run(cmd):
            return reply(json.dumps(links if "addr" in cmd else [{"dev": "eth0"}]))
        for p in (patch.object(sm, "run", run), patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def test_lists_cards_without_an_address_and_puts_primary_first(self):
        found = sm.list_interfaces()
        self.assertEqual([i["name"] for i in found], ["eth0", "enp2s0"])
        self.assertEqual(found[0]["address"], "10.0.0.5/24")

    def test_changes_need_confirmation_and_a_real_interface(self):
        with patch.object(sm, "apply_interfaces") as apply, patch.object(sm, "web_netplan") as netplan:
            self.assertFalse(sm.web_action({"action": "dhcp", "iface": "eth0"}))
            self.assertFalse(sm.web_action({"action": "dhcp", "iface": "nope", "confirm": "on"}))
        apply.assert_not_called()
        netplan.assert_not_called()


class TestHttps(unittest.TestCase):
    def test_front_door_serves_443(self):
        text = sm.https_front_door("a.test", "/c.crt", "/c.key")
        for part in ("listen 443 ssl;", "proxy_pass https://127.0.0.1:8443;", "return 301 https://"):
            self.assertIn(part, text)


class TestDkimConfig(unittest.TestCase):
    def test_pid_file_matches_the_systemd_unit(self):
        self.assertIn("PidFile /run/opendkim/opendkim.pid", sm.CONFIG)


if __name__ == "__main__":
    unittest.main()
