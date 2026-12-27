"""The helper's side of the Desk against the ERP's own answers: the real `support_help.api` (on the fake site of test_support_help.py)
behind the page in a headless browser. Nothing leaves this computer.
Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests import test_support_help as server

HERE = 'https://erp.example.com'       # the page's address in these tests


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def setUp(self):
        super().setUp()
        self.site = site = server.Site()
        self.addCleanup(site.doCleanups)
        site.setUp()
        site.frappe.conf['host_name'] = HERE
        self.said_, self.view = [], site.ask()
        for name in ('list', 'take', 'drop', 'end', 'viewer'):
            self.answers('support_help.api.' + name, self.real(name))

    def real(self, name):
        def answer(body):
            out = self.site.as_(server.LEAD, getattr(self.site.api, name), **body)
            if name != 'list':
                self.said_.append((name, body, out))
            return out
        return answer

    def helper(self):
        page = self.base(client=False)
        page.route('**/support_help/viewer.js', lambda r: r.fulfill(status=200, content_type='text/javascript', body=shared.VIEWER))
        self.until(page, 'Asker is seeking help with their work.')
        return page

    def until(self, page, text):
        for _ in range(40):
            if self.notice(page) == text:
                return
            self.run_on(page, 500)
        self.assertEqual(self.notice(page), text)

    def allow(self, page):
        self.site.requests.allow(self.site.requests.locked(self.view))
        for _ in range(60):
            self.run_on(page, 500)
            if page.evaluate("typeof PICTURE!=='undefined'&&PICTURE.ticket!==window.BEFORE"):
                return page.evaluate('window.BEFORE=PICTURE.ticket')
            page.wait_for_timeout(50)
        self.fail('no picture')

    def bodies(self, name):
        return [body for n, body, _ in self.said_ if n == name]

    def test_the_lists_id_takes_and_the_views_id_does_the_rest_also_after_a_reload(self):
        page, offer = self.helper(), self.site.offer(self.view)
        self.assertNotEqual(offer, self.view)
        self.press(page, 'Help')
        self.until(page, 'Waiting for Asker to allow it.')
        self.assertEqual(self.said_, [('take', {'id': offer}, {'ok': True, 'id': self.view})])
        page.evaluate("sessionStorage.setItem('cloud-desk-help',JSON.stringify([%r,'an older word']))" % offer)
        page.reload()                                   # the list's own line for the helper has the view's id
        self.until(page, 'Waiting for Asker to allow it.')
        self.allow(page)
        self.assertEqual(self.bodies('viewer'), [{'id': self.view}])
        page.click('#ph-help-end')
        self.run_on(page, 1000)
        self.assertEqual((self.bodies('end'), self.site.row(self.view)['state'], self.site.row(self.view)['reason']),
                         ([{'id': self.view}], 'ended', 'ended_helper'))
        self.assertTrue(all(out['ok'] for _, _, out in self.said_), self.said_)

    def test_ask_again_after_no_answer(self):
        page, offer = self.helper(), self.site.offer(self.view)
        self.press(page, 'Help')
        self.until(page, 'Waiting for Asker to allow it.')
        self.site.later(seconds=100)
        self.until(page, 'Asker did not answer.')
        self.press(page, 'Ask again')
        self.until(page, 'Waiting for Asker to allow it.')
        self.assertEqual(self.said_, [('take', {'id': offer}, {'ok': True, 'id': self.view})] * 2)

    def test_after_a_lost_connection_it_is_asked_once(self):
        page, offer = self.helper(), self.site.offer(self.view)
        self.press(page, 'Help')
        self.until(page, 'Waiting for Asker to allow it.')
        self.allow(page)
        page.evaluate("PICTURE.onEnded('lost')")
        self.until(page, 'The connection was lost.')
        self.press(page, 'Ask again')
        self.run_on(page, 30000)
        self.assertEqual((len(self.bodies('take')), self.site.row(self.view)['state']), (1, 'allowed'), 'the ERP does not know of the loss yet')
        self.assertEqual((self.notice(page), self.buttons(page)), ('Waiting for Asker to allow it.', ['Cancel']))
        self.site.later(seconds=80)                     # the device is silent: the ERP's own rule
        for _ in range(20):
            if len(self.bodies('take')) > 1:
                break
            self.run_on(page, 500)
        self.assertEqual((self.bodies('take'), self.site.row(self.view)['attempt']), ([{'id': offer}] * 2, 2))
        self.allow(page)
        self.assertEqual(self.bodies('viewer'), [{'id': self.view}] * 2)

    def test_cancel_while_the_erp_does_not_know_of_the_loss(self):
        page = self.helper()
        self.press(page, 'Help')
        self.until(page, 'Waiting for Asker to allow it.')
        self.allow(page)
        page.evaluate("PICTURE.onEnded('lost')")
        self.until(page, 'The connection was lost.')
        self.press(page, 'Ask again')
        self.run_on(page, 1000)
        self.press(page, 'Cancel')
        self.run_on(page, 10000)
        self.assertEqual((self.said_[-1], len(self.bodies('take'))), (('drop', {'id': self.view}, {'ok': True}), 1))
        self.assertEqual(self.site.row(self.view)['state'], 'ended')

    def test_too_many_takes(self):
        page, offer = self.helper(), self.site.offer(self.view)
        for _ in range(5):
            self.press(page, 'Help')
            self.until(page, 'Waiting for Asker to allow it.')
            self.press(page, 'Cancel')
            self.until(page, 'Asker is seeking help with their work.')
        self.assertEqual((self.bodies('take'), self.bodies('drop')), ([{'id': offer}] * 5, [{'id': self.view}] * 5))
        self.press(page, 'Help')
        self.until(page, 'The help has ended.')
        self.assertEqual(self.said_[-1], ('take', {'id': offer}, {'ok': False, 'code': 'too_many'}))
        self.run_on(page, 120000)
        self.assertEqual((self.notice(page), len(self.bodies('take'))), ('', 6), 'not offered again at once, and not asked again by itself')
        self.site.later(seconds=601)
        self.run_on(page, 540000)
        self.until(page, 'Asker is seeking help with their work.')
        self.press(page, 'Help')
        self.until(page, 'Waiting for Asker to allow it.')


if __name__ == '__main__':
    unittest.main()
