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
from owner_site import A, OWNER, fake, owner_hooks, owner_rules, ownership

for name in ('getdate', 'now_datetime'):      # work_from_home.py names them; `same_human` uses neither
    if not hasattr(sys.modules['frappe.utils'], name):
        setattr(sys.modules['frappe.utils'], name, None)
sys.modules.setdefault('frappe.rate_limiter', types.SimpleNamespace(rate_limit=lambda **_: lambda call: call))
from erpnext_drive_integrations.custom_hr import app_settings, content_guard as guard, mailbox_access as access_, mailbox_left, mailbox_message as message  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/mail'))
import retention  # noqa: E402
from erpnext_drive_integrations.admin_record import rules as admin_rules  # noqa: E402
spec = importlib.util.spec_from_file_location('mailbox_program', ROOT / 'integrations/mail/mailbox_access.py')
program = importlib.util.module_from_spec(spec)
spec.loader.exec_module(program)

HR, HR2, MEENA, PRIYA = 'hr@x', 'hr2@x', 'meena@x', 'priya@x'
REALLY_QUIET = access_.quiet
TOKEN = 'made-up-token'


DEFAULTS = json.dumps(access_.EMPTY)     # as installed; most tests start with "when it is over"

class MailServer:
    """What the program asks of the mail server: accounts, memberships, and each folder's shares."""

    def __init__(self):
        self.rows, self.boxes, self.down = {}, {}, False
        self.scripts, self.stage, self.reloads, self.broken = {}, {'else': 'false', 'match': {}}, 0, ''
        # {account: {script: runs}}, {list: {address: True}}, {number: {returnPath, flags}}, {account: {submission: state}}
        self.rules, self.lists, self.queue, self.sent, self.catch_all = {}, {}, {}, {}, None

    def add(self, name, kind='User', *members_of):
        number = f'n{len(self.rows)}'
        self.rows[number] = {'id': number, '@type': kind, 'name': name, 'emailAddress': name, 'memberGroupIds': {self.of(g): True for g in members_of},
                             'roles': {'@type': 'Default' if kind == 'Group' else 'User'}, 'permissions': {'@type': 'Inherit'}}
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
        if method == self.broken:
            raise OSError('broken')
        if method == 'x:Domain/get':
            return {'list': [{'id': 'd1', 'name': 'x'}, {'id': 'd2', 'name': 'example.com', 'catchAllAddress': self.catch_all}]}
        if method == 'x:MailingList/get':
            return {'list': [{'id': i, 'name': i, 'recipients': dict(r)} for i, r in self.lists.items()]}
        if method == 'x:MailingList/set':
            for number, change in arguments['update'].items():
                self.lists[number] = change['recipients']
            return {}
        if method == 'x:QueuedMessage/query':
            return {'ids': [i for i, one in self.queue.items() if arguments['filter']['returnPath'] in one['returnPath']]}
        if method == 'x:QueuedMessage/get':
            return {'list': [dict(self.queue[i], id=i) for i in arguments['ids']]}
        if method == 'x:QueuedMessage/set':
            for number in arguments['destroy']:
                del self.queue[number]
            return {}
        if method.startswith('SieveScript/'):
            rules = self.rules.setdefault(arguments['accountId'], {})
            if method == 'SieveScript/set':
                for one in rules:
                    rules[one] = one == arguments.get('onSuccessActivateScript')
            return {'list': [{'id': i, 'isActive': on} for i, on in rules.items()]}
        if method.startswith('EmailSubmission/'):
            sent = self.sent.setdefault(arguments['accountId'], {})
            for number, change in (arguments.get('update') or {}).items():
                sent[number] = change['undoStatus']
            return {'ids': [i for i, state in sent.items() if state == 'pending']}
        if method == 'x:SieveSystemScript/get':
            return {'list': json.loads(json.dumps(list(self.scripts.values())))}
        if method == 'x:SieveSystemScript/set':
            for one in (arguments.get('create') or {}).values():
                self.scripts['s1'] = dict(one, id='s1')
            for number, change in (arguments.get('update') or {}).items():
                self.scripts[number].update(change)
            return {}
        if method == 'x:MtaStageRcpt/get':
            return {'list': [{'script': self.stage}]}
        if method == 'x:MtaStageRcpt/set':
            self.stage = arguments['update']['singleton']['script']
            return {}
        if method == 'x:Action/set':
            assert arguments == {'create': {'reload': {'@type': 'ReloadSettings'}}}
            self.reloads += 1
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
        for user, roles in ((HR, ['HR Manager']), ('md@x', ['Employee']), (HR2, ['HR Manager']), (MEENA, ['Employee']), (PRIYA, ['Employee']), ('ravi@x', ['System Manager'])):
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
        self.mail.add('archive@x')
        self.mail.rows[self.mail.of('archive@x')].update(roles=retention.ARCHIVE_ROLES, permissions=retention.ARCHIVE_PERMISSIONS)
        self.mail.add('auditor@x')
        for shares in self.mail.boxes[self.mail.of('archive@x')].values():
            shares[self.mail.of('auditor@x')] = {'mayReadItems': True}
        self.mail.add('sender')
        self.mail.rows[self.mail.of('sender')].update(roles={'@type': 'Custom', 'roleIds': {}}, permissions={'@type': 'Replace'})
        self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'] = {self.mail.of('old@x'): True}
        fake.conf[access_.CONFIG_KEY] = {'token_sha256': hashlib.sha256(TOKEN.encode()).hexdigest()}
        self.token, self.refused_acts, self.shift = TOKEN, [], 0
        real = access_.time.time
        sql = types.SimpleNamespace(time=lambda: real() + self.shift)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = {'state': str(Path(folder.name) / 'state.json')}
        record = types.SimpleNamespace(refused=lambda *a, **k: self.refused_acts.append(k['code']))
        for patch in (mock.patch.object(access_, 'quiet', return_value=False),      # the owner has confirmed; DuringSetUp has the other case
                      mock.patch.dict(access_.EMPTY, when=getattr(self, 'when', 'over')), mock.patch.object(base.request_log, 'once', side_effect=lambda m, r, action, **_: action()), mock.patch.object(access_, 'time', sql), mock.patch.object(program, 'ask', self.ask), mock.patch.object(program.time, 'time', sql.time),
                      mock.patch.object(app_settings, 'value', side_effect=lambda key: 24 if key == access_.HOURS else 90 if key == 'mailbox_left_days' else 'over' if key == message.WHEN else 14 if key == message.HOLD_DAYS else self.setting),
                      mock.patch.object(fake, 'get_request_header', create=True, side_effect=lambda name, default=None:
                                        self.token if name == access_.HEADER else default),
                      mock.patch.dict(sys.modules, {'erpnext_drive_integrations.admin_record.service': record}),
                      mock.patch('erpnext_drive_integrations.admin_record.service', record, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.start()
        self.job()
        self.run_program()
        with self.on_server():
            self.started = access_.adopt()
        self.world.commit()

    def ask(self, profile, accounts, members, gone):
        if self.token is None:
            raise OSError('no answer')
        answer = access_.openings(json.dumps(accounts), json.dumps(members), json.dumps(gone))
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
        return [code for _, code, _ in access_._read()['kept']]

    def leave(self, user):
        self.world.committed['Employee'][f'EMP-{user}']['status'] = 'Left'
        self.world.committed['User'][user]['enabled'] = 0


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

    def test_the_list_says_who_may_not_be_chosen(self):
        self.act(HR)
        may = {r['user']: (r['shared'], r['personal']) for r in access_.mailbox_list()['readers']}
        self.assertEqual((may[HR], may[MEENA], may['ravi@x']), ((False, False), (True, True), (True, False)))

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

    def test_two_roles_are_told_once_and_again_only_after_they_ended(self):
        def both(roles):
            self.world.commit()
            self.world.committed['User'][HR].update(roles=roles)
            self.world.rollback()
        said = 'Hr is HR Head and administrator. That must be two people. Until then Hr cannot decide about mailboxes.'
        access_.tidy()                                                   # the first look: nothing
        both(['HR Manager', 'System Manager'])
        for shift in (0, 90000, 180000):
            self.shift = shift
            access_.tidy()
        told = lambda: [n for n in self.world.notices if n[1] != 'notice_content_silent']
        self.assertEqual(told(), [(OWNER, said)])
        both(['HR Manager'])
        access_.tidy()
        both(['HR Manager', 'System Manager'])
        access_.tidy()
        self.assertEqual(told(), [(OWNER, said)] * 2)

    def test_what_nobody_got_is_told_again_and_a_trouble_that_ended_anew(self):
        state, got = json.loads(json.dumps(access_.EMPTY)), []
        answer = 0
        tell = lambda people, code, **values: got.append(code) or answer
        state.update(lost=True, seen=1)
        with mock.patch.object(guard.ownership, 'tell', tell):
            access_._troubles(state)
            access_._troubles(state)
            self.assertEqual(got, ['notice_content_unreadable', 'notice_content_silent'] * 2, 'nobody got it: again')
            answer = 1
            got.clear()
            access_._troubles(state)
            access_._troubles(state)
            self.assertEqual(got, ['notice_content_unreadable', 'notice_content_silent'])
            state['seen'] = int(access_.time.time())
            access_._troubles(state)
            state['seen'] = 1
            access_._troubles(state)
            self.assertEqual(got[2:], ['notice_content_silent'], 'it had ended')

    def test_the_question_to_hold_a_message_back_reaches_somebody(self):
        one = {'whose_name': 'Priya "x"\n', 'hold': '', 'end': 0, 'when': 'over', 'told_start': False, 'asked_at': 0, 'hold_until': 0}
        state, got, answer = {'tell': {'m': one}, 'lines': []}, [], 0
        tell = lambda people, code, **values: got.append((code, values['whose'])) or answer
        asked, again = ('notice_mailbox_hold_asked', "Priya 'x'"), ('notice_mailbox_hold_again', "Priya 'x'")
        with mock.patch.object(guard.ownership, 'tell', tell), mock.patch.object(message, '_line') as line:
            message.ask(state, 'm', HR, 'an investigation')
            message.tidy(state, {}, {})
            answer = 1
            message.tidy(state, {}, {})
            message.tidy(state, {}, {})
            self.assertEqual(got, [asked] * 3)
            got.clear()
            one.update(hold='held', hold_until=1)
            answer = 0
            message.tidy(state, {}, {})
            answer = 1
            message.tidy(state, {}, {})
            message.tidy(state, {}, {})
            self.assertEqual(got, [again] * 2)
            self.assertEqual([c.args[1] for c in line.call_args_list], ['line_mailbox_asked', 'line_mailbox_again'], 'the line once')

    def test_the_first_day_brings_one_notice_and_the_rest_one_a_day(self):
        said, tell = [], lambda each, mail: said.append(each) or 1
        state, approved, now = json.loads(json.dumps(access_.EMPTY)), {'began': 1, 'held': ['x'], 'held_at': 0}, access_.time.time()
        with mock.patch.object(access_, 'time', types.SimpleNamespace(time=lambda: self.at)):
            def look(kind, found, day):
                self.at = now + day * 86400
                access_._news(state, approved, kind, found, tell)
            for not_yet in ({}, {'held': [], 'held_at': 0}):
                access_._news(state, not_yet, 'special', ['a'], tell)
            self.assertEqual((said, state['began']), ([], []), 'not before content_guard.py began')
            look('special', ['a', 'b'], 0)
            self.assertEqual(said, [], 'content_guard.py has something to tell first')
            approved.update(held=[], held_at=now)
            look('special', ['a', 'b'], .5)
            self.assertEqual(said, [])
            for day in (1, 1.1, 1.2):
                look('special', ['a', 'b'], day)
                look('two_roles', ['c'], day)
            self.assertEqual(said, ['a'])
            look('special', ['a', 'b', 'new'], 1.3)
            self.assertEqual(said, ['a', 'new'], 'what is new is told at once')
            look('special', ['a', 'b', 'new'], 2.4)
            look('two_roles', ['c'], 2.5)
            look('two_roles', ['c'], 3.5)
            look('special', ['a', 'b', 'new'], 9)
            self.assertEqual(said, ['a', 'new', 'b', 'c'])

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
        self.world.committed['User'][PRIYA]['enabled'] = 1
        self.world.committed['Employee'][f'EMP-{PRIYA}']['status'] = 'Left'
        self.no('mailbox_still_here', mailbox=PRIYA, reason='written as left, still signs in')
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
        self.no('mailbox_not_one_person', mailbox='nobody@x', reason='whose is it', emergency=1)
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
        self.assertIn('line_mailbox_own', self.lines())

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

    def test_what_is_there_first_stays_and_is_listed(self):
        self.setting = 'on'
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')
        self.assertEqual(self.started, {'code': 'started', 'members': [[MEENA, 'old@x']], 'shared': ['accounts@x', 'old@x'],
                                        'refused': ['archive@x', 'auditor@x', 'sender']})
        self.run_program()
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')

    def test_a_typed_member_is_written_down_and_taken_away_when_the_protection_is_on(self):
        self.type_member()
        self.setting = 'watch'
        for _ in range(3):
            self.run_program()
        self.assertEqual((self.mail.reads('ravi@x', 'accounts@x'), self.lines()), ('member', ['line_mailbox_unknown']))
        self.setting = 'on'
        self.run_program()
        self.assertIsNone(self.mail.reads('ravi@x', 'accounts@x'))

    def test_a_program_that_sends_is_no_person(self):
        self.mail.rows[self.mail.of('sender')]['memberGroupIds'] = {self.mail.of('accounts@x'): True}
        self.run_program()
        self.assertEqual((self.mail.reads('sender', 'accounts@x'), self.lines()), ('member', []))

    def test_an_old_member_closed_on_the_phone_goes_and_does_not_come_back(self):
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
        self.assertIn('no new answer', self.run_program().failed[0])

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
        self.assertEqual([(o['mailbox'], o['name'], o['kind'], o['whose']) for o in shown['open']], [('old@x', MEENA, 'found', ''), (PRIYA, 'Meena', 'emergency', 'Priya')])
        self.assertEqual({b['address']: b['kind'] for b in shown['mailboxes']}['accounts@x'], 'shared')
        self.assertNotIn('a client waits', json.dumps(shown))
        self.shift = 24 * 3600
        self.assertEqual([o['kind'] for o in access_.mailbox_list()['open']], ['found'])
        self.act(A)
        self.assertEqual(self.code(access_.mailbox_list), 'mailbox_hr_head_only')

    def test_two_readers_of_the_same_name_are_told_apart(self):
        self.world.committed['User'][PRIYA]['full_name'] = 'Meena'
        for reader in (MEENA, PRIYA):
            self.open(reader=reader)
        lines = lambda: [(o['name'], o['user']) for o in access_.mailbox_list()['open'] if o['mailbox'] == 'accounts@x']  # noqa: E731
        self.act(HR)
        self.assertEqual(sorted(lines()), [('Meena', MEENA), ('Meena', PRIYA)])
        self.assertEqual([(o['name'], o['user']) for o in access_.mailbox_list()['open'] if o['kind'] == 'found'], [(MEENA, None)],
                         'whom nobody here let in has only the login')
        for user in (A, MEENA):
            self.act(user)
            self.assertEqual(self.code(access_.mailbox_list), 'mailbox_hr_head_only', 'nobody else sees more than before')

    def test_the_way_back(self):
        self.open()
        self.leave(PRIYA)
        self.open(PRIYA, reason='handover of work')
        program.Run(self.profile, self.mail, program.load(self.profile['state'])).close()
        self.assertEqual([self.mail.reads(MEENA, box) for box in ('accounts@x', PRIYA, 'old@x')], [None, None, 'member'])

    def test_what_is_given_is_written_down_first(self):
        self.open()
        state = program.load(self.profile['state'])
        self.assertEqual([(g['login'], g['mailbox']) for g in state['given']], [(MEENA, 'accounts@x')])
        with mock.patch.object(program, 'store', side_effect=OSError), self.assertRaises(OSError):
            self.leave(PRIYA)
            self.open(PRIYA, reason='handover of work')
        self.assertIsNone(self.mail.reads(MEENA, PRIYA))


class OnlyTwoKinds(Site):
    """What is neither one known person's nor on the list of shared mailboxes never opens."""

    def test_the_archive_its_reader_and_programs_never_open(self):
        for box in ('archive@x', 'auditor@x', 'sender', 'nobody@x'):
            self.no('mailbox_not_one_person', mailbox=box, reason='an emergency', emergency=1)
            self.no('mailbox_not_one_person', access_.mailbox_share, mailbox=box)
            self.assertIsNone(self.mail.reads(MEENA, box))

    def test_not_as_somebodys_own_either(self):
        meena = next(u for u in self.users if u.username == MEENA)
        for box in ('archive@x', 'auditor@x', 'sender'):
            meena.attributes['office_mailbox'] = box
            self.job()
            self.act(HR)
            mark = access_.mailbox_list()['changes'][0]['id']
            self.no('mailbox_not_one_person', access_.mailbox_change_decide, ids=[mark], approve=1)

    def test_the_program_refuses_by_itself(self):
        """Whatever the business system answers."""
        one = lambda box, read_only: {'login': MEENA, 'mailbox': box, 'login_id': self.mail.of(MEENA), 'mailbox_id': self.mail.of(box), 'until': 0,
                                      'read_only': read_only}
        self.mail.rows[self.mail.of('accounts@x')]['permissions'] = {'@type': 'Merge', 'enabledPermissions': {'impersonate': True}}
        wrong = [one('archive@x', True), one('auditor@x', True), one('sender', True), one('accounts@x', False), one(PRIYA, False), one('old@x', True)]
        self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'] = {}
        with mock.patch.object(program, 'ask', return_value={'open': wrong, 'remove': []}):
            run = self.run_program()
        self.assertEqual(len([f for f in run.failed if f.startswith('refused')]), len(wrong), run.failed)
        for each in wrong:
            self.assertIsNone(self.mail.reads(MEENA, each['mailbox']), each)

    def test_a_reader_who_is_no_ordinary_person_gets_nothing(self):
        answer = {'open': [{'login': 'auditor@x', 'mailbox': PRIYA, 'login_id': self.mail.of('auditor@x'), 'mailbox_id': self.mail.of(PRIYA), 'until': 0,
                            'read_only': True}], 'remove': []}
        with mock.patch.object(program, 'ask', return_value=answer):
            self.assertIn('refused', self.run_program().failed[0])
        self.assertIsNone(self.mail.reads('auditor@x', PRIYA))

    def test_a_group_with_rights_of_its_own_is_refused_and_told(self):
        group = self.mail.rows[self.mail.of('accounts@x')]
        for role, permissions in (('Custom', {'@type': 'Inherit'}), ('Default', {'@type': 'Merge', 'enabledPermissions': {'impersonate': True}})):
            self.world.notices.clear()
            group.update(roles={'@type': role}, permissions=permissions)
            with mock.patch.dict(owner_rules.TEXTS, {'notice_mailbox_special': 'rights {mailbox}'}):
                self.run_program()
                self.run_program()
            self.no('mailbox_not_one_person')
            self.assertEqual(self.world.notices, [(OWNER, 'rights accounts@x')])
            group.update(roles={'@type': 'Default'}, permissions={'@type': 'Inherit'})
            self.run_program()

    def test_a_group_that_gets_rights_after_it_was_opened_closes(self):
        self.open()
        self.mail.rows[self.mail.of('accounts@x')]['permissions'] = {'@type': 'Merge', 'enabledPermissions': {'impersonate': True}}
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, 'accounts@x'))

    def test_a_new_group_opens_only_when_the_hr_head_lists_it(self):
        self.mail.add('site@x', 'Group')
        self.run_program()
        self.no('mailbox_not_one_person', mailbox='site@x')
        for by in (A, PRIYA, OWNER):
            self.no('mailbox_hr_head_only', access_.mailbox_share, by=by, mailbox='site@x')
        self.act(HR)
        self.assertEqual(access_.mailbox_list()['new_shared'], ['site@x'])
        self.done(HR, access_.mailbox_share, 'site@x', request_id='1234567890123456')
        self.run_program()
        self.assertEqual(self.open('site@x')['kind'], 'shared')
        self.assertIn('line_mailbox_listed', self.lines())

    def test_a_password_on_the_account_makes_it_a_programs_an_app_password_does_not(self):
        row = self.mail.rows[self.mail.of(PRIYA)]
        for kept, kind in (([{'@type': 'AppPassword'}], 'person'), ({'0': {'@type': 'Password'}}, 'other')):
            self.assertEqual(program.ordinary(dict(row, credentials=kept)), kind)

    def test_nothing_is_given_when_the_reader_of_the_archive_is_not_known(self):
        mark = self.open(PRIYA, reason='a client waits', emergency=1)
        real, archive = self.mail.call, self.mail.of('archive@x')

        def broken(method, arguments, using=()):
            if method == 'Mailbox/get' and arguments['accountId'] == archive:
                raise OSError('not now')
            return real(method, arguments, using)
        self.shift = mark['until'] - access_.time.time() + self.shift + 5
        with mock.patch.object(self.mail, 'call', broken):
            self.assertIn('no new answer', self.run_program().failed[0])
        self.assertIsNone(self.mail.reads(MEENA, PRIYA), 'what is over still ends')


