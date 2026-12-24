"""Tests for the shared write and package-check helpers."""
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class TestWriteHelpers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "f")

    def test_writes_text_and_json(self):
        with patch.object(sm, "DRY_RUN", False):
            sm.write_file(self.path, "hello")
            with open(self.path) as f:
                self.assertEqual(f.read(), "hello")
            sm.write_json(self.path, {"a": 1})
            with open(self.path) as f:
                self.assertEqual(json.load(f), {"a": 1})

    def test_dry_run_writes_nothing(self):
        with patch.object(sm, "DRY_RUN", True), patch("builtins.print"):
            sm.write_file(self.path, "hello")
        self.assertFalse(os.path.exists(self.path))


class TestIsInstalled(unittest.TestCase):
    def test_only_a_full_install_counts(self):
        for code, status, expected in ((0, "install ok installed", True),
                                       (0, "deinstall ok config-files", False),
                                       (1, "", False)):
            reply = MagicMock(returncode=code, stdout=status)
            with self.subTest(status=status), patch.object(sm, "run", return_value=reply):
                self.assertIs(sm.is_installed("x"), expected)


if __name__ == "__main__":
    unittest.main()
