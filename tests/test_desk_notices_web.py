"""The Desk: requests that offer nothing or too many, sites that open or are refused, uploads, downloads and links (see test_desk_notices.py).
Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import SITE, THIN_WEB


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_too_many_requests(self):
        self.states(sent={'ok': False, 'error': 'too_many'})
        page = self.client()
        self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
        page.keyboard.type('For the tender')
        page.click('#ph-web-ask-go')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('You have asked for many sites today. Try again tomorrow, or talk to your administrator.', ['OK']))

    def test_a_blocked_page_without_an_address(self):
        self.answers('web_sites_api.ask', {'ok': False, 'error': 'no_reason'})
        page = self.client()
        for _ in range(3):
            self.outside(page, {'type': 'blocked'})
        self.assertEqual(self.notice(page), 'This site is not allowed.')
        self.assertFalse(page.locator('#ph-notice-more').is_visible())
        self.assertIn('polygon', page.evaluate("getComputedStyle(document.getElementById('ph-notice-open'),'::before').clipPath"), 'the warning sign')
        self.assertEqual(self.called('ask'), [])

    def test_a_listed_site_opens_and_a_refused_one_never_goes_round_in_circles(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.client()
        opened = lambda: page.evaluate("WEB.filter(x=>x[0]==='open').length")
        self.outside(page, {'type': 'blocked', 'host': 'www.tax.example.net'})
        self.assertEqual(opened(), 1)
        for _ in range(5):       # the client still refuses it, although the ERP allows it
            self.outside(page, {'type': 'blocked', 'host': 'tax.example.net'})
            self.run_on(page, 3000)
        self.assertLessEqual(opened(), 2)

    def test_a_link_to_a_listed_site_opens_at_every_click(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.client()
        for count in (1, 2, 3):          # each time from an application, a moment after the one before
            page.evaluate("document.querySelector('[data-app-id=erpnext]').click();OUTSIDE({type:'blocked',host:'tax.example.net'})")
            self.run_on(page, 3000)          # two calls, one after the other
            self.assertEqual(page.evaluate("WEB.filter(x=>x[0]==='open').length"), count)
        self.assertFalse(page.locator('#ph-say').is_visible())

    def test_a_click_right_after_another_question_is_not_lost(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'never'})
        page = self.client()
        page.evaluate("for(const host of['a.example.net','b.example.net'])OUTSIDE({type:'blocked',host})")
        self.run_on(page, 1000)
        page.evaluate("OUTSIDE({type:'blocked',host:'c.example.net'})")
        self.run_on(page, 1000)
        self.assertEqual([b['host'] for b in self.called('ask')], ['a.example.net', 'b.example.net', 'c.example.net'])

    def test_a_listed_site_opens_without_the_erps_answer(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', [{'ok': True, 'state': 'never'}, None])
        page = self.client()
        click = "h=>{document.querySelector('[data-app-id=erpnext]').click();OUTSIDE({type:'blocked',host:h});}"
        for host, opened in (('bad.tax.example.net', 0), ('bad.tax.example.net', 0), ('tax.example.net', 1), ('other.example.net', 1)):
            page.evaluate(click, host)
            self.run_on(page, 3000)
            self.assertEqual(page.evaluate("WEB.filter(x=>x[0]==='open').length"), opened, host)
            if host.startswith('bad'):
                self.assertEqual(self.notice(page), 'This site is not allowed.')

    def test_a_refused_web_window_leaves_the_application_that_shows_in_front(self):
        self.answers('web_sites_api.sites', {'sites': [SITE, dict(SITE, id='shop', hosts=['shop.example.net'], url='https://shop.example.net/')]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        opens = lambda host: page.evaluate("host=>OUTSIDE({type:'blocked',host})", host)
        for refusal in ("Promise.resolve({ok:false})", "Promise.reject(new Error('x'))"):
            page = self.client()
            page.evaluate("document.querySelector('[data-app-id=erpnext]').click();window.OPEN=EXTRA.web.open;EXTRA.web.open=()=>%s;0" % refusal)
            self.run_on(page, 1000)
            opens('tax.example.net')
            self.run_on(page, 2000)
            self.assertEqual(page.evaluate(self.FRONT), [False, ['erpnext'], True], refusal)
            self.assertIn('The web browser did not open', self.notice(page))
            # it opens, and then another site is refused: the first one still shows
            page.evaluate('EXTRA.web.open=OPEN;0')
            opens('tax.example.net')
            self.run_on(page, 2000)
            self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []])
            page.evaluate("EXTRA.web.open=()=>%s;0" % refusal)
            opens('shop.example.net')
            self.run_on(page, 2000)
            self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []], 'the first site still shows')
            page.close()

    def test_a_web_window_that_does_not_come_back_after_a_menu(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.client()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click();OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.run_on(page, 2000)
        page.click('#ph-user')
        self.run_on(page, 1000)
        page.evaluate("EXTRA.web.show=()=>Promise.resolve({ok:false});0")
        page.keyboard.press('Escape')
        self.run_on(page, 2000)
        page.evaluate("document.getElementById('ph-user-menu').hidden=true")
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])

    def test_a_refused_web_window_on_the_thin_client(self):
        web = THIN_WEB
        page = self.base(client=False, query='?thinclient=1', first=web)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        for _ in range(20):
            self.run_on(page, 1000)
            if page.locator('#ph-web').is_visible():
                break
        page.click('#ph-web')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])
        page.evaluate('WEBNOW.show=200')
        page.click('#ph-web')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []])
        page.evaluate("WEBNOW.show=404;dispatchEvent(new Event('resize'))")
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []], 'it still shows')

    def test_a_host_of_a_listed_site_that_is_never_allowed(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'never'})
        page = self.client()
        self.outside(page, {'type': 'blocked', 'host': 'bad.tax.example.net'})
        self.assertEqual(self.called('ask'), [{'host': 'bad.tax.example.net', 'client': 'windows', 'reason': ''}])
        self.assertEqual(page.evaluate("WEB.filter(x=>x[0]==='open').length"), 0)
        self.assertEqual(self.notice(page), 'This site is not allowed.')

    def test_uploads_and_downloads(self):
        self.answers('web_sites_api.sites', {'sites': [SITE, dict(SITE, id='shop', download=False, hosts=['shop.example.net'])]})
        self.answers('web_sites_api.record', {'ok': True})
        page = self.client()
        self.outside(page, {'type': 'upload-off', 'site': 'tax'})
        self.assertEqual(page.inner_text('#ph-say-text'), 'You cannot upload files to this site. Ask your administrator if your work needs it.')
        page.click('#ph-say button')
        self.outside(page, {'type': 'uploaded', 'site': 'tax', 'name': 'a.pdf', 'size': 7})
        self.assertEqual(self.called('record')[-1], {'site': 'tax', 'direction': 'up', 'name': 'a.pdf', 'size': 7})
        self.assertEqual(self.notice(page), '', 'nobody is told that the site received it')
        page.evaluate("OUTSIDE({type:'download',site:'tax',name:'Plan.pdf',blob:new Blob(['1234'])})")
        self.run_on(page, 3000)
        self.assertEqual(self.notice(page), 'Saved to Drive → Downloads: Plan.pdf')
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        self.assertEqual(drive.evaluate('GAVE'), [['Plan.pdf', 4]])
        self.assertEqual(self.called('record')[-1]['sha256'], '03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4')
        self.run_on(page, 7000)
        self.assertEqual(self.notice(page), '', 'goes by itself')
        page.evaluate("OUTSIDE({type:'download',site:'shop',name:'No.pdf',blob:new Blob(['1'])})")
        self.run_on(page, 3000)
        self.assertEqual(page.inner_text('#ph-say-text'), 'You cannot download files from this site. Ask your administrator if your work needs it.')
        self.assertEqual(len(drive.evaluate('GAVE')), 1, 'a file from a site whose tick is off is not kept')

    def test_downloads_of_our_own_applications(self):
        page = self.client()
        down = lambda d: page.evaluate('d=>ON.download(Object.assign(d,d.text?{blob:new Blob([d.text])}:{}))', d)
        down({'name': 'In Drive.pdf', 'from': 'https://drive.example.com/dav/spaces/a/In%20Drive.pdf', 'text': 'x'})
        self.run_on(page, 2000)
        self.assertEqual(self.notice(page), 'This file is already in Drive.')
        self.run_on(page, 6000)
        self.assertEqual(self.notice(page), '')
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        drive.evaluate("DRIVE_SAYS={ok:false,reason:'infected'}")
        down({'name': 'Bad.pdf', 'from': 'https://mail.example.com/download/1', 'text': 'bad'})
        self.run_on(page, 2000)
        self.assertEqual(self.notice(page), 'This file had a virus and was not saved.')
        self.assertEqual(self.buttons(page), ['×'], 'until closed')
        self.run_on(page, 9000)
        self.assertEqual(self.notice(page), 'This file had a virus and was not saved.')
        page.click('#ph-notice-acts button')
        self.assertEqual(self.notice(page), '')
        down({'name': 'x.exe', 'blocked': True})
        self.assertEqual(self.notice(page), 'This file was blocked. This kind of file is not allowed.')
        self.assertEqual(self.buttons(page), ['Close'])
        self.assertEqual(len(drive.evaluate('GAVE')), 1)

    def test_a_download_drive_does_not_take_is_asked_about_at_the_sign_out(self):
        page = self.client()
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        drive.evaluate("DRIVE_SAYS={ok:false,reason:'save-500'}")
        page.evaluate("ON.download({name:'Pay.pdf',from:'https://erp.example.com/x',blob:new Blob(['1'])})")
        self.run_on(page, 7000)
        self.assertEqual(self.said(page, 'unsaved')[-1], [['Drive']], 'the program asks on Quit')
        page.click('#ph-user')
        page.click('#ph-signout')
        self.run_on(page, 17000)
        self.assertTrue(page.locator('#ph-web-leave').is_visible())
        self.assertIn('Pay.pdf', page.inner_text('#ph-web-leave-files'))
        self.assertEqual(self.out, [])

    def test_a_link_for_no_application_and_one_that_waits(self):
        page = self.client()
        page.evaluate("ON['open-link']({site:'https://other.example.com',path:'/x'})")
        self.assertEqual(page.inner_text('#ph-say-text'), 'You do not have the app for this link. Nothing was opened.')
        page.click('#ph-say button')
        next(f for f in page.frames if 'mail.example' in f.url).evaluate("document.title='dirty'")
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        page.evaluate("ON['open-link']({site:'https://mail.example.com',path:'/mail/folder/sent'})")
        self.run_on(page, 1000)
        self.assertEqual(page.inner_text('#ph-say-text'), 'This link opens when your work in Mail is saved.')
        self.assertIsNone(page.get_attribute('#ph-say-text', 'data-sign'), 'nothing went wrong')
        page.click('#ph-say button')
        self.run_on(page, 6000)
        self.assertFalse(page.locator('#ph-say').is_visible(), 'said once')

    def test_an_address_for_no_application(self):
        page = self.base(client=False, query='#open:/desk/x', apps=wc.APPS[1:])
        self.assertEqual(page.inner_text('#ph-say-text'), 'You do not have the app for this link. Nothing was opened.')
        page = self.base(client=False, query='#drive')
        self.assertFalse(page.locator('#ph-say').is_visible())


if __name__ == '__main__':
    unittest.main()
