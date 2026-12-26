"""Tests for local HTTPS, DKIM and Minecraft."""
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


class TestLocalNames(Base):
    def test_private_names_and_addresses(self):
        for name in ("box.local", "lab", "a.test", "192.168.1.5", "127.0.0.1", "10.0.0.1"):
            self.assertTrue(sm.is_local(name), name)
        for name in ("example.com", "8.8.8.8", "local.example.org"):
            self.assertFalse(sm.is_local(name), name)

    def test_bad_names_never_reach_nginx_config(self):
        run = self.set("run", MagicMock())
        for name in ("a;b", "x y.local", "a.local\n}", "../etc"):
            self.assertFalse(sm.issue(name), name)
        run.assert_not_called()


class TestDkim(Base):
    def test_long_keys_are_split_for_dns(self):
        value = sm.record_value('( "v=DKIM1; k=rsa; "\n "p=' + "A" * 400 + '" )')
        record = sm.zone_record(value)
        self.assertTrue(all(len(part) <= 255 for part in record.split('"')[1::2]))
        self.assertEqual("".join(record.split('"')[1::2]), value)

    def test_invalid_domain_is_refused(self):
        run = self.set("run", MagicMock())
        self.assertFalse(sm.setup_dkim("x; rm -rf /"))
        run.assert_not_called()


class TestMinecraft(Base):
    def test_eula_must_be_accepted(self):
        write = self.set("write_file", MagicMock())
        self.assertFalse(sm.create("survival", False))
        write.assert_not_called()

    def test_bad_options_are_refused(self):
        self.set("is_docker_installed", lambda: True)
        write = self.set("write_file", MagicMock())
        for args in ({"name": "../x"}, {"port": 80}, {"memory": 0}, {"kind": "x"},
                     {"version": '1"\n  privileged: true'}):
            options = {"name": "ok", "accept_eula": True, **args}
            self.assertFalse(sm.create(**options), args)
        write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