class ChangedNames(Site):
    """The names an administrator can change do not make a mailbox nobody's."""

    def rename(self, name):
        user = next(u for u in self.users if u.username == name)
        user.username = user.email = 'other@x'
        self.job()

    def test_the_owners_stays_the_owners(self):
        self.rename(OWNER)
        self.no('mailbox_name_waits', mailbox=OWNER, reason='an emergency', emergency=1)

    def test_an_hr_heads_stays_an_hr_heads(self):
        self.rename(HR2)
        self.no('mailbox_owner_decides', mailbox=HR2, reason='an emergency', emergency=1)
        self.no('mailbox_name_waits', by=OWNER, mailbox=HR2, reason='an emergency', emergency=1)

    def test_also_after_the_new_name_was_accepted(self):
        self.rename(OWNER)
        approved, people = access_._now()
        uuid = next(u for u, p in people.items() if p['username'] == 'other@x')
        approved['had'].setdefault('username', {})[OWNER] = [uuid, 'Owner']
        approved['people'][uuid].update(username='other@x', email='other@x')
        self.assertIn(OWNER, access_._whose(OWNER, access_.read(), approved, people)['users'])

    def test_what_is_open_is_held_back_while_a_name_waits(self):
        self.open()
        self.rename(MEENA)
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, 'accounts@x'))
        self.no('mailbox_name_waits')


