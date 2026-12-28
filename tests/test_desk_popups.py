"""The two popups of the keys (owner, 28 December 2026), in a real browser:

| Situation | What happens |
| Ctrl + the key above Tab, let go at once | the last two applications change places, no popup |
| The same, Ctrl held | the applications' popup, above the middle; the arrows move, Enter and a click open, Escape closes |
| Ctrl+Tab | the same with the tabs of the application in front, the most recently used first, below the middle |
| Ctrl let go | the marked one opens |

The program around the Desk tells the keys (event "key"); 0.9.0 of the Windows client tells neither "ctrl-up" nor the arrows, and must
work as before. Written with AI assistance.
"""
import unittest

from tests import desk_keys_page as shared
from tests import test_desk_windows_client as wc

APPS, TABS = '#ph-switcher', '#ph-tabswitch'
MANY = wc.APPS + [{'id': 'x%d' % i, 'name': 'Extra %d' % i, 'url': '/desk/x%d' % i, 'logo': 'x'} for i in range(12)]


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class Popups(shared.Browser):
    def tell(self, page, *names):
        for name in names:
            page.evaluate('n=>ON.key(n)', name)

    def marked(self, page, box=APPS):
        return page.locator(box + ' [aria-selected=true]').inner_text()

    def open_two(self, page):
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=erpnext]').click()")

    def tab(self, page):
        return page.locator('#ph-filetabs [aria-selected=true]').inner_text()

    def test_a_quick_press_swaps_at_once_without_a_popup(self):
        page = self.desk()
        self.open_two(page)
        for wanted in ('#drive', '#erpnext', '#drive'):
            self.tell(page, 'app-next', 'ctrl-up')
            self.assertEqual(self.at(page), wanted, 'no time passed')
            self.assertFalse(page.locator(APPS).is_visible())
            page.clock.run_for(60)
        # once the program has told a release, a press soon after another is not taken for a quick one
        self.tell(page, 'app-next')
        self.run_on(page, 200)
        self.assertTrue(page.locator(APPS).is_visible())
        self.tell(page, 'ctrl-up')
        self.assertEqual(self.at(page), '#erpnext')

    def test_the_client_in_use_works_as_before(self):
        page = self.desk(first="window.CAN=['lock','keys-1225','web','support'];")
        self.open_two(page)
        page.keyboard.press('Control')
        self.tell(page, 'app-next')
        self.assertEqual(self.at(page), '#drive', 'a release seen just before')
        page.clock.run_for(1000)
        self.tell(page, 'app-next')
        self.run_on(page, 1000)
        self.assertTrue(page.locator(APPS).is_visible())
        self.run_on(page, 5000)
        self.assertEqual(self.at(page), '#erpnext', 'the release was never seen')
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        page.clock.run_for(1000)
        self.tell(page, 'tab-next')
        self.run_on(page, 6000)
        self.assertEqual(self.tab(page), 'Alerts')

    def test_arrows_enter_escape_in_the_page(self):
        for page in (self.desk(), self.thin()):
            self.open_two(page)
            page.keyboard.down('Control')
            page.keyboard.press('Backquote')
            self.run_on(page, 300)
            self.assertEqual(self.marked(page), 'Drive')
            page.keyboard.press('ArrowRight')
            third = self.marked(page)
            self.assertNotIn(third, ('Drive', 'ERP'))
            page.keyboard.press('ArrowLeft')
            page.keyboard.press('ArrowLeft')
            self.assertEqual(self.marked(page), 'ERP')
            page.keyboard.press('ArrowLeft')
            self.assertEqual(self.marked(page), 'User', 'round the end')
            page.keyboard.press('Escape')
            self.assertFalse(page.locator(APPS).is_visible())
            self.assertEqual(self.at(page), '#erpnext')
            page.keyboard.press('Backquote')
            self.run_on(page, 300)
            page.keyboard.press('Enter')
            self.assertEqual(self.at(page), '#drive', 'opened with Ctrl still held')
            page.keyboard.up('Control')
            self.settle(page)
            self.assertEqual(self.at(page), '#drive', 'letting go does nothing more')

    def test_the_words_of_the_program_do_the_same_and_only_in_a_popup(self):
        page = self.desk()
        self.open_two(page)
        self.tell(page, 'enter', 'left', 'cancel', 'constructor', 'ctrl-up')
        self.assertEqual(self.at(page), '#erpnext')
        self.tell(page, 'app-next', 'right', 'left')       # before it is painted
        self.assertEqual(self.marked(page), 'Drive')
        self.tell(page, 'enter', 'ctrl-up')
        self.assertEqual(self.at(page), '#drive')
        page.clock.run_for(1000)
        self.tell(page, 'app-next', 'cancel', 'ctrl-up')
        self.assertEqual((self.at(page), page.locator(APPS).is_visible()), ('#drive', False))

    def test_up_and_down_by_rows(self):
        page = self.desk(apps=MANY)
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        place = lambda: page.locator(APPS + ' [aria-selected=true]').bounding_box()
        first = place()
        self.tell(page, 'down')
        below = place()
        self.assertGreater(below['y'], first['y'] + 40)
        self.tell(page, 'up')
        self.assertEqual(place(), first)
        box = page.locator(APPS).bounding_box()
        self.assertTrue(box['y'] >= 0 and box['y'] + box['height'] <= 400, 'above the middle')

    def test_a_click_opens(self):
        page = self.desk()
        self.open_two(page)
        page.keyboard.down('Control')
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        page.locator(APPS + ' button', has_text='Mail').click()
        page.keyboard.up('Control')
        self.assertEqual((self.at(page), page.locator(APPS).is_visible()), ('#mail', False))

    def test_the_tabs_the_most_recently_used_first(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        page.get_by_role('tab', name='Devices').click()
        self.tell(page, 'tab-next', 'ctrl-up')
        self.assertEqual((self.tab(page), page.locator(TABS).is_visible()), ('Admin', False), 'quick: the last two change places')
        page.clock.run_for(1000)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.assertEqual(page.locator(TABS + ' button').all_inner_texts(), ['Admin', 'Devices', 'Alerts'])
        self.assertEqual(self.marked(page, TABS), 'Devices')
        self.assertGreaterEqual(page.locator(TABS).bounding_box()['y'], 400, 'below the middle')
        self.tell(page, 'down')
        self.assertEqual(self.marked(page, TABS), 'Alerts')
        self.tell(page, 'ctrl-up')
        self.assertEqual(self.tab(page), 'Alerts')
        page.clock.run_for(1000)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.tell(page, 'cancel', 'ctrl-up')
        self.assertEqual(self.tab(page), 'Alerts')

    LISTEN = ("window.GOT=[];addEventListener('keydown',e=>GOT.push((e.ctrlKey?'Ctrl+':'')+e.key));"
              "document.getElementById('f').focus();")

    def heard(self, page):
        """Two applications, a listener in each; the one in front has its field's cursor."""
        self.open_two(page)
        self.settle(page, 2000)
        return [f for f in page.frames if f is not page.main_frame and not f.evaluate(self.LISTEN)]

    def got(self, frames):
        return [k for f in frames for k in f.evaluate('GOT') if 'Control' not in k]

    def test_enter_held_down_never_reaches_the_opened_page(self):
        for told in (False, True):
            page = self.desk(own=shared.ERP_PAGE, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
            frames = self.heard(page)
            page.keyboard.down('Control')
            if told:
                self.tell(page, 'app-next')
            else:
                page.keyboard.press('Backquote')
            self.run_on(page, 300)
            for _ in range(6):                          # the press and the key's own repeats
                page.keyboard.down('Enter')
                self.run_on(page, 100)
            self.assertEqual((self.at(page), page.locator(APPS).is_visible()), ('#drive', False), 'open at the press')
            page.keyboard.up('Control')
            page.keyboard.down('Enter')
            self.run_on(page, 100)
            self.assertEqual(self.got(frames), [], told)
            page.keyboard.up('Enter')
            self.run_on(page, 300)
            page.keyboard.press('a')
            self.assertEqual(self.got(frames), ['a'], 'then the page has the keyboard')
            self.assertEqual(page.evaluate("document.activeElement.tagName"), 'IFRAME')

    def test_an_arrow_before_the_popup_is_drawn_and_the_cursor_afterwards(self):
        page = self.desk(own=shared.ERP_PAGE, apps=[dict(a, url='/desk/' + a['id']) for a in wc.APPS])
        frames = self.heard(page)
        page.keyboard.down('Control')
        page.keyboard.press('Backquote')
        # The page tells the Desk of the key by a message; the Desk has the keyboard once it has read it, on a busy computer a few
        # milliseconds later. Until then a key still goes to the page.
        for _ in range(200):
            if page.evaluate("document.activeElement.id") == 'ph-keys':
                break
            page.wait_for_timeout(2)
        self.assertFalse(page.locator(APPS).is_visible())
        page.keyboard.press('ArrowLeft')            # before the popup is drawn, 150 ms after the press
        self.assertEqual((self.marked(page), self.got(frames)), ('ERP', []))
        page.keyboard.press('Escape')
        page.keyboard.up('Control')
        self.run_on(page, 300)
        page.keyboard.press('b')
        self.assertEqual(self.got(frames), ['b'])
        front = [f for f in frames if f.evaluate("document.hasFocus()")][0]
        self.assertEqual(front.evaluate("document.activeElement.id+document.activeElement.value"), 'fb', 'in the field, where the cursor was')

    def test_a_field_of_the_desk_keeps_the_cursor_after_a_cancel(self):
        page = self.desk()
        page.evaluate("const i=document.createElement('input');i.id='own';document.body.append(i);i.focus()")
        self.tell(page, 'app-next', 'cancel', 'ctrl-up')
        self.assertEqual(page.evaluate('document.activeElement.id'), 'own')

    def test_the_fallback_starts_again_after_each_word(self):
        page = self.desk()
        self.open_two(page)
        self.tell(page, 'app-next')
        self.run_on(page, 4000)
        self.tell(page, 'right')
        self.run_on(page, 4000)
        self.assertTrue(page.locator(APPS).is_visible())
        self.run_on(page, 1500)
        self.assertFalse(page.locator(APPS).is_visible(), 'the release was never told')

    def test_never_both_open(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.tell(page, 'app-next')
        self.run_on(page, 300)
        self.assertEqual((page.locator(APPS).is_visible(), page.locator(TABS).is_visible()), (True, False))
        self.assertEqual(self.tab(page), 'Alerts', 'the marked tab opened')
        self.tell(page, 'cancel', 'ctrl-up')
        self.assertEqual(self.at(page), '#admin')

    def test_nothing_to_choose_no_popup(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.tell(page, 'tab-next')
        self.run_on(page, 300)
        self.assertFalse(page.locator(TABS).is_visible())


if __name__ == '__main__':
    unittest.main()
