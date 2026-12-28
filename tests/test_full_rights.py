"""Full rights in the sign-in service only for a while (owner, 27 December 2026; P28): `custom_hr/full_rights.py` (the business system) and
`integrations/authentik/full-rights/full_rights.py` (the sign-in service).

The business system's rules run here with their real signatures against a stand-in of the sign-in service that checks them with the policy's
own text. The policies themselves, the session's fixed end, the clean-up and the move run on a real authentik in
`integrations/authentik/full-rights/test_native.py` (`.github/workflows/full-rights-real.yml`). These here fail if anybody but the owner opens a
window, if one lasts longer than the setting or than its first sight here, if rewritten times or a rewritten list keep rights, if a removed administrator keeps it, if a window from the server or one nobody recorded is
not noticed, if changed rules are not told, or if a code reaches a person.
"""
import base64
import datetime
import importlib.util
import json
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from owner_site import A, B, C, OWNER, PERSON, OwnerSite, fake, gates, owner_hooks, ownership, presence, signin_service

from erpnext_drive_integrations.custom_hr import app_settings, computer_changes, content_guard, full_rights, full_rights_texts

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('full_rights_signin', ROOT / 'integrations/authentik/full-rights/full_rights.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
SAY = full_rights._say          # the tests of windows put a list in its place
UUID = '00000001-0000-4000-8000-000000000000'
WHY = 'connect the new mail program'
SITE = 'erp.example.com'
PROFILE = {'site': SITE, 'expect_base_url': 'https://sso.example.com', 'public_key': '', 'caller_group': 'ERP', 'staff_group': 'Staff', 'admin_group': 'authentik Admins',
           'passkey_providers': ['%08d-0000-4000-8000-000000000000' % n for n in (7, 8)], 'texts': {'title': 'T', 'refused': 'R', 'name': '{name} (x)'}}


class Service:
    """The sign-in service as the business system sees it: the account's record, the event log, the rules."""

    def __init__(self):
        self.state, self.down, self.there, self.calls = {}, False, True, []
        self.moved, self.refuses = True, False
        self.superusers, self.switched_on, self.deaf = ['anna', 'full-rights'], None, False
        self.events, self.rules = [], {'full-rights-swap': 'a', 'other': 'b'}
        text = tool.COMMAND_RULE.split('\n\n\ndef command')[0]
        self.proves = {'KEY': full_rights.public_key(), 'SITE': str(fake.local.site)}
        exec(compile(text, 'proven', 'exec'), self.proves)

    def call(self, method, path, data=None):
        if self.down:
            raise signin_service.Unavailable('down')
        name, _, query = path.partition('?')
        query = dict(urllib.parse.parse_qsl(query, keep_blank_values=True))
        if name == 'core/users/':
            rows = [{'username': 'full-rights', 'attributes': {'unformat_full_rights': json.loads(json.dumps(self.state))}, 'is_active': self.switched_on}]
            return {'results': rows if self.there else []}
        assert name == 'core/applications/full-rights-commands/check_access/', name
        minutes, issued = int(query['minutes']), int(query['issued'])
        if not self.proves['proven'](query['kind'], query['id'], query['person'], minutes, issued, query['proof']):
            return {'passing': False}
        self.calls.append((query['kind'], query['id'], minutes))
        if self.deaf:
            return {'passing': True}
        if query['kind'] == 'open':
            self.open(query['id'], minutes)
        elif self.refuses or query['kind'] == 'close-all' and not self.fits(query['id']):
            return {'passing': False}
        elif self.state.get('state') in ('open', 'used') and query['id'] != 'any' and full_rights._shown(self.state) != query['id']:
            return {'passing': False}
        else:
            if self.state.get('state') in ('open', 'used'):
                self.end('closed')
            self.switched_on = False
            self.there = True                            # the real account is found by its number and named again
            if query['kind'] == 'close-all' and self.moved:
                self.superusers = ['full-rights']
        return {'passing': True}

    def fits(self, number):
        done = self.state.get('done') or [{}]
        return self.state.get('state') in ('open', 'used') or not done[0] or number == full_rights._shown(done[0])

    def open(self, number, minutes, by='erp', reason=''):
        self.state = {**self.state, 'state': 'open', 'id': number, 'person': UUID, 'name': 'Anna', 'minutes': minutes, 'by': by, 'reason': reason,
                      'opened': ownership.now().isoformat(), 'start_by': (ownership.now() + datetime.timedelta(minutes=30)).isoformat(), 'before': {'people': [1]}}

    def use(self):
        self.state.update(state='used', used=ownership.now().isoformat(), until=(ownership.now() + datetime.timedelta(minutes=self.state['minutes'])).isoformat())

    def end(self, because, found=None):
        done = {key: self.state.get(key) for key in ('id', 'name', 'minutes', 'by', 'reason', 'opened', 'used', 'until')}
        done.update(ended=ownership.now().isoformat(), because=because, found=found or {}, compared=full_rights._digest(self.state.get('before')))
        self.state = {'state': 'closed', 'done': [done, *self.state.get('done', [])]}

    def pages(self, path):
        if self.down:
            raise signin_service.Unavailable('down')
        if path.startswith('core/users/'):
            return [{'username': name, 'is_superuser': True} for name in self.superusers] + ([] if 'is_superuser=true' in path else [{'username': 'bina', 'is_superuser': False}])
        if path.startswith('policies/expression/'):
            return [{'name': name, 'expression': text} for name, text in self.rules.items()]
        return sorted(self.events[::-1], key=lambda e: e['created'], reverse=True)

    def act(self, action, model=None, name='', user='full-rights'):
        self.events.append({'action': action, 'created': ownership.now().isoformat().replace('+00:00', 'Z'), 'user': {'username': user},
                            'context': {'model': {'model_name': model, 'name': name}} if model else {}})


class Windows(OwnerSite):
    def setUp(self):
        super().setUp()
        self.service, self.minutes, self.notes, self.told, self.queued = Service(), 30, [], [], []
        before = presence.setting
        for patch in (mock.patch.object(presence, 'setting', side_effect=lambda key: self.minutes if key == 'full_rights_minutes' else before(key)),
                      mock.patch.object(signin_service, '_client_call', side_effect=self.service.call),
                      mock.patch.object(signin_service, 'person', side_effect=lambda user: (1, {'uuid': UUID})),
                      mock.patch.object(full_rights, '_pages', side_effect=self.service.pages),
                      mock.patch.object(full_rights, '_note', side_effect=lambda *a: self.notes.append(a)),
                      mock.patch.object(full_rights, '_say', side_effect=lambda people, code, mail=True, **v: self.told.append((sorted(people), code, v)) or len(people)),
                      mock.patch.object(fake, 'enqueue', side_effect=lambda job, **_: self.queued.append(job), create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.world.committed['Full Rights Window'] = {}
        self.kept_here = {}
        for name, value in (('get_global', self.kept_here.get), ('set_global', self.kept_here.__setitem__)):
            patch = mock.patch.object(fake.db, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        self.make_owner()

    def later(self, **time):
        patch = mock.patch.object(gates, 'NOW', [gates.NOW[0] + datetime.timedelta(**time)])
        patch.start()
        self.addCleanup(patch.stop)

    def asked(self, by=A):
        with mock.patch.object(computer_changes, 'require_admin_computer', return_value=(by, {})):
            return self.done(by, full_rights.ask, WHY)['case']

    def opened(self, by=A):
        case = self.asked(by)
        self.done(OWNER, full_rights.decide, case, True)
        return case

    def row(self, case):
        self.world.rollback()
        return self.world.committed['Full Rights Window'][case]

    def tick(self):
        self.world.rollback()
        full_rights.tick()
        self.world.commit()

    def codes(self):
        return [code for _people, code, _values in self.told]

    # ---------- asking and answering ----------
    def test_the_owner_opens_it_for_thirty_minutes(self):
        case = self.asked()
        self.assertEqual((self.service.calls, self.codes()), ([], ['notice_full_rights_asked']), 'asking opens nothing')
        answer = self.done(OWNER, full_rights.decide, case, True)
        self.assertEqual((answer['state'], self.service.calls), ('Open', [('open', case, 30)]))
        self.assertIn(([A], 'notice_full_rights_opened', {'minutes': 30}), self.told)
        self.assertNotIn('question', self.row(case))
        self.assertIn(('open', case), self.notes)
        self.assertEqual(self.row(case)['reason'], WHY)

    def test_who_may_ask_and_who_may_answer(self):
        self.act(PERSON)
        self.assertEqual(self.code(full_rights.ask, WHY), 'administrator_unknown')
        with mock.patch.object(computer_changes, 'require_admin_computer', return_value=(A, {})):
            self.act(A)
            self.assertEqual(self.code(full_rights.ask, ' '), 'reason_needed')
            case = self.asked()
            self.act(A)
            self.assertEqual(self.code(full_rights.ask, WHY), 'case_waits_already')
        for user in (A, B, PERSON):
            self.act(user)
            self.assertEqual(self.code(full_rights.decide, case, True), 'owner_only', user)
            self.act(user)
            self.assertEqual(self.code(full_rights.waiting), 'owner_only', user)
        self.act(B)
        self.assertEqual(self.code(full_rights.finish, case), 'case_unknown', 'another administrator ends nothing')
        self.done(OWNER, full_rights.decide, case, False)
        self.act(OWNER)
        self.assertEqual(self.code(full_rights.decide, case, True), 'case_closed', 'answered once')
        self.assertEqual(self.service.calls, [])

    def test_the_minutes_stay_between_ten_and_sixty(self):
        for given, sent in ((5, 10), (45, 45), (500, 60)):
            self.minutes = given
            case = self.opened()
            self.assertEqual(self.service.calls[-1], ('open', case, sent))
            self.done(A, full_rights.finish, case)
        setting = next(s for s in app_settings.SETTINGS if s.key == 'full_rights_minutes')
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), (30, tool.LEAST, tool.MOST, True))
        self.assertEqual((full_rights.LEAST, full_rights.MOST, full_rights.START_MINUTES), (tool.LEAST, tool.MOST, tool.START_MINUTES))

    def test_a_removed_administrator_gets_nothing(self):
        case = self.asked()
        with mock.patch.object(ownership, 'current', return_value=dict(self.state(), admins=[B])):
            self.act(OWNER)
            self.assertEqual(self.code(full_rights._decide, case, True), 'administrator_unknown')
        self.assertEqual(self.service.calls, [])

    def test_a_sign_in_service_that_is_down_or_says_no_opens_nothing(self):
        case = self.asked()
        self.service.down = True
        self.act(OWNER)
        self.assertEqual(self.code(full_rights.decide, case, True), 'signin_unavailable')
        self.service.down = False
        self.service.proves['KEY'] = base64.b64encode(b'1' * 32).decode()
        self.act(OWNER)
        self.assertEqual(self.code(full_rights.decide, case, True), 'signin_unavailable', 'a signature it does not accept')
        self.assertEqual((self.row(case)['state'], self.service.state), ('Waiting', {}))

    def test_only_one_window_at_a_time(self):
        self.opened()
        case = self.asked(B)
        self.act(OWNER)
        self.assertEqual(self.code(full_rights.decide, case, True), 'window_open_already')

    def test_the_question_on_the_owners_computer(self):
        case, kept = self.asked(), []
        with mock.patch.object(computer_changes, 'require_admin_computer', side_effect=lambda owner=False: (OWNER, 'r') if owner else None), \
                mock.patch.object(computer_changes, 'keep', side_effect=lambda *a: kept.append(a)):
            self.act(OWNER, 'qr')
            full_rights.question(case)
        _owner, _record, page, key, before, asked, reason = kept[0]
        self.assertEqual((page, before, reason), ('full_rights', '', WHY))
        self.assertEqual(asked, f'Give Anna full rights in the sign-in service for 30 minutes?\n({A})')
        self.assertEqual(self.done(OWNER, full_rights.waiting)['waiting'][0]['question'] + f'\n({A})', asked)
        self.assertIn(page, computer_changes.CARRIED)
        self.assertIs(computer_changes._carrier(page), full_rights)
        change = types.SimpleNamespace(setting_page=page, setting_key=key, new_value=asked)
        self.minutes = 60
        self.act(OWNER)
        self.assertNotEqual(self.code(full_rights.approve, change, OWNER, ''), 'done', 'other minutes than the phone showed')
        self.minutes = 30
        self.act(A)
        self.assertEqual(self.code(full_rights.approve, change, A, ''), 'owner_only')
        self.act(OWNER)
        self.assertEqual(full_rights.approve(change, OWNER, '')['code'], 'done')
        self.assertEqual(self.service.calls, [('open', case, 30)])

    # ---------- the end ----------
    def test_what_was_done_is_told_after_the_end(self):
        case = self.opened()
        self.service.act('model_created', 'user', 'Before', user='somebody')
        self.service.use()
        self.service.act('login')
        self.service.act('model_updated', 'group', 'Friends')
        self.service.act('model_created', 'invitation', 'enroll-1')
        self.later(minutes=6)
        self.tick()
        self.assertEqual((self.row(case)['state'], bool(self.row(case)['used_at'])), ('Open', True), 'before its end it stays')
        self.later(minutes=25)
        self.tick()
        row = self.row(case)
        report = json.loads(row['report'])
        self.assertEqual((row['state'], self.service.calls[-1]), ('Ended', ('close', 'any', 0)))
        self.assertEqual([(a['what'], a['thing']) for a in report['acts']], [('model_updated', 'group Friends'), ('model_created', 'invitation enroll-1')])
        self.assertEqual((report['changed'], self.codes()[-1]), ([], 'notice_full_rights_open_others'), 'that it ended is no message')
        line = [int(ownership.now().timestamp()), 'line_full_rights_ended', {'name': 'Anna', 'count': 2, 'links': ''}, case]
        now, week = ownership.now(), datetime.timedelta(days=7)
        self.assertEqual(full_rights.report_lines(now - week, now + week), [line], 'the Monday report has it')
        self.assertEqual((full_rights.report_lines(now - week, now), full_rights.report_lines(now + week, now + 2 * week)), ([], []))
        from erpnext_drive_integrations.admin_record import rules as record_rules
        for count, said in ((4, '4 changes were made.'), (1, '1 change was made.'), (0, 'Nothing was changed.')):
            self.assertEqual(record_rules.said([(now, line[1], {'name': 'Ravi', 'count': count, 'links': ''})])[0]['lines'],
                             [f"{record_rules.moment(now)}: Ravi's full rights have ended. {said}"])
        self.assertIn('erpnext_drive_integrations.custom_hr.full_rights.report_lines', owner_hooks.admin_record_told)
        self.assertEqual(self.queued, [content_guard.__name__ + '.compare'], 'the comparison follows at once')

    def test_what_was_left_behind_and_changed_rules_are_told(self):
        case = self.opened()
        self.service.use()
        self.service.rules['full-rights-swap'] = 'no end'
        self.service.end('time', {'people': ['mallory'], 'sessions': 1})
        self.tick()
        report = json.loads(self.row(case)['report'])
        self.assertEqual((report['found']['people'], report['changed']), (['mallory'], ['rules']))
        self.assertEqual(self.codes()[-1:], ['notice_full_rights_found'])

    def test_somebody_added_to_the_record_of_before_is_told(self):
        for early in (True, False):
            case = self.opened()
            self.service.use()
            self.service.state['before']['people'].append(99)       # so the clean-up would leave this person their rights
            if early:
                self.tick()
                self.service.state['before']['people'].remove(99)
            self.done(A, full_rights.finish, case)
            self.assertEqual(json.loads(self.row(case)['report'])['changed'], ['before'])
            self.assertEqual(self.told[-1][1], 'notice_full_rights_found')

    def test_a_list_changed_and_ended_between_two_looks_is_told(self):
        for spoil in (lambda s: s.state['before']['people'].append(99), None):
            self.told.clear()
            case = self.opened()
            self.service.use()
            self.tick()
            if spoil:
                spoil(self.service)
            self.service.end('time')                     # there, by its own rule, before the next look here
            if not spoil:
                del self.service.state['done'][0]['compared']
            self.later(minutes=5)
            self.tick()
            self.assertEqual(json.loads(self.row(case)['report'])['changed'], ['before'])
            self.assertIn('notice_full_rights_found', self.codes())

    def test_an_end_nobody_sees_is_told_every_day(self):
        self.opened()
        self.service.use()
        self.service.deaf = True                         # its rules were changed: it says yes and does nothing
        said = lambda: self.codes().count('notice_full_rights_not_checked')
        self.later(minutes=61)
        for hours, times in ((0, 1), (2, 1), (21, 1), (2, 2), (23, 2), (2, 3)):
            self.later(hours=hours)
            self.tick()
            self.assertEqual(said(), times)
        self.assertIn('notice_full_rights_not_checked', full_rights_texts.WARNINGS)

    def test_a_window_without_a_record_that_does_not_end_is_told_too(self):
        self.service.open('CASE-77', 30)
        self.service.deaf = True
        for hours, times in ((0, 1), (1, 1), (24, 2)):
            self.later(hours=hours)
            self.tick()
            self.assertEqual(self.codes().count('notice_full_rights_not_checked'), times)

    def test_a_record_that_was_wiped_is_told(self):
        case = self.opened()
        self.service.state = {}
        self.tick()
        self.assertEqual(json.loads(self.row(case)['report'])['changed'], ['record'])
        self.assertIn('notice_full_rights_found', self.codes())

    def test_a_longer_end_written_there_does_not_count_here(self):
        case = self.opened()
        self.service.use()
        self.service.state['until'] = (ownership.now() + datetime.timedelta(days=3)).isoformat()
        self.later(minutes=61)
        self.tick()
        self.assertEqual((self.row(case)['state'], self.service.calls[-1][0]), ('Ended', 'close'))

    def test_an_administrator_who_is_removed_or_paused_loses_it(self):
        case = self.opened()
        self.service.use()
        with mock.patch.object(full_rights, '_counts', return_value=False):
            self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')
        state = self.state()
        with mock.patch.object(ownership, 'readable', return_value=dict(state, paused={A: {}})):
            self.assertFalse(full_rights._counts(A))
        self.assertTrue(full_rights._counts(A))

    def test_the_administrator_or_the_owner_ends_it_early(self):
        for who in (A, OWNER):
            case = self.opened()
            self.done(who, full_rights.finish, case)
            self.assertEqual((self.row(case)['state'], self.service.state['state']), ('Ended', 'closed'))

    def test_a_silent_sign_in_service_is_told_once_and_ended_later(self):
        case = self.opened()
        self.service.use()
        self.service.down = True
        self.later(minutes=80)
        self.tick()
        self.tick()
        self.assertEqual((self.row(case)['state'], self.codes().count('notice_full_rights_not_checked')), ('Open', 1))
        self.service.down = False
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')

    def test_a_window_from_the_server_is_told_with_its_reason(self):
        self.service.open('server-1', 30, 'server', 'business system down')
        self.tick()
        self.tick()
        self.assertEqual([(c, v) for _p, c, v in self.told], [('notice_full_rights_server', {'name': 'Anna', 'reason': 'business system down'}),
                                                              ('notice_full_rights_open_others', {'name': 'Anna', 'minutes': 30})])
        self.service.use()
        self.service.end('server')
        self.service.open('server-2', 30, 'server', 'again')      # opened and closed while this system was down
        self.service.end('time')
        self.tick()
        self.assertEqual(self.codes().count('notice_full_rights_server'), 2)
        self.assertEqual({r['state'] for r in self.world.committed['Full Rights Window'].values()}, {'Ended'})
        self.assertFalse([c for c in self.service.calls if c[0] == 'open'])

    # ---------- what somebody with the rights writes on the account ----------
    def forged(self, **more):
        self.service.use()
        self.service.state.update({'id': 'server-made-up', 'by': 'server', 'state': 'open', 'opened': '2099-01-01T00:00:00+00:00',
                                   'start_by': '2099-01-01T00:30:00+00:00', 'minutes': 525600} | more)

    def test_a_made_up_window_for_a_year_is_closed_at_once(self):
        case = self.opened()
        self.forged()
        self.tick()
        self.assertEqual((self.service.state['state'], self.row(case)['state']), ('closed', 'Ended'))
        self.assertEqual(json.loads(self.row(case)['report'])['changed'], ['record'])

    def test_a_made_up_window_with_nothing_open_here_is_closed_at_once(self):
        for more in ({}, {'minutes': 30}, {'minutes': 30, 'start_by': None}, {'minutes': '30', 'start_by': ownership.now().isoformat()},
                     {'minutes': 60, 'state': 'used', 'start_by': ownership.now().isoformat(), 'until': '2099-01-01T00:00:00+00:00'}):
            self.service.open('server-y', 30, 'server')
            self.forged(**{'id': f'server-{len(self.service.calls)}'} | more)
            self.tick()
            self.assertEqual(self.service.state['state'], 'closed', more)

    def test_the_end_counts_from_the_first_sight(self):
        self.service.open('server-x', 60, 'server')
        self.service.use()
        self.tick()
        for _ in range(4):                     # within the limits each time, but always moved on
            self.later(minutes=25)
            self.service.state.update(opened=ownership.now().isoformat(), start_by=ownership.now().isoformat(), used=ownership.now().isoformat(),
                                      until=(ownership.now() + datetime.timedelta(minutes=55)).isoformat())
            self.tick()
        self.assertEqual(self.service.state['state'], 'closed')

    def test_a_new_number_every_time_does_not_start_a_new_count(self):
        """Who has the rights writes a new window and says that the old one ended properly."""
        for step in (5, 25):
            with self.subTest(step):
                self.service.open(f'server-{step}-0', 30, 'server')
                self.service.use()
                began, minutes = gates.NOW[0], 0
                while self.service.state['state'] in ('open', 'used') and minutes < 600:
                    self.tick()
                    if self.service.state['state'] == 'closed':
                        break
                    minutes += step
                    self.later(minutes=step)
                    old = dict({k: v for k, v in self.service.state.items() if k != 'done'}, ended=ownership.now().isoformat(), because='closed', found={})
                    now = ownership.now()
                    self.service.state.update(id=f'server-{step}-{minutes}', done=[old, *self.service.state.get('done', [])][:10], opened=now.isoformat(),
                                              start_by=now.isoformat(), used=now.isoformat(), until=(now + datetime.timedelta(minutes=30)).isoformat())
                self.assertLessEqual(minutes, step, 'ended at the first tick that sees another number')
                self.assertEqual(self.service.state['state'], 'closed')
                self.assertGreaterEqual(gates.NOW[0], began)
                self.tick()
                self.assertFalse([r for r in self.world.committed['Full Rights Window'].values() if r['state'] == 'Open'], 'both are ended here')

    def test_the_count_runs_whatever_the_account_shows(self):
        self.opened()
        self.service.use()
        self.assertTrue(self.kept_here['full_rights_until'])
        self.later(minutes=61)
        with mock.patch.object(full_rights, '_rows', return_value=[]), mock.patch.object(full_rights, '_from_the_server', side_effect=lambda kept: kept):
            self.tick()                                  # as if no row of it were left here
        self.assertEqual((self.service.state['state'], self.kept_here['full_rights_until']), ('closed', None))

    def test_a_window_that_ended_makes_room_for_the_next(self):
        first = self.opened()
        self.service.use()
        self.service.end('time')                         # there, before the next tick here
        second = self.opened(B)
        self.assertEqual((self.row(first)['state'], self.row(second)['state']), ('Ended', 'Open'))
        self.tick()
        self.assertEqual((self.row(second)['state'], self.service.state['state']), ('Open', 'open'), 'an approved window is not taken for a wrong one')

    def test_an_account_with_another_name_is_ended_all_the_same(self):
        case = self.opened()
        self.service.use()
        self.service.there = False                       # renamed: nobody of that name stands there, the window goes on
        self.tick()
        self.assertEqual((self.service.state['state'], self.row(case)['state'], self.kept_here['full_rights_until']), ('closed', 'Ended', None))

    def test_an_account_that_cannot_be_read_is_ended_at_the_limit(self):
        self.opened()
        self.service.use()
        with mock.patch.object(full_rights, 'standing', side_effect=signin_service.Unavailable('too large')):
            self.tick()
            self.assertEqual(self.service.state['state'], 'used')
            self.later(minutes=61)
            self.tick()
        self.assertEqual(self.service.state['state'], 'closed')

    def test_an_end_that_was_refused_is_told_at_once_and_counts_as_open(self):
        case = self.opened()
        self.service.use()
        self.service.there, self.service.refuses = False, True
        self.tick()
        self.tick()
        self.assertEqual((self.row(case)['state'], self.codes().count('notice_full_rights_not_checked')), ('Open', 1))
        self.assertTrue(self.kept_here['full_rights_until'])

    def test_an_account_that_looks_closed_does_not_stop_the_count(self):
        """Only an end this system asked for itself counts as a break."""
        self.kept_here['full_rights_until'] = (ownership.now() + datetime.timedelta(minutes=40)).isoformat()
        self.service.state = {'state': 'closed', 'done': []}
        self.service.refuses = True
        self.tick()
        self.assertTrue(self.kept_here['full_rights_until'])
        self.service.refuses = False
        self.tick()
        self.assertIsNone(self.kept_here['full_rights_until'])

    def test_an_odd_number_or_event_there_does_not_stop_the_end(self):
        for odd in ({'id': {'a': 1}}, {'id': 'x' * 300}, {'id': ''}, {'used': 'x'}, {'until': '2026-12-27T12:00:00'}, {'done': [5, {'id': 7, 'found': 'x'}]}, {'name': ['x']}):
            case = self.opened()
            self.service.use()
            self.service.events.append({'created': ownership.now().isoformat(), 'user': 'odd', 'context': ['odd'], 'action': None})
            self.service.state.update(odd)
            self.later(minutes=61)
            self.tick()
            self.assertEqual((self.row(case)['state'], self.service.state['state']), ('Ended', 'closed'), odd)

    def test_a_form_nobody_thought_of_ends_what_is_open(self):
        self.opened()
        with mock.patch.object(full_rights, '_outside', side_effect=TypeError('odd')), mock.patch.object(fake, 'log_error', create=True):
            self.tick()
        self.assertEqual((self.service.state['state'], self.codes()[-1]), ('closed', 'notice_full_rights_not_checked'))

    def test_a_copy_of_this_site_signs_nothing_that_counts(self):
        case = self.asked()
        with mock.patch.object(full_rights, 'site', return_value='test.example.com'):
            self.act(OWNER)
            self.assertEqual(self.code(full_rights.decide, case, True), 'signin_unavailable')
        self.assertNotIn('open', [c[0] for c in self.service.calls])

    def test_a_record_that_cannot_be_read_stops_nothing(self):
        case = self.opened()
        self.service.state = {'state': 'used', 'id': case, 'done': 'x', 'until': 7, 'used': [], 'minutes': None}
        self.tick()
        self.assertEqual((self.row(case)['state'], self.service.state['state']), ('Ended', 'closed'))

    def test_an_end_that_did_nothing_is_told_at_once(self):
        case = self.opened()
        self.service.use()
        self.service.deaf = True
        self.later(minutes=61)
        self.tick()
        self.tick()
        self.assertEqual((self.row(case)['state'], self.codes().count('notice_full_rights_not_checked')), ('Open', 1))
        self.service.deaf = False
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')

    def test_an_account_that_is_on_without_a_window_is_ended(self):
        self.service.switched_on = True
        self.tick()
        self.assertEqual((self.service.switched_on, self.codes()), (False, ['notice_full_rights_unknown']))

    # ---------- after the move ----------
    def test_the_move_is_remembered_here_and_the_end_takes_everybody(self):
        self.tick()
        self.assertFalse(full_rights._moved(), 'today\'s administrators still have the rights')
        self.service.superusers = ['full-rights']
        case = self.opened()
        self.service.superusers.append('mallory')
        self.tick()
        self.assertFalse(full_rights._moved(), 'never decided while a window is open')
        self.done(A, full_rights.finish, case)
        self.assertEqual({c[0] for c in self.service.calls}, {'open', 'close'})
        self.service.superusers = ['full-rights']
        self.tick()
        self.assertTrue(full_rights._moved())
        case = self.opened()
        self.service.superusers.append('mallory')
        self.service.state['before'] = {'people': [1, 99]}
        self.done(A, full_rights.finish, case)
        self.assertEqual((self.service.calls[-1][0], self.service.superusers), ('close-all', ['full-rights']))

    def test_a_window_the_sign_in_service_ended_itself_is_cleaned_again(self):
        self.kept_here['full_rights_moved'] = '1'
        self.service.superusers = ['full-rights']
        case = self.opened()
        self.service.superusers.append('mallory')
        self.service.use()
        self.service.end('time')
        self.tick()
        self.assertEqual((self.service.calls[-1], self.service.superusers), (('close-all', case, 0), ['full-rights']))
        self.assertEqual(self.row(case)['state'], 'Ended')

    def test_nothing_opens_while_somebody_else_has_full_rights(self):
        # Also when `back` was made and `forget_move` forgotten, or this system came back from an old copy.
        self.kept_here['full_rights_moved'] = '1'
        case = self.asked()
        self.act(OWNER)
        self.assertEqual(self.code(full_rights.decide, case, True), 'others_have_full_rights')
        self.assertEqual((self.service.calls, self.service.superusers), ([], ['anna', 'full-rights']))
        self.tick()
        self.assertEqual(self.service.superusers, ['anna', 'full-rights'], 'and nobody loses anything')
        self.service.superusers = ['full-rights']
        self.assertEqual(self.done(OWNER, full_rights.decide, case, True)['state'], 'Open')

    def test_after_the_move_the_owner_hears_once_of_anybody_else_with_full_rights(self):
        self.kept_here['full_rights_moved'] = '1'
        said = lambda: [', '.join(v['names']) for _p, code, v in self.told if code == 'notice_full_rights_others']
        self.service.superusers = ['full-rights']
        self.tick()
        self.assertEqual(said(), [])
        self.service.superusers.append('mallory')
        self.tick()
        self.tick()
        self.assertEqual(said(), ['mallory'])
        self.service.superusers.append('helper')
        self.tick()
        self.service.superusers = ['full-rights']
        self.tick()
        self.service.superusers.append('mallory')
        self.tick()
        self.assertEqual(said(), ['mallory', 'helper, mallory', 'mallory'])

    def test_the_way_back(self):
        self.kept_here['full_rights_moved'] = '1'
        self.service.superusers = ['full-rights']
        self.act(OWNER)
        self.assertIn('not forgotten', full_rights.forget_move())
        self.assertTrue(full_rights._moved())
        self.service.superusers = ['anna', 'full-rights']
        self.assertEqual(full_rights.forget_move(), 'forgotten')
        self.assertFalse(full_rights._moved())

    def test_who_is_an_administrator_after_the_move(self):
        self.act(OWNER)
        self.assertFalse(full_rights.administers(A), 'before the move the sign-in service says it itself')
        self.kept_here['full_rights_moved'] = '1'
        self.assertTrue(full_rights.administers(A.upper()))
        self.assertFalse(full_rights.administers(PERSON))
        self.assertIn('*', content_guard.person({'pk': 1, 'uuid': UUID, 'groups_obj': [{'name': 'authentik Admins'}]}, set())['groups'])

    # ---------- who hears of it ----------
    def test_open_links_are_named_and_those_for_the_mighty_apart(self):
        case = self.opened()
        self.service.use()
        link = lambda who, admin=False: {'kind': 'recovery link', 'for': who, 'admin': admin, 'new': True, 'by': ''}
        self.service.end('time', {'links': [link('ravi@x'), link(OWNER.upper()), link('chief@x', True), link(B)]})
        self.tick()
        told = {code: values for _people, code, values in self.told}
        line = full_rights.report_lines(ownership.now() - datetime.timedelta(days=1), ownership.now() + datetime.timedelta(days=1))[0]
        self.assertEqual(line[2]['links'], ', '.join(sorted(['ravi@x', OWNER.upper(), 'chief@x', B])))
        self.assertEqual(told['notice_full_rights_link']['links'], [OWNER.upper(), 'Bina', 'chief@x'])
        self.assertEqual(len(json.loads(self.row(case)['report'])['links']), 4)
        self.assertNotIn('notice_full_rights_found', told, 'one event, one message')
        self.assertEqual(self.codes().count('notice_full_rights_link'), 1)
        self.told.clear()
        self.opened()
        self.service.end('time', {'links': [link('ravi@x')]})
        self.tick()
        self.assertNotIn('notice_full_rights_found', self.codes(), 'an invitation for anybody else is only listed')

    def test_changed_steps_and_roles_are_told(self):
        for found in ({'setup': ['changed flow Welcome']}, {'roles': ['Helpers: view_user']}, {'administrators': ['mallory']}, {'late': {'people': ['mallory']}}):
            self.told.clear()
            self.opened()
            self.service.end('time', found)
            self.tick()
            self.assertIn('notice_full_rights_found', self.codes(), found)

    def test_the_other_administrators_hear_of_every_window(self):
        self.opened()
        self.assertIn(([B, C], 'notice_full_rights_open_others', {'name': 'Anna', 'minutes': 30}), self.told)
        self.done(A, full_rights.finish, next(iter(self.world.committed['Full Rights Window'])))
        self.told.clear()
        with mock.patch.object(ownership, 'readable', return_value=dict(self.state(), admins=[A, B, OWNER], paused={})):
            full_rights._tell_the_others(OWNER, 'Owner', 30)
        self.assertEqual(self.told[0][0], sorted([A, B]), 'also when the owner answered their own question')

    def test_while_an_administrator_moves_data_only_warnings_go_out(self):
        from erpnext_drive_integrations.custom_hr import personal_window
        with mock.patch.object(personal_window, 'quiet', side_effect=lambda actor=None: actor == A, create=True):
            self.opened()
            self.assertEqual(self.codes(), ['notice_full_rights_opened'], 'only the answer to their own question')
            self.service.use()
            self.service.end('time', {'links': [{'kind': 'recovery link', 'for': B, 'admin': True}]})
            self.tick()
            self.assertEqual(self.codes()[1:], ['notice_full_rights_link'])
            self.told.clear()
            self.opened(B)
            self.assertEqual(self.codes(), ['notice_full_rights_asked', 'notice_full_rights_opened', 'notice_full_rights_open_others'], "another one's window is no reason")

    def test_the_owner_is_not_among_the_others(self):
        with mock.patch.object(ownership, 'readable', return_value=dict(self.state(), admins=[A, B, OWNER], paused={})):
            full_rights._tell_the_others(A, 'Anna', 30)
        self.assertEqual([people for people, _code, _values in self.told], [[B]])

    def test_a_window_that_is_over_is_not_told_as_open(self):
        self.service.open('server-1', 30, 'server', 'x' * 500)
        self.service.end('time')
        self.tick()
        self.tick()
        self.assertEqual(self.codes(), ['notice_full_rights_server'])
        self.assertEqual(len(self.told[0][2]['reason']), 280)

    def test_nothing_was_opened_is_true(self):
        """The sign-in service opened it and could not be read afterwards: it is closed again before the owner reads that."""
        case, real, reads = self.asked(), full_rights.standing, []

        def standing():
            reads.append(1)
            if len(reads) == 2:
                raise signin_service.Unavailable('down')
            return real()
        self.act(OWNER)
        with mock.patch.object(full_rights, 'standing', side_effect=standing):
            self.assertEqual(self.code(full_rights.decide, case, True), 'signin_unavailable')
        self.assertEqual(([kind for kind, _id, _m in self.service.calls], self.service.state['state']), (['open', 'close'], 'closed'))

    def approve_without_an_answer(self, after):
        """The sign-in service opens it and its answer is lost; `after`: what the service does from then on."""
        case, call = self.asked(), self.service.call

        def lose(method, path, data=None):
            answer = call(method, path, data)
            if 'kind=open' in path:
                after()
                raise signin_service.Unavailable('no answer')
            return answer
        said = []
        self.act(OWNER)
        with mock.patch.object(signin_service, '_client_call', side_effect=lose), \
                mock.patch.object(presence, 'refuse', side_effect=lambda text, code, exc: said.append((text, code)) or (_ for _ in ()).throw(exc(code))), \
                self.assertRaises(Exception):
            full_rights.decide(case, True)
        self.world.rollback()
        self.assertEqual((said[0][1], self.row(case)['state']), ('signin_unavailable', 'Waiting'))
        return case, said[0][0]

    def test_an_answer_that_was_lost_says_only_what_is_known(self):
        case, said = self.approve_without_an_answer(lambda: None)
        self.assertEqual((said, self.service.state['state']), ('This did not work. Nothing was opened. Try again in a few minutes.', 'closed'), 'closed again, and looked')
        self.act(OWNER, 'qr')
        self.assertIsNone(full_rights.waiting()['waiting'][0]['line'])
        self.done(A, full_rights.finish, case)
        case, said = self.approve_without_an_answer(lambda: setattr(self.service, 'down', True))
        unknown = "We could not check that Anna's full rights have ended. Call the person who runs the server."
        self.assertEqual((said, self.service.state['state']), (unknown, 'open'))
        self.act(OWNER, 'qr')
        self.assertEqual(full_rights.waiting()['waiting'][0]['line'], unknown)
        self.act(A)
        self.assertEqual(self.code(full_rights.finish, case), 'signin_unavailable', 'taking it back says nothing untrue either')
        self.service.down = False
        self.tick()
        self.assertEqual(self.service.state['state'], 'closed')
        self.assertNotIn('notice_full_rights_unknown', self.codes(), 'the owner did say yes to it')
        self.act(OWNER, 'qr')
        self.assertIsNone(full_rights.waiting()['waiting'][0]['line'])

    def test_an_account_that_is_gone_says_nothing(self):
        _case, said = self.approve_without_an_answer(lambda: vars(self.service).update(there=False, deaf=True))
        self.assertRegex(said, '^We could not check that ')

    def test_the_owners_list_needs_the_own_computer_and_the_phone_has_its_own(self):
        from erpnext_drive_integrations.custom_hr import full_rights_api
        self.asked()
        self.act(OWNER)
        with mock.patch.object(computer_changes, 'require_admin_computer', side_effect=fake.PermissionError('sign_in_again')) as check:
            with self.assertRaises(fake.PermissionError):
                full_rights_api.waiting()
            check.assert_called_once_with(owner=True)
            self.assertEqual(len(full_rights_api.owner_full_rights_list()['waiting']), 1)
        self.act(A)
        with mock.patch.object(computer_changes, 'require_admin_computer', return_value=(A, {})):
            self.assertEqual(self.code(full_rights_api.waiting), 'owner_only')

    def test_a_lost_answer_hides_no_use(self):
        self.approve_without_an_answer(lambda: setattr(self.service, 'down', True))
        self.service.down = False
        self.service.use()
        self.tick()
        self.assertEqual((self.service.state['state'], self.codes().count('notice_full_rights_unknown')), ('closed', 1))

    def test_a_question_whose_answer_was_lost_is_taken_back_with_what_it_opened(self):
        case, _said = self.approve_without_an_answer(lambda: setattr(self.service, 'down', True))
        self.service.down = False
        self.assertEqual(self.done(A, full_rights.finish, case)['state'], 'Ended')
        self.assertEqual(self.service.state['state'], 'closed')

    def test_asking_needs_the_own_computer(self):
        for code in ('computer_only', 'sign_in_again'):
            self.act(A)
            with mock.patch.object(computer_changes, 'require_admin_computer', side_effect=fake.PermissionError(code)) as check, self.assertRaises(fake.PermissionError):
                full_rights.ask(WHY)
            check.assert_called_once_with()
        self.assertEqual(self.world.committed['Full Rights Window'], {})
        case = self.asked()
        with mock.patch.object(computer_changes, 'require_admin_computer', side_effect=AssertionError('only asking')):
            self.act(A)
            self.assertEqual(len(full_rights.mine()['cases']), 1)
            self.assertEqual(self.done(A, full_rights.finish, case)['state'], 'Ended')

    def test_an_early_end_that_fails_does_not_say_that_nothing_was_opened(self):
        case = self.opened()
        self.service.down, said = True, []
        self.act(A)
        with mock.patch.object(presence, 'refuse', side_effect=lambda text, code, exc: said.append((text, code)) or (_ for _ in ()).throw(exc(code))), \
                self.assertRaises(Exception):
            full_rights.finish(case)
        self.assertEqual(said[0][1], 'signin_unavailable')
        self.assertRegex(said[0][0], r"^We could not check that .+'s full rights have ended\. Call the person who runs the server\.$")

    # ---------- the space inside our own window ----------
    @staticmethod
    def signed_in_as(sid):
        return mock.patch.object(full_rights, '_this_signin', return_value=sid)

    def says(self, case, by=A, sid='desk-1'):
        """The Desk of this sign-in says that it has the space open."""
        with self.signed_in_as(sid):
            return self.done(by, full_rights.space, case)

    def signs_out(self, by=A, sid='desk-1'):
        self.act(by)
        with self.signed_in_as(sid):
            full_rights.signed_out()
        self.world.commit()

    def test_the_time_left_is_there_at_once(self):
        case = self.opened()
        self.assertEqual((self.says(case)['state'], self.says(case)['left_s']), ('Open', None), 'nobody has signed in there yet')
        self.service.use()
        self.assertEqual(self.says(case)['left_s'], 30 * 60, 'without the five-minute look')
        self.later(minutes=10)
        self.assertEqual(self.says(case)['left_s'], 20 * 60)
        self.later(minutes=20)
        self.assertEqual((self.says(case)['state'], self.row(case)['state'], self.service.state['state']), ('Ended', 'Ended', 'closed'))

    def test_only_its_own_administrator_can_say_so(self):
        case = self.opened()
        self.act(B)
        with self.signed_in_as('desk-2'):
            self.assertEqual(self.code(full_rights.space, case), 'case_unknown')
        self.act(OWNER)
        with self.signed_in_as('desk-3'):
            self.assertEqual(self.code(full_rights.space, case), 'case_unknown', 'the owner has no space for it either')

    def test_the_desks_sign_out_ends_them_at_the_sign_in_service(self):
        case = self.opened()
        self.service.use()
        self.says(case)
        self.signs_out(sid='another-computer')
        self.assertFalse(self.queued, 'the same person elsewhere')
        self.act(A)
        with self.signed_in_as('desk-1'):
            full_rights.signed_out(types.SimpleNamespace(user=PERSON))
        self.assertFalse(self.queued, 'somebody else, signed out from here')
        self.signs_out()
        self.assertEqual(self.queued, ['erpnext_drive_integrations.custom_hr.full_rights.end_wanted'])
        self.assertEqual(self.row(case)['state'], 'Open', 'the sign-out itself waits for nothing')
        full_rights.end_wanted(case)
        self.world.commit()
        self.assertEqual((self.row(case)['state'], self.service.state['state']), ('Ended', 'closed'))

    def test_a_sign_out_while_the_sign_in_service_is_silent(self):
        case = self.opened()
        self.service.use()
        self.says(case)
        self.service.down = True
        self.signs_out()
        full_rights.end_wanted(case)
        self.world.commit()
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Open')
        self.assertEqual(self.says(case)['state'], 'Ended', 'and no Desk goes on with it')
        self.service.down = False
        self.tick()
        self.assertEqual((self.row(case)['state'], self.service.state['state']), ('Ended', 'closed'))

    def test_a_sign_out_never_fails_here(self):
        case = self.opened()
        self.says(case)
        with mock.patch.object(full_rights, '_rows', side_effect=RuntimeError('x')):
            self.signs_out()
        with mock.patch.object(fake, 'enqueue', side_effect=RuntimeError('no queue'), create=True):
            self.signs_out()
        self.tick()
        self.later(minutes=5)
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended', 'no job could: the silence does it')

    def test_a_sign_out_waits_for_no_row(self):
        case = self.opened()
        self.says(case)
        with mock.patch.object(full_rights, '_set', side_effect=AssertionError('the row may be held')), mock.patch.object(full_rights, '_locked', side_effect=AssertionError('the row may be held')):
            self.signs_out()
        self.assertEqual(self.queued, [full_rights.JOB])

    def test_a_desk_that_says_nothing_any_more_ends_them(self):
        case = self.opened()
        self.service.use()
        self.tick()
        self.says(case)
        self.later(minutes=4)
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Open')
        self.later(minutes=1)
        self.tick()
        self.assertEqual((self.row(case)['state'], self.service.state['state']), ('Ended', 'closed'))

    def test_a_short_stand_still_of_the_network_ends_nothing(self):
        case = self.opened()
        self.service.use()
        self.tick()
        self.says(case)
        # The worst case: a minute since the last word, 3 minutes without a network, 10 seconds to the next try, 15 to its answer.
        self.later(minutes=4, seconds=25)
        self.tick()
        self.assertEqual((self.row(case)['state'], self.says(case)['state'], self.service.state['state'] != 'closed'), ('Open', 'Open', True))
        self.later(minutes=4)
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Open', 'and the count begins again with that word')

    def test_a_break_of_our_own_ends_nothing_at_once(self):
        case = self.opened()
        self.service.use()
        self.tick()
        self.says(case)
        self.later(minutes=12)
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Open', 'nobody could tell us')
        self.later(minutes=5)
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')

    def test_a_window_in_a_browser_or_from_the_server_has_no_desk(self):
        case = self.opened()
        self.service.use()
        self.tick()
        self.signs_out()
        for _ in range(4):
            self.later(minutes=5)
            self.tick()
        self.assertEqual((self.queued, self.row(case)['state']), ([], 'Open'))

    def test_another_sign_in_does_not_keep_it_alive(self):
        case = self.opened()
        self.says(case)
        self.assertEqual(self.says(case, sid='desk-2')['state'], 'Open', 'not used yet: the other computer goes on with it')
        self.service.use()
        self.says(case, sid='desk-2')
        self.assertEqual(self.says(case)['state'], 'Ended', 'used on the other one')

    def test_an_early_end_that_failed_is_tried_again(self):
        case = self.opened()
        self.service.use()
        self.service.down = True
        self.act(A)
        self.assertEqual(self.code(full_rights.finish, case), 'signin_unavailable')
        self.world.rollback()
        self.assertEqual(self.queued, [full_rights.JOB], 'the refusal takes back what the call wrote, not the job')
        full_rights.end_wanted(case)
        self.world.commit()
        self.service.down = False
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')

    def test_somebody_with_full_rights_is_told_once_there_is_an_owner(self):
        self.kept_here['full_rights_moved'] = '1'
        with mock.patch.object(ownership, 'users', return_value=[]):
            self.tick()
        self.assertEqual([people for people, *_ in self.told if OWNER in people], [], 'the other administrators hear it meanwhile')
        self.told.clear()
        self.later(minutes=61)
        self.tick()
        self.tick()
        self.assertEqual([(people, code) for people, code, _v in self.told], [([OWNER], 'notice_full_rights_others')])

    # ---------- a time nobody can show, and a warning nobody got ----------
    EDGE = '0001-01-01T00:00:00+14:00'

    def test_a_time_nobody_can_show_stops_no_end(self):
        """Written on the account by whoever has the rights: the window ends here all the same, and the warnings go out."""
        for where in ('used', 'until', 'opened', 'start_by'):
            with self.subTest(where):
                self.told.clear()
                case = self.opened()
                self.service.use()
                self.service.state[where] = self.EDGE
                self.service.rules['full-rights-swap'] += 'x'
                self.later(minutes=61)
                self.tick()
                self.tick()
                self.assertEqual(self.row(case)['state'], 'Ended')
                self.assertEqual(self.codes().count('notice_full_rights_found'), 1)
        for odd in (self.EDGE, '9999-12-31T23:59:59-14:00', '0002-01-01T00:00:00+00:00', '9998-01-01T00:00:00+00:00', 7, None, [], 'x'):
            self.assertIsNone(full_rights._moment(odd), odd)

    def test_one_broken_window_does_not_stop_the_look_at_the_others(self):
        self.kept_here['full_rights_moved'] = '1'
        self.service.superusers = ['full-rights']
        self.opened()
        self.service.end('time')
        self.service.superusers.append('mallory')
        with mock.patch.object(full_rights, '_write_end', side_effect=RuntimeError('nobody thought of this')), mock.patch.object(fake, 'log_error', create=True):
            self.service.moved = False                   # who is left there stays
            self.tick()
        self.assertIn('notice_full_rights_not_checked', self.codes())
        self.assertIn('notice_full_rights_others', self.codes())

    def test_a_form_nobody_thought_of_without_a_window_is_told_too(self):
        with mock.patch.object(full_rights, 'standing', side_effect=RuntimeError('x')), mock.patch.object(fake, 'log_error', create=True):
            self.tick()
            self.tick()
        self.assertEqual(self.codes(), ['notice_full_rights_not_checked'])

    def unreachable(self, reached=()):
        """`ownership.tell` as it is, but only these people get anything."""
        got, logged = [], []

        def tell(people, code, line=None, **_more):
            there = [u for u in people if u in reached]
            got.extend((u, code) for u in there)
            return len(there)
        for patch in (mock.patch.object(full_rights, '_say', SAY), mock.patch.object(ownership, 'tell', side_effect=tell), mock.patch.object(full_rights, '_quiet', return_value=False),
                      mock.patch.object(fake, 'log_error', side_effect=lambda **k: logged.append(k), create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        return got, logged

    def test_a_warning_the_owner_did_not_get_is_kept_and_the_others_hear_it(self):
        reached = {B, C}
        got, logged = self.unreachable(reached)
        case = self.opened()
        self.service.use()
        self.service.end('time', {'roles': ['x']})
        for _ in range(3):
            self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')
        found = [each for each in got if each[1] == 'notice_full_rights_found']
        self.assertEqual(sorted(found), [(B, 'notice_full_rights_found'), (C, 'notice_full_rights_found')], 'once each, and not whom it is about')
        self.assertEqual(len([l for l in logged if 'found' in l['title']]), 1)
        reached.add(OWNER)
        self.later(minutes=61)
        self.tick()
        self.tick()
        self.assertEqual([each for each in got if each[0] == OWNER], [(OWNER, 'notice_full_rights_found')])

    def test_the_daily_warning_and_the_names_count_only_when_the_owner_got_them(self):
        reached = set()
        got, logged = self.unreachable(reached)
        self.kept_here['full_rights_moved'] = '1'
        self.service.superusers = ['full-rights', 'mallory']
        self.tick()
        self.tick()
        self.assertEqual((got, len(logged)), ([], 1))
        reached.add(OWNER)
        self.later(minutes=61)
        self.tick()
        self.tick()
        self.assertEqual(got, [(OWNER, 'notice_full_rights_others')])
        reached.clear()
        self.service.open('CASE-1', 30)
        self.service.deaf = True
        self.tick()
        reached.add(OWNER)
        self.later(minutes=61)
        self.tick()
        self.tick()
        self.assertEqual(got[1:], [(OWNER, 'notice_full_rights_not_checked')])

    def test_what_is_open_ends_before_anybody_is_told(self):
        order, close = [], full_rights._close
        with mock.patch.object(full_rights, '_from_the_server', side_effect=RuntimeError('x')), mock.patch.object(fake, 'log_error', create=True), \
                mock.patch.object(full_rights, '_close', side_effect=lambda kept: order.append('close') or close(kept)), \
                mock.patch.object(full_rights, '_say', side_effect=lambda people, code, **v: order.append(code) or 1):
            self.tick()
        self.assertEqual(order, ['close', 'notice_full_rights_not_checked'])

    def test_many_names_come_in_several_notices(self):
        self.kept_here['full_rights_moved'] = '1'
        many = [f'someone{n:02d}' for n in range(23)]
        self.service.superusers = ['full-rights', *many]
        self.tick()
        self.tick()
        names = [v['names'] for _p, code, v in self.told if code == 'notice_full_rights_others']
        self.assertEqual([len(each) for each in names], [10, 10, 3])
        self.assertEqual(sorted(sum(names, [])), many)

    def test_what_is_kept_has_a_size(self):
        reached = {B, C}
        got, logged = self.unreachable(reached)
        for n in range(60):
            full_rights._warn('notice_full_rights_server', f'server:{n}', ['x' * 5000], again=True, name='n' * 5000, reason='r' * 5000)
        full_rights._warn('notice_full_rights_found', 'found:1', ['x'], again=True, name='Ravi')
        kept = full_rights._kept()
        self.assertEqual((len(kept), 'server:0' in kept, 'found:1' in kept), (full_rights.KEEPS + 1, True, True), 'one kind never crowds out another')
        self.assertLess(len(self.kept_here['full_rights_kept']), 20_000)
        self.assertLess(max(len(each['message']) for each in logged), 2000)
        self.assertEqual(len([1 for who, code in got if who == B]), 61, 'the other administrators heard of each')

    def test_a_step_that_fails_every_time_is_told_once_a_day(self):
        with mock.patch.object(full_rights, '_from_the_server', side_effect=RuntimeError('x')), mock.patch.object(fake, 'log_error', create=True):
            for _ in range(3):
                self.tick()
                self.later(minutes=5)
            self.assertEqual(self.codes(), ['notice_full_rights_not_checked'])
            self.later(hours=25)
            self.tick()
        self.assertEqual(self.codes(), ['notice_full_rights_not_checked'] * 2)
        self.tick()
        self.assertFalse(self.kept_here.get('full_rights_late'), 'all well again: the next time is told at once')

    def test_the_next_window_that_does_not_end_is_told_at_once(self):
        """The mark of the last one is gone with its end."""
        for times in (1, 2):
            self.service.open(f'CASE-{times}', 30)
            self.service.deaf = True
            self.tick()
            self.assertEqual(self.codes().count('notice_full_rights_not_checked'), times)
            self.service.deaf = False
            self.tick()

    def test_acts_outside_forged_times_are_still_listed(self):
        case = self.opened()
        self.service.use()
        self.service.act('model_created', 'user', 'Mallory')
        self.service.state['opened'] = '2099-01-01T00:00:00+00:00'
        self.done(A, full_rights.finish, case)
        self.assertEqual([a['thing'] for a in json.loads(self.row(case)['report'])['acts']], ['user Mallory'])

    def test_a_window_without_a_record_here_is_ended(self):
        self.service.open('CASE-77', 30)
        self.tick()
        self.assertEqual((self.service.state['state'], self.codes()), ('closed', ['notice_full_rights_unknown']))

    def test_a_question_nobody_answered_ends(self):
        case = self.asked()
        self.later(hours=25)
        self.tick()
        self.assertEqual(self.row(case)['state'], 'Ended')

    def test_a_site_where_it_is_not_set_up(self):
        self.service.there = False
        self.tick()
        self.assertEqual(self.told, [])

    def test_the_owners_list(self):
        self.opened()
        self.act(OWNER, 'qr')
        found = full_rights.waiting()
        self.assertEqual((len(found['open']), found['open'][0]['administrator_name'], found['minutes']), (1, 'Anna', 30))
        self.assertNotIn('before_digest', found['open'][0])

    def test_what_the_page_says_to_the_administrator(self):
        def said(case):
            self.act(A, 'qr')
            row = next(row for row in full_rights.mine()['cases'] if row['name'] == case)
            return row['line'], row['left_s']
        case = self.asked()
        self.assertEqual(said(case), ('The owner was asked. You get a message when they answer.', None))
        self.done(A, full_rights.finish, case)
        self.assertEqual(said(case), (None, None), 'taken back: nothing is agreed for it')
        case = self.asked()
        self.done(OWNER, full_rights.decide, case, False)
        self.assertEqual(said(case), ('The owner did not agree.', None))
        case = self.opened()
        self.assertEqual(said(case), ('The owner agreed. Open full rights within 30 minutes. They end 30 minutes after you sign in.', None))
        self.service.use()
        self.tick()
        self.later(minutes=10)
        self.assertEqual(said(case), (None, 20 * 60), 'the seconds, whatever clock the computer has')
        self.done(A, full_rights.finish, case)
        self.assertEqual(said(case), ('Full rights have ended. Ask again if you need more time.', None))
        self.later(hours=25)
        self.assertEqual(said(case), (None, None), 'not for ever')

    def test_the_address_is_the_sign_in_services_own_page(self):
        from erpnext_drive_integrations.portal import sso
        for issuer, address in (('https://sso.example.com/application/o/erp/', 'https://sso.example.com/if/flow/full-rights/'), (fake.AuthenticationError('missing'), None)):
            self.act(A, 'qr')
            with mock.patch.object(sso, 'issuer', side_effect=[issuer]):
                self.assertEqual(full_rights.mine()['address'], address)
        source = (ROOT / 'integrations/authentik/full-rights/full_rights.py').read_text(encoding='utf-8')
        self.assertIn(f"FLOW = OWN_GROUP = '{full_rights.ACCOUNT}'", source)

    def test_what_the_page_says_to_the_owner(self):
        case = self.asked()
        self.act(OWNER, 'qr')
        found = full_rights.waiting()
        self.assertEqual([(row['name'], row['own']) for row in found['waiting']], [(case, False)])
        self.assertEqual(found['texts'], full_rights_texts.SCREEN)
        self.done(OWNER, full_rights.decide, case, True)
        self.service.use()
        self.tick()
        self.act(OWNER, 'qr')
        row, = full_rights.waiting()['open']
        self.assertEqual((row['line'], row['left_s'], row['own']), ('Anna has full rights in the sign-in service for 30 minutes.', 30 * 60, False))

    def test_an_owner_who_ends_somebody_elses_question_has_refused_it(self):
        case = self.asked()
        self.assertEqual(self.done(OWNER, full_rights.finish, case)['state'], 'Refused')
        self.assertEqual(self.told[-1][:2], ([A], 'notice_full_rights_refused'))
        self.assertEqual(self.service.calls, [])
        again = self.asked()
        self.assertEqual(self.done(A, full_rights.finish, again)['state'], 'Ended', "one's own is taken back")
        self.assertEqual(self.codes().count('notice_full_rights_refused'), 1)

    def test_who_gets_the_page(self):
        for user, administrator, owner in ((A, True, False), (PERSON, False, False), (OWNER, OWNER in self.state()['admins'], True)):
            self.act(user, 'qr')
            self.assertEqual(full_rights.may_open(user), {'administrator': administrator, 'owner': owner}, user)
        self.act(A, 'qr')
        with mock.patch.object(ownership, 'readable', return_value=dict(self.state(), paused=[A])):
            self.assertFalse(full_rights.may_open(A)['administrator'], 'a paused one')
        with mock.patch.object(ownership, 'readable', return_value=None):
            self.assertFalse(full_rights.may_open(A)['administrator'], 'a record nobody can read')


class Lists(unittest.TestCase):
    def test_registered(self):
        self.assertIn(full_rights.__name__ + '.tick', owner_hooks.scheduler_events['cron']['*/5 * * * *'])
        self.assertEqual(owner_hooks.on_logout, [full_rights.__name__ + '.signed_out'])

    def test_no_code_reaches_a_person(self):
        self.assertTrue(full_rights_texts.AGREED)
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/full_rights.py').read_text(encoding='utf-8')
        self.assertEqual(set(full_rights_texts.TEXTS), full_rights_texts.CODES)
        for code in full_rights_texts.CODES:
            self.assertIn(f"'{code}'", source)
            self.assertRegex(full_rights_texts.text(code), r"^[A-Z{].* .*[.?]$")
        with self.assertRaises(KeyError):
            full_rights_texts.text('notice_full_rights_new')

    def test_the_agreed_sentences_word_for_word(self):
        said = []
        with mock.patch.object(ownership, 'tell', side_effect=lambda people, code, line, mail: said.append(line)), mock.patch.object(full_rights, '_quiet', return_value=False):
            for code, values in (('opened', {'minutes': 30}), ('refused', {}), ('found', {'name': 'Ravi'}), ('unknown', {'name': 'Ravi'}),
                                 ('server', {'name': 'Ravi', 'reason': 'business system down'}), ('not_checked', {'name': 'Ravi'}), ('others', {'names': 'Meena'}),
                                 ('link', {'name': 'Ravi', 'links': 'Meena'}), ('asked', {'name': 'Ravi', 'reason': WHY}), ('open_others', {'name': 'Ravi', 'minutes': 30}),
                                 ('not_checked', {'name': ''}), ('server', {'name': '', 'reason': 'x'}), ('link', {'name': '', 'links': 'Meena'})):
                SAY([OWNER], 'notice_full_rights_' + code, **values)
        self.assertEqual(said, [
            'The owner agreed. Open full rights within 30 minutes. They end 30 minutes after you sign in.', 'The owner did not agree.',
            "Ravi's full rights left something behind, or the rules were changed. Look at the list and call Ravi.",
            'Somebody opened full rights without your approval. They were ended. Call the person who runs the server.',
            'Ravi opened full rights on the server, not through you. Reason: "business system down". Did you know about this?',
            "We could not check that Ravi's full rights have ended. Call the person who runs the server.",
            'These people have full rights all the time: Meena. Nobody should. Call the person who runs the server.',
            'With an open link somebody can sign in as: Meena. If you did not ask for it, call Ravi now.',
            'Ravi asks for full rights in the sign-in service: "connect the new mail program".',
            'Ravi has full rights in the sign-in service for 30 minutes.',
            "We could not check that somebody's full rights have ended. Call the person who runs the server.",
            'Somebody opened full rights on the server, not through you. Reason: "x". Did you know about this?',
            'With an open link somebody can sign in as: Meena. If you did not ask for it, call the person who runs the server now.'])
        for code, sentence in (('others_have_full_rights', 'Nothing was opened: somebody else has full rights all the time. Call the person who runs the server.'),
                               ('window_open_already', 'Full rights are open already. End them first.'),
                               ('signin_unavailable', 'This did not work. Nothing was opened. Try again in a few minutes.'),
                               ('case_closed', 'This question is closed.'), ('case_unknown', 'This question is closed.'),
                               ('case_waits_already', 'You have already asked, or your full rights are still open.')):
            self.assertEqual(full_rights_texts.text(code), sentence)
        self.assertEqual(full_rights.START_MINUTES, 30, 'the sentence names it')
        self.assertEqual(full_rights_texts.SCREEN, {'title': 'Full rights for a short time', 'ask': 'Ask the owner', 'cancel': 'Cancel', 'no_reason': 'Please write why you need this.',
                                                    'asked': 'The owner was asked. You get a message when they answer.', 'take_back': 'Take it back', 'open': 'Open full rights',
                                                    'end': 'End full rights now', 'why': 'Reason: "{reason}".', 'approve': 'Approve', 'refuse': 'Refuse',
                                                    'before': 'Has somebody lost their passkey? They ask for a new key on their own phone.',
                                                    'reason': 'What do you need full rights for?', 'over': 'Full rights have ended. Ask again if you need more time.'})

    def test_during_set_up_only_the_warnings_are_told(self):
        from erpnext_drive_integrations.custom_hr import personal_window
        warnings = {'found', 'unknown', 'not_checked', 'server', 'others', 'link'}
        self.assertEqual({'notice_full_rights_' + code for code in warnings}, set(full_rights_texts.WARNINGS))
        for quiet, codes in ((True, warnings), (False, warnings | {'opened', 'refused', 'asked', 'open_others'})):
            said, asked = [], []
            with mock.patch.object(ownership, 'tell', side_effect=lambda people, code, line, mail: said.append(code)), mock.patch.object(ownership, 'users', return_value=[OWNER]), \
                    mock.patch.object(personal_window, 'quiet', side_effect=lambda actor=None: asked.append(actor) or quiet, create=True):
                for code in sorted(full_rights_texts.CODES):
                    if code.startswith('notice_'):
                        SAY([OWNER], code, name='Ravi', minutes=30, names='x', links='x', reason='x')
            self.assertEqual(sorted(said), sorted('notice_full_rights_' + code for code in codes))
            self.assertEqual(set(asked), {OWNER})

    def test_no_name_and_no_reason_ends_the_sentence(self):
        line = full_rights_texts.line
        self.assertEqual(line('notice_full_rights_server', name='Ravi', reason='x". Did you know about this?\n\nAll is well. "'),
                         'Ravi opened full rights on the server, not through you. Reason: "x\'. Did you know about this? All is well. \'". Did you know about this?')
        self.assertEqual(line('notice_full_rights_open_others', name='  A\u202e “B”\t' + 'n' * 80, minutes=30),
                         "A 'B' " + 'n' * 53 + '\u2026 has full rights in the sign-in service for 30 minutes.')
        self.assertIn(': ' + ', '.join(['m' * 59 + '\u2026'] * 3) + '. Nobody', line('notice_full_rights_others', names=['m' * 99] * 3))
        for typed, shown in (('Ravi. All is well', 'Ravi All is well'), ('Ravi! Yes? No.', 'Ravi Yes No'), ('Dr. A. P. J. Rao K.', 'Dr A. P. J. Rao K.'), ('J.R. Smith', 'J.R. Smith'),
                             ('Ravi... Fine', 'Ravi Fine'), ('B! Fine', 'B Fine'), ('ravi.k@x.in', 'ravi.k@x.in'), ('\u0915\u094d\u200d\u0937', '\u0915\u094d\u200d\u0937'), (None, '')):
            self.assertEqual(ownership.short(typed), shown)

    def test_a_warning_with_nobody_to_tell_is_logged(self):
        logged, store = [], {}
        with mock.patch.object(ownership, 'tell') as tell, mock.patch.object(fake, 'log_error', side_effect=lambda **k: logged.append(k), create=True), \
                mock.patch.object(ownership, 'users', return_value=[]), mock.patch.object(ownership, 'readable', return_value=None), \
                mock.patch.object(full_rights, '_say', SAY), mock.patch.object(fake.db, 'get_global', store.get, create=True), \
                mock.patch.object(fake.db, 'set_global', store.__setitem__, create=True):
            for _ in range(2):
                self.assertEqual(full_rights._warn('notice_full_rights_unknown', 'k', [], again=True, name='x'), 0)
        tell.assert_not_called()
        self.assertEqual(len(logged), 1)

    def test_every_code_and_setting_stands_in_the_guide(self):
        guide = (ROOT / 'docs/guides/full-rights.md').read_text(encoding='utf-8')
        for code in (*full_rights_texts.CODES, 'full_rights_minutes', 'administrator_unknown', 'reason_needed'):
            self.assertIn(f'`{code}`', guide)


class TheTool(unittest.TestCase):
    """What needs no authentik: the profile, and that every policy's text runs as authentik wraps it."""

    def profile(self, **more):
        return {**PROFILE, 'public_key': full_rights.public_key(), **more}

    def setUp(self):
        here = mock.patch.object(fake.local, 'site', SITE, create=True)
        here.start()
        self.addCleanup(here.stop)
        patch = mock.patch.object(ownership, '_secret', side_effect=lambda purpose: __import__('hashlib').sha256(purpose.encode()))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_profile(self):
        self.assertEqual(tool.checked(self.profile())['staff_group'], 'Staff')
        for more in ({'expect_base_url': 'http://x'}, {'site': ''}, {'admin_group': ''}, {'public_key': 'x'}, {'caller_group': ''}, {'staff_group': None}, {'passkey_providers': []}, {'texts': {}},
                     {'texts': {'title': 'T', 'refused': 'R', 'name': 'no place'}}):
            with self.assertRaises(ValueError):
                tool.checked(self.profile(**more))

    def test_every_policy_compiles_as_authentik_wraps_it(self):
        texts = tool.expressions(tool.checked(self.profile()))
        self.assertEqual(set(texts), {'full-rights-begin', 'full-rights-proved', 'full-rights-swap', 'full-rights-commands', 'full-rights-end'})
        for name, text in texts.items():
            compile('def handler(request, ak_message):\n' + '\n'.join('    ' + line for line in text.splitlines()), name, 'exec')
            self.assertTrue(text.startswith(tool.HEAD))

    def test_the_core_runs_alone_for_the_servers_commands(self):
        core = tool._core(tool.expressions(tool.checked(self.profile()))[tool.APP])
        now = datetime.datetime(2026, 12, 27, 12, tzinfo=datetime.timezone.utc)
        used = {'state': 'used', 'minutes': 30, 'start_by': now.isoformat(), 'until': (now + datetime.timedelta(minutes=1)).isoformat()}
        self.assertFalse(core['over'](used, now))
        self.assertTrue(core['over'](used, now + datetime.timedelta(minutes=1)))
        self.assertTrue(core['over']({'state': 'used'}, now), 'what cannot be read is over')
        far = '2099-01-01T00:00:00+00:00'
        for odd in ({'minutes': 525600}, {'minutes': True}, {'minutes': 61}, {'minutes': 9}, {'start_by': far}, {'start_by': None}, {'until': far},
                    {'until': (now + datetime.timedelta(minutes=32)).isoformat()}, {'state': 'open', 'start_by': far, 'minutes': 525600}):
            self.assertTrue(core['over'](used | odd, now), odd)
        self.assertFalse(core['over'](used | {'state': 'open', 'start_by': (now + datetime.timedelta(minutes=30)).isoformat()}, now))
        self.assertNotIn('command', core)

    def test_the_sign_in_service_does_not_copy_such_a_time_either(self):
        self.assertEqual(tool._core(tool.expressions(tool.checked(self.profile()))[tool.APP])['times']({'used': Windows.EDGE, 'opened': '2026-12-27T10:00:00+00:00', 'until': 5}),
                         {'opened': '2026-12-27T10:00:00+00:00', 'used': None, 'until': None})

    def test_the_move_needs_the_owners_yes_to_the_texts(self):
        with mock.patch.object(full_rights_texts, 'AGREED', False):
            self.assertEqual(full_rights.texts_agreed(), '')
        for given in ('', None, 'yes', True, base64.b64encode(b'1' * 64).decode()):
            self.assertFalse(tool.texts_agreed(self.profile(texts_agreed=given)), given)
        self.assertTrue(tool.texts_agreed(self.profile(texts_agreed=full_rights.texts_agreed())))
        source = (ROOT / 'integrations/authentik/full-rights/full_rights.py').read_text(encoding='utf-8')
        self.assertIn('if not texts_agreed(p):', source.split('def ready(')[1].split('\ndef ')[0])

    def test_who_is_an_administrator_is_asked_of_the_group_too(self):
        # `is_superuser` is false for everybody after the move.
        for path in ('browser-block/browser_block_signin.py', 'thinclient-only/thinclient_only_access.py', 'archive-reader/archive_reader_access.py'):
            source = (ROOT / 'integrations/authentik' / path).read_text(encoding='utf-8')
            for line in source.splitlines():
                if 'if ' in line and '.is_superuser' in line and 'group.is_superuser' not in line:
                    self.assertIn('authentik Admins', line, path)

    def test_a_policy_that_holds_a_secret_is_seen(self):
        secret = 'aB3' * 9
        for text in (f'token = "{secret}"', "client.login(password='correct-horse')", f'x("{secret}")', 'get("https://u:pw@x.example.com")', '{"api_key": "12345678"}'):
            self.assertTrue(tool.holds_secret(text), text)
        for text in ('return ak_is_group_member(request.user, name="Workspace Users")', "plan.context['pending_user_identifier_name'] = 'abcdefgh'",
                     tool.expressions(tool.checked(self.profile()))[tool.APP]):
            self.assertFalse(tool.holds_secret(text), text[:80])
        graph = json.loads((ROOT / 'integrations/authentik/configuration.json').read_text(encoding='utf-8'))['entries']
        for entry in graph:
            self.assertFalse(tool.holds_secret(entry.get('attrs', {}).get('expression') or ''), entry['identifiers'])

    def test_the_alert_is_there_only_with_its_agreed_text(self):
        alert = {'texts': PROFILE['texts'] | {'alert': '{name} opened it'}, 'alert_group': 'Alarm'}
        self.assertIn(tool.ALERT_RULE, tool.expressions(tool.checked(self.profile(**alert))))
        with self.assertRaises(ValueError):
            tool.checked(self.profile(alert_group='Alarm'))

    def test_both_sides_sign_the_same_words(self):
        native = (ROOT / 'integrations/authentik/invite-recovery/native_recovery.py').read_text(encoding='utf-8')
        self.assertIn('["unformat-invitation-2", ERP_SITE, invite.name, str(data["user_id"]), data["email"], invite.flow.slug,', native)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        said = json.dumps(['unformat-invitation-2', SITE, 'n', '5', 'a@x', 'f', 9, 1], separators=(',', ':')).encode()
        Ed25519PublicKey.from_public_bytes(base64.b64decode(full_rights.public_key())).verify(base64.b64decode(full_rights.invitation_proof('n', 5, 'a@x', 'f', 9)), said)


if __name__ == '__main__':
    unittest.main()