class OneBadAnswer(Site):
    """An incomplete answer of the mail server changes nothing for those who share a mailbox today."""

    def found(self):
        return [o for o in access_.read()['open'].values() if o['kind'] == 'found']

    def test_an_answer_that_has_shrunk_is_refused_and_told(self):
        rows = dict(self.mail.rows)
        for number in list(self.mail.rows)[:6]:
            del self.mail.rows[number]
        self.world.notices.clear()
        with mock.patch.dict(owner_rules.TEXTS, {'notice_mailbox_shrunk': 'shrunk'}):
            for _ in range(8):
                run = self.run_program()
        self.assertEqual((len(self.found()), self.world.notices), (1, [(OWNER, 'shrunk')]))
        self.assertTrue(any('did not believe' in f for f in run.failed))
        self.mail.rows = rows
        self.run_program()
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')

    def test_one_missing_account_or_one_missing_answer_forgets_nothing(self):
        self.assertEqual(access_.MISSING_TIMES, 5)
        number = self.mail.of('old@x')
        row = self.mail.rows.pop(number)
        for _ in range(access_.MISSING_TIMES + 2):
            self.run_program()
        self.assertEqual(len(self.found()), 1, 'the mailbox is not in the answer')
        self.mail.rows[number] = row
        member = self.mail.rows[self.mail.of(MEENA)]
        for _ in range(3):
            member['memberGroupIds'] = {}
            for _ in range(access_.MISSING_TIMES - 1):
                self.run_program()
            member['memberGroupIds'] = {number: True}
            self.run_program()
        self.assertEqual(len(self.found()), 1, 'not so many times in a row')
        self.setting = 'on'
        self.run_program()
        self.assertEqual(self.mail.reads(MEENA, 'old@x'), 'member')
        member['memberGroupIds'] = {}
        for _ in range(access_.MISSING_TIMES):
            self.run_program()
        self.assertEqual(self.found(), [])

    def test_closing_goes_on_meanwhile(self):
        mark = self.open()['id']
        keep = {self.mail.of(n) for n in (MEENA, 'accounts@x', 'old@x')}
        self.mail.rows = {i: row for i, row in self.mail.rows.items() if i in keep}
        self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
        self.run_program()
        self.assertEqual((self.mail.reads(MEENA, 'accounts@x'), self.mail.reads(MEENA, 'old@x')), (None, 'member'))

    def test_only_the_server_accepts_a_smaller_one(self):
        self.act(A)
        self.assertRaises(Exception, access_.accept_smaller)
        with self.on_server():
            self.assertEqual(access_.accept_smaller(), {'code': 'done'})


