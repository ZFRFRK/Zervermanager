"""Tests for Ubuntu Server support."""
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class Base(unittest.TestCase):
    def setUp(self):
        self.set("DRY_RUN", False)
        p = patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def set(self, name, value):
        p = patch.object(sm, name, value)
        self.addCleanup(p.stop)
        p.start()
        return value


class TestReleases(Base):
    def test_only_lts_server_releases(self):
        for name, expected in (("Ubuntu 22.04.5 LTS", True), ("Ubuntu 24.04 LTS", True),
                               ("Ubuntu 26.04 LTS", True), ("Ubuntu 25.10", False),
                               ("Linux Mint 22", False)):
            with self.subTest(name=name):
                self.assertIs(sm.is_ubuntu_lts(name), expected)

    def test_ifupdown_is_not_installed_alongside_netplan(self):
        self.set("detect_netplan", lambda: True)
        self.assertNotIn("ifupdown", sm.required_packages())
        self.set("detect_netplan", lambda: False)
        self.assertIn("ifupdown", sm.required_packages())


class TestDovecot(Base):
    def test_syntax_follows_the_installed_version(self):
        for version, is_24 in (("1:2.3.21+dfsg1-2ubuntu6", False), ("1:2.4.1+dfsg1-6", True), ("", False)):
            self.set("run", MagicMock(return_value=MagicMock(stdout=version)))
            with self.subTest(version=version):
                self.assertIs(sm.dovecot_is_24(), is_24)


class TestNetplan(Base):
    def test_yaml(self):
        text = sm.netplan_yaml("ens3", "192.168.1.10/255.255.255.0", "192.168.1.1", ["1.1.1.1"])
        self.assertIn('"192.168.1.10/24"', text)
        self.assertIn('via: "192.168.1.1"', text)
        self.assertIn("dhcp4: true", sm.netplan_yaml("ens3"))

    def test_bad_values_are_refused(self):
        for args in (("ens3:\n  x", "10.0.0.2/24"), ("ens3", "not-an-ip"), ("ens3", "10.0.0.2/24", "x")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                sm.netplan_yaml(*args)

    def test_rejected_config_is_rolled_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sm.NETPLAN_FILE)
            with open(path, "w") as f:
                f.write("old")
            self.set("NETPLAN_DIR", tmp)
            run = self.set("run", MagicMock(return_value=MagicMock(returncode=1, stderr="bad")))
            self.assertFalse(sm.apply_netplan("new"))
            with open(path) as f:
                self.assertEqual(f.read(), "old")
            run.assert_called_once_with(["netplan", "generate"])


if __name__ == "__main__":
    unittest.main()
