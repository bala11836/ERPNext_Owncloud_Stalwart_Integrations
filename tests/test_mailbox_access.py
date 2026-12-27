"""A second mailbox opens only when the HR Head says so: `custom_hr/mailbox_access.py` and the program on the mail server,
`integrations/mail/mailbox_access.py`, together. The mail server and the sign-in service are stand-ins: this proves the rules, not them.

These fail if an administrator, the person themselves (also by a second account) or the owner decides what is the HR Head's; if a personal mailbox
opens without a reason, before the person left, or longer than the emergency; if anything opens without an HR Head; if somebody else's
mailbox takes the place of a person's own; or if a membership typed on the mail server stays unnoticed.
"""
import datetime
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import test_content_guard as base
from owner_site import A, OWNER, fake, owner_rules, ownership

for name in ('getdate', 'now_datetime'):      # work_from_home.py names them; `same_human` uses neither
    if not hasattr(sys.modules['frappe.utils'], name):
        setattr(sys.modules['frappe.utils'], name, None)
sys.modules.setdefault('frappe.rate_limiter', types.SimpleNamespace(rate_limit=lambda **_: lambda call: call))
from erpnext_drive_integrations.custom_hr import app_settings, content_guard as guard, mailbox_access as access_  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/mail'))
spec = importlib.util.spec_from_file_location('mailbox_program', ROOT / 'integrations/mail/mailbox_access.py')
program = importlib.util.module_from_spec(spec)
spec.loader.exec_module(program)

HR, HR2, MEENA, PRIYA = 'hr@x', 'hr2@x', 'meena@x', 'priya@x'
TOKEN = 'made-up-token'


class MailServer:
    """What the program asks of the mail server: accounts, memberships, and each folder's shares."""

    def __init__(self):
        self.rows, self.boxes, self.down = {}, {}, False

    def add(self, name, kind='User', *members_of):
        number = f'n{len(self.rows)}'
        self.rows[number] = {'id': number, '@type': kind, 'name': name, 'emailAddress': name, 'memberGroupIds': {self.of(g): True for g in members_of}}
        self.boxes[number] = {f'{number}-inbox': {}, f'{number}-sent': {}}

    def of(self, name):
        return next(i for i, row in self.rows.items() if row['name'] == name)

    def call(self, method, arguments, using=()):
        if self.down:
            raise OSError('down')
        if method == 'x:Account/get':
            return {'list': json.loads(json.dumps(list(self.rows.values())))}
        if method == 'x:Account/set':
            for number, change in arguments['update'].items():
                self.rows[number].update(change)
            return {}
        folders = self.boxes[arguments['accountId']]
        if method == 'Mailbox/get':
            return {'list': [{'id': i, 'shareWith': dict(s)} for i, s in folders.items()]}
        for number, change in arguments['update'].items():
            folders[number] = change['shareWith']
        return {}

    def reads(self, reader, box):
        """'member', 'read only' (every folder) or None."""
        reader, box = self.of(reader), self.of(box)
        if self.rows[reader]['memberGroupIds'].get(box):
            return 'member'
        shares = [s.get(reader) for s in self.boxes[box].values()]
        return 'read only' if all(s == {'mayReadItems': True} for s in shares) else 'part' if any(shares) else None