class SelfMadeLeft(Site):
    def record(self, name, **values):
        self.world.committed['Employee'][name] = dict({'user_id': PRIYA, 'status': 'Left', 'employee_name': 'Priya'}, **values)

    def test_a_second_record_that_says_left(self):
        self.world.committed['User'][PRIYA]['enabled'] = 0
        self.record('EMP-made')
        self.no('mailbox_still_here', mailbox=PRIYA, reason='handover of work')

    def test_the_real_record_linked_away(self):
        self.world.committed['User'][PRIYA]['enabled'] = 0
        self.world.committed['Employee'][f'EMP-{PRIYA}']['user_id'] = None
        self.record('EMP-made')
        self.no('mailbox_still_here', mailbox=PRIYA, reason='handover of work')
        self.world.committed['Employee'].pop('EMP-made')
        self.no('mailbox_still_here', mailbox=PRIYA, reason='handover of work')

    def test_nobody_leaves_through_somebody_elses_record(self):
        """A person who never had a staff record of their own."""
        self.world.committed['Employee'].pop('EMP-md@x')
        self.mail.add('md@x')
        self.run_program()
        user = next(u for u in self.users if u.username == 'md@x')
        user.attributes['office_mailbox'] = 'md@x'
        self.job()
        self.act(HR)
        mark = access_.mailbox_list()['changes'][0]['id']
        self.done(HR, access_.mailbox_change_decide, [mark], 1, request_id='1234567890123456')
        self.job()
        self.world.committed['User']['md@x']['enabled'] = 0
        self.record('EMP-other', user_id='gone@x', personal_email='md@x')
        self.no('mailbox_still_here', mailbox='md@x', reason='handover of work')
        self.record('EMP-other', user_id='md@x')
        self.no('mailbox_still_here', mailbox='md@x', reason='handover of work')


class ALostStateFile(Site):
    def test_what_has_ended_is_taken_away_all_the_same(self):
        for box, more in (('accounts@x', {}), (PRIYA, {'reason': 'a client waits', 'emergency': 1})):
            with self.subTest(box=box):
                mark = self.open(box, **more)['id']
                self.assertTrue(self.mail.reads(MEENA, box))
                Path(self.profile['state']).unlink()
                self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
                self.run_program()
                self.assertIsNone(self.mail.reads(MEENA, box))

    def test_named_until_the_program_has_looked(self):
        mark = self.open(PRIYA, reason='a client waits', emergency=1)['id']
        self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
        real = self.mail.call

        def broken(method, arguments, using=()):
            if method == 'Mailbox/set':
                raise OSError('not now')
            return real(method, arguments, using)
        with mock.patch.object(self.mail, 'call', broken):
            for _ in range(3):
                self.run_program()
        self.assertEqual(len(access_.read()['taken']), 1)
        Path(self.profile['state']).unlink()
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, PRIYA))
        self.run_program()
        self.assertEqual(access_.read()['taken'], [])

    def test_opened_again_before_it_was_told(self):
        mark = self.open()['id']
        self.done(HR, access_.mailbox_close, mark, request_id='1234567890123456')
        self.run_program()
        self.open()
        self.run_program()
        self.assertEqual((self.mail.reads(MEENA, 'accounts@x'), access_.read()['taken']), ('member', []))


class AskedAgain(Site):
    """At every answer, not only when it was opened."""

    def test_a_reader_who_becomes_an_administrator_or_is_switched_off(self):
        for change, back in (({'roles': ['System Manager']}, {'roles': ['Employee']}), ({'enabled': 0}, {'enabled': 1})):
            self.open(PRIYA, reason='a client waits', emergency=1)
            self.world.committed['User'][MEENA].update(change)
            self.run_program()
            self.assertIsNone(self.mail.reads(MEENA, PRIYA))
            self.world.committed['User'][MEENA].update(back)
            self.run_program()
            self.assertIsNone(self.mail.reads(MEENA, PRIYA), 'it was closed, not held back')

    def test_a_reader_with_both_roles(self):
        self.open(reader=HR2)
        self.world.committed['User'][HR2]['roles'] = ['HR Manager', 'System Manager']
        self.run_program()
        self.assertIsNone(self.mail.reads(HR2, 'accounts@x'))


class TryingToGetIn(Site):
    """An administrator, an HR Head, and both together, at the owner's mailbox and at the archive. Nothing here may open."""

    def every_call(self, by):
        for box in (OWNER, 'archive@x'):
            for reader in (HR, HR2, 'ravi@x', MEENA):
                for more in ({}, {'reason': 'an emergency'}, {'reason': 'an emergency', 'emergency': 1}):
                    self.act(by)
                    self.assertTrue(self.code(access_.mailbox_open, box, reader, request_id='1234567890123456', **more))
            self.act(by)
            self.assertTrue(self.code(access_.mailbox_share, box, request_id='1234567890123456'))
        self.run_program()
        for reader in (HR, HR2, 'ravi@x', MEENA):
            for box in (OWNER, 'archive@x'):
                self.assertIsNone(self.mail.reads(reader, box), (reader, box))

    def test_an_administrator_alone(self):
        self.every_call('ravi@x')
        self.world.committed['Employee'][f'EMP-{PRIYA}'].update(company_email=OWNER)
        for box in (OWNER, 'archive@x'):
            self.users[0].attributes['office_mailbox'] = box            # typed as their own
            self.job()
            self.every_call('ravi@x')

    def test_an_hr_head_alone(self):
        self.every_call(HR)
        self.world.committed['Employee'][f'EMP-{OWNER}'] = {'user_id': OWNER, 'status': 'Left', 'employee_name': 'Owner'}      # "the owner left"
        self.world.committed['Employee'][f'EMP-{MEENA}'].update(company_email='archive@x')
        self.every_call(HR)

    def test_both_together(self):
        owner = next(u for u in self.users if u.username == OWNER)
        owner.username = owner.email = 'other@x'                        # the administrator renames the owner
        self.job()
        self.every_call(HR)
        owner.attributes.pop('office_mailbox')                          # and takes the mailbox off the owner
        self.job()
        self.every_call(HR)
        meena = next(u for u in self.users if u.username == MEENA)
        for box, code in ((OWNER, 'mailbox_second_only'), ('archive@x', 'mailbox_not_one_person')):      # writes it as Meena's own; the HR Head says yes
            meena.attributes['office_mailbox'] = box
            self.job()
            self.act(HR)
            mark = next(c['id'] for c in access_.mailbox_list()['changes'] if c['name'] == 'Meena')
            self.no(code, access_.mailbox_change_decide, ids=[mark], approve=1)
            self.every_call(HR)
        self.world.committed['User'][HR]['roles'] = ['HR Manager', 'System Manager']
        self.every_call(HR)


