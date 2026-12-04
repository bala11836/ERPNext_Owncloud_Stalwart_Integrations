"""P179: the left column inside the Desk, a module list that can be clicked, and one open section."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text(encoding='utf-8')


class PaneAndMenus(unittest.TestCase):
    def test_pane_stays_inside_the_desk_only_and_not_on_phones(self):
        self.assertIn("if(window.self===window.top||sidebar.__ufPane", HEADER)
        self.assertIn("if(shown&&this.current_module&&!frappe.is_mobile())", HEADER)
        self.assertIn("return own.call(this);", HEADER)

    def test_open_list_is_rebuilt_only_when_it_changed(self):
        self.assertIn("if(menuEl.dataset.list!==listKey){menuEl.dataset.list=listKey;menuEl.replaceChildren();", HEADER)
        self.assertEqual(HEADER.count('menuEl.replaceChildren()'), 1)

    def test_one_section_open_at_a_time(self):
        self.assertIn('if(picked&&!picked.collapsed){for(const s of list)if(s!==picked)shut(s);return;}', HEADER)
        self.assertIn('oneSection(sidebar);', HEADER)


if __name__ == '__main__':
    unittest.main()