class Site(base.Site):
    def setUp(self):
        super().setUp()
        w = self.world
        for user, roles in ((HR, ['HR Manager']), (HR2, ['HR Manager']), (MEENA, ['Employee']), (PRIYA, ['Employee']), ('ravi@x', ['System Manager'])):
            w.committed['User'][user] = {'enabled': 1, 'user_type': 'System User', 'email': user, 'roles': roles, 'role_profiles': [],
                                         'full_name': user.split('@')[0].title()}
            w.committed['Employee'][f'EMP-{user}'] = {'user_id': user, 'status': 'Active', 'employee_name': user.split('@')[0].title()}
        make = lambda pk, name: base.User(pk=pk, uuid=f'{pk:08d}-0000-4000-8000-000000000000', name=name.title(), username=name + '@x', email=name + '@x',
                                          is_active=True, is_superuser=False, type='internal', attributes={'office_mailbox': name + '@x'}, groups=[])
        self.users += [make(11, 'hr'), make(12, 'hr2'), make(13, 'meena'), make(14, OWNER.split('@')[0])]
        self.users[0].attributes['office_mailbox'] = 'ravi@x'
        self.mail = MailServer()
        self.mail.add('accounts@x', 'Group')
        self.mail.add('old@x', 'Group')
        for name in (HR, HR2, MEENA, PRIYA, 'ravi@x', OWNER):
            self.mail.add(name)
        self.mail.add('nobody@x')
        self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'] = {self.mail.of('old@x'): True}
        fake.conf[access_.CONFIG_KEY] = {'token_sha256': hashlib.sha256(TOKEN.encode()).hexdigest()}
        self.token, self.refused_acts, self.shift = TOKEN, [], 0
        real = access_.time.time
        sql = types.SimpleNamespace(time=lambda: real() + self.shift)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = {'state': str(Path(folder.name) / 'state.json')}
        record = types.SimpleNamespace(refused=lambda *a, **k: self.refused_acts.append(k['code']))
        for patch in (mock.patch.object(base.request_log, 'once', side_effect=lambda m, r, action, **_: action()), mock.patch.object(access_, 'time', sql), mock.patch.object(program, 'ask', self.ask), mock.patch.object(program.time, 'time', sql.time),
                      mock.patch.object(app_settings, 'value', side_effect=lambda key: 24 if key == access_.HOURS else self.setting),
                      mock.patch.object(fake, 'get_request_header', create=True, side_effect=lambda name, default=None:
                                        self.token if name == access_.HEADER else default),
                      mock.patch.dict(sys.modules, {'erpnext_drive_integrations.admin_record.service': record}),
                      mock.patch('erpnext_drive_integrations.admin_record.service', record, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.start()
        self.job()
        self.run_program()

    def ask(self, profile, accounts, members):
        if self.token is None:
            raise OSError('no answer')
        answer = access_.openings(json.dumps(accounts), json.dumps(members))
        self.world.commit()
        return answer

    def run_program(self):
        run = program.Run(self.profile, self.mail, program.load(self.profile['state']))
        run.everything()
        return run

    def open(self, mailbox='accounts@x', reader=MEENA, by=HR, reason=None, **more):
        self.number = getattr(self, 'number', 0) + 1
        answer = self.done(by, access_.mailbox_open, mailbox, reader, reason, request_id=f'0000000000{self.number:06d}', **more)
        self.run_program()
        return answer

    def no(self, code, call=None, by=HR, **more):
        self.act(by)
        self.number = getattr(self, 'number', 0) + 1
        call = call or access_.mailbox_open
        given = dict({'mailbox': 'accounts@x', 'reader': MEENA, 'reason': None} if call is access_.mailbox_open else {}, **more)
        self.assertEqual(self.code(call, request_id=f'0000000000{self.number:06d}', **given), code)
        self.run_program()

    def lines(self):
        return [code for _, code, _ in access_.read()['lines']]

    def leave(self, user):
        self.world.committed['Employee'][f'EMP-{user}']['status'] = 'Left'


class Shared(Site):
    def test_the_hr_head_opens_it_beside_the_persons_own(self):
        answer = self.open()
        self.assertEqual((answer['kind'], answer['until'], self.mail.reads(MEENA, 'accounts@x')), ('shared', None, 'member'))
        self.assertIn(HR, self.signatures)
        self.assertEqual(self.users[-2].attributes['office_mailbox'], MEENA, 'the own mailbox stays what it was')
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member', 'other memberships stay')
        self.assertEqual((self.lines(), self.world.notices), (['line_mailbox_shared'], []), 'only for Monday')
        self.no('mailbox_open_already')

    def test_closed_again(self):
        mark = self.open()['id']
        self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, 'accounts@x'))
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')

    def test_nobody_else_decides(self):
        for by in (A, 'ravi@x'):
            self.no('mailbox_hr_head_only', by=by)
        self.assertEqual(self.refused_acts, ['mailbox_hr_head_only'] * 2, 'a refused try of an administrator is recorded')
        for by in (OWNER, PRIYA):
            self.no('mailbox_hr_head_only', by=by)
        self.assertIsNone(self.mail.reads(MEENA, 'accounts@x'))

    def test_without_an_hr_head_nobody_does(self):
        for user in (HR, HR2):
            self.world.committed['User'][user]['roles'] = ['Employee']
        for by in (A, OWNER, HR):
            self.no('mailbox_no_hr_head', by=by)

    def test_an_administrator_who_is_hr_head_too_is_refused_and_the_owner_told(self):
        self.world.committed['User'][HR]['roles'] = ['HR Manager', 'System Manager']
        self.no('mailbox_two_roles')
        with mock.patch.dict(owner_rules.TEXTS, {'notice_mailbox_two_roles': 'two {name}'}):
            for _ in range(3):
                access_.tidy()
        self.assertEqual(self.world.notices, [(OWNER, 'two Hr')])

    def test_the_second_role_in_a_second_account_counts_too(self):
        self.world.committed['Employee'][f'EMP-{A}'].update(cell_number='9876543210')
        self.world.committed['Employee'][f'EMP-{HR}'].update(cell_number='+91 98765 43210')
        self.no('mailbox_two_roles')
        self.world.committed['Employee'][f'EMP-{HR}'].update(cell_number='1112223334')
        next(u for u in self.users if u.username == HR).is_superuser = True
        self.no('mailbox_two_roles')

    def test_nobody_for_themselves(self):
        self.no('mailbox_not_for_yourself', reader=HR)
        self.world.committed['Employee'][f'EMP-{MEENA}'].update(personal_email=HR)
        self.no('mailbox_not_for_yourself')
        self.world.committed['Employee'][f'EMP-{MEENA}'].pop('personal_email')
        self.assertEqual(self.open(reader=HR, by=HR2)['kind'], 'shared', 'another HR Head may')

    def test_the_owner_decides_for_the_only_hr_head(self):
        self.world.committed['User'][HR2]['roles'] = ['Employee']
        self.no('mailbox_not_for_yourself', reader=HR)
        self.open(reader=HR, by=OWNER)
        self.assertEqual(self.mail.reads(HR, 'accounts@x'), 'member')

    def test_the_reader_needs_a_mailbox_of_their_own_that_nobody_shares(self):
        self.no('mailbox_reader_own', reader=A)
        self.open()
        self.users[2].attributes['office_mailbox'] = MEENA      # somebody types Meena's mailbox on another account
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, 'accounts@x'), 'it would open for them too')
        del self.users[2].attributes['office_mailbox']
        self.run_program()
        self.assertEqual(self.mail.reads(MEENA, 'accounts@x'), 'member')

    def test_a_reader_whose_account_is_off_loses_it(self):
        self.open()
        self.world.committed['User'][MEENA]['enabled'] = 0
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, 'accounts@x'))
        self.assertIn('line_mailbox_ended', self.lines())


