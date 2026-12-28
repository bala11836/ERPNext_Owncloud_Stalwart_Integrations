"""The Desk: help for a person, and what the helper never sees (see test_desk_notices.py).
Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import ERP


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_a_request_and_its_messages(self):
        page = self.person()
        self.ask(page, 'Problem with the computer')
        self.assertEqual(self.called('ask'), [{'kind': 'computer'}])
        self.assertEqual((self.notice(page), self.buttons(page)), ('You asked for help. Waiting for someone to answer.', ['Cancel request']))
        self.mine = dict(self.mine, remind=True)
        self.run_on(page, 6000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Nobody has answered yet.', ['Keep waiting', 'Cancel request']))
        self.mine = dict(self.mine, remind=False)
        self.press(page, 'Keep waiting')
        self.run_on(page, 4000)
        self.assertEqual(self.notice(page), 'You asked for help. Waiting for someone to answer.')
        self.assertEqual(self.called('keep_waiting'), [{'id': 'HR-1'}])
        self.press(page, 'Cancel request')
        self.mine = None
        self.run_on(page, 4000)
        self.assertEqual((self.notice(page), self.called('cancel')), ('', [{'id': 'HR-1'}]))

    def test_a_refusal(self):
        page = self.person()
        self.answers('support_help.api.ask', {'ok': False, 'code': 'device_unknown'})
        self.ask(page)
        self.assertEqual(page.inner_text('#ph-say-text'), 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.')

    def test_what_is_covered(self):
        page = self.person(own=ERP)
        whole = [[0, 44, 1280, 756]]
        self.viewed(page)
        covers = lambda: page.evaluate('COVERS')
        self.assertEqual([c['boxes'] for c in covers()], [whole + [[0, 44, 1280, 34]]], 'Home has mail and chat: covered with its row of tabs, without asking')
        self.assertEqual(self.called('may_show'), [])
        page.evaluate("COVERS.length=0;document.querySelector('[data-app-id=erpnext]').click()")
        self.covers(page, 3000, want=[])
        self.assertEqual(self.called('may_show')[-1], {'id': 'HR-1', 'app': 'erpnext', 'route': '/desk/setup/home'})
        self.assertTrue(covers()[0]['all'], 'all first')
        self.assertEqual((covers()[-1]['all'], covers()[-1]['boxes']), (False, []), 'then only what the helper may see')
        self.assertEqual([c['seq'] for c in covers()], sorted(c['seq'] for c in covers()))
        # another page of the same application, through its own router: not painted before the cover
        page.evaluate('COVERS.length=0;OK=false')
        erp = next(f for f in page.frames if '/desk/setup' in f.url)
        erp.evaluate("history.pushState(null,'','/desk/salary-slip/1')")
        self.assertTrue(page.evaluate("document.documentElement.classList.contains('ph-view-hold')&&getComputedStyle(document.getElementById('ph-frames')).opacity==='0'"))
        self.assertTrue(covers()[0]['all'])

    def test_the_tabs_under_the_logo_stay_covered(self):
        page = self.person(own=ERP)
        self.viewed(page)
        whole = [[0, 44, 1280, 756], [0, 44, 1280, 34]]
        self.assertEqual(self.covers(page, want=whole), whole)
        # in the same turn as the click, so before the browser can paint the other tab
        safe = """i=>{document.querySelectorAll('#ph-filetabs [role=tab]')[i].click();return new Promise(r=>queueMicrotask(()=>{const c=COVERS[COVERS.length-1];
r([document.getElementById('ph-homeview').dataset.tab,document.documentElement.classList.contains('ph-view-hold')||c.all||c.boxes.some(b=>b[1]<=44&&b[3]>=756&&b[2]>=1280)]);}));}"""
        for i, tab in ((1, 'approvals'), (2, 'tasks'), (0, 'home'), (2, 'tasks')):
            self.assertEqual(page.evaluate(safe, i), [tab, True])
            self.assertEqual(self.covers(page, want=whole), whole, tab)
        self.assertEqual([c for c in page.evaluate('COVERS') if not c['all'] and c['boxes'] != whole], [], 'never less')
        self.assertEqual(self.called('may_show'), [])

    def test_a_page_the_helper_may_not_see_a_menu_and_a_message(self):
        page = self.person(own=ERP)
        self.viewed(page)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.covers(page, 3000, want=[])
        erp = next(f for f in page.frames if '/desk/setup' in f.url)
        page.evaluate('COVERS.length=0')
        erp.evaluate("visit('/desk/salary-slip/1')")
        self.covers(page, want=self.WHOLE)
        covers = lambda: page.evaluate('COVERS.splice(0)')
        got = covers()
        self.assertEqual((got[0]['all'], got[-1]['boxes']), (True, [[0, 44, 1280, 756]]))
        erp.evaluate("visit('/desk/setup/home')")
        self.covers(page, want=[])
        self.assertEqual(covers()[-1]['boxes'], [])
        page.evaluate("ON.download({name:'x.exe',blocked:true})")      # a message: it could name something
        self.covers(page)
        page.wait_for_timeout(200)
        for _ in range(30):
            if page.evaluate('!COVERS[COVERS.length-1].all&&COVERS[COVERS.length-1].boxes.length===1'):
                break
            self.run_on(page, 1000)
        got = covers()
        self.assertTrue(got[0]['all'])
        box = page.evaluate("(()=>{const r=document.getElementById('ph-notice').getBoundingClientRect();return[Math.floor(r.left),Math.floor(r.top)];})()")
        self.assertEqual([b[:2] for b in got[-1]['boxes']], [box])
        self.press(page, 'Close')
        self.covers(page, want=[])
        covers()
        page.click('#ph-user')          # the person's menu names nobody else
        self.run_on(page, 2000)
        self.assertEqual([c['boxes'] for c in covers() if not c['all']][-1:], [] )
        page.keyboard.press('Escape')
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.covers(page, want=[[0, 44, 1280, 756], [0, 44, 1280, 34]])
        self.assertEqual(covers()[-1]['boxes'], [[0, 44, 1280, 756], [0, 44, 1280, 34]], 'Drive with its tab row, never asked')
        self.assertFalse([b for b in self.called('may_show') if b['app'] != 'erpnext'])

    def test_the_page_before_stays_covered_until_the_new_one_is_drawn(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        erp.evaluate("visit('/desk/salary-slip/1')")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)
        # the address is the allowed one at once; the pay slip stays on the screen until the record has come
        erp.evaluate("DRAW=false;visit('/desk/item/A')")
        asked = len(self.called('may_show'))
        self.assertEqual(self.covers(page, 8000, want=self.WHOLE), self.WHOLE)
        self.assertEqual(len(self.called('may_show')), asked, 'not even asked')
        # Frappe names the new record in the form before the fields are drawn
        erp.evaluate("frappe.router.current_route=['Form','Item','A'];draw();cur_frm.layout.doc={name:'B'}")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)
        erp.evaluate("draw();frappe.request.ajax_count=1")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, 'still loading')
        erp.evaluate("frappe.request.ajax_count=0")
        self.assertEqual(self.covers(page, want=[]), [])
        # another page on the screen under the same address
        self.before_painted(page, erp, "frappe.container.page={label:'Salary Slip',getClientRects:()=>[1]};document.getElementById('body').append('x')")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)
        erp.evaluate("draw()")
        self.assertEqual(self.covers(page, want=[]), [])
        erp.evaluate("window.frappe=undefined")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, 'cannot be read: covered')

    def test_a_page_with_a_part_that_is_not_known_stays_covered(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        for path, seen in (('/desk/item', []), ('/desk/print/Item/A', self.WHOLE), ('/desk/leaderboard', []), ('/received-file', self.WHOLE)):
            erp.evaluate("p=>visit(p)", path)
            self.assertEqual(self.covers(page, want=seen), seen, path)

    def test_what_opens_over_the_erp_page_covers_it(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        for opens, closes in (("document.querySelector('.modal').classList.add('show')", "document.querySelector('.modal').classList.remove('show')"),
                              ("document.getElementById('body').insertAdjacentHTML('beforeend','<div class=awesomplete><ul role=listbox><li>Asha</li></ul></div>')", "document.querySelector('.awesomplete ul').hidden=true"),
                              ("document.getElementById('alerts').innerHTML='<p>Asha was paid</p>'", "document.getElementById('alerts').innerHTML=''"),
                              ("document.body.insertAdjacentHTML('beforeend','<div id=new style=position:fixed;top:9px>a mail</div>')", "document.getElementById('new').remove()"),
                              ("document.body.insertAdjacentHTML('beforeend','<dialog id=d>x</dialog>');document.getElementById('d').showModal()", "document.getElementById('d').close()")):
            self.before_painted(page, erp, opens)
            self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, opens)
            erp.evaluate(closes)
            self.assertEqual(self.covers(page, want=[]), [], closes)
        # closed by a style only, nothing in the page's text changes: seen by looking again
        erp.evaluate("document.head.insertAdjacentHTML('beforeend','<style id=s>.modal{display:block!important}</style>')")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)

    def test_our_own_bar_on_a_narrow_window_names_nothing(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        erp.evaluate("document.body.insertAdjacentHTML('beforeend','<nav class=uf-bottom-bar style=position:fixed;bottom:0>Menu</nav>')")
        self.assertEqual(self.covers(page, want=[]), [])

    def test_a_page_made_bigger_by_two_fingers_is_covered(self):
        page = self.person(own=ERP)
        self.erp_shown(page)
        cdp = page.context.new_cdp_session(page)
        page.evaluate('COVERS.length=0')   # before: the page may cover itself at once, and says it only once
        cdp.send('Emulation.setPageScaleFactor', {'pageScaleFactor': 2})
        for _ in range(50):
            if page.evaluate('visualViewport.scale') == 2:
                break
            page.wait_for_timeout(50)
        self.assertEqual(page.evaluate('visualViewport.scale'), 2)
        page.evaluate("visualViewport.dispatchEvent(new Event('resize'))")
        self.assertIs(self.covers(page), True)
        cdp.send('Emulation.setPageScaleFactor', {'pageScaleFactor': 1})
        page.wait_for_timeout(300)
        self.assertEqual(self.covers(page, want=[]), [])


if __name__ == '__main__':
    unittest.main()
