"""The owner's page "Open a window for data moving" (P398): who gets it, its texts, and its script in Node with the stand-in browser of
`test_admin_computer_page`. The calls behind it: tests/test_personal_data.py.

These checks fail if anybody but the owner gets more than the refusal; if a sentence differs from what the owner agreed; if the page starts
anything before a kind is ticked and a reason written, or without the CSRF token; if it says "open" without the server's word, or
"nothing was changed" when the window did open in the code's last second.
"""
import json
import re
import shutil
import subprocess
import types
import unittest
from unittest import mock

import owner_site  # noqa: F401 - the small site the server's modules are imported with
import test_admin_computer_page as other

APP, fake = other.APP, other.fake
SCRIPT = APP / 'public/custom_hr/data-window.js'
JS = SCRIPT.read_text(encoding='utf-8')
HTML = (APP / 'www/data-window.html').read_text(encoding='utf-8')
TITLE = 'Open a window for data moving'
TOP = 'One administrator may work with personal records until the window closes. Everything is recorded.'
CODE = 'Nothing is open yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code. Time left: 5:00'

HARNESS = other.HARNESS
for old, new in (("n.value = a; n.onchange(); }", "n.value = a; }"),
                 ("url.split('api.computer_')[1].split('?')[0]", "url.split('?')[0].split('.').pop()"),
                 ("    if (what === 'type')", "    if (what === 'tick') { const n = find((x) => x.value === a && x.type === 'checkbox'); n.checked = !n.checked; }\n    if (what === 'type')")):
    assert HARNESS.count(old) == 1
    HARNESS = HARNESS.replace(old, new)

CHOICES = {'administrators': [{'user': 'ravi@example.com', 'full_name': 'Ravi'}, {'user': 'one@example.com', 'full_name': 'Anil'},
                              {'user': 'two@example.com', 'full_name': 'Anil'}],
           'kinds': ['employees', 'leave', 'pay'], 'days': 7, 'most_days': 14, 'open': []}
OPEN = dict(CHOICES, open=[{'case': 'CASE-9', 'user': 'ravi@example.com', 'until': '2027-01-03 11:05:00'}])
STARTED = {'change': 'ID-1', 'qr': '<svg onload="x()"></svg>', 'state': 'waiting', 'because': None, 'expires_in_s': 300, 'key': 'CASE-9', 'value': 'x', 'before': ''}


def state(name, because=None):
    return dict(STARTED, state=name, because=because)


FILLED = [('choose', 'ravi@example.com'), ('tick', 'pay'), ('type', 3, 'We move the old data in')]
SHOWN = FILLED + [('send',)]