class Personal(Site):
    def test_only_after_the_person_left_and_with_a_reason(self):
        self.no('mailbox_reason', mailbox=PRIYA)
        self.no('mailbox_still_here', mailbox=PRIYA, reason='handover of work')
        self.world.committed['User'][PRIYA]['enabled'] = 0
        self.no('mailbox_still_here', mailbox=PRIYA, reason='switched off is not left')
        self.leave(PRIYA)
        self.assertEqual(self.open(PRIYA, reason='handover of work')['kind'], 'left')
        self.assertEqual(self.mail.reads(MEENA, PRIYA), 'read only')
        self.world.committed['Employee'][f'EMP-{PRIYA}']['status'] = 'Active'
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, PRIYA), 'Priya is back')

    def test_an_emergency_ends_by_itself_also_without_the_business_system(self):
        for away in (False, True):
            with self.subTest(away=away):
                self.shift, self.token = 0, TOKEN
                self.run_program()
                self.assertTrue(self.open(PRIYA, reason='a client waits', emergency=1)['until'])
                self.no('mailbox_open_already', mailbox=PRIYA, reason='a little longer', emergency=1)
                self.shift = 24 * 3600 - 60
                self.run_program()
                self.assertEqual(self.mail.reads(MEENA, PRIYA), 'read only')
                self.token = None if away else TOKEN
                self.shift = 24 * 3600 + 1
                self.run_program()
                self.assertIsNone(self.mail.reads(MEENA, PRIYA))
                self.token = TOKEN
                access_.tidy()
        self.assertEqual(self.lines(), ['line_mailbox_emergency', 'line_mailbox_ended'] * 2)

    def test_a_folder_made_later_is_shared_and_taken_back_too(self):
        self.leave(PRIYA)
        mark = self.open(PRIYA, reason='handover of work')['id']
        self.mail.boxes[self.mail.of(PRIYA)]['new'] = {'other': {'mayReadItems': True}}
        self.run_program()
        self.assertEqual(self.mail.reads(MEENA, PRIYA), 'read only')
        self.mail.rows[self.mail.of(MEENA)].update(name='renamed@x', emailAddress='renamed@x')
        self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
        self.run_program()
        self.assertIsNone(self.mail.reads('renamed@x', PRIYA))
        self.assertEqual(self.mail.boxes[self.mail.of(PRIYA)]['new'], {'other': {'mayReadItems': True}}, 'somebody else\'s share stays')

    def test_the_hr_heads_own_only_by_the_owner(self):
        self.no('mailbox_not_for_yourself', mailbox=HR, reason='my own mail', emergency=1)
        self.no('mailbox_owner_decides', mailbox=HR, by=HR2, reason='an emergency', emergency=1)
        self.no('mailbox_owner_decides', mailbox=HR, by=A, reason='an emergency', emergency=1)
        self.assertEqual(self.open(HR, by=OWNER, reason='an emergency', emergency=1)['kind'], 'emergency')

    def test_not_the_owners_and_not_for_an_administrator(self):
        self.no('mailbox_of_the_owner', mailbox=OWNER, reason='an emergency', emergency=1)
        self.leave(PRIYA)
        self.no('mailbox_reader_admin', mailbox=PRIYA, reader='ravi@x', reason='handover of work')

    def test_nobody_is_known_or_somebody_typed_a_second_holder(self):
        self.no('mailbox_still_here', mailbox='nobody@x', reason='whose is it')
        self.assertEqual(self.open('nobody@x', reason='whose is it', emergency=1)['kind'], 'emergency')
        self.users[2].attributes['office_mailbox'] = PRIYA      # does not make Priya's mailbox a shared one
        self.job()
        self.no('mailbox_reason', mailbox=PRIYA)
        self.users[1].attributes.pop('office_mailbox')          # taken off Priya: still hers
        self.job()
        self.no('mailbox_reason', mailbox=PRIYA)


