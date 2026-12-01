"""P153 (owner, 1 December 2026): the business apps at phone width look like Mail.

A menu button at the top left opens the sidebar as a drawer (the same two levels as on a desktop), the page title
opens the same drawer instead of Frappe's bottom panel, the module header's rows sit in a bar along the bottom, and
the page follows the window without a reload. Checked in a browser on the test site; these checks keep the parts in
place.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'erpnext_drive_integrations/public/narrow-layout-20261201.js').read_text(encoding='utf-8')
HOOKS = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')


class NarrowLayoutTests(unittest.TestCase):
    def test_loaded_after_the_module_header_in_every_desk_app(self):
        self.assertIn("'/assets/erpnext_drive_integrations/module-header-20261115.js?v=7', "
                      "'/assets/erpnext_drive_integrations/narrow-layout-20261201.js?v=1'", HOOKS)

    def test_same_phone_line_as_frappe(self):
        self.assertIn("const PHONE='(max-width: 767.98px)'", SCRIPT)

    def test_menu_button_at_the_top_left_opens_the_drawer(self):
        self.assertIn("document.querySelectorAll('.page-head .title-area')", SCRIPT)
        self.assertIn("area.prepend(b)", SCRIPT)
        self.assertIn("b.onclick=e=>{e.stopPropagation();openDrawer();}", SCRIPT)
        self.assertIn("s.wrapper.show();s.open();", SCRIPT)

    def test_the_title_opens_the_drawer_not_the_bottom_panel(self):
        self.assertIn("nav.open_navigation=openDrawer", SCRIPT)

    def test_bottom_bar_has_the_five_rows_in_order(self):
        labels = ["'Search'", "'My Settings'", "'Manage Dock'", "'Reload'", "'Edit Sidebar'"]
        positions = [SCRIPT.index(label) for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("closeDrawer();row?.click();", SCRIPT, 'each button presses the row it stands for')
        self.assertIn("const off=!row||row.hidden;", SCRIPT, 'hidden whenever its row is')

    def test_the_bar_is_hidden_while_the_drawer_is_open(self):
        self.assertIn("body.uf-module-header:not(.sidebar-collapsed) .uf-bottom-bar{display:none!important}", SCRIPT)

    def test_the_page_follows_the_window_without_a_reload(self):
        self.assertIn("phone.addEventListener('change',follow);", SCRIPT)
        self.assertIn("s.load_expanded_state();s.apply_expanded_state();", SCRIPT)
        self.assertIn("frappe.ui.mobile_nav?.close_sheet?.()", SCRIPT)

    def test_the_desktop_rail_shows_icons_only(self):
        self.assertIn(".body-sidebar-container:not(.expanded) .uf-fixed-actions button>span", SCRIPT)


class OtherAppsAtPhoneWidthTests(unittest.TestCase):
    def test_documents_menu_button_is_at_the_top_left(self):
        dms = (ROOT / 'integrations/dms/cloud_session/session.js').read_text(encoding='utf-8')
        self.assertIn("#uf-dms-menu{display:none;position:fixed;left:8px;top:8px;", dms)
        self.assertNotIn("left:8px;bottom:8px", dms)
        self.assertIn("/cloud-session.js?v=20261201-p153", (ROOT / 'integrations/dms/cloud_session/middleware.py').read_text(encoding='utf-8'))

    def test_drive_menu_has_a_menu_icon_and_search_first(self):
        drive = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
        self.assertIn("i.className='uf-menu-icon'", drive)
        self.assertIn("li.id='uf-drive-search-item'", drive)
        self.assertIn("first.before(li);", drive, 'Search is the first entry')
        self.assertIn("html.uf-in-desk.uf-drive-search-open #files-global-search{display:flex!important;", drive)

    def test_insights_pane_is_a_drawer_at_phone_width(self):
        session = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
        self.assertIn("pane.classList.add('uf-insights-pane')", session)
        self.assertIn("header.prepend(b)", session)
        self.assertIn("if (e.target.closest('a[href]')) setTimeout(close, 50);", session, 'a chosen page closes it')
    def test_chat_room_keeps_the_width_and_the_list_is_a_drawer(self):
        chat = (ROOT / 'integrations/chat/web-module/index.js').read_text(encoding='utf-8')
        self.assertIn(".mx_MatrixChat>[data-group] .mx_Separator{display:none!important}", chat, 'no narrow strip')
        self.assertIn(".mx_MatrixChat>[data-group]>#left-panel{display:none!important}", chat)
        self.assertIn("header.prepend(button);", chat)
        self.assertIn("root.classList.toggle('uf-chat-home', home);", chat, 'the list fills the home page')
        self.assertIn("window.addEventListener('hashchange', () => { document.documentElement.classList.remove('uf-chat-open'); narrow(); });", chat)


if __name__ == '__main__':
    unittest.main()
