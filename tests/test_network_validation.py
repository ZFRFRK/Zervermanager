"""Unit tests for /api/manage/network request validation."""
import inspect
import unittest
from unittest import mock

from zm import network, webserver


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

    def test_static_accepts_valid_prefix_boundaries_and_rejects_bad_masks(self):
        # /0 (default route) and /32 (host route) are valid IPv4 prefix lengths
        # for ipaddress/netplan, so validation must not reject them arbitrarily.
        base = {"action": "static", "confirm": "on", "iface": "eth0", "ip": "192.168.1.50"}
        for netmask in ("0", "32", "0.0.0.0", "255.255.255.255", "24", "255.255.255.0"):
            with self.subTest(netmask=netmask):
                self.assertIsNone(webserver._network_validation_error({**base, "netmask": netmask}))
        for cidr in ("192.168.1.50/0", "192.168.1.50/32", "192.168.1.50/24"):
            with self.subTest(ip=cidr):
                self.assertIsNone(webserver._network_validation_error({**base, "ip": cidr}))
        for netmask in ("33", "-1", "255.0.255.0", "255.255.255.256", "not-a-mask"):
            with self.subTest(netmask=netmask):
                self.assertEqual(
                    webserver._network_validation_error({**base, "netmask": netmask}),
                    "Invalid IP address or subnet mask.",
                )
        for cidr in ("192.168.1.50/33", "192.168.1.50/-1"):
            with self.subTest(ip=cidr):
                self.assertEqual(
                    webserver._network_validation_error({**base, "ip": cidr}),
                    "Invalid IP address or subnet mask.",
                )

    def test_restore_needs_no_interface(self):
        self.assertIsNone(
            webserver._network_validation_error({"action": "restore", "confirm": "on"})
        )

    def test_confirmation_contract_accepts_only_checkbox_value(self):
        invalid = [None, False, True, 0, 1, "", "yes", "true", "1", ["on"]]
        for action in ("static", "dhcp", "restore"):
            with self.subTest(action=action):
                valid_payload = {
                    "action": action,
                    "confirm": "on",
                    "iface": "eth0",
                    "ip": "192.168.1.50",
                    "netmask": "255.255.255.0",
                }
                self.assertIsNone(webserver._network_validation_error(valid_payload))
                self.assertTrue(network.has_network_confirmation(valid_payload))
                for confirm in invalid:
                    payload = {**valid_payload, "confirm": confirm}
                    self.assertEqual(
                        webserver._network_validation_error(payload),
                        "Network change acknowledgment is required.",
                    )
                    self.assertFalse(network.has_network_confirmation(payload))

    def test_runtime_rejects_same_invalid_confirmations_without_applying(self):
        invalid = [None, False, True, 0, 1, "", "yes", "true", "1", ["on"]]
        with mock.patch.object(network, "list_interfaces", return_value=[{"name": "eth0"}]), \
                mock.patch.object(network, "detect_netplan", return_value=False), \
                mock.patch.object(network, "apply_interfaces", return_value=True) as apply, \
                mock.patch.object(network.core, "err"):
            for confirm in invalid:
                payload = {"action": "dhcp", "confirm": confirm, "iface": "eth0"}
                self.assertFalse(network.web_action(payload))
            apply.assert_not_called()

    def test_runtime_accepts_checkbox_confirmation(self):
        with mock.patch.object(network, "list_interfaces", return_value=[{"name": "eth0"}]), \
                mock.patch.object(network, "detect_netplan", return_value=False), \
                mock.patch.object(network, "apply_interfaces", return_value=True) as apply:
            self.assertTrue(network.web_action({"action": "dhcp", "confirm": "on", "iface": "eth0"}))
            apply.assert_called_once_with("dhcp", "eth0", "", "", "")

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