class OwnMailbox(Site):
    """The field in the sign-in service: a person's own mailbox."""

    def typed(self, name, value):
        user = next(u for u in self.users if u.username == name)
        user.attributes['office_mailbox'] = value
        self.job()
        self.act(OWNER)
        return user, next((c['id'] for c in guard._open()[2] if c['kind'] == 'mailbox'), None)

    def test_the_hr_head_says_yes_and_the_owner_does_not(self):
        self.mail.add('new@x')
        self.run_program()
        user, mark = self.typed('md@x', 'new@x')
        self.assertEqual(self.monday, ['notice_content_mailbox'], 'the owner is not asked, and reads it on Monday')
        self.assertEqual(len(self.world.notices), 1)
        self.refused(user)
        self.act(HR)
        self.assertEqual([c['id'] for c in access_.mailbox_list()['changes']], [mark])
        self.act(OWNER)
        self.assertEqual(guard.content_changes()['items'], [])
        self.no('mailbox_hr_head_only', guard.content_change_decide, by=OWNER, ids=[mark], approve=1)
        with self.on_server():
            self.assertEqual(self.code(guard.decide_on_server, [mark], 1), 'mailbox_hr_head_only')
        self.no('mailbox_hr_head_only', access_.mailbox_change_decide, by=A, ids=[mark], approve=1)
        self.done(HR, access_.mailbox_change_decide, [mark], 1, request_id='1234567890123456')
        self.assertEqual(self.claim(user), {'office_mailbox': 'new@x'})
        self.assertIn('line_mailbox_own', [code for _, code, _ in guard.read()['lines']])

    def test_never_somebody_elses_in_its_place(self):
        for value in (PRIYA, 'accounts@x'):
            _, mark = self.typed(MEENA, value)
            self.no('mailbox_second_only', access_.mailbox_change_decide, ids=[mark], approve=1)
        self.done(HR, access_.mailbox_change_decide, [mark], 0, request_id='1234567890123456')
        self.assertEqual(next(u for u in self.users if u.username == MEENA).attributes['office_mailbox'], MEENA)

    def test_an_hr_heads_own_is_the_owners(self):
        self.mail.add('head@x')
        self.run_program()
        user, mark = self.typed(HR2, 'head@x')
        self.no('mailbox_owner_decides', access_.mailbox_change_decide, ids=[mark], approve=1)
        self.act(OWNER)
        self.assertEqual([c['id'] for c in guard.content_changes()['items']], [mark])
        self.done(OWNER, guard.content_change_decide, [mark], 1, request_id='1234567890123456')
        self.assertEqual(self.claim(user), {'office_mailbox': 'head@x'})

    def test_the_hr_head_decides_nothing_else(self):
        self.users[0].username = 'other@x'
        self.act(OWNER)
        mark = next(c['id'] for c in guard._open()[2] if c['kind'] == 'username')
        self.no('owner_only', access_.mailbox_change_decide, ids=[mark], approve=1)


