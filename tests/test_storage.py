"""Tests for NAS features."""
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class Base(unittest.TestCase):
    def setUp(self):
        self.set("DRY_RUN", False)
        p = patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)
        self.run_mock = self.set("run", MagicMock(return_value=MagicMock(returncode=0, stdout="")))

    def set(self, name, value):
        p = patch.object(sm, name, value)
        self.addCleanup(p.stop)
        p.start()
        return value


class TestShares(Base):
    def test_unsafe_input_runs_nothing(self):
        for args in (("a b", "alex", "password1"), ("docs", "root", "password1"),
                     ("docs", "alex", "short"), ("global", "alex", "password1")):
            self.assertFalse(sm.add_share(*args), args)
        self.run_mock.assert_not_called()

    def test_removing_one_block_keeps_the_others(self):
        text = sm.share_block("one", "a") + sm.share_block("two", "b", True)
        left = sm._without(text, "one")
        self.assertEqual(left, sm.share_block("two", "b", True))

    def test_nfs_is_private_networks_only(self):
        for network in ("0.0.0.0/0", "8.8.8.0/24", "*", "192.168.1.0/24(rw)"):
            self.assertFalse(sm.add_export("media", network), network)
        self.run_mock.assert_not_called()


class TestDisks(Base):
    def test_full_data_disk_and_failing_drive_are_reported(self):
        self.set("mounts", lambda: [("/", 95, "1G"), ("/mnt/data", 93, "2G")])
        self.set("failing_disks", lambda: ["/dev/sdb"])
        self.assertEqual(sm.problems(), ["/mnt/data is 93% full", "/dev/sdb is failing"])


if __name__ == "__main__":
    unittest.main()
