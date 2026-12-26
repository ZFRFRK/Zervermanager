"""Tests for menu search, preferences and the installer."""
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_helpers import sm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestSearch(unittest.TestCase):
    def test_finds_by_title_or_keyword(self):
        for query, title in (("ssl", "SSL certificate (Apache)"), ("/netplan", "IP address"),
                             ("nextcloud", "App Store")):
            with self.subTest(query=query):
                self.assertEqual([a[0] for a in sm.search(query)], [title])
        self.assertGreater(len(sm.search("/")), 10)
        self.assertEqual(sm.search("zzzz"), [])


class TestPreferences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "settings.json")
        p = patch.object(sm, "SETTINGS_FILE", self.path)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(sm.load)        # restore colors for other tests

    def test_bad_values_are_ignored_and_colors_can_be_off(self):
        with open(self.path, "w") as f:
            json.dump({"color": False, "clear": "yes", "unknown": 1}, f)
        settings = sm.load()
        self.assertFalse(settings["clear"])
        self.assertEqual(sm.C.RED, "")
        self.assertNotIn("unknown", settings)

    def test_damaged_file_gives_defaults(self):
        with open(self.path, "w") as f:
            f.write("[1")
        self.assertEqual(sm.load(), sm.DEFAULTS)


class TestInstaller(unittest.TestCase):
    @unittest.skipUnless(os.path.isfile(os.path.join(ROOT, "install.sh"))
                         and os.path.isdir(os.path.join(ROOT, "web_config"))
                         and os.path.isfile("/etc/debian_version"), "needs Debian and the full folder")
    def test_install_and_uninstall_under_a_prefix(self):
        with tempfile.TemporaryDirectory() as prefix:
            env = dict(os.environ, PREFIX=prefix)
            script = os.path.join(ROOT, "install.sh")
            app = os.path.join(prefix, "opt/zervermanager/app/zervermanager.py")
            subprocess.run(["bash", script], env=env, check=True, capture_output=True)
            out = subprocess.run(["python3", app, "--version"], capture_output=True, text=True)
            self.assertIn(sm.SCRIPT_VERSION, out.stdout)
            subprocess.run(["bash", script, "--uninstall"], env=env, check=True, capture_output=True)
            self.assertFalse(os.path.exists(app))


if __name__ == "__main__":
    unittest.main()