class TheMailServer(Site):
    def type_member(self):
        self.mail.rows[self.mail.of('ravi@x')]['memberGroupIds'] = {self.mail.of('accounts@x'): True}

    def adopt(self):
        with self.on_server():
            return access_.adopt()

    def test_what_is_there_first_stays_and_is_listed(self):
        self.setting = 'on'
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')
        self.assertEqual(self.adopt(), {'code': 'started', 'members': [[MEENA, 'old@x']]})
        self.run_program()
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')

    def test_a_typed_member_is_written_down_and_taken_away_when_the_protection_is_on(self):
        self.adopt()
        self.type_member()
        self.setting = 'watch'
        for _ in range(3):
            self.run_program()
        self.assertEqual((self.mail.reads('ravi@x', 'accounts@x'), self.lines()), ('member', ['line_mailbox_unknown']))
        self.setting = 'on'
        self.run_program()
        self.assertIsNone(self.mail.reads('ravi@x', 'accounts@x'))

    def test_a_program_that_sends_is_no_person(self):
        self.adopt()
        self.mail.add('sender', 'User', 'accounts@x')
        self.run_program()
        self.assertEqual((self.mail.reads('sender', 'accounts@x'), self.lines()), ('member', []))

    def test_an_old_member_closed_on_the_phone_goes_and_does_not_come_back(self):
        self.adopt()
        mark = next(iter(access_.read()['open']))
        self.setting = 'watch'
        self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, 'old@x'))
        self.run_program()
        self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'] = {self.mail.of('old@x'): True}
        self.run_program()
        self.assertIn('line_mailbox_unknown', self.lines())

    def test_only_with_the_token(self):
        self.token = 'wrong'
        with self.assertRaises(Exception):
            access_.openings({}, [])
        self.assertIn('did not answer', self.run_program().failed[0])

    def test_a_program_that_is_silent_opens_nothing(self):
        self.shift = access_.SILENT_SECONDS + 400
        self.act(HR)
        self.assertEqual(self.code(access_.mailbox_open, 'accounts@x', MEENA, request_id='1234567890123456'), 'mailbox_not_ready')

    def test_a_program_that_was_stopped_is_told_to_the_owner(self):
        """Only it takes away what has ended."""
        self.world.notices.clear()
        for later, said in ((3000, []), (4000, [(OWNER, 'notice_content_silent')])):
            self.shift = later
            access_.tidy()
            access_.tidy()
            self.assertEqual(self.world.notices, said)

    def test_the_list_shows_what_is_open_now(self):
        self.open(PRIYA, reason='a client waits', emergency=1)
        self.act(HR)
        shown = access_.mailbox_list()
        self.assertEqual([(o['mailbox'], o['name'], o['kind'], o['whose']) for o in shown['open']], [(PRIYA, 'Meena', 'emergency', 'Priya')])
        self.assertEqual({b['address']: b['kind'] for b in shown['mailboxes']}['accounts@x'], 'shared')
        self.assertNotIn('a client waits', json.dumps(shown))
        self.shift = 24 * 3600
        self.assertEqual(access_.mailbox_list()['open'], [])
        self.act(A)
        self.assertEqual(self.code(access_.mailbox_list), 'mailbox_hr_head_only')

    def test_the_way_back(self):
        self.open()
        self.leave(PRIYA)
        self.open(PRIYA, reason='handover of work')
        program.Run(self.profile, self.mail, program.load(self.profile['state'])).close()
        self.assertEqual([self.mail.reads(MEENA, box) for box in ('accounts@x', PRIYA, 'old@x')], [None, None, 'member'])

    def test_what_is_given_is_written_down_first(self):
        self.open()
        state = program.load(self.profile['state'])
        self.assertEqual(state['members'], [[MEENA, 'accounts@x']])
        with mock.patch.object(program, 'store', side_effect=OSError), self.assertRaises(OSError):
            self.leave(PRIYA)
            self.open(PRIYA, reason='handover of work')
        self.assertIsNone(self.mail.reads(MEENA, PRIYA))


class Monday(Site):
    def test_the_report_gets_the_lines_of_the_week_and_hears_when_they_cannot_be_read(self):
        self.open()
        now = datetime.datetime.now(datetime.timezone.utc)
        week = datetime.timedelta(days=7)
        (_, code, values), = access_.report_lines(now - week, now + week)
        self.assertEqual((code, values['by'], values['name'], values['mailbox']), ('line_mailbox_shared', 'Hr', 'Meena', 'accounts@x'))
        self.assertEqual(access_.report_lines(now - 2 * week, now - week), [])
        for module in (access_, access_.guard):
            with mock.patch.object(module, 'read', return_value=access_.ownership.UNREADABLE), self.assertRaises(ValueError):
                access_.report_lines(now - week, now + week)

    def test_the_guide_has_every_code(self):
        text = (ROOT / 'docs/guides/content-privacy.md').read_text(encoding='utf-8')
        for code in owner_rules.NO_TEXT_YET:
            self.assertTrue(f'`{code}`' in text, code)

    def test_the_hours_are_the_owners_within_limits(self):
        setting = app_settings.BY_KEY[access_.HOURS]
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), (24, 1, 72, True))


if __name__ == '__main__':
    unittest.main()
