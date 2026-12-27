"""The Desk: how often the ERP is asked for news (see test_desk_notices.py).
Written with AI assistance.
"""
import json
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_notices_page import part


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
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
