"""Snapshots must archive, compare and restore real files."""
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from test_helpers import sm


@unittest.skipUnless(shutil.which("tar") and os.name == "posix", "needs tar")
class TestSnapshots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conf = os.path.join(tmp.name, "etc")
        os.mkdir(self.conf)
        self.file = os.path.join(self.conf, "site.conf")
        self.write("old\n")
        for name, value in (("ZM_SNAPSHOT_DIR", os.path.join(tmp.name, "snaps")),
                            ("_CONFIG_SCOPE_PATHS", [self.conf]), ("DRY_RUN", False),
                            ("_ensure_zm_dirs", lambda: os.makedirs(sm.ZM_SNAPSHOT_DIR, exist_ok=True)),
                            ("audit", lambda **kw: None)):
            p = patch.object(sm, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def write(self, text):
        with open(self.file, "w") as f:
            f.write(text)

    def test_diff_then_restore(self):
        snap = sm.cli_snapshot_create("t")
        self.write("new\n")
        self.assertIn("+new", sm.snapshot_diff(snap))
        self.assertTrue(sm.snapshot_restore(snap))
        with open(self.file) as f:
            self.assertEqual(f.read(), "old\n")

    def test_restore_does_not_write_through_a_link(self):
        snap = sm.cli_snapshot_create("t")
        other = os.path.join(os.path.dirname(self.conf), "other")
        with open(other, "w") as f:
            f.write("keep\n")
        os.remove(self.file)
        os.symlink(other, self.file)
        self.assertTrue(sm.snapshot_restore(snap))
        self.assertFalse(os.path.islink(self.file))
        with open(other) as f:
            self.assertEqual(f.read(), "keep\n")

    def test_empty_or_unknown_archive_is_not_a_success(self):
        snap = sm.cli_snapshot_create("t")
        for name in os.listdir(f"{sm.ZM_SNAPSHOT_DIR}/{snap}"):
            if name.startswith("files"):
                open(f"{sm.ZM_SNAPSHOT_DIR}/{snap}/{name}", "w").close()
        os.remove(f"{sm.ZM_SNAPSHOT_DIR}/{snap}/SHA256SUMS")
        self.assertFalse(sm.snapshot_restore(snap))
        self.assertFalse(sm.snapshot_restore("../../etc"))


if __name__ == "__main__":
    unittest.main()
