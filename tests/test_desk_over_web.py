"""The Desk's boxes over an outside website in the Windows client (owner, 28 December 2026: "the change of screen is a bit surprising
and unpolished"), in a real browser. The client is a stand-in: with "over-web" it lays the Desk above the website; without it, or when
it says no, the website goes away meanwhile, as before. Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import SITE, SUPPORT

NEW = SUPPORT + """CAN.push('over-web','put-away');window.OVER=true;
EXTRA.web.over=on=>{WEB.push(['over',on,document.body.classList.contains('ph-over')]);return on&&OVER===null?new Promise(()=>{}):Promise.resolve(OVER||!on?{ok:true}:{ok:false,code:'not_now'});};
EXTRA.web.tab=id=>{WEB.push(['tab',id]);};EXTRA.escaped=u=>{SAID.push(['escaped',u]);};"""
SEEN = ("()=>['ph-top','ph-switcher','ph-tabswitch','ph-commands','ph-user-menu','ph-homeview','ph-frames','ph-name'].filter(id=>{const e=document.getElementById(id);"
        "return e&&e.getClientRects().length&&getComputedStyle(e).visibility==='visible';})")


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class OverTheWebsite(shared.Browser):
    def outside(self, first=NEW):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.base(first=first, name={'name': 'Asha Rao', 'strength': 1, 'now': 1798000000})
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=erpnext]').click()")
        page.evaluate("OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.run_on(page, 2000)
        self.tabs(page, 'b')
        self.assertTrue(page.evaluate("document.getElementById('ph-web').hasAttribute('aria-current')"))
        page.evaluate('WEB.length=0')
        return page

    def tabs(self, page, current):
        page.evaluate("c=>OUTSIDE({type:'tabs',tabs:['a','b','c'].map(id=>({site:'tax',id,title:'<b>'+id,current:id===c,active:id===c}))})", current)
        page.wait_for_timeout(20)

    def web(self, page):
        page.wait_for_timeout(30)
        return [w for w in page.evaluate('WEB.splice(0)') if w[0] != 'sites']

    def test_the_command_box_and_the_popups_without_a_flip(self):
        page = self.outside()
        page.evaluate("ON.key('commands')")
        self.assertEqual(self.web(page), [['over', True, True]], 'the class is on before the client is asked; the website is not hidden')
        self.assertEqual(page.evaluate(SEEN), ['ph-top', 'ph-commands'])
        self.assertEqual(page.evaluate('[document.body,document.documentElement].map(e=>getComputedStyle(e).backgroundColor)'), ['rgba(0, 0, 0, 0)'] * 2)
        page.keyboard.press('Escape')
        self.assertEqual(self.web(page), [['over', False, True]])
        self.assertFalse(page.evaluate("document.body.classList.contains('ph-over')"))
        for word, box in (('app-next', 'ph-switcher'), ('tab-next', 'ph-tabswitch')):
            page.clock.run_for(1000)
            page.evaluate('w=>ON.key(w)', word)
            self.run_on(page, 300)
            self.assertEqual(self.web(page), [['over', True, True]])
            self.assertEqual(page.evaluate(SEEN), ['ph-top', box])
            page.evaluate("ON.key('cancel');ON.key('ctrl-up')")
            self.assertEqual(self.web(page), [['over', False, True]])

    def test_a_quick_swap_only_hides_the_website_and_back(self):
        page = self.outside()
        page.evaluate("ON.key('app-next');ON.key('ctrl-up')")
        self.assertEqual((self.web(page), page.evaluate('location.hash')), ([['hide']], '#erpnext'))
        page.clock.run_for(1000)
        page.evaluate("ON.key('app-next');ON.key('ctrl-up')")
        page.wait_for_timeout(30)
        self.assertTrue(page.evaluate("document.getElementById('ph-web').hasAttribute('aria-current')"))

    def test_another_application_from_the_popup(self):
        page = self.outside()
        page.evaluate("ON.key('app-next')")
        self.run_on(page, 300)
        self.assertIn('Browser', page.locator('#ph-switcher button').all_inner_texts())
        page.evaluate("ON.key('enter');ON.key('ctrl-up')")
        self.assertEqual(self.web(page), [['over', True, True], ['hide'], ['over', False, True]], 'hidden first, so that it does not flash')
        self.assertEqual(page.evaluate('location.hash'), '#erpnext')

    def test_the_browsers_tabs(self):
        page = self.outside()
        page.evaluate("ON.key('tab-next');ON.key('ctrl-up')")
        self.assertEqual(self.web(page), [['tab', 'a']])
        self.tabs(page, 'a')
        page.clock.run_for(1000)
        page.evaluate("ON.key('tab-next')")
        self.run_on(page, 300)
        self.assertEqual(page.locator('#ph-tabswitch button').all_inner_texts(), ['<b>a', '<b>b', '<b>c'], 'the last used first, as text')
        page.evaluate("ON.key('down');ON.key('ctrl-up')")
        self.assertEqual([w for w in self.web(page) if w[0] == 'tab'], [['tab', 'c']])

    def test_a_client_that_says_no_or_nothing_hides_the_website_as_before(self):
        for answer in ('false', 'null'):
            page = self.outside()
            page.evaluate('OVER=' + answer)
            page.evaluate("ON.key('commands')")
            self.run_on(page, 2000)
            self.assertEqual(self.web(page)[-1], ['hide'], answer)
            self.assertFalse(page.evaluate("document.body.classList.contains('ph-over')"))
            self.assertTrue(page.locator('#ph-commands').is_visible())
            page.keyboard.press('Escape')
            self.run_on(page, 300)
            self.assertTrue(page.evaluate("document.getElementById('ph-web').hasAttribute('aria-current')"), 'and it is back')
            page.close()

    def test_the_client_in_use_hides_the_website(self):
        page = self.outside(SUPPORT)
        page.evaluate("ON.key('commands')")
        self.assertEqual(self.web(page), [['hide']])
        page.keyboard.press('Escape')
        self.run_on(page, 1000)
        page.evaluate("ON.key('app-next')")
        self.assertEqual(self.web(page), [['hide']])
        self.run_on(page, 300)
        self.assertTrue(page.locator('#ph-switcher').is_visible())

    def test_the_client_ends_it(self):
        page = self.outside()
        for open_, box in (("ON.key('commands')", '#ph-commands'), ("ON.key('app-next')", '#ph-switcher'), ("document.getElementById('ph-user').click()", '#ph-user-menu')):
            page.clock.run_for(1000)
            page.evaluate(open_)
            self.run_on(page, 300)
            self.assertTrue(page.locator(box).is_visible(), box)
            page.evaluate("OUTSIDE({type:'over',on:false})")
            self.assertEqual((page.locator(box).is_visible(), page.evaluate("document.body.classList.contains('ph-over')")), (False, False), box)

    def test_a_click_beside_the_popup_closes_it(self):
        page = self.outside()
        page.keyboard.down('Control')
        page.evaluate("ON.key('app-next')")
        self.run_on(page, 300)
        page.mouse.click(30, 700)
        page.keyboard.up('Control')
        self.assertFalse(page.locator('#ph-switcher').is_visible())
        self.assertEqual(self.web(page), [['over', True, True], ['over', False, True]], 'the website stays')

    def test_another_box_takes_the_website_away(self):
        page = self.outside()
        page.evaluate("document.getElementById('ph-say').showModal()")
        self.assertEqual(self.web(page), [['hide']])

    def test_escape_is_told_once_and_whether_it_was_used(self):
        page = self.outside()
        said = lambda: (self.run_on(page, 50), page.evaluate("SAID.filter(s=>s[0]==='escaped').map(s=>s[1])"))[1]
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False])
        page.click('#ph-user')
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False, True])
        page.evaluate("ON.key('commands')")
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False, True, True])
        page.keyboard.press('Escape')
        self.assertEqual(said(), [False, True, True, False])


if __name__ == '__main__':
    unittest.main()
