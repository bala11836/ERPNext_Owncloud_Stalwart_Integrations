"""The page "Full rights for a short time" (P28, P398): who gets it, and its script in Node with the stand-in browser of `test_admin_computer_page`. The
rules and the words behind it: tests/test_full_rights.py.

These checks fail if anybody but an administrator or the owner gets more than the refusal; if the page reads a list that is not this person's (each
such try stands in the owner's report); if it has words of its own for this matter; if a lost answer is shown as "nothing was changed"; if a look by
itself takes away what somebody types; or if the owner's yes leaves the page without the key phone.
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
from erpnext_drive_integrations.custom_hr import full_rights_texts

APP, fake = other.APP, other.fake
SCRIPT = APP / 'public/custom_hr/full-rights.js'
JS = SCRIPT.read_text(encoding='utf-8')
HTML = (APP / 'www/full-rights.html').read_text(encoding='utf-8')
WORDS = full_rights_texts.SCREEN
WHY = 'connect the new mail program'
CODE = 'Nothing is open yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code. Time left: 5:00'
OVER = 'Full rights have ended. Ask again if you need more time.'
OPENED = 'The owner agreed. Open full rights within 30 minutes. They end 30 minutes after you sign in.'
ADDRESS = 'https://sso.example.com/if/flow/full-rights/'
QUESTION = 'Give Ravi full rights in the sign-in service for 30 minutes?'

HARNESS = other.HARNESS
for old, new in (("url.split('api.computer_')[1].split('?')[0]", "url.split('?')[0].split('.').pop()"),
                 ("  removeAttribute(name)", "  getAttribute(name) { return this.attrs[name]; }\n  querySelectorAll(name) { return [...this.all()].filter((n) => '.' + n.className === name); }\n  removeAttribute(name)"),
                 ("const main = fixed['ac-main']", "fixed['ac-main'].attrs['data-for'] = hash;\nconst main = fixed['ac-main']"),
                 ("  window: {scrollTo() {}}", "  window: {scrollTo() {}, get top() { if (opened === 'strange') throw new Error('no'); return {__cloudDeskKeys: opened !== 'navigate', cloudFullRights: opened.startsWith('space') ? {can: () => true, ended: (id) => calls.push({method: 'ended ' + id}), open: async (id) => { calls.push({method: 'open ' + id}); return opened === 'space'; }} : undefined}; }}"),
                 ("qr: [...main.all()]", "links: [...main.all()].filter((x) => x.tag === 'a').map((x) => [x.href, x.target]), qr: [...main.all()]")):
    assert HARNESS.count(old) == 1, old
    HARNESS = HARNESS.replace(old, new)


def case(state, line=None, name='C1', **more):
    return {'name': name, 'state': state, 'reason': WHY, 'line': line, 'left_s': None, 'used_at': None, **more}


def mine(*cases):
    return {'cases': list(cases), 'texts': WORDS, 'address': ADDRESS}


def lists(waiting=(), opened=()):
    return {'waiting': list(waiting), 'open': list(opened), 'ended': [], 'minutes': 30, 'texts': WORDS}


WAITS = case('Waiting', WORDS['asked'])
ASKS = case('Waiting', question=QUESTION, own=False)
RUNS = case('Open', 'Ravi has full rights in the sign-in service for 30 minutes.', own=False)
STARTED = {'change': 'ID-1', 'qr': '<svg onload="x()"></svg>', 'state': 'waiting', 'because': None, 'expires_in_s': 300}


def state(name, because=None):
    return dict(STARTED, state=name, because=because)


class ThePage(unittest.TestCase):
    def context(self, user, may):
        from erpnext_drive_integrations.www import full_rights as page
        self.assertEqual(page.no_cache, 1)
        self.headers, self.flags = {}, types.SimpleNamespace(redirect_location=None)
        context = types.SimpleNamespace(refusal=None, csrf_token=None, http_status_code=None, title=None)
        with mock.patch.object(fake, 'session', types.SimpleNamespace(user=user)), mock.patch.object(page.full_rights, 'may_open', may), \
                mock.patch.object(fake, 'local', types.SimpleNamespace(response_headers=self.headers, flags=self.flags)), \
                mock.patch.object(fake, 'Redirect', type('Redirect', (Exception,), {}), create=True) as self.redirect, \
                mock.patch.object(fake, 'sessions', types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1'), create=True):
            try:
                return page.get_context(context)
            finally:
                self.assertEqual(self.headers, {'Content-Security-Policy': "frame-ancestors 'self'"})

    def test_a_guest_goes_to_sign_in_and_comes_back(self):
        with self.assertRaises(Exception) as raised:
            self.context('Guest', lambda user: {'owner': True})
        self.assertIs(type(raised.exception), self.redirect)
        self.assertEqual(self.flags.redirect_location, '/login?redirect-to=%2Ffull-rights')

    def test_an_administrator_and_the_owner_get_their_part(self):
        for may, shown in (({'administrator': True, 'owner': False}, 'administrator'), ({'administrator': False, 'owner': True}, 'owner'),
                           ({'administrator': True, 'owner': True}, 'administrator owner')):
            context = self.context('ravi@example.com', lambda user, may=may: may)
            self.assertEqual((context.refusal, context.title, context.csrf_token, context.shown_for), (None, 'Full rights for a short time', 'csrf-1', shown))

        def broken(user):
            raise RuntimeError('the sealed record cannot be read')
        for may in (lambda user: {'administrator': False, 'owner': False}, broken):
            context = self.context('meena@example.com', may)
            self.assertEqual((context.refusal, context.http_status_code, context.csrf_token, context.title), ('Only the admin can do this.', 403, None, None))

    def test_what_the_two_pages_hold(self):
        head = re.sub(r'\{% if not refusal %\}.*?\{% endif %\}', '', HTML.split('<body>')[0], flags=re.S)
        refused = HTML.split('<body>')[1].split('{% else %}')[0]
        for word in ('full-rights.js', 'csrf', 'title'):
            self.assertNotIn(word, head + refused)
        self.assertEqual(re.findall(r'\{\{(?!.*?\|e \}\}).*?\}\}', HTML), [], 'everything is escaped')
        for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'localStorage', 'sessionStorage', 'document.cookie', 'console.', 'eval('):
            self.assertNotIn(word, JS + HTML)

    def test_the_words_of_this_matter_are_not_typed_again(self):
        for text in (*full_rights_texts.TEXTS.values(), *(text for key, text in WORDS.items() if len(text) > 8)):
            self.assertNotIn(f"'{text}'", JS)
            self.assertNotIn(text, HTML)
        self.assertEqual(set(re.findall(r'\bwords\.(\w+)', JS)) - {'why'} | {'title', 'over', 'asked', 'why'}, set(WORDS), 'each is used, and none is missing')


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheScript(unittest.TestCase):
    def run_page(self, steps, who='administrator', where='navigate', **answers):
        answers = {'mine': [mine()], 'waiting': [lists()], 'ask': [{'case': 'C1'}], 'finish': [{'case': 'C1'}], 'question': [STARTED],
                   'computer_change_status': [state('waiting')], 'computer_change_cancel': [state('cancelled', 'cancelled')], **answers}
        done = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps({'answers': answers, 'steps': steps, 'hash': who, 'opened': where})],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        out = json.loads(done.stdout)
        self.calls = out['calls']
        return out['seen']

    def last(self, steps, *args, **answers):
        return self.run_page(steps, *args, **answers)[-1]

    def methods(self):
        return [call['method'] for call in self.calls]

    # ---------- the administrator ----------
    def test_each_reads_only_their_own_list(self):
        for who, calls in (('administrator', ['mine']), ('owner', ['waiting']), ('administrator owner', ['mine', 'waiting'])):
            self.last([('wait', 1)], who)
            self.assertEqual(self.methods(), calls)

    def test_asking(self):
        first = self.last([('wait', 1)])
        self.assertEqual((first['main'], first['buttons'], first['say'], first['unsaved']), ('Ask the owner', ['Ask the owner'], '', False))
        form = [('press', 'Ask the owner')]
        seen = self.last(form)
        self.assertEqual(seen['main'], 'Has somebody lost their passkey? They ask for a new key on their own phone.What do you need full rights for?Ask the ownerCancel')
        for typed, says in ((' ', 'Please write why you need this.'), (' abc ', 'Write why, in at least 5 characters.')):
            seen = self.last(form + [('type', 0, typed), ('send',)])
            self.assertEqual((seen['say'], self.methods()), (says, ['mine']))
        seen = self.last(form + [('type', 0, f' {WHY} '), ('send',)], mine=[mine(), mine(WAITS)])
        self.assertEqual(self.calls[1], {'method': 'ask', 'http': 'POST', 'token': 'csrf-1', 'args': {'reason': WHY}})
        self.assertEqual((seen['main'], seen['say'], seen['unsaved']), (f'{WORDS["asked"]}Reason: "{WHY}".Take it back', '', False))
        self.assertEqual(self.last(form + [('type', 0, WHY), ('press', 'Cancel')])['buttons'], ['Ask the owner'])

    def test_a_look_by_itself_leaves_what_is_typed(self):
        ended = mine(case('Ended', OVER))
        seen = self.last([('press', 'Ask the owner'), ('type', 0, WHY), ('wait', 25)], mine=[mine(), ended])
        self.assertGreater(self.methods().count('mine'), 2)
        self.assertEqual((seen['fields'], seen['unsaved']), ([WHY], True))

    def test_what_the_owner_answered_comes_by_itself(self):
        for answer, main in ((case('Refused', 'The owner did not agree.'), 'The owner did not agree.Ask the owner'),
                             (case('Ended', OVER), OVER + 'Ask the owner'), (case('Ended'), 'Ask the owner'),
                             (case('Open', OPENED), f'{OPENED}Reason: "{WHY}".Open full rightsEnd full rights now')):
            self.assertEqual(self.last([('wait', 12)], mine=[mine(WAITS), mine(answer)])['main'], main)

    def test_taking_back_and_ending(self):
        self.last([('press', 'Take it back')], mine=[mine(WAITS), mine(case('Ended'))])
        self.assertEqual(self.calls[1], {'method': 'finish', 'http': 'POST', 'token': 'csrf-1', 'args': {'case': 'C1'}})
        seen = self.last([('press', 'End full rights now')], mine=[mine(case('Open', OPENED)), mine(case('Ended', OVER))])
        self.assertEqual((seen['main'], self.methods()), (OVER + 'Ask the owner', ['mine', 'finish', 'mine']))

    def test_where_full_rights_are_opened(self):
        for where, links in (('navigate', [[ADDRESS, '_blank']]), ('client', []), ('strange', [])):
            seen = self.last([('wait', 1)], 'administrator', where, mine=[mine(case('Open', OPENED))])
            self.assertEqual(seen['links'], links, 'never in our own window or on a thin client: there it would count as a sign-out')
            self.assertIn('End full rights now', seen['buttons'])
        self.assertEqual(self.last([('wait', 1)], mine=[dict(mine(case('Open', OPENED)), address=None)])['links'], [], 'no address, no empty link')

    def test_the_windows_client_opens_them_in_a_space_of_its_own(self):
        opened = mine(case('Open', OPENED))
        seen = self.last([('wait', 1)], 'administrator', 'space', mine=[opened])
        self.assertEqual((seen['links'], seen['buttons']), ([], ['Open full rights', 'End full rights now']), 'no address goes with it')
        seen = self.last([('press', 'Open full rights')], 'administrator', 'space', mine=[opened])
        self.assertEqual((seen['say'], self.methods()), ('', ['mine', 'open C1']))
        seen = self.last([('press', 'Open full rights')], 'administrator', 'space refused', mine=[opened])
        self.assertEqual(seen['say'], 'No answer. Nothing was changed. Try again.')
        self.last([('press', 'End full rights now')], 'administrator', 'space', mine=[opened, mine(case('Ended', OVER))])
        self.assertEqual(self.methods(), ['mine', 'finish', 'ended C1', 'mine'])
        seen = self.last([('wait', 1)], 'administrator', 'space', mine=[mine(case('Open', None, left_s=600, used_at='x'))])
        self.assertEqual(seen['buttons'], ['End full rights now'], 'used: it opens nothing a second time')

    def test_the_time_left_runs(self):
        used = case('Open', None, left_s=600, used_at='x')
        seen = self.run_page([('wait', 1), ('wait', 5)], mine=[mine(used)])
        self.assertEqual([each['main'] for each in seen], [f'Time left: {left}Reason: "{WHY}".End full rights now' for left in ('9:59', '9:54')])
        self.assertEqual(seen[-1]['links'], [])

    # ---------- refusals and lost answers ----------
    def test_an_answer_that_was_lost_is_looked_for(self):
        ask = [('press', 'Ask the owner'), ('type', 0, WHY), ('send',)]
        seen = self.last(ask, ask=['down'], mine=[mine(), mine(WAITS)])
        self.assertEqual((seen['say'], seen['buttons']), ('', ['Take it back']), 'it did arrive')
        seen = self.last(ask, ask=['down'])
        self.assertEqual((seen['say'], seen['fields']), ('The company system could not answer just now. Try again later.', [WHY]), 'never "nothing was changed"')

    def test_refusals(self):
        ask = [('press', 'Ask the owner'), ('type', 0, WHY), ('send',)]
        text = 'You have already asked, or your full rights are still open.'
        seen = self.last(ask, ask=[{'code': 'case_waits_already', 'says': text}], mine=[mine(), mine(WAITS)])
        self.assertEqual((seen['say'], seen['buttons']), (text, ['Take it back']))
        self.assertEqual(self.last(ask, ask=[{'code': 'something_new', 'says': 'something_new'}])['say'], 'No answer. Nothing was changed. Try again.', 'never the code')
        text = "We could not check that Ravi's full rights have ended. Call the person who runs the server."
        self.assertEqual(self.last([('press', 'End full rights now')], mine=[mine(case('Open', OPENED))], finish=[{'code': 'signin_unavailable', 'says': text}])['say'], text)
        seen = self.last([('wait', 1)], mine=[{'code': 'administrator_unknown', 'says': 'Only the admin can do this.'}])
        self.assertEqual((seen['say'], seen['buttons']), ('Only the admin can do this.', ['Read again']))
        seen = self.last([('wait', 1), ('press', 'Read again')], mine=['down', mine(WAITS)])
        self.assertEqual((seen['say'], seen['buttons']), ('', ['Take it back']))

    def test_a_look_that_is_refused_clears_the_page(self):
        used, silent = case('Open', OPENED, left_s=600), 'The company system could not answer just now. Try again later.'
        paused = {'code': 'administrator_unknown', 'says': 'Only the admin can do this.'}
        for answer, says in (('down', silent), (paused, 'Only the admin can do this.')):
            seen = self.last([('wait', 12)], mine=[mine(used), answer])
            self.assertEqual((seen['main'], seen['links'], seen['say']), ('Read again', [], says), 'no reason, no time, no link')
        ended = {'frappe': 'Login to access <b>custom_hr.full_rights_api.mine</b>'}
        typed = [('press', 'Ask the owner'), ('type', 0, WHY), ('wait', 12)]
        seen = self.last(typed, mine=[mine(), ended])
        self.assertEqual((seen['main'], seen['say'], seen['unsaved']), ('Read again', silent, False), "the session ended: never Frappe's own words")
        self.assertEqual(self.last(typed, mine=[mine(), paused])['unsaved'], False, 'who was turned away leaves nothing')
        seen = self.last(typed + [('wait', 12)], mine=[mine(), 'down', mine()])
        self.assertEqual((seen['say'], seen['fields']), ('', [WHY]), 'the connection came back by itself')

    def test_an_owner_with_an_old_sign_in_can_still_end_their_own(self):
        both, text = 'administrator owner', 'You signed in a long time ago. Sign in again to go on.'
        old, runs = {'code': 'sign_in_again', 'says': text}, mine(case('Open', None, left_s=600, used_at='x'))
        for waiting, steps in (([old], [('wait', 1)]), ([lists(), old], [('wait', 12)])):
            seen = self.last(steps, both, mine=[runs], waiting=waiting)
            self.assertEqual((seen['buttons'], seen['say']), (['End full rights now', 'Sign in'], text))
        self.last([('press', 'End full rights now')], both, mine=[runs], waiting=[old])
        self.assertIn('finish', self.methods())
        seen = self.last([('wait', 12)], both, mine=[runs], waiting=[old, lists()])
        self.assertEqual((seen['buttons'], seen['say']), (['End full rights now'], ''))
        seen = self.last([('wait', 1)], both, mine=[runs], waiting=['down'])
        self.assertEqual(seen['buttons'], ['Read again'], 'no connection: nothing of before stays')

    def test_the_limits_words_are_not_ours(self):
        seen = self.last([('press', 'Ask the owner'), ('type', 0, WHY), ('send',)], ask=[{'code': 'limit_reached', 'says': 'You hit the rate limit because of too many requests.'}])
        self.assertEqual(seen['say'], 'The company system could not answer just now. Try again later.')

    def test_asking_without_the_key_phones_sign_in(self):
        ask = [('press', 'Ask the owner'), ('type', 0, WHY), ('send',)]
        seen = self.last(ask, ask=[{'code': 'sign_in_again', 'says': 'You signed in a long time ago. Sign in again to go on.'}])
        self.assertEqual((seen['main'], seen['say']), ('Sign in', 'You signed in a long time ago. Sign in again to go on.'))
        text = 'This works only on a computer where you signed in with your key phone.'
        seen = self.last(ask, ask=[{'code': 'computer_only', 'says': text}])
        self.assertEqual((seen['main'], seen['say']), ('Read again', text))

    def test_a_yes_nobody_can_check_is_not_called_nothing(self):
        text = "We could not check that Ravi's full rights have ended. Call the person who runs the server."
        seen = self.last([('press', 'Approve'), ('wait', 5)], 'owner', waiting=[lists([ASKS]), lists([dict(ASKS, line=text)])], computer_change_status=[state('expired')])
        self.assertEqual((seen['main'], seen['say']), (f'{QUESTION}Reason: "{WHY}".{text}ApproveRefuse', ''))

    # ---------- the owner ----------
    def test_the_owner_reads_the_question_and_refuses(self):
        seen = self.last([('wait', 1)], 'owner', waiting=[lists([ASKS])])
        self.assertEqual((seen['main'], seen['buttons']), (f'{QUESTION}Reason: "{WHY}".ApproveRefuse', ['Approve', 'Refuse']))
        seen = self.last([('press', 'Refuse')], 'owner', waiting=[lists([ASKS]), lists()])
        self.assertEqual((self.calls[1]['method'], self.calls[1]['args'], seen['main']), ('finish', {'case': 'C1'}, ''))

    def test_the_owners_yes_goes_through_the_key_phone(self):
        shown = [('press', 'Approve')]
        seen = self.last(shown, 'owner', waiting=[lists([ASKS])])
        self.assertEqual((self.calls[1]['method'], self.calls[1]['args']), ('question', {'case': 'C1'}))
        self.assertEqual((seen['main'], seen['buttons']), (f'{QUESTION}Reason: "{WHY}".{CODE}Cancel', ['Cancel']))
        self.assertEqual(seen['qr'], ['data:image/svg+xml,%3Csvg%20onload%3D%22x()%22%3E%3C%2Fsvg%3E'])
        for status in (state('done', 'saved'), state('expired')):      # signed in the code's last second: it is open all the same
            seen = self.last(shown + [('wait', 5)], 'owner', waiting=[lists([ASKS]), lists((), [RUNS])], computer_change_status=[status])
            self.assertEqual((seen['main'], seen['say']), (f'{RUNS["line"]}Reason: "{WHY}".End full rights now', ''))
        for status, says in ((state('expired'), 'The time is over. Nothing was changed.'), (state('cancelled', 'not_me'), 'This change was stopped on your phone. Nothing was changed.'),
                             (state('cancelled', 'replaced'), 'You started another change, so this one was cancelled. Nothing was changed here.')):
            seen = self.last(shown + [('wait', 5)], 'owner', waiting=[lists([ASKS])], computer_change_status=[status])
            self.assertEqual((seen['say'], seen['buttons']), (says, ['Approve', 'Refuse']))
        seen = self.last(shown + [('press', 'Cancel')], 'owner', waiting=[lists([ASKS])])
        self.assertEqual((seen['say'], self.calls[-2]['method'], self.calls[-2]['http']), ('Cancelled. Nothing was changed.', 'computer_change_cancel', 'POST'))
        seen = self.last(shown + [('wait', 5)], 'owner', waiting=[lists([ASKS])], computer_change_status=['down'])
        self.assertEqual(seen['say'], 'No connection. Look on your phone to see if it was saved. This page looks again by itself.')

    def test_a_question_that_cannot_be_started(self):
        for code, says, buttons in (('case_closed', 'This question is closed.', ['Approve', 'Refuse']), ('sign_in_again', 'You signed in a long time ago. Sign in again to go on.', ['Sign in']),
                                    ('computer_only', 'This works only on a computer where you signed in with your key phone.', ['Read again'])):
            seen = self.last([('press', 'Approve')], 'owner', waiting=[lists([ASKS])], question=[{'code': code, 'says': says}])
            self.assertEqual((seen['say'], seen['buttons']), (says, buttons))

    def test_an_owner_who_is_an_administrator_sees_their_own_once(self):
        both = 'administrator owner'
        seen = self.last([('wait', 1)], both, mine=[mine(WAITS)], waiting=[lists([dict(ASKS, own=True)])])
        self.assertEqual(seen['buttons'], ['Take it back', 'Approve'], 'their own question: the yes, and no refusal of oneself')
        seen = self.last([('wait', 1)], both, mine=[mine(case('Open', OPENED))], waiting=[lists((), [dict(RUNS, own=True), dict(RUNS, name='C2')])])
        self.assertEqual(seen['buttons'], ['Open full rights', 'End full rights now', 'End full rights now'])


if __name__ == '__main__':
    unittest.main()
