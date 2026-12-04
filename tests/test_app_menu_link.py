"""The app header has no app logo and no "All apps" item.

The logo led back to the portal home until the owner had the link removed (2 December 2026: "all frappe apps
icons on app pages are linked to .../place_holder / need to remove this link"); the Desk's top bar is the way to
the other applications. The owner removed the
"All apps" sidebar item from ERPNext, HRMS, Onboarding and India Compliance;
it came back once when the repository build replaced the hand-patched files,
so this test fails if it ever reappears.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text()
HOOKS = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text()


class AppMenuLinkTests(unittest.TestCase):
    def test_the_header_has_no_app_logo_and_no_link(self):
        # P170 rework (owner, 2 December 2026): "remove app logo from the level-1 drop down menu"; the logo had
        # already lost its link to the portal home earlier the same day.
        for gone in ("uf-app-home", "app_logo_url", "createElement('img')", "home.href", "/place_holder'"):
            self.assertNotIn(gone, HEADER, gone)

    def test_there_is_no_all_apps_item(self):
        self.assertNotIn('All apps', HEADER)
        self.assertNotIn("className='uf-all-apps'", HEADER)
        self.assertNotIn("apps.href", HEADER)
        # ... and a copy left in an already open tab is removed.
        self.assertEqual(HEADER.count('uf-all-apps'), 1)
        self.assertIn(".querySelectorAll('.uf-all-apps').forEach(item=>item.remove())", HEADER)

    def test_other_fixed_actions_and_the_hidden_native_home_item_stay(self):
        self.assertIn('Edit Sidebar', HEADER)
        self.assertIn("help.className='uf-help'", HEADER)
        self.assertIn("'uf-hide-home'", HEADER)

    def test_browsers_get_the_new_script_version(self):
        # P170 rework (owner, 2 December 2026): the header is bumped to v=10 for the flat module dropdown.
        self.assertIn("module-header-20261115.js?v=13", HOOKS)
        self.assertIn("two-level-menu-20261202.js", HOOKS)


if __name__ == '__main__':
    unittest.main(verbosity=2)
