"""The Desk's fixed place for messages, help inside the Desk with its covering, outside websites in both clients, downloads into
Drive and the archive's notes (P198, P347, P374, P397; owner, 26 December 2026; integrations/desktop-client/CONTRACT.md,
sections 16, 17, 18 and 20). The texts are the agreed ones, word for word.

`InNode` runs the pure parts of the page; `InABrowser` the whole page in a headless Chrome with stand-ins for the ERP, for
Drive's page, for the Windows client, for the thin client's extension and for the picture's program
(tests/test_desk_windows_client.py has the common ones). Nothing leaves this computer. 
This file: the pure parts, the place for messages, and asking for websites. The rest, in files that can run side by side:
`test_desk_notices_web.py`, `_help.py`, `_helper.py`, `_files.py`, `_mail.py`, `_news.py`, `_name.py`; common: `desk_notices_page.py`. Written with AI assistance.
"""
import json
import shutil
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import COVER, PAGE, RELAY_PASS, SITE, THIN_WEB, part

AGAIN = 'Could not send. Nothing was sent. Please try again.'


@unittest.skipUnless(shutil.which('node'), 'needs node')
class InNode(unittest.TestCase):
    def cover(self, steps):
        return wc.node(COVER + '(async()=>{const out=[];' + steps + 'console.log(JSON.stringify(out));})();')

    def test_a_view_starts_covered_and_every_change_covers_first(self):
        out = self.cover("""c.start();out.push(cut());await run(300);out.push(cut());
page='erp /desk/a';list=[];c.changed();out.push(cut());await run(5);out.push(cut());await run(300);out.push(cut());
c.changed();await run(400);out.push(cut());c.changed(true);await run(400);out.push(cut());out.push(seqs.every((x,i)=>x===i+1));""")
        self.assertEqual(out[0], [], 'covered by itself: nothing to say yet')
        self.assertEqual(out[1], ['[[0,0,1,1]]'])
        self.assertEqual(out[2], ['hold'], 'the new page is not painted, at once')
        self.assertEqual(out[3], ['all'], 'and stays so until the client says ok')
        self.assertEqual(out[4], ['free', '[]'], 'the person goes on, the picture opens once it is quiet')
        self.assertEqual(out[5], [], 'nothing changed')
        self.assertEqual(out[6], ['hold', 'all', 'free', '[]'], 'a scroll or a new size covers in any case')
        self.assertTrue(out[7], 'the numbers rise one by one')

    def test_no_answer_ends_the_view_and_never_holds_the_person_longer(self):
        out = self.cover("""c.start();await run(300);cut();slow=-1;page='b';c.changed();await run(1900);out.push(cut(),c.on());await run(200);out.push(cut(),c.on());""")
        self.assertEqual(out, [['hold', 'all'], True, ['failed', 'free'], False], 'the view is closed first')

    def test_when_frappe_has_drawn_the_address(self):
        """Frappe 16's own objects, one kind of page after the other; `path` is the address without the shell in front."""
        out = wc.node(part('P347-MODEL') + r"""
const page=(label,more)=>Object.assign({label,getClientRects:()=>[1],querySelector:()=>null},more);
const F=(at,shown,more)=>({frappe:Object.assign({router:{current_route:at,routes:{item:{doctype:'Item'},'stock-settings':{doctype:'Stock Settings'}},private_workspace:s=>s==='mine'?{name:'Mine-a'}:null},container:{page:shown},workspaces:{home:{name:'Home'}},workspace:{_page:{name:'Home'}}},more&&more.frappe),cur_frm:more&&more.frm});
const t=(path,w)=>{w.frappe.router.path_on_screen=()=>path;return helpDrawn(w,path);};
const frm=(doctype,docname,drawn=docname)=>({doctype,docname,doc:{name:docname},layout:{doc:{name:drawn}}});
const form=(path,at,f)=>t(path,F(at,page(f.doctype,{frm:f}),{frm:f}));
const rep=(q,shown)=>t('/desk/query-report/Stock%20Ledger',F(['query-report','Stock Ledger'],page('query-report',shown),{frappe:{query_report:q}}));
console.log(JSON.stringify([
[form('/desk/item/A%2F1/2',['Form','Item','A/1/2'],frm('Item','A/1/2')),form('/desk/stock-settings',['Form','Stock Settings','Stock Settings'],frm('Stock Settings','Stock Settings'))],
[form('/desk/item/B',['Form','Item','A'],frm('Item','A')),form('/desk/item/B',['Form','Item','B'],frm('Item','A')),form('/desk/item/B',['Form','Item','B'],frm('Item','B','A')),form('/desk/user/B',['Form','User','B'],frm('User','B')),t('/desk/item/B',F(['Form','Item','B'],page('User'),{frm:frm('Item','B')}))],
[t('/desk/item',F(['List','Item','List'],page('List/Item/List'))),t('/desk/item/view/kanban/Mine',F(['List','Item','Kanban','Mine'],page('List/Item/Kanban/Mine'))),t('/desk/item/view/tree',F(['Tree','Item'],page('Tree/Item')))],
[t('/desk/item',F(['List','Item','List'],page('Form/Item'))),t('/desk/item/view/kanban/Pay',F(['List','Item','Kanban','Mine'],page('List/Item/Kanban/Mine')))],
[t('/desk/home',F(['Workspaces','Home'],page('Workspaces'))),t('/desk/private/mine',F(['Workspaces','private','Mine-a'],page('Workspaces'),{frappe:{workspace:{_page:{name:'Mine-a'}}}}))],
[t('/desk/home',F(['Workspaces','Home'],page('Workspaces'),{frappe:{workspace:{_page:{name:'Pay'}}}})),t('/desk/home',F(['Workspaces','Home'],page('Workspaces',{querySelector:()=>({})})))],
[rep({report_name:'Stock Ledger',report_doc:{name:'Stock Ledger'},datatable:{}}),rep({report_name:'Stock Ledger',report_doc:{name:'Stock Ledger'},datatable:null})],
[rep({report_name:'Salary Register',report_doc:{name:'Salary Register'},datatable:{}}),rep({report_name:'Stock Ledger',report_doc:{name:'Salary Register'},datatable:null}),rep({report_name:'Stock Ledger',report_doc:{name:'Stock Ledger'},datatable:null},{querySelector:()=>({})})],
[t('/desk/leaderboard',F(['leaderboard'],page('leaderboard')))],
[t('/desk/print/Item/A',F(['print','Item','A'],page('print'))),t('/desk',F([],page('home'))),t('/insights',F(['insights'],page('insights'))),helpDrawn({},'/desk/home'),t('/desk/leaderboard',F(['leaderboard'],page('leaderboard',{getClientRects:()=>[]})))]]));""")
        for i, kind in enumerate(('form', 'list', 'workspace', 'report', 'page')):
            self.assertEqual((set(out[2 * i]), set(out[2 * i + 1])), ({True}, {False}), (kind, out[2 * i], out[2 * i + 1]))

    def test_a_change_while_the_erp_is_asked_keeps_the_cover(self):
        out = self.cover("""let answer;list=()=>new Promise(r=>answer=r);c.start();await run(300);page='b';c.changed();answer([]);await run(100);out.push(cut());
list=[[1,2,3,4]];await run(300);out.push(cut());list=new Array(33).fill([0,0,1,1]);page='c';c.changed();await run(400);out.push(cut());
list=()=>{throw new Error('x');};page='d';c.changed(true);await run(400);out.push(cut());""")
        self.assertEqual(out[0], [], 'the answer for the page before opens nothing')
        self.assertEqual(out[1], ['[[1,2,3,4]]'])
        self.assertEqual(out[2], ['hold', 'all', 'free'], 'more than 32 boxes: all of it stays covered')
        self.assertEqual(out[3], [], 'and an error too')

    def test_boxes_of_a_moment_ago_are_never_sent_for_what_shows_now(self):
        """A page goes quiet, or something opens, without a word, while the boxes are worked out."""
        out = self.cover("""list=()=>page==='home'?[]:[[0,0,1,1]];onPaint=()=>{page='other';onPaint=()=>{};};c.start();await run(300);out.push(cut());await run(300);out.push(cut());""")
        self.assertEqual(out, [[], ['[[0,0,1,1]]']])

    def test_what_another_program_paints_waits_for_the_cover(self):
        out = self.cover("""let gone='';c.covered().then(()=>gone+='none ');await run(1);c.start();c.covered().then(()=>gone+='start ');await run(300);
c.covered().then(()=>gone+='covered ');await run(5);out.push(gone);await run(10);out.push(gone);slow=-1;c.changed(true);await run(300);c.changed(true);c.covered().then(()=>gone+='ended');await run(3000);out.push(gone,c.on());""")
        self.assertEqual(out, ['none start ', 'none start covered ', 'none start covered ended', False])

    def test_boxes_are_pixels_of_the_picture_rounded_outwards(self):
        out = wc.node(part('P347-MODEL') + """const b=(r,d,x,y)=>helpBox({left:r[0],top:r[1],right:r[2],bottom:r[3]},d,{x,y},1000,600);
console.log(JSON.stringify([b([0,44,1000,600],1,0,0),b([10.2,44.5,20.1,50],1.25,0,0),b([-5,-5,2000,900],1,0,0),b([0,0,10,10],2,100,50),b([5,5,5,9],1,0,0),b([1200,0,1300,10],1,0,0)]));""")
        self.assertEqual(out, [[0, 44, 1000, 556], [12, 55, 14, 8], [0, 0, 1000, 600], [200, 100, 20, 20], None, None])

    def test_only_this_sites_relay(self):
        good = f'/support-relay/{RELAY_PASS}'
        ask = lambda urls, site: wc.node(part('P347-MODEL') + 'console.log(JSON.stringify(%s.map(u=>helpRelay(u,%s))));' % (json.dumps(urls), json.dumps(site)))
        yes = ['wss://erp.example.com' + good, good, 'https://erp.example.com' + good, 'wss://help.example.com' + good, 'wss://help.erp.example.com' + good]
        no = ['ws://erp.example.com' + good, 'wss://evil.example.net' + good, '//evil.example.net' + good, 'wss://evilexample.com' + good, 'wss://example.com' + good,
              'wss://help.example.com:444' + good, good + '?ticket=1', good + '#x', '/support-relay/../x', '/other/ab', '/support-relay/' + 'c' * 32, good + '0',
              'wss://a@erp.example.com' + good, None]
        self.assertEqual(ask(yes + no, 'https://erp.example.com'),
                         ['wss://erp.example.com' + good] * 3 + ['wss://help.example.com' + good, 'wss://help.erp.example.com' + good] + [''] * len(no))
        self.assertEqual(ask(['wss://help.example.com' + good, 'wss://other.com' + good], 'https://example.com'), ['wss://help.example.com' + good, ''])

    def test_the_archives_texts(self):
        out = wc.node(part('P198-ARCHIVE') + """console.log(JSON.stringify([{name:'Plan.pdf',event:'arrived',until:'2027-03-14 10:00:00'},{name:'Plan.pdf',event:'late'},{name:'Plan.pdf',event:'failed'},
{name:'Plan.pdf',event:'arrived',until:'soon'},{event:'late'},{name:'x',event:'new'},null].map(archiveText)));""")
        self.assertEqual(out, ['Plan.pdf is back from the archive. You can open it until 14 March.', 'Plan.pdf is taking longer than 24 hours. Your administrator has been told.',
                               'Plan.pdf could not be brought back. Your administrator has been told.', '', '', '', ''])

    def test_which_downloads_are_in_drive_already(self):
        drive = 'https://drive.example.com'
        urls = [drive + '/dav/spaces/a/b.pdf', drive + '/remote.php/dav/spaces/a/b.pdf', drive + '/dav/public-files/tok/b.pdf', drive + '/archiver?id=1',
                drive + '/dav/meta/a/v/123', 'https://mail.example.com/dav/x', 'blob:https://drive.example.com/1', None]
        out = wc.node(part('P374-MODEL') + 'console.log(JSON.stringify(%s.map(u=>webInDrive(u,%s))));' % (json.dumps(urls), json.dumps(drive)))
        self.assertEqual(out, [True, True, False, False, False, False, False, False])

    def test_the_site_of_a_host_is_the_longest_that_covers_it(self):
        sites = [{'id': 'a', 'name': 'A', 'url': 'https://a.example', 'hosts': ['a.example']}, {'id': 'b', 'name': 'B', 'url': 'https://b.a.example', 'hosts': ['b.a.example']},
                 {'id': 'bad', 'name': 'x', 'url': 'http://c.example', 'hosts': ['c.example']}]
        out = wc.node(part('P374-MODEL') + 'const s=webSiteList(%s);console.log(JSON.stringify(["x.a.example","B.A.example","nota.example","c.example","",null,"a.example/x"].map(h=>webSiteOf(h,s))));' % json.dumps(sites))
        self.assertEqual(out, ['a', 'b', '', '', '', '', ''])



