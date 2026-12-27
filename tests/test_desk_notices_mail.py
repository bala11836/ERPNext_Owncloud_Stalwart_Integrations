"""The Desk: file requests in mail, numbered problems, the name on the screen, a browser without a client (see test_desk_notices.py).
Written with AI assistance.
"""
import json
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import SCRIPT, part


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def test_mails_file_requests(self):
        states = {'<a@x>': 'not_asked', '<b@x>': 'made up', '<d@x>': 'declined', '<v@x>': 'virus', '<l@x>': 'locked', '<r@x>': 'refused'}
        self.answers('file_links.file_requests.state', lambda b: {'state': states.get(b['message_id'], 'not_a_file_link')})
        self.answers('file_links.file_requests.ask', lambda b: {'state': 'asked' if b['confirmed'] else 'confirm'})
        page = self.base(client=False)
        frame = lambda host: next(f for f in page.frames if f.url.startswith('https://%s.example.com' % host))
        listen = "window.GOT=[];addEventListener('message',e=>{if(e.data&&e.data.type==='file-request')GOT.push([e.origin,e.data]);})"
        frame('mail').evaluate(listen)
        frame('chat').evaluate(listen)
        def say(host, **data):
            frame(host).evaluate("d=>parent.postMessage(Object.assign({source:'cloud-session',type:'file-request'},d),'https://erp.example.com')", data)
            self.run_on(page, 1000)
        link = 'https://files.example.net/f/1'
        say('mail', id='1', call='state', message_id='<a@x>', user='someone@example.com')
        say('mail', id='2', call='ask', message_id='<a@x>', link=link, confirmed='yes')
        say('mail', id='3', call='ask', message_id='<a@x>', link=link, confirmed=True)
        say('mail', id='4', call='state', message_id='<b@x>')
        for wrong in ({'call': 'delete', 'message_id': '<a@x>'}, {'call': '../x', 'message_id': '<a@x>'}, {'call': 'state'}, {'call': 'constructor', 'message_id': '<a@x>'},
                      {'call': 'ask', 'message_id': '<a@x>', 'link': 'javascript:1'}, {'call': 'state', 'message_id': ['<a@x>']}):
            say('mail', id='w', **wrong)
        say('chat', id='5', call='state', message_id='<a@x>')
        for n, m in (('6', '<d@x>'), ('7', '<v@x>'), ('8', '<l@x>'), ('9', '<r@x>')):
            say('mail', id=n, call='state', message_id=m)
        got = frame('mail').evaluate('GOT')
        self.assertEqual({o for o, _ in got}, {'https://erp.example.com'})
        self.assertEqual(got[0][1], {'source': 'cloud-desk', 'type': 'file-request', 'id': '1', 'state': 'not_asked'})
        self.assertEqual([(d['id'], d['state']) for _, d in got], [('1', 'not_asked'), ('2', 'confirm'), ('3', 'asked'), ('4', None)] + [('w', None)] * 6 + [('6', 'declined'), ('7', 'virus'), ('8', 'locked'), ('9', 'refused')])
        self.assertEqual(self.calls, [('state', {'message_id': '<a@x>'}), ('ask', {'message_id': '<a@x>', 'link': link, 'confirmed': False}),
                                      ('ask', {'message_id': '<a@x>', 'link': link, 'confirmed': True}), ('state', {'message_id': '<b@x>'}), *[('state', {'message_id': m}) for m in ('<d@x>', '<v@x>', '<l@x>', '<r@x>')]])
        self.assertEqual(frame('chat').evaluate('GOT'), [], 'only Mail may ask')
        self.assertEqual(self.notice(page), '')

    def test_the_sender_will_not_send_the_file(self):
        news = [{'id': 'r1', 'event': 'declined', 'sender': 'Kumar', 'subject': 'Drawings for gate 4'}, {'id': 'r2', 'event': 'declined', 'sender': 'Kumar', 'subject': ''},
                {'id': 'r3', 'event': 'made up', 'sender': 'Kumar', 'subject': 'x'}, {'event': 'declined', 'sender': 'Kumar'}, None]
        self.answers('file_requests.news', {'ok': True, 'news': news})
        self.answers('file_requests.seen', {'ok': True})
        for client in (False, True):          # a PC's browser too: the mail is read there as well
            self.calls.clear()
            page = self.base(client=client)
            self.run_on(page, 15000)
            self.assertEqual((self.notice(page), self.buttons(page)), ('Kumar will not send the file you were waiting for.', ['×']))
            self.assertEqual((page.locator('#ph-notice-more').is_visible(), self.called('seen')), (True, []), 'one for each request, told until seen')
            page.click('#ph-notice-acts button')
            self.assertEqual(self.notice(page), 'Kumar will not send the file you were waiting for: Drawings for gate 4.')
            page.click('#ph-notice-acts button')
            self.run_on(page, 1000)
            self.assertEqual(sorted(b['id'] for b in self.called('seen')), ['r1', 'r2'])
            self.run_on(page, 301000)         # an answer from before does not bring them back
            self.assertGreater(len(self.called('news')), 1)
            self.assertEqual(self.notice(page), '')

    def test_the_owner_reads_about_the_phones_for_updates(self):
        text = "Meena's phone can now approve updates. <b>Asha</b> approved this on 27 December at 14:30."
        self.answers('desktop_updates.api.news', {'ok': True, 'news': [{'id': 'E-1:0', 'event': 'updates_phone', 'text': text}, {'id': 'E-1:1', 'event': 'other', 'text': 'x'},
                                                                       {'id': 'E-1:2', 'event': 'updates_phone', 'text': 5}, {'event': 'updates_phone', 'text': 'x'}, None]})
        self.answers('desktop_updates.api.seen', {'ok': True})
        page = self.base(client=False)
        self.run_on(page, 15000)
        self.assertEqual((self.notice(page), page.locator('#ph-notice-more').is_visible(), self.called('seen')), (text, False, []))
        self.run_on(page, 60000)
        self.assertEqual(self.notice(page), text, 'until seen')
        page.click('#ph-notice-acts button')
        self.run_on(page, 301000)
        self.assertEqual((self.called('seen'), self.notice(page)), ([{'id': 'E-1:0'}], ''))

    def test_the_owner_reads_that_acting_for_somebody_was_refused(self):
        self.answers('same_person.news', {'ok': True, 'news': [{'id': 'A-1', 'event': 'acting_refused', 'text': 'The <b>text</b> of the ERP.'}]})
        self.answers('same_person.seen', {'ok': True})
        page = self.base(client=False)
        self.run_on(page, 15000)
        self.assertEqual(self.notice(page), 'The <b>text</b> of the ERP.')
        page.click('#ph-notice-acts button')
        self.run_on(page, 1000)
        self.assertEqual((self.called('seen'), self.notice(page)), ([{'id': 'A-1'}], ''))

    def test_the_news_about_phones_costs_others_one_call_now_and_then(self):
        self.answers('desktop_updates.api.news', [{'ok': True, 'news': []}, {'ok': False, 'code': 'not_available'}])
        page = self.base(client=False)
        self.run_on(page, 100000)
        self.assertEqual(len(self.called('news')), 1)
        self.run_on(page, 601000)
        self.assertEqual((len(self.called('news')), self.notice(page)), (2, ''), 'switched off: not asked again')

    def test_file_requests_switched_off_are_asked_about_once(self):
        self.answers('file_requests.news', {'ok': False, 'code': 'not_available'})
        page = self.base(client=False)
        self.run_on(page, 15000)
        self.run_on(page, 601000)
        self.assertEqual((len(self.called('news')), self.notice(page)), (1, ''))

    def test_file_requests_are_asked_about_again_when_the_erp_did_not_answer(self):
        self.answers('file_requests.news', [None, {'ok': True, 'news': []}])
        page = self.base(client=False, first="{const f=window.fetch;let n=0;window.fetch=(u,o)=>String(u).includes('file_requests.news')&&!n++?Promise.reject(new Error('down')):f(u,o);}")
        self.erp['file_requests.news'] = {'ok': True, 'news': [{'id': 'r1', 'event': 'declined', 'sender': 'Kumar', 'subject': ''}]}
        self.run_on(page, 15000)
        self.assertEqual(self.notice(page), '')
        self.run_on(page, 301000)
        self.assertEqual(self.notice(page), 'Kumar will not send the file you were waiting for.')

    def test_a_sender_and_a_subject_are_words_from_outside(self):
        cases = [('Kumar', 'Is this the one?', 'Kumar will not send the file you were waiting for: Is this the one?'),
                 ('Kumar', 'Plan.', 'Kumar will not send the file you were waiting for: Plan.'),
                 ('<img src=x onerror=boom()>', '<b>x</b>', '<img src=x onerror=boom()> will not send the file you were waiting for: <b>x</b>.'),
                 ('Ku\u202emar\n\u200b', ' a\t\n b\u2066 ', 'Kumar will not send the file you were waiting for: a b.'),
                 ('k' * 500, 's' * 500, 'k' * 80 + ' will not send the file you were waiting for: ' + 's' * 100 + '.'),
                 ('', 'x', ''), (None, 'x', ''), ('Kumar', None, 'Kumar will not send the file you were waiting for.')]
        out = wc.node(part('P397-MODEL') + 'console.log(JSON.stringify(%s.map(([sender,subject])=>declinedText({sender,subject}))));' % json.dumps([c[:2] for c in cases]))
        self.assertEqual(out, [c[2] for c in cases])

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
            page.click('#ph-commands-open')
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
        out = wc.node(model + "console.log(JSON.stringify([nameText('Ravi Kumar',new Date(2026,11,27,14,5).getTime()),nameTile('a<b>&\"c',1,100)]));")
        self.assertEqual(out[0], 'Ravi Kumar · 27 Dec 2026 · 14:05')
        self.assertIn('a&#60;b&#62;&#38;&#34;c', out[1])
        self.assertIn('opacity="0.07"', out[1])

    def test_a_computer_with_a_wrong_clock_shows_the_servers_time(self):
        page = self.base(client=False, name=dict(self.NAME, now=1798378500))
        self.shown_name(page)
        want = page.evaluate("(()=>{const d=new Date(1798378500000);return d.getDate()+' '+['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getMonth()]+' '+d.getFullYear();})();")
        self.assertIn(want, page.evaluate("decodeURIComponent(document.getElementById('ph-name').style.backgroundImage)"))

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
