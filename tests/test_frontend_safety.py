"""
Frontend safety regression tests — v1.2.0 (dev).

Covers the P1 error-prevention / accessibility fixes in web_config/:
  * destructive service uninstalls and Docker prune confirm first,
  * Enter activates only the focused dialog button,
  * overlays expose dialog semantics, trap focus, close on Escape, restore focus,
  * global shortcuts are ignored behind overlays and inside editable targets.

Run with:
    python tests/run_tests.py
  or:
    node --test tests/frontend_safety.test.mjs
"""
import os
import shutil
import subprocess
import unittest
from collections import defaultdict
from html.parser import HTMLParser

SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(SCRIPT_DIR, "web_config")


def _read(name):
    with open(os.path.join(WEB_DIR, name), "r", encoding="utf-8") as fh:
        return fh.read()


class _MarkupIndex(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.by_id = {}
        self.by_class = defaultdict(list)
        self.buttons = []
        self.forms = []
        self.elements = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if "id" in attrs:
            self.by_id[attrs["id"]] = (tag, attrs)
        for cls in (attrs.get("class") or "").split():
            self.by_class[cls].append((tag, attrs))
        if tag == "button":
            self.buttons.append(attrs)
        if tag == "form":
            self.forms.append(attrs)


class TestDestructiveActionConfirmations(unittest.TestCase):
    def setUp(self):
        self.html = _read("index.html")
        self.app = _read("app.js")

    def test_uninstall_buttons_confirm_before_submitting(self):
        for endpoint in ("mail", "ftp", "pma", "samba"):
            self.assertIn(
                f"onclick=\"uninstallService(this, '/api/uninstall/{endpoint}', 'services-term')\"",
                self.html,
                f"uninstall/{endpoint} must go through uninstallService()",
            )
            self.assertIn(f"'/api/uninstall/{endpoint}'", self.app)
        for dead in (
            "submitCustomAction(this, '/api/uninstall/",
            "submitApiForm(event, '/api/uninstall/",
        ):
            self.assertNotIn(dead, self.html, "uninstall buttons must not bypass confirmation")

    def test_uninstall_service_uses_cancel_safe_confirm_and_empty_form(self):
        start = self.app.index("async function uninstallService")
        end = self.app.index("async function submitDockerPrune")
        body = self.app[start:end]
        self.assertIn("await showConfirm(", body)
        self.assertIn("if (ok !== true) return;", body)
        form_part = body[body.index("const form = document.createElement('form')"):]
        self.assertIn("form.appendChild(submit)", form_part)
        self.assertLess(body.index("await showConfirm("), body.index("submitApiForm("))
        self.assertNotIn("required", form_part, "uninstall form must have no required fields")

    def test_docker_prune_form_uses_confirm_handler(self):
        self.assertIn("onsubmit=\"submitDockerPrune(event)\"", self.html)
        self.assertNotIn(
            "onsubmit=\"submitApiForm(event, '/api/manage/docker', 'term-docker-main')\" style=\"display:inline-block;\"",
            self.html,
            "the prune form must not call submitApiForm directly",
        )
        self.assertIn('<input type="hidden" name="action" value="prune">', self.html)

        start = self.app.index("async function submitDockerPrune")
        end = self.app.index("// --- Manage Sites ---", start)
        body = self.app[start:end]
        self.assertIn("await showConfirm(", body)
        self.assertIn("if (ok !== true) return;", body)
        self.assertLess(body.index("await showConfirm("), body.index("submitApiForm("))
        self.assertIn("'/api/manage/docker'", body)


class TestDialogAccessibility(unittest.TestCase):
    def setUp(self):
        self.index = _MarkupIndex()
        self.index.feed(_read("index.html"))
        self.app = _read("app.js")

    def _attrs_for_id(self, element_id):
        self.assertIn(element_id, self.index.by_id, f"#{element_id} must exist")
        return self.index.by_id[element_id][1]

    def test_confirm_dialog_semantics(self):
        box = self._attrs_for_id("dialog-box")
        self.assertEqual(box.get("role"), "alertdialog")
        self.assertEqual(box.get("aria-modal"), "true")
        self.assertEqual(box.get("aria-labelledby"), "dialog-title")
        self.assertEqual(box.get("aria-describedby"), "dialog-msg")
        self.assertEqual(box.get("tabindex"), "-1")
        self._attrs_for_id("dialog-title")
        self._attrs_for_id("dialog-msg")

        for btn_id in ("dialog-cancel-btn", "dialog-ok-btn"):
            btn = self._attrs_for_id(btn_id)
            self.assertEqual(btn.get("type"), "button")

    def test_other_overlays_are_labeled_dialogs(self):
        dialog_boxes = [
            attrs for tag, attrs in self.index.by_class["modal-box"]
            if attrs.get("aria-labelledby") == "modify-site-title"
        ]
        self.assertEqual(len(dialog_boxes), 1, "modify site modal must be a labelled dialog")
        modify = dialog_boxes[0]
        self.assertEqual(modify.get("role"), "dialog")
        self.assertEqual(modify.get("aria-modal"), "true")
        self.assertEqual(modify.get("tabindex"), "-1")
        self._attrs_for_id("modify-site-title")

        kbd = self.index.by_class["kbd-panel"][0][1]
        self.assertEqual(kbd.get("role"), "dialog")
        self.assertEqual(kbd.get("aria-modal"), "true")
        self.assertEqual(kbd.get("aria-labelledby"), "kbd-panel-title")
        self.assertEqual(kbd.get("tabindex"), "-1")
        self._attrs_for_id("kbd-panel-title")

        phone = self.index.by_class["phone-box"][0][1]
        self.assertEqual(phone.get("role"), "dialog")
        self.assertEqual(phone.get("aria-modal"), "true")
        self.assertEqual(phone.get("aria-labelledby"), "phone-title")
        self.assertEqual(phone.get("tabindex"), "-1")
        self._attrs_for_id("phone-title")

        video = self.index.by_class["video-container"][0][1]
        self.assertEqual(video.get("role"), "dialog")
        self.assertEqual(video.get("aria-modal"), "true")
        self.assertEqual(video.get("aria-label"), "Tutorial video")
        self.assertEqual(video.get("tabindex"), "-1")

    def test_overlay_close_buttons_have_accessible_names(self):
        for cls in ("modal-close", "phone-close", "close-video-btn"):
            matches = [attrs for _tag, attrs in self.index.by_class[cls]]
            self.assertTrue(matches, f".{cls} must exist")
            for attrs in matches:
                self.assertEqual(attrs.get("type"), "button")
                self.assertTrue((attrs.get("aria-label") or "").strip(), f".{cls} needs aria-label")

    def test_enter_cannot_confirm_over_cancel(self):
        self.assertNotIn("if (e.key === 'Enter')  { e.preventDefault(); dialogOk(); }", self.app)
        start = self.app.index("function _openDialog(")
        end = self.app.index("function _closeDialog()", start)
        body = self.app[start:end]
        self.assertIn("initialFocus: hasCancel ? cancelBtn : okBtn", body)
        self.assertIn("onEscape: dialogCancel", body)

    def test_shared_modal_controller_traps_focus_and_restores_it(self):
        start = self.app.index("function zmOpenModal(")
        end = self.app.index("// Where the dialog came from", start)
        body = self.app[start:end]
        self.assertIn("prevFocus: document.activeElement", body)
        self.assertIn("returnFocus", body)
        self.assertIn("record.prevFocus.focus(", body)
        self.assertIn("e.key === 'Escape'", body)
        self.assertIn("e.key === 'Tab'", body)
        self.assertIn("e.stopImmediatePropagation()", body)


class TestShortcutGating(unittest.TestCase):
    def setUp(self):
        self.app = _read("app.js")
        self.fx = _read("fx.js")
        self.motion = _read("motion.js")
        self.term = _read("term.js")

    def test_global_shortcuts_skip_overlays_and_editables(self):
        start = self.app.index("// Global keyboard shortcuts")
        end = self.app.index("async function loadDocker()", start)
        body = self.app[start:end]
        self.assertIn("if (e.isComposing) return;", body)
        self.assertIn("if (zmIsOverlayOpen()) return;", body)
        self.assertIn("if (zmIsEditableTarget(e.target)) return;", body)
        self.assertNotIn("closeModifyModal()", body)
        self.assertNotIn("closeKbdOverlay()", body)

    def test_modal_awareness_in_fx_motion_and_terminal(self):
        self.assertIn("anyOverlayOpen", self.fx)
        self.assertIn("typeof window.zmIsOverlayOpen", self.fx)
        self.assertIn("if (anyOverlayOpen()) return;", self.fx)
        self.assertIn("typeof window.zmIsOverlayOpen", self.motion)
        self.assertIn("typeof window.zmIsOverlayOpen", self.term)
        self.assertIn("Reload all services", self.motion)
        self.assertNotIn("Reload data", self.motion)


class TestFrontendSafetyBrowser(unittest.TestCase):
    def test_headless_browser_behaviors(self):
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("Node.js not available")
        test_file = os.path.join(SCRIPT_DIR, "tests", "frontend_safety.test.mjs")
        proc = subprocess.run(
            [node, "--test", test_file],
            cwd=SCRIPT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if proc.returncode != 0:
            self.fail(
                "Headless browser tests failed:\n"
                + (proc.stdout or "")
                + "\n"
                + (proc.stderr or "")
            )
        self.assertIn("pass", (proc.stdout or "").lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
