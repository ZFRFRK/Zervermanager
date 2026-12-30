"""Unit tests for /api/manage/network request validation."""
import inspect
import unittest

from zm import webserver


class TestNetworkValidation(unittest.TestCase):
    def test_show_is_read_only_and_needs_no_confirmation(self):
        self.assertIsNone(webserver._network_validation_error({"action": "show"}))
        self.assertIsNone(webserver._network_validation_error({"action": "show", "iface": "eth0"}))

    def test_show_rejects_malformed_interface(self):
        self.assertEqual(
            webserver._network_validation_error({"action": "show", "iface": "eth0; rm -rf /"}),
            "Invalid interface name.",
        )

    def test_mutations_require_acknowledgment(self):
        for action in ("static", "dhcp", "restore"):
            with self.subTest(action=action):
                payload = {"action": action, "iface": "eth0", "ip": "192.168.1.50"}
                self.assertEqual(
                    webserver._network_validation_error(payload),
                    "Network change acknowledgment is required.",
                )

    def test_dhcp_requires_valid_interface(self):
        self.assertEqual(
            webserver._network_validation_error({"action": "dhcp", "confirm": "on", "iface": ""}),
            "Interface name is required.",
        )
        self.assertEqual(
            webserver._network_validation_error({"action": "dhcp", "confirm": "on", "iface": "a/b"}),
            "Invalid interface name.",
        )
        self.assertIsNone(
            webserver._network_validation_error({"action": "dhcp", "confirm": "on", "iface": "eth0"})
        )

    def test_static_validates_addresses(self):
        base = {"action": "static", "confirm": "on", "iface": "eth0"}
        self.assertEqual(
            webserver._network_validation_error({**base, "ip": ""}),
            "IP address is required for a static configuration.",
        )
        self.assertEqual(
            webserver._network_validation_error({**base, "ip": "not-an-ip", "netmask": "255.255.255.0"}),
            "Invalid IP address or subnet mask.",
        )
        self.assertEqual(
            webserver._network_validation_error(
                {**base, "ip": "192.168.1.50", "netmask": "255.255.255.0", "gateway": "bad-gw"}
            ),
            "Invalid gateway address.",
        )
        self.assertIsNone(
            webserver._network_validation_error(
                {
                    "action": "static",
                    "confirm": "on",
                    "iface": "eth0",
                    "ip": "192.168.1.50",
                    "netmask": "255.255.255.0",
                    "gateway": "192.168.1.1",
                }
            )
        )

    def test_restore_needs_no_interface(self):
        self.assertIsNone(
            webserver._network_validation_error({"action": "restore", "confirm": True})
        )

    def test_unknown_action_rejected(self):
        self.assertEqual(
            webserver._network_validation_error({"action": "bogus", "confirm": "on"}),
            "Choose a valid network action.",
        )

    def test_handler_validates_before_streaming(self):
        source = inspect.getsource(webserver.WebUIHandler.handle_manage_post)
        self.assertIn("_network_validation_error", source)
        self.assertLess(source.index("_network_validation_error"), source.index("_setup_stream"))


if __name__ == "__main__":
    unittest.main()
