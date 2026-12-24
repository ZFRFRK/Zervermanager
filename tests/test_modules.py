"""Checks that the zm/ package stays wired together."""
import ast
import glob
import importlib
import os
import unittest
from unittest.mock import MagicMock, patch

from test_helpers import sm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestPackage(unittest.TestCase):
    def test_every_cross_module_reference_resolves(self):
        ours = list(sm._MODULES)
        broken = []
        for path in glob.glob(os.path.join(ROOT, "zm", "[!_]*.py")):
            module = importlib.import_module("zm." + os.path.basename(path)[:-3])
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    target = vars(module).get(node.value.id)
                    if target in ours and not hasattr(target, node.attr):
                        broken.append(f"{module.__name__}:{node.lineno} {node.value.id}.{node.attr}")
        self.assertEqual(broken, [])

    def test_patching_is_undone_in_the_owning_module(self):
        original = sm.run
        with patch.object(sm, "run"):
            self.assertIsNot(sm.run, original)
        self.assertIs(sm.run, original)

    def test_paths_point_at_the_program_folder(self):
        self.assertEqual(sm.ROOT_DIR, ROOT)
        self.assertTrue(os.path.isfile(sm.SCRIPT_PATH))

    def test_health_endpoint_reports_the_version(self):
        with patch.object(sm, "_web_json") as reply:
            sm.web_handle_new_api(MagicMock(), "/api/health")
        self.assertEqual(reply.call_args[0][1]["backend_version"], sm.SCRIPT_VERSION)


if __name__ == "__main__":
    unittest.main()
