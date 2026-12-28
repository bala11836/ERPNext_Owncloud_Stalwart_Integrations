"""The Desk: numbered problems, the name on the screen, a browser without a client (see test_desk_notices.py).
Written with AI assistance.
"""
import json
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import SCRIPT, SUPPORT, part


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_nobody_can_help_and_asked_too_often(self):
        for code, text in (('nobody', 'There is nobody here who can help you. Please call a colleague.'),
                           ('too_many', 'You have asked for help many times. Please call a colleague, or try again in an hour.'), ('bad_request', 'Could not send. Nothing was sent.')):
            self.answers('support_help.api.mine', {'ok': True, 'request': None})
            self.answers('support_help.api.ask', {'ok': False, 'code': code})
            page = self.client()
            self.ask(page)
            self.assertEqual(page.inner_text('#ph-say-text'), text)

    def test_a_file_that_is_in_drive_already(self):
        page = self.client()
        page.evaluate("ON.download({name:'Plan.pdf',from:'https://drive.example.com/remote.php/dav/files/a/Plan.pdf',blob:new Blob(['x'])})")
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), 'This file is already in Drive.')
        self.run_on(page, 7000)
        self.assertEqual(self.notice(page), '')

    def test_the_archive_says_why_it_did_not_take_a_question(self):
        self.answers('file_archive.api.state', {'ok': True, 'files': {'f1': {'state': 'archived'}}})
        for says, text in (({'ok': False, 'code': 'too_many'}, 'You have asked for many files today. Try again tomorrow, or talk to your administrator.'),
                           ({'ok': False, 'code': 'not_reached'}, 'The archive cannot be reached now. Try again later.'), (None, 'The archive cannot be reached now. Try again later.'),
                           ({'ok': False, 'code': 'not_found'}, 'Could not send. Nothing was sent.'), ({'ok': False, 'code': 'not_available'}, 'Could not send. Nothing was sent.')):
            self.answers('file_archive.api.ask', says)
            page = self.client()
            page.evaluate("document.querySelector('[data-app-id=drive]').click()")
            self.run_on(page, 1000)
            next(f for f in page.frames if 'drive.example' in f.url).evaluate("""addEventListener('message',e=>{if(e.data&&e.data.type==='web-files')parent.postMessage({source:'cloud-session',type:'web-files',id:e.data.id,ok:true,
items:[{id:'f1',name:'Plan.pdf',folder:false,size:2048,space:'s',path:'Plan.pdf'}]},'https://erp.example.com');})""")
            page.evaluate("document.getElementById('ph-web-add').click()")
            self.run_on(page, 2000)
            page.click('#ph-web-pick-list >> text=Ask for it')
            self.run_on(page, 1000)
            self.assertEqual(page.inner_text('#ph-say-text'), text)

    def test_a_refused_helper_gets_a_number_when_it_is_our_fault(self):
        self.assertEqual(wc.node(SCRIPT[SCRIPT.index('const problemText='):].split('\n')[0] + 'console.log(JSON.stringify(["HELP-4","<b>4","help-4","H-4","HELP-","HELP-1234567890","HELP-4 x",4,null].map(problem=>problemText({problem}))));'),
                         [self.PROBLEM % 'HELP-4'] + [''] * 8)
        for problem, text in (('HELP-4', self.PROBLEM % 'HELP-4'), (None, 'Priya is seeking help with their work.')):
            page = self.helper()
            self.answers('support_help.api.take', dict({'ok': False, 'code': 'not_allowed'}, **({'problem': problem} if problem else {})))
            self.calls.clear()
            self.press(page, 'Help')
            self.run_on(page, 4000)
            self.assertEqual((self.notice(page), len(self.called('take'))), (text, 1), problem)
            if problem:
                self.assertEqual(self.buttons(page), ['OK'])
                self.run_on(page, 60000)
                self.assertEqual(self.notice(page), text, 'until seen')

    def test_a_file_that_could_not_be_saved_three_times_is_a_numbered_problem(self):
        page = self.not_saved('not-found', {'ok': True, 'problem': 'DRIVE-12'})
        self.assertEqual((self.notice(page), self.buttons(page)), (self.PROBLEM % 'DRIVE-12', ['OK']))
        self.assertEqual(self.called('report'), [{'kind': 'drive_not_saved', 'code': 'not-found'}], 'once, and never the name')
        self.assertTrue(page.evaluate('desktopClient&&true'))
        page.click('#ph-notice-acts button')
        next(f for f in page.frames if 'drive.example' in f.url).evaluate('delete window.DRIVE_SAYS')
        for _ in range(20):
            self.run_on(page, 4000)
            if self.notice(page):
                break
        self.assertEqual(self.notice(page), 'Saved to Drive → Downloads: Secret plan.pdf', 'the Desk went on trying')

    def test_without_a_number_the_text_stays_as_it_was(self):
        old = 'Could not save "Secret plan.pdf" to Drive yet (%s). The Desk keeps trying, and asks you before you sign out.'
        for says in ({'ok': False, 'code': 'too_many'}, {'ok': True, 'problem': 'DRIVE 12'}, None):
            self.assertEqual(self.notice(self.not_saved('not-found', says)), old % 'it is no longer there')
        for reason, words in (('too-large', 'it is too large'), ('signed-out', 'Drive is still signing in')):
            self.assertEqual(self.notice(self.not_saved(reason, {'ok': True, 'problem': 'DRIVE-12'})), old % words)
            self.assertEqual(self.called('report'), [], 'the person can do something about it')

    def test_without_the_erps_answer_mail_gets_null(self):
        page = self.base(client=False)
        mail = next(f for f in page.frames if 'mail.example' in f.url)
        mail.evaluate("window.GOT=[];addEventListener('message',e=>{if(e.data&&e.data.type==='file-request')GOT.push(e.data.state);});parent.postMessage({source:'cloud-session',type:'file-request',id:'1',call:'state',message_id:'<a@x>'},'https://erp.example.com')")
        self.run_on(page, 1000)
        self.assertEqual(mail.evaluate('GOT'), [None])

    def test_an_uploaded_file_back_from_the_archive(self):
        self.answers('file_archive.api.news', [{'ok': True, 'news': [{'id': 'm2', 'kind': 'links', 'file': 'KMF-1', 'name': 'Plan.pdf', 'event': 'late', 'until': None}]},
                                               {'ok': True, 'news': [{'id': 'm2', 'kind': 'links', 'file': 'KMF-1', 'name': 'Plan.pdf', 'event': 'arrived', 'until': '2027-03-14 00:00:00'}]}])
        self.answers('file_archive.api.seen', {'ok': True})
        page = self.base(client=False)
        self.run_on(page, 6000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Plan.pdf is taking longer than 24 hours. Your administrator has been told.', ['OK']))
        self.press(page, 'OK')
        page.clock.fast_forward(300000)
        self.run_on(page, 2000)
        self.assertEqual(self.notice(page), 'Plan.pdf is back from the archive. You can open it until 14 March.', 'late first, then here: both are told')

    def test_without_the_setting_no_name_is_drawn(self):
        self.assertEqual(self.base(client=False).locator('#ph-name').count(), 0)

    def test_the_name_lies_over_everything_and_takes_nothing(self):
        for client in (False, True):
            page = self.base(client=client, name=self.NAME)
            self.shown_name(page)
            about = page.evaluate("(()=>{const e=document.getElementById('ph-name'),s=getComputedStyle(e),r=e.getBoundingClientRect();return{open:e.matches(':popover-open'),events:s.pointerEvents,hidden:e.getAttribute('aria-hidden'),text:e.textContent,inert:e.inert,size:[r.left,r.top,r.width,r.height],own:decodeURIComponent(s.backgroundImage)};})();")
            self.assertEqual({k: about[k] for k in ('open', 'events', 'hidden', 'text', 'inert', 'size')},
                             {'open': True, 'events': 'none', 'hidden': 'true', 'text': '', 'inert': True, 'size': [0, 0, 1280, 800]})
            self.assertNotIn('<b>', about['own'], 'a name is never markup')
            page.click('#ph-user')          # it takes no click and no key
            page.evaluate("(()=>{document.getElementById('ph-user-menu').hidden=true;document.getElementById('ph-commands').showModal();document.getElementById('ph-cmd-find').focus();})()")
            page.keyboard.type('leave')
            self.assertEqual(page.input_value('#ph-cmd-find'), 'leave')
            page.keyboard.press('Escape')
            page.emulate_media(media='print')
            self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('ph-name')).display"), 'none', 'never on paper')

    def test_the_name_is_drawn_over_a_box_a_menu_an_application_and_a_whole_screen(self):
        grey = "const s=document.createElement('style');s.textContent='body *{visibility:hidden!important}html,body,dialog,iframe,.TEST{background:#888!important;background-image:none!important}dialog::backdrop{background:#888!important}.TEST{visibility:visible!important}';"
        page = self.base(client=False, name=self.NAME)
        self.shown_name(page)
        page.evaluate("(()=>{" + grey + "document.head.append(s);const d=document.createElement('dialog');d.id='t-box';d.className='TEST';d.style.cssText='width:600px;height:400px;border:0;outline:0';document.body.append(d);const f=document.createElement('iframe');f.id='t-full';f.className='TEST';f.style.cssText='position:fixed;left:0;top:400px;width:600px;height:300px;border:0';f.srcdoc='<body style=\"background:#888;margin:0\">';f.allowFullscreen=true;document.body.append(f);})();")
        page.wait_for_timeout(100)
        self.assertGreater(self.marks(page, {'x': 0, 'y': 400, 'width': 600, 'height': 300}), 300, 'over a frame')
        page.evaluate("document.getElementById('t-box').showModal()")
        page.wait_for_timeout(50)
        self.assertGreater(self.marks(page, {'x': 400, 'y': 250, 'width': 450, 'height': 300}), 300, 'over a box opened later')
        page.evaluate("document.getElementById('t-box').close()")
        page.mouse.click(5, 5)
        page.evaluate("document.getElementById('t-full').requestFullscreen()")
        page.wait_for_timeout(300)
        self.assertTrue(page.evaluate('!!document.fullscreenElement'))
        self.assertGreater(self.marks(page), 1000, 'over the whole screen')

    def test_the_time_goes_on_without_a_moment_without_the_name(self):
        page = self.base(client=False, name=self.NAME)
        self.shown_name(page)
        asked = len(self.asked)
        page.evaluate("window.SEEN=[];new MutationObserver(()=>SEEN.push(document.getElementById('ph-name').style.backgroundImage!=='')).observe(document.getElementById('ph-name'),{attributes:true,attributeFilter:['style']});")
        was = page.evaluate("document.getElementById('ph-name').style.backgroundImage")
        page.clock.run_for(61000)
        for _ in range(100):
            if page.evaluate("SEEN.length"):
                break
            page.wait_for_timeout(20)
        self.assertEqual(page.evaluate("[SEEN.every(x=>x),document.getElementById('ph-name').style.backgroundImage!==arguments0]".replace('arguments0', json.dumps(was))), [True, True])
        self.assertFalse([a for a in self.asked[asked:] if 'svg' in a[1]], 'nothing is loaded')

    def test_the_text_of_the_name(self):
        model = part('NAME-ON-SCREEN')
        out = wc.node(model + "console.log(JSON.stringify([nameText('Ravi Kumar',new Date(2026,11,27,14,5).getTime()),nameTile('a<b>&\"c',1,100),...[nameTile('x',2,270.2),nameTile('x',0,800)].map(s=>s.match(/^.*?>/)[0]+s.match(/opacity=\"[^\"]+/)[0])]));")
        self.assertEqual(out[0], 'Ravi Kumar · 27 Dec 2026 · 14:05')
        self.assertIn('a&#60;b&#62;&#38;&#34;c', out[1])
        self.assertIn('opacity="0.07"', out[1])
        self.assertEqual(out[2:], ['<svg xmlns="http://www.w3.org/2000/svg" width="531" height="360">opacity="0.13',
                                   '<svg xmlns="http://www.w3.org/2000/svg" width="1060" height="444">opacity="0.07'], 'picture B')

    # The names drawn, as the browser measures them, and whether one stands whole in the window; and the window's own picture.
    WHOLE = """(()=>{const e=document.getElementById('ph-name'),s=getComputedStyle(e),svg=decodeURIComponent(s.backgroundImage.slice(5,-2)).replace('data:image/svg+xml,',''),
[px,py]=s.backgroundPosition.split(' ').map(parseFloat),d=document.createElement('div');d.style.cssText='position:absolute;left:0;top:0';d.innerHTML=svg;document.body.append(d);
const g=d.firstChild,w=+g.getAttribute('width'),h=+g.getAttribute('height'),o=g.getBoundingClientRect(),two=g.querySelectorAll('g[transform]'),all=[...two.length?two:g.querySelectorAll('text')].map(t=>t.getBoundingClientRect());
let whole=0;for(const r of all)for(let i=-3;i<4;i++)for(let j=-3;j<4;j++){const x=r.left-o.left+px+i*w,y=r.top-o.top+py+j*h;if(x>=0&&y>=0&&x+r.width<=innerWidth&&y+r.height<=innerHeight)whole++;}
const size=+g.firstChild.getAttribute('font-size');d.remove();return{whole,size,two:two.length>0,at:[px,py]};})()"""

    def test_one_whole_name_in_a_narrow_window_and_no_change_in_a_wide_one(self):
        names = {'short': 'Asha Rao', 'usual': 'Venkata Ramana Murthy', 'bracket': 'Venkata Ramana Murthy Subrahmanyam (venkata.ramana)',
                 'longest': 'Venkata Satyanarayana Subrahmanya Raghavendra (venkata.ragh)'}
        self.assertEqual(len(names['longest']), 60)
        for what, name in names.items():
            page = self.base(client=False, name=dict(self.NAME, name=name))
            self.shown_name(page)
            wide = page.evaluate(self.WHOLE)
            for width, height in ((360, 640), (640, 378), (320, 480), (1280, 720), (1920, 1080), (360, 640), (1280, 800)):
                page.set_viewport_size({'width': width, 'height': height})
                page.wait_for_timeout(80)
                got = page.evaluate(self.WHOLE)
                self.assertGreater(got['whole'], 0, (what, width, height, got))
                if width >= 1280:
                    self.assertEqual((got['size'], got['two'], got['at']), (16, False, [0, 0]), (what, width, 'picture B'))
                else:
                    self.assertGreaterEqual(got['size'], 8, (what, width, got))
            self.assertEqual(got, wide)

    def test_long_names_never_touch(self):
        page = self.base(client=False)
        for width in (100, 270, 480, 800):
            tile = part('NAME-ON-SCREEN') + "const d=new DOMParser().parseFromString(nameTile('x',1,%d),'image/svg+xml');" % width
            points = page.evaluate("(()=>{" + tile + "return[...d.querySelectorAll('text')].map(t=>[+t.getAttribute('x'),+t.getAttribute('y')]);})()")
            sin, cos = 0.34202, 0.93969                 # each line lies at 20 degrees, `width` long and about 20 high
            for i, (x, y) in enumerate(points):
                for x2, y2 in points[:i]:
                    along, across = abs((x2 - x) * cos - (y2 - y) * sin), abs((x2 - x) * sin + (y2 - y) * cos)
                    self.assertTrue(along > width + 20 or across > 24, (width, (x, y), (x2, y2)))

    def test_a_computer_with_a_wrong_clock_shows_the_servers_time(self):
        page = self.base(client=False, name=dict(self.NAME, now=1798378500))
        self.shown_name(page)
        want = page.evaluate("(()=>{const d=new Date(1798378500000);return d.getDate()+' '+['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getMonth()]+' '+d.getFullYear();})();")
        self.assertIn(want, page.evaluate("decodeURIComponent(document.getElementById('ph-name').style.backgroundImage)"))

    def test_the_windows_client_gets_the_line_for_its_outside_window(self):
        marks = SUPPORT + 'window.MARKS=[];EXTRA.web.mark=x=>{MARKS.push(x);return Promise.reject(new Error("no window yet"));};'
        line = dict(self.NAME, now=1798378500)
        for name, want in ((line, line), (None, None)):
            page = self.base(first=marks, name=name)
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate('MARKS'), [want], 'once, also when it is off')
        page = self.base(first=SUPPORT, name=self.NAME)         # an older client has no such call
        self.shown_name(page)
        self.assertNotEqual(page.evaluate("document.getElementById('ph-name').style.backgroundImage"), '')

    def test_a_plain_browser_has_no_client_parts(self):
        page = self.base(client=False)
        page.click('#ph-user')
        self.assertFalse(page.locator('#ph-help-open').is_visible())
        self.assertFalse(page.locator('#ph-web').is_visible())
        self.run_on(page, 61000)
        for name in ('support_help.api.mine', 'web_sites_api.', 'cover'):
            self.assertFalse([a for a in self.asked if name in a[1]], name)
        self.assertFalse([a for a in self.asked if '//127.0.0.1' in a[1]])

    def test_an_older_windows_client_works_without_the_new_functions(self):
        page = self.base()
        self.assertFalse(page.locator('#ph-web').is_visible())
        page.click('#ph-user')
        self.assertFalse(page.locator('#ph-help-open').is_visible())


if __name__ == '__main__':
    unittest.main()
