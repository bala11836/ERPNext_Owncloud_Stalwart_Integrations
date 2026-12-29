"""The page under the logo with its tabs Home, Approvals and Tasks, the number on the logo, and Websites as a tab of Admin
(owner, 28 December 2026: "websites will into admin as a tab", "approvals & tasks will go under cockpit (logo) as tabs").

The whole Desk page in a browser without a window; nothing leaves this computer. Written with AI assistance.
"""
import unittest

from tests import test_desk_windows_client as wc
from tests.desk_keys_page import ADMIN, ROOT, Browser

WEBSITES = {'id': 'thin-client-web-sites', 'name': 'Websites', 'url': '/thin-client-web-sites'}
APPS = wc.APPS + [dict(ADMIN, tabs=ADMIN['tabs'] + [WEBSITES])]
CSS = (ROOT / 'erpnext_drive_integrations/public/team_tasks/inbox.css').read_text(encoding='utf-8')
PARTS = "[...document.querySelectorAll('#ph-homeview .ph-ib-section,#ph-homeview .ph-ib-cards')].filter(x=>x.offsetParent).map(x=>x.dataset.part||'cards')"
LOGO = "(()=>{const b=document.querySelector('#ph-home>b');return[b.hidden?'':b.textContent,b.classList.contains('ph-quiet'),document.getElementById('ph-home').title]})()"
ALERTS = '<!doctype html><title>a</title><a id="there" href="/thin-client-web-sites#ws-sites">x</a><p id="ws-sites">y</p>'


