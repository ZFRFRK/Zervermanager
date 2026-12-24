"""Tests for the terms gate, backups and menu shortcuts."""
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class Base(unittest.TestCase):
    def setUp(self):
        sm.DRY_RUN = False
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.patch("sys.stdout", new_callable=__import__("io").StringIO)

    def patch(self, target, *args, **kwargs):
        p = patch(target, *args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def set(self, name, value):
        p = patch.object(sm, name, value)
        self.addCleanup(p.stop)
        p.start()


class TestTerms(Base):
    def setUp(self):
        super().setUp()
        self.set("TERMS_FILE", os.path.join(self.tmp, "terms.json"))

    def test_refusal_terminates(self):
        for answer in ("no", "", "agree", EOFError, KeyboardInterrupt):
            with self.subTest(answer=answer), patch("builtins.input", side_effect=[answer]):
                with self.assertRaises(SystemExit) as stop:
                    sm.require_terms()
                self.assertEqual(stop.exception.code, 1)
                self.assertFalse(sm.terms_accepted())

    def test_agreeing_is_remembered_until_terms_change(self):
        self.patch("builtins.input", return_value="i agree")
        sm.require_terms()
        self.assertTrue(sm.terms_accepted())
        self.set("TERMS_TEXT", "new terms")
        self.assertFalse(sm.terms_accepted())


class TestBackups(Base):
    def setUp(self):
        super().setUp()
        site = os.path.join(self.tmp, "www")
        os.mkdir(site)
        self.set("BACKUP_DIR", os.path.join(self.tmp, "backups"))
        self.set("BACKUP_PATHS", [site])
        self.set("BACKUP_KEEP", 2)
        self.patch("shutil.which", return_value=None)

    def seed(self, *names):
        for name in names:
            os.makedirs(os.path.join(sm.BACKUP_DIR, name))

    def test_success_prunes_oldest(self):
        self.seed("20200101-000000", "20200102-000000", "keep-me")
        self.assertTrue(sm.run_backup())
        self.assertEqual(len(sm.list_backups()), 2)
        self.assertNotIn("20200101-000000", sm.list_backups())
        self.assertIn("keep-me", os.listdir(sm.BACKUP_DIR))

    def test_failure_keeps_old_backups_and_no_partial(self):
        self.seed("20200101-000000", "20200102-000000")
        with patch("subprocess.run", return_value=MagicMock(returncode=2, stderr="disk full")):
            self.assertFalse(sm.run_backup())
        self.assertEqual(sorted(os.listdir(sm.BACKUP_DIR)), ["20200101-000000", "20200102-000000"])

    def test_timer_text(self):
        service, timer = sm.backup_units("weekly", "2:30")
        self.assertIn("OnCalendar=Sun *-*-* 02:30:00", timer)
        self.assertIn("--scheduled-backup", service)

    def test_bad_schedule_rejected(self):
        for args in (("hourly", "02:00"), ("daily", "24:00"), ("daily", "2am")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                sm.backup_units(*args)


class TestScreen(Base):
    def test_shortcuts(self):
        self.set("service_statuses", lambda names: {n: "stopped" for n in names})
        for key, expected in (("Q", "0"), ("b", "8"), ("?", "6"), ("3", "3")):
            with self.subTest(key=key), patch("builtins.input", return_value=key):
                self.assertEqual(sm.display_main_menu(), expected)

    def test_bar_is_clamped(self):
        self.assertIn("100.0%", sm.usage_bar(250))
        self.assertIn("0.0%", sm.usage_bar(-5))


if __name__ == "__main__":
    unittest.main()