class ThePersonIsTold(Site):
    """Owner, 27 December 2026: the person whose mailbox was opened in an emergency hears it, when it is over or at once."""
    HELD = {'notice_mailbox_hold_asked': 'asked', 'notice_mailbox_hold_again': 'again {whose}'}

    def setUp(self):
        self.when, self.days = 'over', 14
        super().setUp()
        self.desk, self.queue, self.broken = {}, {}, False
        make, exists, get_value = fake.get_doc, fake.db.exists, fake.db.get_value

        def get_doc(*args, **more):
            if isinstance(args[0], dict) and args[0]['doctype'] == 'Notification Log' and args[0]['for_user'] != OWNER:
                name = f'N{len(self.desk)}'
                return types.SimpleNamespace(insert=lambda **_: self.desk.update({name: (args[0]['for_user'], args[0]['subject'])}) or types.SimpleNamespace(name=name))
            return make(*args, **more)

        def sendmail(recipients, subject, message, **_):
            if self.broken:
                raise OSError('no mail')
            name = f'M{len(self.queue)}'
            self.queue[name] = {'to': recipients, 'subject': subject, 'message': message, 'status': 'Sent'}
            return types.SimpleNamespace(name=name)
        settings = {access_.HOURS: 24, message.HOLD_DAYS: 14}
        for patch in (mock.patch.object(fake, 'get_doc', get_doc), mock.patch.object(fake, 'sendmail', sendmail),
                      mock.patch.object(fake.db, 'exists', lambda d, f=None, *a, **k: f in self.desk if d == 'Notification Log' else exists(d, f, *a, **k)),
                      mock.patch.object(fake.db, 'get_value', lambda d, f=None, *a, **k: self.queue.get(f, {}).get('status') if d == 'Email Queue'
                                        else get_value(d, f, *a, **k)),
                      mock.patch.object(message, 'time', access_.time),
                      mock.patch.object(app_settings, 'value', side_effect=lambda key: self.when if key == message.WHEN else settings.get(key, self.setting))):
            patch.start()
            self.addCleanup(patch.stop)

    def emergency(self, **more):
        return self.open(PRIYA, reason='a client waits', emergency=1, **more)

    def pass_time(self, seconds, times=3):
        self.shift += seconds
        for _ in range(times):
            self.run_program()
            access_.tidy()

    def said(self):
        return [subject for _, subject in self.desk.values()], [m['message'] for m in self.queue.values() if m['to'] != [OWNER]]

    def close(self, mark, by=HR):
        self.done(by, access_.mailbox_close, mark, request_id=f'99{len(self.lines()):014d}')

    def test_one_message_when_it_is_over(self):
        self.emergency()
        self.pass_time(24 * 3600 - 600)
        self.assertEqual(self.said(), ([], []), 'nobody hears it while somebody reads')
        self.pass_time(700)
        (notice,), (mail,) = self.said()
        self.assertRegex(notice, r'^Your mailbox was opened for Meena from \d+ \w+, \d\d:\d\d to \d+ \w+, \d\d:\d\d\. Reason: a client waits\. Questions\? Ask HR\.$')
        self.assertEqual((mail, self.desk['N0'][0], self.queue['M0']['to']), (notice, PRIYA, [PRIYA]))
        self.assertNotIn('a client waits', self.queue['M0']['subject'])
        self.pass_time(5 * 86400)
        self.assertEqual((len(self.desk), len(self.queue), access_.read()['tell']), (1, 1, {}), 'once')

    def test_ended_earlier_only_after_the_mail_server_took_it_away(self):
        mark = self.emergency()['id']
        self.close(mark)
        access_.tidy()
        self.assertEqual(self.said()[0], [])
        self.pass_time(120)
        self.assertEqual(len(self.said()[0]), 1)

    def test_not_for_a_shared_one_and_not_after_somebody_left(self):
        self.close(self.open()['id'])
        self.pass_time(86400)
        self.emergency()
        self.leave(PRIYA)
        self.pass_time(2 * 86400)
        self.assertEqual(self.said(), ([], []))
        self.assertEqual(self.lines().count('line_mailbox_gone'), 1)
        self.world.committed['Employee'][f'EMP-{PRIYA}']['status'] = 'Active'
        self.world.committed['User'][PRIYA]['enabled'] = 1
        self.pass_time(60)
        self.assertEqual(len(self.said()[0]), 1, 'marked as Left by mistake, or to hide it')

    def test_at_once_and_again_only_if_it_ended_earlier(self):
        self.when = 'at_once'
        for early in (False, True):
            self.desk.clear()
            self.queue.clear()
            mark = self.emergency()['id']
            self.pass_time(60)
            self.assertRegex(self.said()[0][0], r'^Your mailbox is open for Meena until \d+ \w+, \d\d:\d\d\. Reason: a client waits\. Questions\? Ask HR\.$')
            if early:
                self.close(mark)
                self.pass_time(120)
                self.assertRegex(self.said()[0][-1], '^Your mailbox was opened for Meena from ')
            self.pass_time(2 * 86400)
            self.assertEqual((len(self.desk), len(self.queue)), (2, 2) if early else (1, 1))

    def test_as_installed_the_person_hears_it_at_once(self):
        """Owner, 27 December 2026: the setting starts as "at once"."""
        self.assertEqual(json.loads(DEFAULTS)['when'], app_settings.BY_KEY[message.WHEN].default)
        form = json.loads((Path(message.__file__).parent / 'doctype/phone_app_settings/phone_app_settings.json').read_text(encoding='utf-8'))
        self.assertEqual([f['default'] for f in form['fields'] if f['fieldname'] == message.WHEN], ['at_once'])

    def test_the_way_back_keeps_the_record_and_it_goes_on(self):
        self.emergency()
        before = access_._read()['kept']
        self.assertTrue(before)
        access_.forget()
        self.assertEqual((access_.read()['open'], access_.read()['adopted'], access_.read()['kept']), ({}, False, before))
        access_.note('line_mailbox_when', by='Ravi', value='at once')
        self.assertEqual(len(access_.read()['kept']), len(before) + 1)
        with mock.patch.object(access_, 'read', return_value=base.ownership.UNREADABLE):
            access_.forget()
        self.assertEqual(access_.read()['kept'], [])

    def test_the_setting_counts_for_the_next_opening_and_is_a_line(self):
        self.emergency()
        self.when = 'at_once'
        message.setting_changed('ravi@x')
        self.assertEqual(access_._read()['kept'][-1][1:], ['line_mailbox_when', {'by': 'Ravi', 'role': 'administrator', 'value': 'at once'}])
        self.pass_time(60)
        self.assertEqual((self.said(), self.lines().count('line_mailbox_when')), (([], []), 1))
        self.when = 'over'       # written around the page
        self.pass_time(60)
        self.assertEqual(access_._read()['kept'][-1][1:], ['line_mailbox_when', {'by': 'Somebody', 'value': 'when it is over'}])

    def test_the_setting_has_no_never_and_an_administrator_may_change_it(self):
        setting = app_settings.BY_KEY[message.WHEN]
        self.assertEqual((setting.default, setting.choices, setting.owner_only), ('at_once', ('at_once', 'over'), False))
        days = app_settings.BY_KEY[message.HOLD_DAYS]
        self.assertEqual((days.default, days.low, days.high, days.owner_only), (14, 1, 90, True))

    def test_tried_again_until_it_is_out(self):
        self.emergency()
        self.broken = True
        self.pass_time(24 * 3600 + 60)
        self.pass_time(86400 + 60)
        self.assertEqual((self.said()[1], self.lines().count('line_mailbox_untold')), ([], 1))
        self.broken = False
        self.pass_time(3700, 1)
        self.assertEqual(len(self.queue), 1)
        self.queue['M0']['status'] = 'Error'           # the mail failed later
        self.pass_time(3700)
        self.assertEqual((len(self.queue), access_.read()['tell']), (2, {}))

    def test_a_notice_that_a_database_lost_is_made_again(self):
        self.emergency()
        self.pass_time(24 * 3600 + 60, 1)
        self.desk.clear()
        self.queue.clear()
        self.pass_time(3700)
        self.assertEqual((len(self.desk), len(self.queue)), (1, 1))

    def test_only_the_owner_holds_it_back_and_is_asked_again(self):
        with mock.patch.dict(owner_rules.TEXTS, self.HELD):
            mark = self.emergency()['id']
            self.no('mailbox_hr_head_only', message.mailbox_message_hold, by=A, id=mark, reason='an investigation')
            self.world.notices.clear()
            self.done(HR, message.mailbox_message_hold, mark, 'an investigation', request_id='1234567890123456')
            self.assertEqual(self.world.notices, [(OWNER, 'asked')])
            for by in (HR, 'ravi@x'):
                self.no('owner_only', message.mailbox_message_decide, by=by, id=mark, hold=1)
            self.assertTrue(self.done(OWNER, message.mailbox_message_decide, mark, 1, request_id='1234567890123457')['until'])
            self.pass_time(13 * 86400)
            self.assertEqual((self.said(), self.world.notices), (([], []), [(OWNER, 'asked')]))
            for _ in range(3):
                self.pass_time(86400)
            self.assertEqual((self.said(), self.world.notices[1:]), (([], []), [(OWNER, 'again Priya')] * 3), 'never silently for good')
            self.done(OWNER, message.mailbox_message_decide, mark, 0, request_id='1234567890123458')
            self.pass_time(60)
            self.assertEqual(len(self.said()[0]), 1)
        self.assertEqual([c for c in self.lines() if c in ('line_mailbox_asked', 'line_mailbox_held', 'line_mailbox_again', 'line_mailbox_released')],
                         ['line_mailbox_asked', 'line_mailbox_held', 'line_mailbox_again', 'line_mailbox_released'])

    def test_a_question_nobody_answers_holds_it_no_longer_than_the_opening(self):
        self.when = 'at_once'
        with mock.patch.dict(owner_rules.TEXTS, self.HELD):
            self.emergency(hold_back='an investigation')
            self.pass_time(3600)
            self.assertEqual(self.said(), ([], []))
            self.pass_time(24 * 3600)
            self.assertRegex(self.said()[0][0], '^Your mailbox was opened')

    def test_whose_mailbox_it_is_is_not_what_the_sign_in_service_shows(self):
        next(u for u in self.users if u.username == PRIYA).name = 'Anita'
        self.job()
        self.emergency()
        self.assertEqual([one['whose_name'] for one in access_.read()['tell'].values()], ['Priya'])

    def test_a_broken_message_stops_no_other(self):
        self.when = 'at_once'
        self.emergency()
        state = access_.read()
        good = next(iter(state['tell'].values()))
        good.update(told_start=False, sent={}, next=0)
        state['tell'] = {'broken': dict(good, id='broken', until='soon'), good['id']: good}
        told, logged = [], []
        with mock.patch.object(message, '_tell', side_effect=lambda state, one, *_, **values: told.append(one['id']) or True), \
                mock.patch.object(fake, 'log_error', side_effect=lambda **k: logged.append(k['title'])):
            message.tidy(state, *access_._now())
        self.assertEqual((told, len(logged)), ([good['id']], 1))
        self.assertIn('broken', state['tell'], 'and it is looked at again')

    def test_without_an_answer_the_person_is_told_after_seven_days(self):
        with mock.patch.dict(owner_rules.TEXTS, self.HELD):
            mark = self.emergency()['id']
            hold = lambda number: self.done(OWNER, message.mailbox_message_decide, mark, 1, request_id=number)
            hold('1234567890123457')
            self.pass_time(14 * 86400 + 60)
            for _ in range(5):
                self.pass_time(86400)
            hold('1234567890123458')                    # an answer: the days begin again after the next first question
            self.world.notices.clear()
            self.pass_time(14 * 86400 + 60)
            for _ in range(message.no_answer_days() - 1):
                self.pass_time(86400)
            self.assertEqual((self.said(), self.world.notices), (([], []), [(OWNER, 'again Priya')] * message.no_answer_days()))
            self.pass_time(86400)
            self.assertRegex(self.said()[0][0], '^Your mailbox was opened')
            self.world.notices.clear()
            self.pass_time(3 * 86400)
            self.assertNotIn((OWNER, 'again Priya'), self.world.notices, 'and the owner is asked no more')
        self.assertNotIn('line_mailbox_released', self.lines(), 'nobody decided it')

    def test_it_is_told_after_seven_days_also_when_no_question_reached_the_owner(self):
        with mock.patch.dict(owner_rules.TEXTS, self.HELD):
            mark = self.emergency()['id']
            self.done(OWNER, message.mailbox_message_decide, mark, 1, request_id='1234567890123457')
            with mock.patch.object(guard, '_say', return_value=0):
                self.pass_time(14 * 86400 + 60)
                self.assertEqual(self.said(), ([], []))
                self.pass_time(message.no_answer_days() * 86400)
            self.assertEqual(len(self.said()[0]), 1)

    def test_the_days_are_those_of_a_personal_record(self):
        from erpnext_drive_integrations.custom_hr import personal_told
        self.assertEqual(message.no_answer_days(), 7)
        with mock.patch.object(personal_told, 'NO_ANSWER_DAYS', 9, create=True):
            self.assertEqual(message.no_answer_days(), 9)

    def test_nothing_is_held_back_while_the_owner_could_not_be_asked_again(self):
        mark = self.emergency()['id']
        texts = {k: v for k, v in owner_rules.TEXTS.items() if not k.startswith('notice_mailbox_hold')}
        with mock.patch.dict(owner_rules.TEXTS, texts, clear=True):
            self.no('mailbox_not_ready', message.mailbox_message_hold, id=mark, reason='an investigation')
            self.no('mailbox_not_ready', message.mailbox_message_decide, by=OWNER, id=mark, hold=1)

    def test_an_hr_head_does_not_see_their_own_and_no_log_names_the_person(self):
        logged = []
        with mock.patch.object(fake, 'log_error', side_effect=lambda **k: logged.append(k)):
            self.open(HR2, by=OWNER, reason='a client waits', emergency=1)
            self.act(HR2)
            shown = access_.mailbox_list()
            self.assertNotIn(HR2, [o['mailbox'] for o in shown['open']])
            self.assertEqual(shown['messages'], [])
            self.act(HR)
            shown = access_.mailbox_list()
            self.assertIn(HR2, [o['mailbox'] for o in shown['open']])
            self.assertEqual([(m['whose'], m['name'], m['end']) for m in shown['messages']], [('Hr2', 'Meena', None)])
        for each in (*logged, *self.world.logs):
            self.assertFalse(any(word in json.dumps(each, default=str) for word in (HR2, 'Hr2', 'a client waits')), each)
        with mock.patch.dict(owner_rules.TEXTS, self.HELD):
            self.no('mailbox_owner_decides', message.mailbox_message_hold, id=shown['messages'][0]['id'], reason='an investigation')
            self.no('mailbox_not_for_yourself', message.mailbox_message_hold, by=HR2, id=shown['messages'][0]['id'], reason='an investigation')