@unittest.skipUnless(wc.sync_playwright and wc.CHROME, 'needs Playwright for Python and Chrome')
class HomeTabs(Browser):
    def open(self, **over):
        over.setdefault('apps', APPS)
        page = self.desk(**over)
        page.add_style_tag(content=CSS)
        return page

    def tabs(self, page):
        return page.evaluate("[...document.querySelectorAll('#ph-filetabs [role=tab]')].map(t=>[t.firstChild.data,t.querySelector('b')?.textContent||'',t.getAttribute('aria-selected')==='true'])")

    def choose(self, page, name):
        page.locator('#ph-filetabs [role=tab]').filter(has_text=name).click()
        self.settle(page)

    def test_the_tabs_show_their_part_of_one_page(self):
        for over in ({}, {'client': False}):       # the Windows client; a browser (the thin client: below)
            page = self.open(**over)
            self.assertEqual(page.locator('#ph-status button').evaluate_all('x=>x.map(b=>b.dataset.status)'), ['mail', 'chat'])
            self.assertEqual(self.tabs(page), [['Home', '', True], ['Approvals', '2', False], ['Tasks', '1', False]])
            self.assertEqual(page.evaluate(PARTS), ['dashboards', 'cards', 'decide', 'work', 'inform'])
            row, view = page.locator('#ph-filetabs').bounding_box(), page.locator('#ph-homeview').bounding_box()
            self.assertEqual(view['y'], row['y'] + row['height'], 'the row covers nothing of the page')
            self.choose(page, 'Approvals')
            self.assertEqual(page.evaluate(PARTS), ['decide'])
            self.choose(page, 'Tasks')
            self.assertEqual(page.evaluate(PARTS), ['work'])
            page.evaluate("document.querySelector('[data-status=mail]').click()")
            self.settle(page)
            self.assertFalse(page.is_visible('#ph-filetabs'), 'Mail has no tabs')
            page.click('#ph-home')
            self.settle(page)
            self.assertEqual([t[0] for t in self.tabs(page) if t[2]], ['Tasks'], 'as it was left, like every row of tabs')

    def test_the_thin_client_and_a_narrow_window_have_the_same(self):
        page = self.thin(apps=APPS)
        page.add_style_tag(content=CSS)
        self.assertEqual([t[0] for t in self.tabs(page)], ['Home', 'Approvals', 'Tasks'])
        page.set_viewport_size({'width': 360, 'height': 700})
        self.choose(page, 'Approvals')
        self.assertEqual(page.evaluate(PARTS), ['decide'])
        self.assertFalse(page.evaluate("document.documentElement.scrollWidth>innerWidth"))

    def test_the_logo_and_the_key_for_home(self):
        for page in (self.open(), self.thin(apps=APPS)):
            shown = lambda: [t[0] for t in self.tabs(page) if t[2]]
            title = page.get_attribute('#ph-home', 'title')
            self.choose(page, 'Tasks')
            page.evaluate("document.querySelector('[data-app-id=drive]').click()")
            page.click('#ph-home')
            self.assertEqual(shown(), ['Tasks'], 'the tab that was left')
            page.click('#ph-home')
            self.assertEqual(shown(), ['Home'], 'clicked again')
            page.click('#ph-home')
            self.assertEqual((shown(), page.get_attribute('#ph-home', 'title')), (['Home'], title))
            for app in ('', "document.querySelector('[data-app-id=drive]').click()"):
                self.choose(page, 'Approvals')
                page.evaluate(app)
                page.evaluate("document.getElementById('ph-home').focus()")
                page.keyboard.press('Alt+Backquote')
                self.assertEqual((shown(), page.evaluate("document.body.classList.contains('ph-active')")), (['Home'], False))
                self.run_on(page, 1000)

    def test_ctrl_tab_moves_between_them_the_last_used_first(self):
        page = self.open()
        tell = lambda *names: [page.evaluate('n=>ON.key(n)', n) for n in names]
        shown = lambda: [t[0] for t in self.tabs(page) if t[2]]
        self.choose(page, 'Tasks')
        tell('tab-next', 'ctrl-up')
        self.assertEqual((shown(), page.evaluate(PARTS)[0]), (['Home'], 'dashboards'), 'quick: the last two change places')
        page.clock.run_for(1000)
        tell('tab-next')
        self.run_on(page, 300)
        self.assertEqual(page.locator('#ph-tabswitch button span').all_inner_texts(), ['Home', 'Tasks', 'Approvals'])
        tell('down', 'enter', 'ctrl-up')
        self.assertEqual((shown(), page.evaluate(PARTS)), (['Approvals'], ['decide']))
        self.assertEqual(page.evaluate('location.hash'), '')

    def test_the_logo_shows_how_many_wait(self):
        page = self.open()
        self.assertEqual(page.evaluate(LOGO), ['7', False, 'Home: 7'], 'two approvals, five tasks, one overdue: red')
        self.assertEqual(page.locator('#ph-filetabs [role=tab]').nth(2).get_attribute('title'), 'Tasks: 1 overdue of 5 open')
        for counts, logo, tasks in (({'approvals': 1, 'tasks': 3, 'overdue': 0}, ['4', True, 'Home: 4'], '3'),
                                    ({'approvals': 90, 'tasks': 20, 'overdue': 0}, ['99+', True, 'Home: 110'], '20'),
                                    ({'approvals': 0, 'tasks': 0, 'overdue': 0}, ['', True, 'Home: 0'], ''),
                                    (None, ['', True, 'Home'], '')):
            self.erp['desk.counts'] = counts
            self.settle(page, 61000)
            self.assertEqual((page.evaluate(LOGO), self.tabs(page)[2][1]), (logo, tasks))

    ERP = ("<!doctype html><title>erp</title><script>const on={};window.jQuery=d=>({on:(n,f)=>{(on[n]=on[n]||[]).push(f);}});"
           "window.decided=()=>(on['form-refresh']||[]).forEach(f=>f({type:'form-refresh'}));</script>")

    def test_the_number_is_read_again_after_a_decision_and_with_the_page_under_the_logo(self):
        page = self.open(own=self.ERP)
        logo = lambda: page.evaluate(LOGO)[0]
        asked = lambda: sum('desk.counts' in a[1] for a in self.asked)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page)
        erp = self.frame(page, '/desk/')
        erp.wait_for_function('document.readyState==="complete"')
        self.erp['desk.counts'] = {'approvals': 1, 'tasks': 5, 'overdue': 1}
        before = asked()
        erp.evaluate('decided();decided();decided()')
        self.settle(page, 6000)
        self.assertEqual((logo(), asked() - before), ('6', 1), 'while the document is still in front, asked once')
        self.erp['desk.counts'] = {'approvals': 0, 'tasks': 5, 'overdue': 1}
        page.click('#ph-home')
        self.settle(page)
        self.assertEqual(logo(), '5')

    def test_a_server_that_hangs_takes_the_number_away(self):
        page = self.open()
        self.assertEqual(page.evaluate(LOGO)[0], '7')
        held = []

        def hang(route):
            page.waiting.discard(route.request)
            held.append(route)
        page.route(lambda url: 'desk.counts' in url, hang)
        page.click('#ph-home')
        self.settle(page, 14000)
        self.assertTrue(held)
        self.assertEqual(page.evaluate(LOGO)[0], '7')
        self.settle(page, 2000)
        self.assertEqual((page.evaluate(LOGO), [t[1] for t in self.tabs(page)]), (['', True, 'Home'], ['', '', '']))
        # the late answer of the call that was given up counts for nothing
        held[0].fulfill(status=200, content_type='application/json', body='{"message":{"approvals":9,"tasks":9,"overdue":9}}')
        self.settle(page)
        self.assertEqual(page.evaluate(LOGO)[0], '')

    def test_a_notice_of_the_windows_client_opens_the_tab(self):
        page = self.open()
        for kind, tab in (('approval', 'Approvals'), ('task', 'Tasks')):
            page.evaluate("document.querySelector('[data-status=mail]').click()")
            page.evaluate("k=>ON.open(k)", kind)
            self.settle(page)
            self.assertEqual((self.at(page), [t[0] for t in self.tabs(page) if t[2]]), ('', [tab]))

    def test_the_command_box_finds_the_tabs(self):
        page = self.open()
        page.keyboard.press('Alt+Space')
        self.opens(page)
        page.fill('#ph-cmd-find', 'approvals')
        page.keyboard.press('Enter')
        self.settle(page)
        self.assertEqual(page.evaluate(PARTS), ['decide'])

    def chosen(self, page):
        return self.at(page), [t[0] for t in self.tabs(page) if t[2]], page.evaluate(
            "[...document.querySelectorAll('iframe')].filter(f=>!f.hidden).map(f=>f.contentWindow.location.pathname+f.contentWindow.location.hash)")

    def test_websites_is_a_tab_of_admin_and_every_old_way_leads_there(self):
        page = self.open(own=ALERTS)
        self.assertEqual(page.locator('#ph-apps [data-app-id=thin-client-web-sites]').count(), 0)
        there = ('#admin', ['Websites'], ['/thin-client-web-sites'])
        page.evaluate("ON['open-link']({path:'/#thin-client-web-sites'})")
        self.settle(page)
        self.assertEqual(self.chosen(page), there)
        # an alert's link, with its place on the page, also when the tab is open already
        self.choose(page, 'Alerts')
        self.frame(page, '/admin-alerts').click('#there')
        self.settle(page)
        self.assertEqual(self.chosen(page), ('#admin', ['Websites'], ['/thin-client-web-sites#ws-sites']))
        self.choose(page, 'Alerts')
        self.assertEqual(self.chosen(page)[2], ['/admin-alerts'], 'Alerts stays Alerts')
        page = self.open(own=ALERTS)
        self.choose_admin(page)
        self.choose(page, 'Alerts')
        self.frame(page, '/admin-alerts').click('#there')
        self.settle(page)
        self.assertEqual(self.chosen(page)[2], ['/thin-client-web-sites#ws-sites'], 'not open before')
        # a kept address, when the Desk starts
        for address in ('#thin-client-web-sites', '#admin:/thin-client-web-sites'):
            page = self.open(own=ALERTS, query=address)
            self.assertEqual(self.chosen(page), there, address)

    def choose_admin(self, page):
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)

    def test_who_has_no_such_tab_gets_nothing_by_the_old_address(self):
        page = self.open(apps=wc.APPS + [ADMIN], own=ALERTS, query='#thin-client-web-sites')
        self.assertEqual((page.evaluate("document.body.classList.contains('ph-active')"), page.evaluate("document.querySelectorAll('iframe[src*=web-sites]').length")), (False, 0))


if __name__ == '__main__':
    unittest.main()
