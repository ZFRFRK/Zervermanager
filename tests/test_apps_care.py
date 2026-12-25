"""Tests for the app store, server care and Docker fixes."""
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.patch("builtins.print")
        self.set("DRY_RUN", False)
        self.run_mock = self.set("run", MagicMock(return_value=MagicMock(returncode=0, stdout="")))
        self.live = self.set("run_live", MagicMock(return_value=(0, "")))

    def patch(self, target, *args, **kwargs):
        p = patch(target, *args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def set(self, name, value):
        p = patch.object(sm, name, value)
        self.addCleanup(p.stop)
        p.start()
        return value


class TestApps(Base):
    def setUp(self):
        super().setUp()
        self.set("STACK_DIR", self.tmp)
        self.set("is_docker_installed", lambda: True)

    def read(self, *parts):
        with open(os.path.join(self.tmp, *parts)) as f:
            return f.read()

    def test_install_keeps_its_secret_on_reinstall(self):
        self.assertTrue(sm.install_app("nextcloud"))
        first = self.read("nextcloud", ".env")
        sm.install_app("nextcloud")
        self.assertEqual(self.read("nextcloud", ".env"), first)
        self.assertEqual(sm.installed_apps(), ["nextcloud"])

    def test_ports_are_only_bound_locally(self):
        for name, (_, _, compose) in sm.APPS.items():
            for line in compose.splitlines():
                if line.strip().startswith("ports:"):
                    self.assertIn('"127.0.0.1:', line, name)

    def test_failed_stop_deletes_nothing(self):
        sm.install_app("gitea")
        self.live.return_value = (1, "boom")
        self.assertFalse(sm.remove_app("gitea", delete_data=True))
        self.assertEqual(sm.installed_apps(), ["gitea"])

    def test_remove_keeps_data_by_default(self):
        sm.install_app("postgres")
        self.assertTrue(sm.remove_app("postgres"))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "postgres", ".env")))

    def test_unknown_names_are_refused(self):
        self.assertFalse(sm.install_app("../x"))
        self.assertFalse(sm.remove_app("../x", delete_data=True))
        self.live.assert_not_called()


class TestCare(Base):
    def test_health_ignores_services_that_are_not_enabled(self):
        def run(cmd):
            out = {"is-enabled": "enabled" if cmd[-1] == "nginx" else "disabled",
                   "is-active": "failed"}[cmd[1]]
            return MagicMock(returncode=0, stdout=out)
        self.set("run", run)
        self.patch("shutil.disk_usage", return_value=MagicMock(used=95, total=100, free=5))
        self.assertEqual(sm.health_problems(), ["Disk is 95% full", "nginx is not running"])

    def test_webhook_must_be_https(self):
        self.assertFalse(sm.set_alerts("http://example.com/hook"))
        self.assertFalse(sm.set_alerts("file:///etc/passwd"))

    def test_swap_limits(self):
        self.assertFalse(sm.create_swap(0))
        self.assertFalse(sm.create_swap(2, path=__file__))
        self.run_mock.assert_not_called()


class TestOsRelease(Base):
    def test_parses_quoted_values(self):
        path = os.path.join(self.tmp, "os-release")
        with open(path, "w") as f:
            f.write('ID=ubuntu\nVERSION_CODENAME="noble"\n')
        self.assertEqual(sm._os_release(path), {"ID": "ubuntu", "VERSION_CODENAME": "noble"})


if __name__ == "__main__":
    unittest.main()
