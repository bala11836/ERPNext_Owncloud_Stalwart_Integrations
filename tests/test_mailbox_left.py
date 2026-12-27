"""One person follows another (owner, 27 December 2026): Priya has left, Meena reads her mailbox for a while, Priya's address takes no mail and sends none,
and everything comes back if she does. The mail server is the stand-in of test_mailbox_access.py. Written with AI assistance (Claude)."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import test_mailbox_access as stand
from test_mailbox_access import A, HR, HR2, MEENA, OWNER, PRIYA, access_, app_settings, owner_rules, program
from erpnext_drive_integrations.custom_hr import mailbox_left as left

ROOT = Path(__file__).resolve().parents[1]
server = program.mailbox_left
DAY = 86400


class Leavers(stand.Site):
    def setUp(self):
        super().setUp()
        self.setting = 'on'
        self.priya = self.mail.of(PRIYA)
        self.mail.rows[self.priya].update(description='Priya Sharma', aliases={'0': {'name': 'p.sharma', 'domainId': 'd1', 'enable': True}})

    def go(self, user=PRIYA):
        self.leave(user)
        self.run_program()

    def back(self, user=PRIYA):
        self.world.committed['Employee'][f'EMP-{user}']['status'] = 'Active'
        self.world.committed['User'][user]['enabled'] = 1
        self.run_program()

    def later(self, seconds):
        self.shift += seconds
        self.run_program()
        access_.tidy()
        self.world.commit()

    def text(self):
        return self.mail.scripts['s1']['contents'] if self.mail.scripts else ''

    def call(self, what, *args, by=HR, **more):
        self.number = getattr(self, 'number', 0) + 1
        answer = self.done(by, what, *args, request_id=f'0000000000{self.number:06d}', **more)
        self.run_program()
        return answer

    def handover(self, **more):
        self.go()
        return self.open(PRIYA, reason='handover of work', **more)


class Reading(Leavers):
    def test_it_opens_read_only_for_ninety_days_and_closes_by_itself(self):
        answer = self.handover()
        self.assertEqual((answer['kind'], round((answer['until'] - access_.time.time()) / DAY), self.mail.reads(MEENA, PRIYA)), ('left', 90, 'read only'))
        self.later(89 * DAY)
        self.assertEqual(self.mail.reads(MEENA, PRIYA), 'read only')
        self.later(DAY + 60)
        self.assertIsNone(self.mail.reads(MEENA, PRIYA))
        self.assertEqual([c for c in self.lines() if c in ('line_mailbox_left', 'line_mailbox_ended')], ['line_mailbox_left', 'line_mailbox_ended'])

    def test_it_ends_on_time_when_the_business_system_is_away(self):
        self.handover()
        self.token = None
        self.shift += 90 * DAY + 60
        self.run_program()
        self.assertIsNone(self.mail.reads(MEENA, PRIYA))

    def test_only_after_she_has_left(self):
        self.no('mailbox_still_here', mailbox=PRIYA, reason='handover of work')
        self.no('mailbox_still_here', mailbox=PRIYA, reason='handover of work', emergency=1, successor=1)

    def test_extend(self):
        answer = self.handover()
        self.later(80 * DAY)
        for code, call in (('mailbox_reason', {'reason': 'x'}), ('not_found', {'id': 'no', 'reason': 'more time needed'})):
            self.no(code, left.mailbox_extend, **{'id': answer['id'], **call})
        for by in (MEENA, A, 'ravi@x'):
            self.no('mailbox_not_for_yourself' if by == MEENA else 'mailbox_hr_head_only', left.mailbox_extend, by=by, id=answer['id'], reason='more time needed')
        longer = self.call(left.mailbox_extend, answer['id'], 'more time needed')
        self.assertEqual(round((longer['until'] - access_.time.time()) / DAY), 90, 'from now, never added up')
        self.later(89 * DAY)
        self.assertEqual(self.mail.reads(MEENA, PRIYA), 'read only')
        self.later(2 * DAY)
        self.assertIsNone(self.mail.reads(MEENA, PRIYA))
        self.no('not_found', left.mailbox_extend, id=answer['id'], reason='more time needed')
        self.assertEqual(self.lines().count('line_mailbox_extended'), 1)

    def test_an_hr_head_who_is_an_administrator_too_decides_nothing_here(self):
        mark = self.handover()['id']
        self.world.committed['User'][HR]['roles'] = ['HR Manager', 'System Manager']
        self.no('mailbox_two_roles', left.mailbox_extend, id=mark, reason='more time needed')
        self.no('mailbox_two_roles', left.mailbox_successor, mailbox=PRIYA, successor=MEENA)

    def test_nothing_else_gets_longer(self):
        shared = self.open()
        urgent = self.open(PRIYA, reason='a client waits', emergency=1)
        for one in (shared, urgent):
            self.no('mailbox_not_longer', left.mailbox_extend, id=one['id'], reason='more time needed')

    def test_the_hr_head_is_reminded_once_a_week_before(self):
        mark = self.handover()['id']
        until = lambda: left.day(access_._read()['open'][mark]['until'])
        said = f'Meena can read the mailbox of Priya, who has left, until {until()}. Extend it if Meena still needs it.'
        self.later(82 * DAY)
        self.assertEqual(self.world.notices, [])
        with mock.patch.object(access_, 'quiet', return_value=True):
            self.later(DAY)
        self.assertEqual(self.world.notices, [], 'not during set-up')
        for _ in range(3):
            self.later(DAY)
        self.assertEqual(sorted(self.world.notices), sorted([(HR2, said), (HR, said)]))
        self.call(left.mailbox_extend, mark, 'more time needed')
        self.later(84 * DAY)
        self.assertEqual(len(self.world.notices), 4, 'and again before the new end')

    def test_the_list_shows_it_too(self):
        self.handover()
        self.act(HR)
        one = next(o for o in access_.mailbox_list()['open'] if o['kind'] == 'left')
        self.assertEqual((one['may_extend'], one['ends_soon']), (True, False))
        self.later(84 * DAY)
        self.act(HR)
        self.assertTrue(next(o for o in access_.mailbox_list()['open'] if o['kind'] == 'left')['ends_soon'])

    def test_the_setting(self):
        setting = app_settings.BY_KEY[left.DAYS]
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), (90, 14, 365, True))
        self.assertLessEqual(left.REMIND_SECONDS * 2, setting.low * DAY)


class NoMail(Leavers):
    VERIFIED = 'anyof (not string :is "${env.authenticated_as}" "", string :is "${env.spf.result}" "pass")'

    def test_the_address_is_refused_with_the_agreed_sentence(self):
        self.handover(successor=1)
        self.assertEqual(self.text(), f'''require ["envelope", "reject", "variables"];
if envelope :matches "to" ["p.sharma@x", "p.sharma+*@x", "priya@x", "priya+*@x"] {{
  if {self.VERIFIED} {{
    reject "550 5.1.1 Priya no longer works here. Please write to meena@x.";
    stop;
  }}
  reject "550 5.1.1 Priya no longer works here.";
  stop;
}}
''')
        self.assertEqual((self.mail.stage, self.mail.reloads), (server.STAGE, 1 + 1), 'she left, then somebody was named')
        for _ in range(3):
            self.run_program()
        self.assertEqual(self.mail.reloads, 2, 'only when something changed')

    def test_nobody_is_named_unless_the_hr_head_does(self):
        self.handover()
        self.assertIn('Priya no longer works here.', self.text())
        self.assertNotIn('Please write to', self.text())
        self.call(left.mailbox_successor, PRIYA, MEENA)
        self.assertIn('Please write to meena@x.', self.text())
        self.call(left.mailbox_successor, PRIYA)
        self.assertNotIn('Please write to', self.text())
        self.assertEqual([c for c in self.lines() if c in ('line_mailbox_successor', 'line_mailbox_nobody')], ['line_mailbox_successor', 'line_mailbox_nobody'])

    def test_the_successor_leaves_too(self):
        self.handover(successor=1)
        self.go(MEENA)
        self.assertNotIn('Please write to', self.text())
        self.assertIn('Meena no longer works here.', self.text())

    def test_the_successor_s_address_goes_when_their_mailbox_is_no_longer_theirs(self):
        self.handover(successor=1)
        next(u for u in self.users if u.username == MEENA).attributes['office_mailbox'] = 'private@example.com'
        self.run_program()
        self.assertNotIn('Please write to', self.text())
        self.assertNotIn('private@', self.text())

    def test_who_may_name_a_successor(self):
        self.no('mailbox_still_here', left.mailbox_successor, mailbox=PRIYA, successor=MEENA)
        self.go()
        for by in (A, 'ravi@x', OWNER):
            self.no('mailbox_hr_head_only', left.mailbox_successor, by=by, mailbox=PRIYA, successor=MEENA)
        self.no('mailbox_not_for_yourself', left.mailbox_successor, mailbox=PRIYA, successor=HR)
        self.no('mailbox_not_one_person', left.mailbox_successor, mailbox='accounts@x', successor=MEENA)
        self.no('mailbox_reader_own', left.mailbox_successor, mailbox=PRIYA, successor=A)
        self.no('not_found', left.mailbox_successor, mailbox=PRIYA, successor='somebody@example.com')

    def test_a_name_never_becomes_a_part_of_the_script(self):
        for name, said in (('Priya "; keep; "', 'Priya'), ('K. R. Priya', 'Priya'), ("Dr. Ann-Marie O'Neil", 'Ann-Marie'), ('$' + '{Priya}', 'Priya'),
                           ('\u092a\u094d\u0930\u093f\u092f\u093e', 'p@x'), ('Zo\u00eb', 'Zoe'), ('', 'p@x')):
            self.assertEqual(server.sentence({'name': name, 'mailbox': 'p@x'}, ''), f'550 5.1.1 {said} no longer works here.')
        text = server.script([({'p@x'}, {'name': 'P', 'mailbox': 'p@x', 'successor': 'm"@x'})])
        self.assertNotIn('Please', text)
        self.assertFalse(server.addresses({'emailAddress': 'a"b@x', 'aliases': [{'name': 'c*', 'domainId': 'd1'}]}, {'d1': 'x'}))

    def test_another_script_there_is_left_alone(self):
        self.mail.stage = {'else': "'other'", 'match': {}}
        self.leave(PRIYA)
        run = self.run_program()
        self.assertEqual((self.mail.stage['else'], self.mail.scripts), ("'other'", {}))
        self.assertTrue(any('RCPT stage already runs' in line for line in run.failed))
        self.assertTrue(server.is_off(self.mail.rows[self.priya]), 'the rest is done')

    def test_a_change_the_server_did_not_take_over_is_tried_again(self):
        self.mail.broken = 'x:Action/set'
        self.go()
        self.assertEqual((self.mail.reloads, bool(self.text())), (0, True))
        self.mail.broken = ''
        self.run_program()
        self.assertEqual(self.mail.reloads, 1)

    def test_what_is_open_goes_on_when_this_part_fails(self):
        self.mail.broken = 'x:Domain/get'
        self.handover()
        self.assertEqual(self.mail.reads(MEENA, PRIYA), 'read only')


class NoSending(Leavers):
    def test_no_sign_in_no_key_no_sending(self):
        self.mail.rows[self.priya]['credentials'] = [{'@type': 'AppPassword'}]
        self.go()
        row = self.mail.rows[self.priya]
        self.assertEqual(row['permissions'], {'@type': 'Merge', 'enabledPermissions': {}, 'disabledPermissions': {
            'authenticate': True, 'authenticateWithAlias': True, 'emailSend': True, 'jmapEmailSubmissionCreate': True}})
        self.assertEqual(row['description'], 'Priya Sharma (left)')
        self.assertEqual(row['credentials'], [{'@type': 'AppPassword'}], 'nothing is lost')
        self.assertEqual(self.lines(), ['line_mailbox_off'])
        self.assertEqual(self.mail.rows[self.mail.of(MEENA)]['permissions'], {'@type': 'Inherit'})

    def test_the_reader_only_reads(self):
        self.handover(successor=1)
        self.assertEqual({json.dumps(s) for s in self.mail.boxes[self.priya].values()}, {json.dumps({self.mail.of(MEENA): {'mayReadItems': True}})})
        self.assertNotIn(self.priya, self.mail.rows[self.mail.of(MEENA)]['memberGroupIds'])

    def test_back_without_loss(self):
        self.handover(successor=1)
        self.back()
        row = self.mail.rows[self.priya]
        self.assertEqual((row['permissions'], row['description'], self.mail.reads(MEENA, PRIYA)), ({'@type': 'Inherit'}, 'Priya Sharma', None))
        self.assertNotIn('priya', self.text())
        self.assertEqual([c for c in self.lines() if c in ('line_mailbox_off', 'line_mailbox_back')], ['line_mailbox_off', 'line_mailbox_back'])
        self.go()
        self.assertNotIn('Please write to', self.text(), 'a second leaving names nobody by itself')

    def test_only_really_back_counts(self):
        self.go()
        off = lambda: server.is_off(self.mail.rows[self.priya])
        next(u for u in self.users if u.username == PRIYA).username = 'other@x'       # an administrator renames her
        self.run_program()
        self.assertTrue(off())
        self.world.committed['Employee']['EMP-new'] = {'user_id': PRIYA, 'status': 'Active', 'employee_name': 'X'}
        self.run_program()
        self.assertTrue(off(), 'a record somebody links')
        self.token = None
        self.run_program()
        self.assertTrue(off(), 'no answer')
        self.token = stand.TOKEN
        with self.on_server():
            access_.forget()
        self.world.commit()
        self.run_program()
        self.assertTrue(off(), 'the business system forgot everything')

    def test_not_before_everything_says_left_and_only_when_on(self):
        self.world.committed['Employee'][f'EMP-{PRIYA}']['status'] = 'Left'
        self.run_program()
        self.assertEqual(self.mail.rows[self.priya]['permissions'], {'@type': 'Inherit'}, 'her account is still on')
        self.setting = 'watch'
        self.go()
        self.assertEqual((self.mail.rows[self.priya]['permissions'], self.text()), ({'@type': 'Inherit'}, ''))

    def test_never_the_owner_a_shared_one_or_a_program(self):
        self.leave(OWNER)
        self.run_program()
        self.assertEqual(self.mail.rows[self.mail.of(OWNER)]['permissions'], {'@type': 'Inherit'})
        run = program.Run(self.profile, self.mail, program.load(self.profile['state']))
        for name in ('accounts@x', 'archive@x', 'sender', 'auditor@x'):
            before = json.dumps(self.mail.rows[self.mail.of(name)])
            server.apply(run, [{'mailbox': name, 'mailbox_id': self.mail.of(name), 'name': 'X', 'successor': ''}])
            self.assertEqual(json.dumps(self.mail.rows[self.mail.of(name)]), before, name)

    def test_the_way_back_takes_mail_again_and_switches_no_key_on(self):
        self.go()
        program.Run(self.profile, self.mail, program.load(self.profile['state'])).close()
        self.assertNotIn('priya', self.text())
        self.assertTrue(server.is_off(self.mail.rows[self.priya]))

    def test_plan_writes_nothing(self):
        self.leave(PRIYA)
        before = json.dumps([self.mail.rows, self.mail.scripts, self.mail.stage])
        run = program.Run(self.profile, self.mail, program.load(self.profile['state']), dry=True)
        run.everything()
        self.assertEqual(json.dumps([self.mail.rows, self.mail.scripts, self.mail.stage]), before)
        self.assertEqual(run.done, ['sends nothing any more: priya@x', 'addresses that take no mail: 1'])


class TheWebmail(unittest.TestCase):
    PATCHES = json.loads((ROOT / 'integrations/mail/source-patches.json').read_text(encoding='utf-8'))['lib/jmap/client.ts'][5:]

    def test_the_name_beside_the_own_mailbox(self):
        self.assertEqual(len(self.PATCHES), 3)
        self.assertIn('this.leftNames[accountId] || account?.name', self.PATCHES[2]['to'])
        node = shutil.which('node')
        major = node and int(subprocess.run([node, '-p', 'process.versions.node.split(".")[0]'], capture_output=True, text=True).stdout or 0)
        if not node or major < 24:
            self.skipTest('Node.js 24 reads TypeScript as it is')
        code = self.PATCHES[0]['to'].rpartition('  private mapRawMailbox')[0]
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'try.mts')
            script.write_text('''import assert from 'node:assert/strict';
class Client { accountId = 'a'; answer: any = {}; asked: any = null;
  async getAccountOwners(ids: string[]) { this.asked = ids; return this.answer; }
''' + code + '''}
const c: any = new Client();
await c.readLeftNames(['a']); assert.equal(c.asked, null);
c.answer = { p: { description: 'Priya Sharma (left)' }, m: { description: 'Meena' }, n: {} };
await c.readLeftNames(['a', 'p', 'm', 'n']);
assert.deepEqual(c.asked, ['p', 'm', 'n']); assert.deepEqual(c.leftNames, { p: 'Priya Sharma (left)' });
c.answer = {}; await c.readLeftNames(['a', 'p']); assert.deepEqual(c.leftNames, { p: 'Priya Sharma (left)' });
''', encoding='utf-8')
            run = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == '__main__':
    unittest.main()
