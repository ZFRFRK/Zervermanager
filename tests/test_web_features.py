"""Tests for the /api/features actions behind the new web tabs."""
import os
import re
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web_config")


class TestActions(unittest.TestCase):
    def setUp(self):
        p = patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def test_unknown_action_is_refused(self):
        self.assertFalse(sm.run_action({"action": "rm -rf"}))
        self.assertFalse(sm.run_action({}))

    def test_image_names_cannot_be_options(self):
        with patch.object(sm, "run_live", MagicMock()) as live:
            self.assertFalse(sm.run_action({"action": "image_pull", "image": "--help"}))
        live.assert_not_called()

    @unittest.skipUnless(os.path.isdir(WEB), "web_config not present")
    def test_every_action_used_by_the_page_exists(self):
        used = set()
        for name, pattern in (("index.html", r'name="action" value="((?:app|image|backup|cert|mc|dkim|share|nfs|snapshot)_\w+|audit|doctor|password|safe_mode|disks|disk_health|big_files|recycle_empty|banner|local_cert|stats|security|health|alerts|auto_updates|fail2ban|swap)"'),
                              ("features.js", r"zmForm\('(\w+)'")):
            with open(os.path.join(WEB, name), encoding="utf-8") as f:
                used |= set(re.findall(pattern, f.read()))
        self.assertGreater(len(used), 15)
        self.assertEqual(used - set(sm.ACTIONS), set())


if __name__ == "__main__":
    unittest.main()
