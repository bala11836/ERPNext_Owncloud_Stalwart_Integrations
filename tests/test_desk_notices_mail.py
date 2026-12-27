"""The Desk: file requests in mail and the news for the owner (see test_desk_notices.py).
Written with AI assistance.
"""
import json
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import part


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


if __name__ == '__main__':
    unittest.main()