@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_newest_first_the_rest_counted_and_seen_in_the_list(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.answers', {'answers': [{'id': 'r1', 'host': 'one.example.net', 'state': 'refused', 'reason': 'Not for work'},
                                                           {'id': 'r2', 'host': 'tax.example.net', 'state': 'approved', 'reason': ''}]})
        self.answers('web_sites_api.seen', {'ok': True})
        page = self.client()
        self.assertEqual(self.notice(page), 'You can open tax.example.net now.')
        self.assertEqual(self.buttons(page), ['Open'])
        self.assertEqual(page.locator('#ph-notice-more').inner_text(), '+1')
        self.assertEqual(self.called('seen'), [])
        page.click('#ph-notice-open')
        self.assertEqual(page.locator('#ph-notices p').all_inner_texts(),
                         ['You can open tax.example.net now.', 'Your request for one.example.net was refused. Reason: Not for work'])
        self.assertTrue(page.locator('#ph-notices').is_visible())
        page.keyboard.press('Escape')
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), '', 'seen')
        self.assertEqual(sorted(b['id'] for b in self.called('seen')), ['r1', 'r2'])
        self.run_on(page, 61000)
        self.assertEqual(self.notice(page), '', 'and not told again')

    def test_an_approved_site_opens_from_its_message(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.answers', [{'answers': [{'id': 'r2', 'host': 'tax.example.net', 'state': 'approved', 'reason': ''}]}, {'answers': []}])
        page = self.client()
        self.press(page, 'Open')
        self.run_on(page, 1000)
        self.assertIn(['open', 'tax'], page.evaluate('WEB'))
        self.assertEqual(self.notice(page), '')

    def test_a_narrow_screen_and_many_applications(self):
        many = wc.APPS + [{'id': 'app%d' % i, 'name': 'App %d' % i, 'url': '/desk/a%d' % i, 'logo': 'x'} for i in range(30)]
        page = self.base(apps=many)
        self.status['incoming'] = [{'id': 'o1', 'from': {'alias': 'ravi'}, 'files': [{'name': 'a very long name of a plan for the site.pdf', 'size': 2048}]}]
        page.evaluate(wc.InABrowser.HELPER)
        self.run_on(page, 3000)
        page.evaluate("()=>{window.SIZED=0;addEventListener('resize',()=>{SIZED=innerWidth;});}")
        for width in (1920, 1000, 768, 600, 412, 360, 320):
            page.set_viewport_size({'width': width, 'height': 700})
            for _ in range(60):         # the browser's own event, in real time: the page's clock stands still
                if page.evaluate('SIZED') == width:
                    break
                page.wait_for_timeout(50)
            self.run_on(page, 1000)
            box = page.evaluate("""()=>{const r=id=>{const b=document.getElementById(id).getBoundingClientRect();return[b.left,b.right,b.top,b.bottom];};
return{notice:r('ph-notice'),apps:r('ph-apps'),user:r('ph-user'),top:r('ph-top'),home:r('ph-homeview'),tabs:r('ph-filetabs'),text:document.getElementById('ph-notice-text').clientWidth,row:document.documentElement.classList.contains('ph-notice-row'),
accept:[...document.querySelectorAll('#ph-notice-acts button')].every(b=>{const x=b.getBoundingClientRect();return document.elementFromPoint(x.left+x.width/2,x.top+x.height/2)===b;})};}""")
            self.assertTrue(box['accept'], (width, 'its buttons can be pressed'))
            self.assertGreaterEqual(box['text'], 90, width)
            self.assertLessEqual(box['notice'][1], width + 1, width)
            self.assertLessEqual(box['user'][1], width + 1, (width, 'the person stays on the screen'))
            self.assertGreaterEqual(box['apps'][1] - box['apps'][0], 40, (width, 'the applications keep room'))
            self.assertLessEqual(box['notice'][3], box['top'][3], width)
            self.assertAlmostEqual(box['top'][3], box['tabs'][2], delta=1.5, msg='the row of tabs starts below the bar, %d' % width)
            self.assertAlmostEqual(box['tabs'][3], box['home'][2], delta=1.5, msg='and the page below the row, %d' % width)
            if not box['row']:
                self.assertLessEqual(box['notice'][1], box['apps'][0], (width, 'nothing lies over the applications'))
        self.assertTrue(box['row'], 'a line of its own where there is no room')
        self.status['incoming'] = []
        self.run_on(page, 3000)
        self.assertEqual(page.evaluate("document.getElementById('ph-top').offsetHeight"), 44, 'gone: the bar is as before')

    def test_no_message_stands_anywhere_else(self):
        self.assertNotIn('ph-saved', PAGE)
        self.assertNotIn('in your downloads', PAGE)

    def test_asking_for_a_site(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        states = {'': {'ok': False, 'error': 'no_reason'}, 'For the tender': {'ok': True, 'state': 'sent'}}
        self.answers('web_sites_api.ask', lambda b: {'ok': True, 'state': 'never'} if b['host'] == 'mail.example.org' else states[b['reason']])
        page = self.client()
        self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
        box = page.locator('#ph-web-ask')
        self.assertEqual(box.locator('p').inner_text(), 'This site is not on our list. Why do you need it?')
        self.assertEqual(box.locator('button').all_inner_texts(), ['Cancel', 'Ask'])
        self.assertTrue(page.locator('#ph-web-ask-go').is_disabled(), 'not without a reason')
        page.keyboard.type('For the tender')
        page.click('#ph-web-ask-go')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Sent to your administrator.', ['OK']))
        self.assertEqual(self.called('ask')[-1], {'host': 'tender.example.org', 'client': 'windows', 'reason': 'For the tender'})
        self.press(page, 'OK')
        self.run_on(page, 3000)
        for _ in range(3):              # going back in the site: refused again without a click
            self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
            self.run_on(page, 3000)
        self.assertFalse(box.is_visible(), 'the box does not open again and again')
        self.assertEqual((self.notice(page), self.buttons(page)), ('This site is not on our list. Why do you need it?', ['Cancel', 'Ask']))
        self.assertFalse(page.locator('#ph-notice-more').is_visible(), 'one message for one site')
        self.press(page, 'Ask')
        self.assertTrue(box.is_visible())
        page.click('#ph-web-ask-cancel')
        self.run_on(page, 3000)
        self.assertEqual([b for b in self.called('ask') if b['reason']], [{'host': 'tender.example.org', 'client': 'windows', 'reason': 'For the tender'}], 'cancelled: nothing sent')
        self.outside(page, {'type': 'blocked', 'host': 'mail.example.org'})
        self.assertFalse(box.is_visible())
        self.assertEqual(self.notice(page), 'This site is not allowed.')

    def test_the_command_box_is_for_commands_only(self):
        for page in (self.client, lambda: self.base(client=False, query='?thinclient=1', first=THIN_WEB)):
            self.states()
            self.calls.clear()
            page = page()
            for text in ('tax.example.net', 'https://tax.example.net/pay', 'tender.example.org', 'mail.example.org'):
                self.assertEqual(self.typed(page, text), [[], 'No command found.'], text)
                page.keyboard.press('Enter')
            self.assertEqual(self.typed(page, 'sign out'), [['Sign out'], ''])
            self.assertEqual(self.called('ask'), [])

    def answered(self, page, **event):
        page.evaluate("([e])=>{window.SAID=[];EXTRA.web.answered=x=>{SAID.push(x);};if(desktopClient.web)desktopClient.web.answered=EXTRA.web.answered;OUTSIDE(e);}", [dict(type='ask', **event)])
        self.run_on(page, 1000)
        return page.evaluate('SAID')

    def test_the_clients_own_page_asks_through_the_desk(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        for says, state in (({'ok': False, 'error': 'no_reason'}, 'no_reason'), ({'ok': True, 'state': 'sent'}, 'sent'), ({'ok': True, 'state': 'waiting'}, 'waiting'),
                            ({'ok': True, 'state': 'allowed'}, 'allowed'), ({'ok': True, 'state': 'never'}, 'never'), ({'ok': False, 'error': 'too_many'}, 'too_many'),
                            ({'ok': False, 'error': 'not_address'}, 'not_address'), ({'ok': False, 'error': 'failed'}, 'failed')):
            self.answers('web_sites_api.ask', says)
            page = self.client()
            self.calls.clear()
            lists = page.evaluate("WEB.filter(x=>x[0]==='sites').length")
            got = self.answered(page, id='a1', url='https://tender.example.org/x?y=1', from_url='https://tax.example.net/', reason='For the tender')
            self.assertEqual(got, [{'id': 'a1', 'state': state}])
            self.assertEqual(self.called('ask'), [{'url': 'https://tender.example.org/x?y=1', 'from_url': 'https://tax.example.net/', 'client': 'windows', 'reason': 'For the tender'}])
            self.assertEqual((page.locator('#ph-web-ask').is_visible(), self.notice(page)), (False, ''), 'the words stand in the tab')
            if state == 'allowed':
                self.assertGreater(page.evaluate("WEB.filter(x=>x[0]==='sites').length"), lists, 'the new list comes first')

    def lose_the_answer(self, page, state):
        """The answer to the ask itself is lost on its way; the ERP says `state` to the call without a reason (None: that one is
        lost too)."""
        def ask(route):
            body = json.loads(route.request.post_data)
            self.calls.append(('ask', body))
            if not body['reason'] and isinstance(state, list):
                route.fulfill(status=200, content_type='application/json', body=json.dumps({'message': state.pop(0)}))
            elif body['reason'] or state is None:
                route.abort()
            else:
                route.fulfill(status=200, content_type='application/json', body=json.dumps({'message': state}))
        page.route('**/*web_sites_api.ask', ask)

    def test_the_words_of_a_search_do_not_pass_through_the_desk(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'sent'})
        page = self.client()
        for url, kept in (('https://html.duckduckgo.com/html/?q=marker7', 'https://html.duckduckgo.com/'), ('HTTPS://DuckDuckGo.com./marker7', 'https://duckduckgo.com/'),
                          ('https://notduckduckgo.com/?q=x', 'https://notduckduckgo.com/?q=x')):
            self.calls.clear()
            self.answered(page, id='a1', url=url, from_url=url, reason='For the tender')
            self.assertEqual([(b['url'], b['from_url']) for b in self.called('ask')], [(kept, kept)])

    def test_nothing_was_sent_is_said_only_when_that_is_certain(self):
        """Agreed for both clients (27 December 2026): "Please try again" stands only where the ERP kept nothing."""
        waiting, nothing = {'ok': True, 'state': 'waiting'}, {'ok': False, 'error': 'no_reason'}
        for state, tab, words in ((waiting, ['waiting'], 'Sent to your administrator.'), (nothing, ['failed'], AGAIN),
                                  ([nothing, waiting], ['waiting'], 'Sent to your administrator.'), ([nothing, {'ok': False, 'error': 'failed'}], [], ''),
                                  ({'ok': False, 'error': 'failed'}, [], ''), (None, [], '')):
            with self.subTest(state=state):
                self.answers('web_sites_api.sites', {'sites': [SITE]})
                page = self.client()
                says = lambda: list(state) if isinstance(state, list) else state
                self.lose_the_answer(page, says())
                got = self.answered(page, id='a1', url='https://tender.example.org/x', reason='For the tender')
                if state == nothing or isinstance(state, list):
                    self.assertEqual(got, [], 'the ask may still be on its way: not said at once')
                self.run_on(page, 3000)
                self.assertEqual([g['state'] for g in page.evaluate('SAID')], tab, 'not known: the tab gets no answer, and puts its question again')
                page.unroute('**/*web_sites_api.ask')
                self.ask_in_the_box(page, lambda: self.lose_the_answer(page, says()))
                self.run_on(page, 3000)
                self.assertEqual(self.notice(page), words)
                box = page.locator('#ph-web-ask')
                self.assertEqual(box.is_visible(), not words, 'not known: the question stands there again, without a sentence')
                if not words:
                    self.assertEqual((page.input_value('#ph-web-ask-why'), page.locator('#ph-web-ask-go').is_disabled()), ('For the tender', False))
                    page.unroute('**/*web_sites_api.ask')
                    self.answers('web_sites_api.ask', waiting)
                    page.click('#ph-web-ask-go')
                    self.run_on(page, 1000)
                    self.assertEqual((self.called('ask')[-1]['host'], self.notice(page), box.is_visible()), ('tender.example.org', 'Sent to your administrator.', False))

    def test_an_ask_the_erp_dropped_or_without_a_connection(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        page = self.client()
        self.ask_in_the_box(page, lambda: self.answers('web_sites_api.ask', {'ok': False, 'error': 'failed'}))
        self.assertEqual(self.notice(page), AGAIN)
        page = self.client()
        self.ask_in_the_box(page, lambda: page.context.set_offline(True))
        self.assertEqual(self.notice(page), AGAIN)
        self.calls.clear()
        self.assertEqual(self.answered(page, id='a1', url='https://tender.example.org/x', reason='For the tender'), [{'id': 'a1', 'state': 'failed'}])
        self.assertEqual(self.called('ask'), [], 'it never left this computer')
        page.context.set_offline(False)

    def test_an_earlier_try_that_ended_unknown_is_remembered(self):
        """It may have been sent: without a connection, or when the ERP says `failed` to the next try, the question comes back."""
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        page = self.client()
        box = page.locator('#ph-web-ask')
        self.ask_in_the_box(page, lambda: self.lose_the_answer(page, None))
        self.assertTrue(box.is_visible())
        page.unroute('**/*web_sites_api.ask')
        page.context.set_offline(True)
        for _ in range(2):
            page.click('#ph-web-ask-go')
            self.run_on(page, 1000)
            self.assertEqual((self.notice(page), box.is_visible(), page.input_value('#ph-web-ask-why')), ('', True, 'For the tender'))
        self.assertEqual(self.answered(page, id='a1', url='https://Tender.example.org/x', reason='For the tender'), [], 'the same site asked from a tab')
        self.assertEqual(self.answered(page, id='a2', url='https://other.example.org/x', reason='For the tender'), [{'id': 'a2', 'state': 'failed'}])
        page.click('#ph-web-ask-cancel')
        self.run_on(page, 2000)
        self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
        self.assertNotIn('Nothing was sent', self.notice(page), 'asked for again: the question, not a sentence that may be untrue')
        page.context.set_offline(False)
        self.answers('web_sites_api.ask', {'ok': False, 'error': 'failed'})
        self.assertEqual(self.answered(page, id='a3', url='https://tender.example.org/x', reason='For the tender'), [], 'this try kept nothing; the first may have')
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'waiting'})
        self.assertEqual([g['state'] for g in self.answered(page, id='a4', url='https://tender.example.org/x', reason='For the tender')][-1:], ['waiting'])
        page.context.set_offline(True)
        self.assertEqual(self.answered(page, id='a5', url='https://tender.example.org/x', reason='For the tender')[-1:], [{'id': 'a5', 'state': 'failed'}], 'known by now')
        page.context.set_offline(False)

    def ask_in_the_box(self, page, before_sending):
        self.answers('web_sites_api.ask', {'ok': False, 'error': 'no_reason'})
        self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
        page.fill('#ph-web-ask-why', 'For the tender')
        before_sending()
        page.click('#ph-web-ask-go')
        self.run_on(page, 1000)

    def test_the_clients_own_page_asks_for_the_state_only_and_never_without_a_number(self):
        self.states()
        page = self.client()
        self.assertEqual(self.answered(page, url='https://tender.example.org/'), [])
        self.assertEqual(self.called('ask'), [])
        self.answers('web_sites_api.ask', {'ok': False, 'error': 'no_reason'})
        self.assertEqual(self.answered(page, id=7, url='https://tender.example.org/', from_url=None), [{'id': 7, 'state': 'no_reason'}])
        self.assertEqual(self.called('ask'), [{'url': 'https://tender.example.org/', 'from_url': '', 'client': 'windows', 'reason': ''}])


if __name__ == '__main__':
    unittest.main()