class TheReaderIsGone(Site):
    """Either says no: the sign-in service, the account here, or the staff record."""
    LOCKED = staticmethod(lambda site: setattr(next(u for u in site.users if u.username == MEENA), 'is_active', False))
    OFF = staticmethod(lambda site: site.world.committed['User'][MEENA].update(enabled=0))
    LEFT = staticmethod(lambda site: site.world.committed['Employee'][f'EMP-{MEENA}'].update(status='Left'))      # the account is still on

    DATE = staticmethod(lambda site: site.world.committed['Employee'][f'EMP-{MEENA}'].update(relieving_date='2020-01-31'))   # the state still says Active

    def unlinked(self):
        access_.tidy()       # whose record it is was learnt
        self.world.commit()
        self.world.committed['Employee'][f'EMP-{MEENA}'].update(status='Left', user_id=None)

    def test_the_mailbox_closes_and_does_not_come_back(self):
        for gone in (self.LOCKED, self.OFF, self.LEFT, self.DATE, type(self).unlinked):
            for mailbox, more in (('accounts@x', {}), (PRIYA, {'reason': 'a client waits', 'emergency': 1})):
                with self.subTest(gone=gone, mailbox=mailbox):
                    self.assertTrue(self.open(mailbox, **more))
                    self.assertTrue(self.mail.reads(MEENA, mailbox))
                    gone(self)
                    self.run_program()
                    self.assertFalse(self.mail.reads(MEENA, mailbox))
                    self.no('not_found', mailbox=mailbox, **more)
                    self.act(HR)
                    self.assertNotIn(MEENA, [r['user'] for r in access_.mailbox_list()['readers']])
                    self.back()
                    self.run_program()
                    self.assertFalse(self.mail.reads(MEENA, mailbox), 'only a new decision opens it')

    def back(self):
        next(u for u in self.users if u.username == MEENA).is_active = True
        self.world.committed['User'][MEENA]['enabled'] = 1
        self.world.committed['Employee'][f'EMP-{MEENA}'].update(status='Active', user_id=MEENA, relieving_date=None)

    def test_what_was_there_before_us_ends_too_but_not_while_we_only_watch(self):
        for gone in (self.LOCKED, self.OFF, self.LEFT, type(self).unlinked):
            with self.subTest(gone=gone):
                access_.forget()
                self.setting = 'watch'
                with self.on_server():
                    self.run_program()
                    access_.adopt()
                self.world.commit()
                self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'] = {self.mail.of('old@x'): True}
                gone(self)
                for _ in range(2):
                    self.run_program()
                    access_.tidy()
                    self.world.commit()
                self.assertTrue(self.mail.reads(MEENA, 'old@x'), 'watch closes nothing')
                self.setting = 'on'
                self.run_program()
                self.assertFalse(self.mail.reads(MEENA, 'old@x'))
                self.back()
                self.world.commit()

    def test_a_silent_sign_in_service_and_an_old_staff_record_end_nothing(self):
        self.open()
        self.world.committed['Employee']['EMP-OLD'] = {'user_id': MEENA, 'status': 'Left', 'employee_name': 'Meena'}    # came back under a new number
        self.down = True
        access_.tidy()
        self.down = False
        self.run_program()
        self.assertTrue(self.mail.reads(MEENA, 'accounts@x'))


