"""Guards for the batched package check and faster backup compression."""
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class TestDependencyCheck(unittest.TestCase):
    def test_one_query_finds_missing_packages(self):
        out = ("apache2\tinstall ok installed\n"
               "bind9\tdeinstall ok config-files\n"
               "ifupdown\tinstall ok installed\n")
        with patch.object(sm, "run", return_value=MagicMock(returncode=1, stdout=out)) as run:
            missing = sm.ensure_dependencies(auto_install=False)
        self.assertEqual(missing, ["bind9", "mariadb-server"])
        run.assert_called_once()


class TestBackupCompression(unittest.TestCase):
    def test_uses_pigz_only_when_installed(self):
        for found, flag in (("/usr/bin/pigz", "--use-compress-program=pigz"), (None, "--gzip")):
            with self.subTest(found=found), tempfile.TemporaryDirectory() as tmp:
                which = lambda name: found if name == "pigz" else None
                with patch.object(sm, "DRY_RUN", False), \
                     patch.object(sm, "BACKUP_DIR", os.path.join(tmp, "out")), \
                     patch.object(sm, "BACKUP_PATHS", [tmp]), \
                     patch("shutil.which", side_effect=which), \
                     patch("subprocess.run", return_value=MagicMock(returncode=2, stderr="x")) as run, \
                     patch("builtins.print"):
                    sm.run_backup()
                self.assertEqual(run.call_args[0][0][1], flag)


if __name__ == "__main__":
    unittest.main()