class ThePage(unittest.TestCase):
    def context(self, user, owner):
        from erpnext_drive_integrations.www import data_window
        self.assertEqual(data_window.no_cache, 1)
        self.headers, self.flags = {}, types.SimpleNamespace(redirect_location=None)
        context = types.SimpleNamespace(refusal=None, csrf_token=None, http_status_code=None, title=None)
        with mock.patch.object(fake, 'session', types.SimpleNamespace(user=user)), mock.patch.object(data_window.access, 'is_owner', owner), \
                mock.patch.object(fake, 'local', types.SimpleNamespace(response_headers=self.headers, flags=self.flags)), \
                mock.patch.object(fake, 'Redirect', type('Redirect', (Exception,), {}), create=True) as self.redirect, \
                mock.patch.object(fake, 'sessions', types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1'), create=True):
            try:
                return data_window.get_context(context)
            finally:
                self.assertEqual(self.headers, {'Content-Security-Policy': "frame-ancestors 'self'"})

    def test_a_guest_goes_to_sign_in_and_comes_back(self):
        with self.assertRaises(Exception) as raised:
            self.context('Guest', lambda: True)
        self.assertIs(type(raised.exception), self.redirect)
        self.assertEqual(self.flags.redirect_location, '/login?redirect-to=%2Fdata-window')

    def test_only_the_owner_gets_the_page(self):
        context = self.context('owner@example.com', lambda: True)
        self.assertEqual((context.refusal, context.title, context.csrf_token), (None, TITLE, 'csrf-1'))

        def broken():
            raise RuntimeError('the sealed record cannot be read')
        for answer in (lambda: False, lambda: None, broken):
            context = self.context('admin@example.com', answer)
            self.assertEqual((context.refusal, context.http_status_code, context.csrf_token, context.title),
                             ('Only the owner can do this. Nothing was changed.', 403, None, None))

    def test_what_the_two_pages_hold(self):
        refused, page = HTML.split('{% if refusal %}')[1].split('{% else %}')
        self.assertIn(f'<p>{TOP}</p>', page)
        self.assertNotIn(TOP, refused)
        head = re.sub(r'\{% if not refusal %\}.*?\{% endif %\}', '', HTML.split('<body>')[0], flags=re.S)
        for word in ('data-window.js', 'csrf', 'title'):
            self.assertNotIn(word, head + refused)
        self.assertEqual(re.findall(r'\{\{(?!.*?\|e \}\}).*?\}\}', HTML), [], 'everything is escaped')
        for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'localStorage', 'sessionStorage', 'document.cookie', 'console.', 'eval('):
            self.assertNotIn(word, JS + HTML)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheScript(unittest.TestCase):
    def run_page(self, steps, **answers):
        answers = {'window_choices': [CHOICES], 'question': [STARTED], 'computer_change_status': [state('waiting')],
                   'computer_change_cancel': [state('cancelled', 'cancelled')], **answers}
        done = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps({'answers': answers, 'steps': steps, 'hash': '', 'opened': 'navigate'})],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        out = json.loads(done.stdout)
        self.calls = out['calls']
        return out['seen']

    def last(self, steps, **answers):
        return self.run_page(steps, **answers)[-1]

    def test_the_form(self):
        seen = self.last([('wait', 1)])
        numbers = ''.join(str(day) for day in range(1, 15))
        self.assertEqual(seen['main'], f'WhoRaviAnil (one@example.com)Anil (two@example.com)WhatEmployeesLeave and attendancePayDays{numbers}14 at mostWhyContinue on your phone')
        self.assertEqual((seen['say'], seen['buttons'], seen['unsaved']), ('', ['Continue on your phone'], False))
        self.assertTrue(self.last(FILLED)['unsaved'])

    def test_nothing_starts_before_all_is_chosen(self):
        for steps, says in (([('send',)], ''), ([FILLED[0], ('send',)], 'Choose what Ravi needs.'),
                            (FILLED[:2] + [('type', 3, ' abc '), ('send',)], 'Write why, in at least 5 characters.')):
            self.assertEqual(self.last(steps)['say'], says)
            self.assertEqual([call['method'] for call in self.calls], ['window_choices'])

    def test_the_code_and_what_is_sent(self):
        seen = self.last(FILLED[:2] + [('tick', 'employees')] + FILLED[2:] + [('send',)])
        self.assertEqual((seen['main'], seen['buttons'], seen['say']), (CODE + 'Cancel', ['Cancel'], ''))
        self.assertEqual(seen['qr'], ['data:image/svg+xml,%3Csvg%20onload%3D%22x()%22%3E%3C%2Fsvg%3E'])
        self.assertEqual(self.calls[-1], {'method': 'question', 'http': 'POST', 'token': 'csrf-1', 'args': {
            'user': 'ravi@example.com', 'kinds': 'employees,pay', 'days': '7', 'reason': 'We move the old data in'}})

    def test_how_it_ends(self):
        opened = 'The window is open for Ravi until 3 January: Pay.'
        for status, then, says in ((state('done', 'saved'), OPEN, opened), (state('expired'), CHOICES, 'The time is over. Nothing was changed.'),
                                   (state('expired'), OPEN, opened),
                                   (state('cancelled', 'not_me'), CHOICES, 'This change was stopped on your phone. Nothing was changed.'),
                                   (state('cancelled', 'replaced'), CHOICES, 'You started another change, so this one was cancelled. Nothing was changed here.')):
            with self.subTest(status['state'], says=says):
                seen = self.last(SHOWN + [('wait', 5)], computer_change_status=[status], window_choices=[CHOICES, then])
                self.assertEqual((seen['say'], seen['buttons']), (says, ['Back']))
        both = self.last(FILLED + [('tick', 'employees'), ('send',), ('wait', 5)], computer_change_status=[state('done', 'saved')], window_choices=[CHOICES, OPEN])
        self.assertEqual(both['say'], 'The window is open for Ravi until 3 January: Employees, Pay.')

    def test_words_that_are_not_ours_are_never_shown(self):
        seen = self.last(SHOWN, question=[{'frappe': 'Login to access <b>custom_hr.personal_api.question</b>'}])
        self.assertEqual(seen['say'], 'No answer. Nothing was changed. Try again.')
        seen = self.last(SHOWN, question=[{'code': 'limit_reached', 'says': 'You hit the rate limit because of too many requests.'}])
        self.assertEqual(seen['say'], 'No answer. Nothing was changed. Try again.')

    def test_cancel(self):
        seen = self.last(SHOWN + [('press', 'Cancel')])
        self.assertEqual((seen['say'], seen['buttons']), ('Cancelled. Nothing was changed.', ['Back']))
        self.assertEqual((self.calls[-1]['http'], self.calls[-1]['args']), ('POST', {'change': 'ID-1'}))
        late = self.last(SHOWN + [('press', 'Cancel')], computer_change_cancel=[state('done', 'saved')], window_choices=[CHOICES, OPEN])
        self.assertIn('The window is open for Ravi', late['say'], 'the phone was first')

    def test_without_the_servers_word_it_never_says_open_or_unchanged(self):
        for answers in ({'computer_change_status': ['down']}, {'computer_change_status': [state('done', 'saved')], 'window_choices': [CHOICES, 'down']}):
            seen = self.last(SHOWN + [('wait', 5)], **answers)
            self.assertEqual((seen['say'], seen['buttons']),
                             ('No connection. Look on your phone to see if it was saved. This page looks again by itself.', ['Cancel']))
        seen = self.last(SHOWN + [('wait', 12)], computer_change_status=['down', state('done', 'saved')], window_choices=[CHOICES, OPEN])
        self.assertIn('The window is open for Ravi', seen['say'])

    def test_refusals(self):
        seen = self.last(SHOWN, question=[{'code': 'window_open_already', 'says': 'window_open_already'}])
        self.assertEqual((seen['say'], seen['fields'][3]), ('Ravi already has an open window. Nothing was changed.', 'We move the old data in'))
        for code in ('administrator_unknown', 'days_not_allowed', 'something_new'):
            with self.subTest(code):
                fewer = dict(CHOICES, administrators=CHOICES['administrators'][1:], most_days=5, days=5)
                seen = self.last(SHOWN, question=[{'code': code, 'says': code}], window_choices=[CHOICES, fewer])
                self.assertEqual(seen['say'], 'No answer. Nothing was changed. Try again.', 'never the code')
                self.assertNotIn('Ravi', seen['main'], 'the lists were read again')
                self.assertEqual((seen['fields'][3], [call['method'] for call in self.calls]), ('We move the old data in', ['window_choices', 'question', 'window_choices']))
        for code, says in (('administrator_unknown', 'Ravi is not an active administrator any more. Nothing was changed.'),
                           ('days_not_allowed', 'At most 5 days are allowed. Nothing was changed.'),
                           ('kinds_needed', 'Choose at least one kind of records. Nothing was changed.')):
            self.assertEqual(self.last(SHOWN, question=[{'code': code, 'says': says}])['say'], says)
        self.assertEqual(self.last([('wait', 1)], window_choices=[{'code': 'something_new'}])['say'], 'No answer. Nothing was changed. Try again.')
        self.assertEqual(self.last(SHOWN, question=['down'])['say'], 'No answer. Nothing was changed. Try again.')
        seen = self.last([('wait', 1)], window_choices=[{'code': 'sign_in_again', 'says': 'You signed in a long time ago. Sign in again to go on.'}])
        self.assertEqual((seen['say'], seen['buttons']), ('You signed in a long time ago. Sign in again to go on.', ['Sign in']))


if __name__ == '__main__':
    unittest.main()