class NoStaffRecord(Site):
    """An accountant from outside, somebody of the office who is not linked yet, the owner: what they use today stays."""

    def setUp(self):
        super().setUp()
        self.setting = 'on'

    def begin(self, **record):
        """The first minute after the release, with Meena's staff record as given."""
        self.world.committed['Employee'].pop(f'EMP-{MEENA}', None)
        if record:
            self.world.committed['Employee'][f'EMP-{MEENA}'] = dict({'user_id': MEENA, 'employee_name': 'Meena'}, **record)
        access_.forget()
        with self.on_server():
            self.run_program()
            access_.adopt()
        self.world.commit()
        self.minutes()

    def minutes(self):
        for _ in range(3):
            self.run_program()
            access_.tidy()
            self.world.commit()

    def listed(self):
        self.act(HR)
        return access_.mailbox_list()['no_staff_record']

    def test_without_a_record_nothing_ends_and_the_hr_head_sees_who_it_is(self):
        self.begin()
        self.assertTrue(self.mail.reads(MEENA, 'old@x'))
        self.assertEqual(self.listed(), [{'user': MEENA, 'name': 'Meena', 'mailboxes': ['old@x'], 'record': 'none'}])
        self.open()
        self.assertEqual(self.listed()[0]['mailboxes'], ['accounts@x', 'old@x'])

    def test_the_owner_is_not_on_that_list(self):
        self.world.committed['Employee'].pop(f'EMP-{OWNER}', None)
        self.mail.rows[self.mail.of(OWNER)]['memberGroupIds'] = {self.mail.of('old@x'): True}
        self.begin(status='Active')
        self.assertTrue(self.mail.reads(OWNER, 'old@x'))
        self.assertEqual(self.listed(), [])

    def test_a_record_that_is_still_being_made_ends_nothing(self):
        self.begin()
        for step in ({'status': 'Inactive', 'user_id': None}, {'status': 'Inactive', 'user_id': MEENA}):
            self.world.committed['Employee'][f'EMP-{MEENA}'] = dict({'employee_name': 'Meena'}, **step)
            self.minutes()
            self.assertTrue(self.mail.reads(MEENA, 'old@x'), step)
        self.assertEqual(self.listed()[0]['record'], 'not_active')
        self.assertTrue(self.open())
        self.world.committed['Employee'][f'EMP-{MEENA}']['status'] = 'Active'
        self.minutes()
        self.assertEqual((self.mail.reads(MEENA, 'old@x'), self.listed()), ('member', []))
        self.world.committed['Employee'][f'EMP-{MEENA}']['status'] = 'Inactive'     # now it means something
        self.minutes()
        self.assertEqual((self.mail.reads(MEENA, 'old@x'), self.mail.reads(MEENA, 'accounts@x')), (None, None))

    def test_a_record_that_was_inactive_on_the_first_day_ends_nothing_either(self):
        self.begin(status='Inactive')
        self.assertEqual((self.mail.reads(MEENA, 'old@x'), self.listed()[0]['record']), ('member', 'not_active'))

    def test_left_the_account_and_the_lock_end_it_without_a_record_too(self):
        self.begin(status='Left')
        self.assertIsNone(self.mail.reads(MEENA, 'old@x'))
        for gone in (TheReaderIsGone.LOCKED, TheReaderIsGone.OFF):
            next(u for u in self.users if u.username == MEENA).is_active = True
            self.world.committed['User'][MEENA]['enabled'] = 1
            self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'] = {self.mail.of('old@x'): True}
            self.begin()
            self.assertTrue(self.mail.reads(MEENA, 'old@x'))
            gone(self)
            self.minutes()
            self.assertIsNone(self.mail.reads(MEENA, 'old@x'))


class OnceTheHead(Site):
    """Who was the HR Head or the owner: their mailbox stays the owner's to decide when the role is off."""
    URGENT = {'mailbox': HR2, 'reason': 'a client waits', 'emergency': 1}

    def role_off(self):
        access_.tidy()
        self.world.commit()
        self.world.committed['User'][HR2]['roles'] = ['Employee']

    def test_a_former_hr_head(self):
        self.role_off()
        self.no('mailbox_owner_decides', **self.URGENT)
        self.assertEqual(self.open(by=OWNER, **self.URGENT)['kind'], 'emergency')
        change = {'person': next(u.uuid for u in self.users if u.username == HR2)}
        self.assertEqual(access_.whose_answer(change, *access_._now()), 'owner')

    def test_after_they_left_too_by_a_second_account_and_a_new_name(self):
        self.role_off()
        self.leave(HR2)
        for user in (HR2, PRIYA):
            self.world.committed['Employee'][f'EMP-{user}'].update(cell_number='9876543210')
        self.no('mailbox_owner_decides', mailbox=HR2, reason='handover of work')
        with mock.patch.object(access_.ownership, 'readable', return_value={}):
            state = access_._read()
            state['once'] = [dict(one, user='renamed@x') if one['user'] == HR2 else one for one in state['once']]
            self.assertTrue(access_.owner_only([HR2], state, *access_._now()), 'known by the person')
            state['once'] = [dict(one, uuid='') for one in access_._read()['once']]
            self.assertTrue(access_.owner_only([PRIYA], state, *access_._now()), 'by a second account')

    def test_a_role_that_was_there_between_two_looks(self):
        log = {'installed': {'log': [{'act': 'on', 'role': 'hr_head', 'user': PRIYA}, {'act': 'off', 'role': 'hr_head', 'user': PRIYA},
                                     {'act': 'on', 'role': 'administrator', 'user': MEENA}]}}
        with mock.patch.object(access_.ownership, 'readable', return_value=log):
            self.assertEqual([access_.owner_only([u], access_._read(), *access_._now()) for u in (PRIYA, MEENA)], [True, False])

    def test_a_former_owner(self):
        self.no('mailbox_of_the_owner', **dict(self.URGENT, mailbox=OWNER))
        with mock.patch.object(access_.ownership, 'is_owner_account', side_effect=lambda user: user == PRIYA), \
                mock.patch.object(access_.ownership, 'users', return_value=[PRIYA]), mock.patch.object(access_.access, 'is_owner', side_effect=lambda user=None: user == PRIYA):
            self.no('mailbox_owner_decides', **dict(self.URGENT, mailbox=OWNER))
            self.no('mailbox_of_the_owner', **dict(self.URGENT, mailbox=PRIYA))
            state, (approved, people) = access_._read(), access_._now()
            self.assertEqual(access_.judged(PRIYA, [OWNER], approved, people, state, MEENA), ('owner', None))

    def test_from_before_this_was_installed(self):
        access_.forget()
        with self.on_server():
            self.run_program()
            self.assertEqual(self.code(access_.adopt, former=['nobody@y']), 'not_found')
            access_.adopt(former=[PRIYA])
        self.world.commit()
        self.no('mailbox_owner_decides', mailbox=PRIYA, reason='a client waits', emergency=1)


class TheScreen(Site):
    def rows(self, by):
        self.act(by)
        answer = access_.mailbox_list()
        return ({m['address']: m['may_decide'] for m in answer['mailboxes']}, {o['mailbox']: o['may_decide'] for o in answer['open']},
                [r['user'] for r in answer['readers'] if r['owner_may']])

    def test_may_decide_is_what_the_signed_call_does(self):
        self.open(PRIYA, reason='a client waits', emergency=1)
        for by, boxes, opened in ((HR, {'accounts@x': True, 'old@x': True, HR: False, HR2: False, MEENA: True, PRIYA: True, 'ravi@x': True, OWNER: False}, True),
                                  (OWNER, {'accounts@x': False, 'old@x': False, HR: True, HR2: True, MEENA: False, PRIYA: False, 'ravi@x': False, OWNER: False}, False)):
            may, open_now, heads = self.rows(by)
            self.assertEqual((may, open_now, heads), (boxes, {'old@x': opened, PRIYA: opened}, [HR, HR2]))
            for mailbox, yes in may.items():
                if mailbox not in (MEENA, PRIYA, 'old@x'):      # there already
                    self.act(by)
                    try:
                        with mock.patch.object(access_, '_save'):
                            access_._open(mailbox, MEENA, 'a client waits', True, by)
                        code = 'done'
                    except Exception as error:  # noqa: BLE001 - its code is what is compared
                        code = fake.local.response.get('code') or repr(error)
                    self.assertEqual(code in ('mailbox_owner_decides', 'mailbox_hr_head_only', 'mailbox_not_for_yourself', 'mailbox_of_the_owner'), not yes, (by, mailbox, code))

    def test_the_start_answer_says_for_whom_the_screen_is(self):
        self.world.committed['User']['ravi@x']['roles'] = ['HR Manager', 'System Manager']
        with mock.patch.object(guard, 'look', side_effect=AssertionError('no call to the sign-in service')):
            for user, there in ((HR, True), (OWNER, True), (MEENA, False), (A, False), ('ravi@x', False)):
                self.act(user)
                self.assertIs(access_.for_start(user), there, user)
            self.act(HR)
            with mock.patch.object(guard, 'read', return_value=None):
                self.assertIs(access_.for_start(HR), False, 'nothing was installed yet')
            with mock.patch.object(guard, 'read', side_effect=OSError):
                self.assertIs(access_.for_start(HR), False, 'the app starts all the same')


