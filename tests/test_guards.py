"""--dry-run must change nothing, and safe mode must persist."""
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_helpers import sm


@unittest.skipUnless(os.path.isdir("/var/tmp"), "needs /var/tmp")
class TestDryRunGuard(unittest.TestCase):
    def test_nothing_outside_temp_is_touched(self):
        # Outside the temp folder, which the guard deliberately leaves writable.
        here = tempfile.mkdtemp(dir="/var/tmp")
        self.addCleanup(shutil.rmtree, here, True)
        new, kept = os.path.join(here, "new"), os.path.join(here, "kept")
        open(kept, "w").close()
        with patch("builtins.print"):
            sm.install()
            try:
                with open(new, "w") as f:
                    f.write("x")
                os.makedirs(new + "-dir")
                os.remove(kept)
                result = subprocess.run(["false"], capture_output=True, text=True)
                with tempfile.NamedTemporaryFile("w", delete=False) as scratch:
                    scratch.write("ok")
                with open(scratch.name) as f:
                    scratch_text = f.read()
            finally:
                sm.uninstall()
        os.unlink(scratch.name)
        self.assertFalse(os.path.exists(new) or os.path.exists(new + "-dir"))
        self.assertTrue(os.path.exists(kept))
        self.assertEqual((result.returncode, scratch_text), (0, "ok"))
        self.assertNotEqual(subprocess.run(["false"]).returncode, 0)     # restored


class TestSafeMode(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("ZM_STATE_DIR", tmp.name), ("_SAFE_MODE", False)):
            p = patch.object(sm, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def test_persists_and_blocks_other_web_actions(self):
        sm.safe_mode_on()
        sm._SAFE_MODE = False           # what a fresh process would see
        self.assertTrue(sm.is_safe_mode())
        with patch.object(sm, "show_disks") as disks:
            self.assertFalse(sm.run_action({"action": "disks"}))
        disks.assert_not_called()
        self.assertTrue(sm.run_action({"action": "safe_mode", "state": "off"}))
        self.assertFalse(sm.is_safe_mode())


if __name__ == "__main__":
    unittest.main()