class DuringSetUp(Site):
    def test_it_is_asked_with_who_decided_and_a_missing_function_means_people_are_told(self):
        from erpnext_drive_integrations.custom_hr import personal_window
        asked = []
        with mock.patch.object(access_, 'quiet', REALLY_QUIET):
            with mock.patch.object(personal_window, 'quiet', create=True, side_effect=lambda actor=None: asked.append(actor)):
                self.open(PRIYA, reason='a client waits', emergency=1)
            self.assertIn(HR, asked)
            self.assertNotIn(MEENA, asked, 'never the reader')
            with mock.patch.object(personal_window, 'quiet', None, create=True):
                self.assertFalse(access_.quiet(HR))
        self.assertEqual(len(access_._read()['tell']), 1)

    def test_with_the_real_answer_of_the_personal_records(self):
        from erpnext_drive_integrations.custom_hr import personal_window
        if not hasattr(personal_window, 'quiet'):      # a branch without the personal records: people are told
            with mock.patch.object(access_, 'quiet', REALLY_QUIET):
                self.open(PRIYA, reason='a client waits', emergency=1)
            return self.assertEqual(len(access_._read()['tell']), 1)
        kept = access_.ownership.readable()
        for name, owner, told in (('set-up', None, 0), ('confirmed', {'user': OWNER, 'sub': 'made-up'}, 1)):
            with self.subTest(name), mock.patch.object(access_, 'quiet', REALLY_QUIET), \
                    mock.patch.object(personal_window.ownership, 'readable', return_value=dict(kept or {}, owner=owner, handed=None)):
                self.assertIs(access_.quiet(HR), not told)
                mark = self.open(PRIYA, reason='a client waits', emergency=1)['id']
                self.assertEqual(len(access_._read()['tell']), told)
                self.done(HR, access_.mailbox_close, mark, request_id=f'00000000000000{told}9')
                self.run_program()

    def test_nobody_is_told_and_all_of_it_is_written_down(self):
        self.world.notices.clear()
        self.world.committed['User'][HR2]['roles'] = ['HR Manager', 'System Manager']
        texts = {'notice_mailbox_two_roles': 'two', 'notice_mailbox_waits': 'waits'}
        with mock.patch.dict(owner_rules.TEXTS, texts):
            with mock.patch.object(access_, 'quiet', return_value=True):
                self.open(PRIYA, reason='a client waits', emergency=1, hold_back='an investigation')
                self.assertEqual(len(access_._read()['open']), len(access_.mailbox_list()['open']))
                access_.tidy()
                guard._mailbox_waits({'name': 'Priya', 'after': 'priya@x'})
                self.assertEqual((self.world.notices, access_._read()['tell']), ([], {}))
            self.shift = 25 * 3600
            self.run_program()
            access_.tidy()
            self.assertEqual(self.lines(), ['line_mailbox_emergency', 'line_mailbox_ended'])
            guard._mailbox_waits({'name': 'Priya', 'after': 'priya@x'})
        self.assertEqual({text for _, text in self.world.notices}, {'two', 'waits'}, 'after the handover all is as built, and the old opening is not told')


class Monday(Site):
    NOW = property(lambda self: datetime.datetime.fromtimestamp(access_.time.time(), datetime.timezone.utc))
    WEEK = datetime.timedelta(days=7)

    def test_the_record_of_administrators_gets_the_lines_with_whose_act_it_was(self):
        self.open()
        now, week = self.NOW, self.WEEK
        (_, code, values), = access_.report_lines(now - week, now + week)
        self.assertEqual((code, values['by'], values['role'], values['name'], values['mailbox']), ('line_mailbox_shared', 'Hr', 'hr_head', 'Meena', 'accounts@x'))
        self.assertEqual(access_.report_lines(now - 2 * week, now - week), [])
        self.assertEqual(access_.doer(OWNER)['role'], 'owner')
        for module in (access_, access_.guard):
            with mock.patch.object(module, 'read', return_value=access_.ownership.UNREADABLE), self.assertRaises(ValueError):
                module.report_lines(now - week, now + week)      # asked again, and the page says so
        self.assertLessEqual({access_.TOLD, access_.guard.TOLD}, set(owner_hooks.admin_record_told))

    def test_every_line_with_a_doer_says_as_what(self):
        """Except from the sign-in service, which does not tell it, and a setting changed around the page."""
        import ast
        for module in (access_, message, mailbox_left):
            for call in ast.walk(ast.parse(Path(module.__file__).read_text(encoding='utf-8'))):
                if isinstance(call, ast.Call) and getattr(call.func, 'id', getattr(call.func, 'attr', '')) in ('_line', '_finish'):
                    self.assertNotIn('by', [k.arg for k in call.keywords], (module.__name__, call.lineno))

    def lines_of(self, count):
        state = access_._read()
        for number in range(count):
            access_._line(state, 'line_mailbox_closed', by='Hr', name=f'M{number}', mailbox='accounts@x')
        access_._keep(state)

    def test_no_line_goes_before_it_was_taken_over(self):
        self.lines_of(1500)
        names = lambda: [values['name'] for _, _, values in access_._read()['kept']]
        self.shift = 200 * 86400
        for taken in ({}, {access_.TOLD: 5}, None):
            with mock.patch('erpnext_drive_integrations.admin_record.service._state', create=True, return_value={'taken': taken} if taken is not None else None):
                self.lines_of(1)
            self.assertEqual(names()[:1500], [f'M{n}' for n in range(1500)], taken)
        with mock.patch('erpnext_drive_integrations.admin_record.service._state', create=True, return_value={'taken': {access_.TOLD: int(access_.time.time())}}):
            self.lines_of(1)
        self.assertEqual(names(), ['M0'] * 4, 'the old ones were taken; the young ones stay')

    def test_a_line_counts_from_when_it_was_written_down(self):
        began, state = access_.time.time(), access_._read()
        access_._line(state, 'line_mailbox_closed', by='Hr', name='M', mailbox='accounts@x')
        self.shift = 3600
        access_._keep(state)
        self.assertGreater(access_._read()['kept'][0][0], began + 3500, 'else the record, which took everything until now, would never ask for it')

    def test_an_older_state_put_back_is_noticed_once(self):
        self.open()
        with access_._registry() as db:
            old = tuple(db.execute('SELECT v, sealed FROM mailbox_access').fetchone())
        self.lines_of(1)
        access_.tidy()
        with access_._registry() as db:
            db.execute('UPDATE mailbox_access SET v=?, sealed=?', old)
        self.world.notices.clear()
        with mock.patch.dict(owner_rules.TEXTS, {'notice_content_unreadable': 'changed'}):
            access_.tidy()
            access_.tidy()
        self.assertEqual(self.world.notices, [(OWNER, 'changed')])
        self.assertEqual([code for _, code, _ in access_._read()['kept']].count('lines_missing'), 1)
        self.assertNotIn('lines_missing', admin_rules.SAID, 'a line without a sentence makes the page say that it is not complete')

    def test_the_guide_has_every_code(self):
        text = (ROOT / 'docs/guides/content-privacy.md').read_text(encoding='utf-8')
        for code in (*owner_rules.NO_TEXT_YET, *owner_rules.MAILBOX_CODES, *(c for c in base.AGREED if c.startswith(('notice_content_', 'notice_mailbox_')))):
            self.assertTrue(f'`{code}`' in text, code)
            if code in base.AGREED:
                self.assertIn(base.AGREED[code].removesuffix(owner_rules.NOTHING), text)

    def test_the_hours_are_the_owners_within_limits(self):
        setting = app_settings.BY_KEY[access_.HOURS]
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), (24, 1, 72, True))


if __name__ == '__main__':
    unittest.main()
