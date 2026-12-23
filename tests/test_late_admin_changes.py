"""Late settings changes and late blocks (P368, part B; owner, 22 and 23 December 2026): the real calls of `custom_hr.api`
with the real guard, signature check and request log, on the fake sites of `test_computer_changes` and
`test_admin_phone_tools`.

These checks fail if a late change of a setting is saved although the setting has another value than the phone read, or
although the phone sent no value; if an old value sent as another type (0, false, a list) counts as the same; if a change
signed with a key replaced since, or by a phone whose clock is ahead, is taken; if the owners are told that a late block
was made "just now"; if it is saved twice; if a computer's change is taken late; if a late block is refused,
or skips a check a block makes at once; if either is taken more than 24 hours after the fingerprint, whatever
`decision_resend_hours` says; if the Activity Log row of a late one lacks one of its two times; or if any other admin
change (a role, an account, a site, the shifts, a lift, a receiver, a tablet, a number checked in person, a whole
sheet) is taken late.
"""
import datetime
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_phone_tools as tools  # noqa: E402  (modules, so their own tests run once, there)
import test_computer_changes as computer  # noqa: E402
import test_decision_windows as windows  # noqa: E402

from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    admin_phone, admin_tools, api, app_settings, kill_switch, presence, presence_rules as rules, signin_service)

gates, fake = tools.gates, tools.gates.fake
ADMIN, ADMIN2, PERSON = computer.ADMIN, computer.ADMIN2, computer.PERSON
PAGE, KEY, REASON, RID = computer.PAGE, computer.KEY, computer.REASON, computer.RID
CALL = 'erpnext_drive_integrations.custom_hr.api.'
BOTH_TIMES = 'Made on the phone at 2026-12-02 11:00, arrived late at 2026-12-02 {}. '


def fresh_request():
    """What a new request starts without."""
    fake.local.response = {}
    for name in ('p172_passed', presence.SIGNED_DECISION_LOCAL, presence.SIGNED_AGE_LOCAL, presence.DECIDES_LOCAL,
                 presence.MADE_OFFLINE_LOCAL, presence.WINDOW_DOCTYPE_LOCAL):
        if hasattr(fake.local, name):
            delattr(fake.local, name)


class LateSetting(computer.Computer):
    """Signed at 11:00 on 2 December, KEY is '3'."""

    def setUp(self):
        super().setUp()
        self.phone()

    def made(self, body, method=computer.METHOD, request_id=RID(1)):
        """The fingerprint now; the request arrives when it is sent."""
        fresh_request()
        self.sign(body, request_id, method=method)

    def again(self):
        """The same request once more."""
        fresh_request()

    def change(self, **more):
        body = dict(page=PAGE, key=KEY, value='5', reason=REASON, before='3')
        body.update(more)
        return {k: v for k, v in body.items() if v is not None}

    def refused_late(self, code, body, call=api.admin_setting_set):
        self.turned_away(code, call, **body)

    def test_with_the_same_old_value_it_is_saved_once_and_the_row_says_both_times(self):
        body = self.change()
        self.made(body)
        self.later(hours=5)
        answer = self.request(api.admin_setting_set, **body)
        self.assertEqual((answer['code'], self.values[KEY], self.saves), ('done', 5, 1))
        log, = [r for r in self.records if r['doctype'] == 'Activity Log']
        self.assertEqual(log['subject'], f'admin-phone: setting {PAGE}.{KEY}: 3 -> 5')
        self.assertTrue(log['content'].startswith(BOTH_TIMES.format('16:00')), log['content'])
        self.assertIn(REASON, log['content'])
        self.again()
        self.assertTrue(self.request(api.admin_setting_set, **body)['repeated'], 'the first answer, nothing saved again')
        self.assertEqual(self.saves, 1)

    def test_one_that_arrives_at_once_says_no_times(self):
        body = self.change()
        self.made(body)
        self.request(api.admin_setting_set, **body)
        self.assertNotIn('Made on the phone', self.records[-1]['content'])

    def test_changed_by_someone_else_in_between_nothing_is_saved_or_logged(self):
        body = self.change()
        self.made(body)
        self.later(hours=5)
        self.values[KEY] = '4'
        self.refused_late('stale_decision', body)
        self.assertEqual((self.values[KEY], self.saves, self.records), ('4', 0, []))

    def test_without_the_old_value_it_is_refused_as_before(self):
        body = self.change(before=None)
        self.made(body)
        self.later(minutes=3)
        self.refused_late('decision_too_old', body)
        self.assertEqual((self.values[KEY], self.saves, self.records), ('3', 0, []))

    def test_an_empty_old_value_is_an_old_value(self):
        del self.values[KEY]
        body = self.change(before='')
        self.made(body)
        self.later(hours=5)
        self.request(api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.saves), (5, 1))

    def test_an_old_value_of_another_type_never_matches_by_accident(self):
        number = 300
        for stored, same in ((None, ('',)), ('', ('',)), ('0', ('0', 0)), ('3', ('3', 3))):
            for sent in ('', '0', '3', 0, 3, False, True, [], ['3'], {}):
                with self.subTest(stored=stored, sent=sent):
                    number += 1
                    self.values.pop(KEY, None)
                    if stored is not None:
                        self.values[KEY] = stored
                    saves, body = self.saves, self.change(before=sent)
                    self.made(body, request_id=RID(number))
                    self.later(minutes=3)
                    if any(type(sent) is type(each) and sent == each for each in same):
                        self.assertEqual(self.request(api.admin_setting_set, **body)['code'], 'done')
                    else:
                        self.refused_late('stale_decision', body)
                        self.assertEqual((self.values.get(KEY), self.saves), (stored, saves))

    def test_a_key_replaced_since_no_longer_counts(self):
        body = self.change()
        self.made(body)
        self.later(hours=5)
        with mock.patch.dict(computer.KEYS, {ADMIN: computer.KEYS[ADMIN2]}):
            self.refused_late('signature_invalid', body)
        self.assertEqual((self.values[KEY], self.saves, self.records), ('3', 0, []))

    def test_a_phones_clock_that_is_ahead_is_refused_and_named(self):
        body = self.change()
        self.later(minutes=10)  # the phone's clock at the fingerprint
        self.made(body)
        self.later(minutes=-10)
        self.refused_late('signature_expired', body)
        self.assertEqual(fake.local.response.get('reason'), presence.CLOCK_AHEAD)
        self.assertEqual((self.values[KEY], self.saves, self.records), ('3', 0, []))

    def test_a_security_setting_is_the_owners_late_too_and_is_compared(self):
        self.values['lock_misses'] = '5'
        body = self.change(key='lock_misses', value='4', before='5')
        self.made(body)
        self.later(hours=5)
        self.refused_late('owner_only', body)
        self.owner = True
        with mock.patch.object(admin_phone, 'nothing_held'):  # its own tests are in test_computer_changes
            self.values['lock_misses'] = '6'
            self.made(body, request_id=RID(2))
            self.later(hours=5)
            self.refused_late('stale_decision', body)
            self.values['lock_misses'] = '5'
            self.made(body, request_id=RID(3))
            self.later(hours=5)
            self.request(api.admin_setting_set, **body)
        self.assertEqual(self.values['lock_misses'], '4')

    def test_at_most_24_hours_whatever_the_setting_says(self):
        for hours, late, code in ((24, dict(hours=23, minutes=59), None), (24, dict(hours=24, minutes=1), 'signature_expired'),
                                  (72, dict(hours=24, minutes=1), 'signature_expired'), (2, dict(hours=1, minutes=59), None),
                                  (2, dict(hours=2, minutes=1), 'signature_expired')):
            with self.subTest(hours=hours, late=late), mock.patch.dict(gates.SETTINGS, {'decision_resend_hours': hours}):
                self.values[KEY] = '3'
                body = self.change()
                self.number += 1
                self.made(body, request_id=RID(100 + self.number))
                self.later(**late)
                if code:
                    self.refused_late(code, body)
                    self.assertEqual(self.values[KEY], '3')
                else:
                    self.assertEqual(self.request(api.admin_setting_set, **body)['code'], 'done')

    def test_a_computers_change_is_never_taken_late(self):
        with mock.patch.dict(gates.SETTINGS, {'computer_change_minutes': 60}):
            self.computer(ADMIN)
            change = self.start()['change']
            self.phone()
            body = self.body(change)
            self.assertEqual(body['before'], '3', 'it sends the old value too')
            self.made(body)
            self.later(minutes=3)
            self.refused_late('decision_too_old', body)
        self.assertEqual((self.values[KEY], self.saves), ('3', 0))

    def test_a_late_one_before_the_day_s_check_in_is_refused_and_can_be_sent_again_after_it(self):
        rollbacks = gates.SignedDecisions.rollbacks(self)
        body = self.change()
        self.made(body)
        self.later(hours=23, minutes=30)  # the next day, after the grace of the day's start
        with mock.patch.object(presence, 'checked_in', return_value=False):
            self.refused_late('no_check_in', body)
        rollbacks.run()
        self.again()
        self.assertEqual(self.request(api.admin_setting_set, **body)['code'], 'done')

    def test_every_other_admin_change_is_still_refused_late(self):
        changes = {
            'admin_role_set': (api.admin_role_set, dict(user=PERSON, role='Field Supervisor', action='remove', reason=REASON)),
            'admin_user_enable': (api.admin_user_enable, dict(user=PERSON, enabled=0, reason=REASON)),
            'save_site': (lambda **b: admin_phone.site_change('save_site', b['reason'], self.fail), dict(reason=REASON)),
            'create_shifts': (lambda **b: admin_phone.site_change('create_shifts', b['reason'], self.fail), dict(reason=REASON)),
            'tablet_allow': (lambda **b: kill_switch.allow_tablet(**b), dict(user=PERSON, reason=REASON)),
        }
        people = {name: ([r.role for r in doc.roles], doc.enabled) for name, doc in self.users.items()}
        for number, (name, (call, body)) in enumerate(changes.items()):
            with self.subTest(name):
                self.made(body, method=CALL + name, request_id=RID(200 + number))
                self.later(seconds=121)
                self.refused_late('decision_too_old', body, call)
        self.assertEqual(people, {name: ([r.role for r in doc.roles], doc.enabled) for name, doc in self.users.items()})
        self.assertEqual(self.records, [])
        # The rest begin with the same guard and name nothing before it (`refused_late` reads that in the code).
        rest = {'custom_hr.api.review_many', 'custom_hr.face_api.face_phone_lift', 'phone_app.api.number_check_in_person',
                'phone_app.api.number_check_receiver_add', 'phone_app.api.number_check_receiver_remove'}
        others = rest | {'custom_hr.api.' + name for name in changes}
        self.assertEqual(others - windows.refused_late(), set())
        self.assertFalse({'custom_hr.api.admin_setting_set', 'custom_hr.api.person_block'} & windows.refused_late())
        self.assertEqual({m for m, kind in rules.METHOD_KINDS.items() if kind == rules.ADMIN_LATE},
                         {'custom_hr.api.admin_setting_set', 'custom_hr.api.person_block'})


for _name in [n for n in dir(computer.Computer) if n.startswith('test')]:
    setattr(LateSetting, _name, None)


class LateBlock(tools.AdminTools):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(gates.SETTINGS, {'decision_web_view_unsigned': 'no'})
        patch.start()
        self.addCleanup(patch.stop)

    def key(self, user):
        return super().key(user) and self.jwk

    def made(self, user=PERSON, request_id='b' * 20, method=CALL + 'person_block'):
        """The fingerprint now, on the admin's key phone."""
        body = dict(user=user, reason='phone lost, left')
        raw = json.dumps(body).encode()
        document, signature = gates.signed(self.private, rules.DECISION, dict(
            user=ADMIN, method=method, request_id=request_id, body_sha256=rules.body_digest(raw),
            signed_at=gates.NOW[0].isoformat(), clock_offset_s=0))

        def send(**later):
            gates.NOW[0] += datetime.timedelta(**later)
            self.as_admin()
            fresh_request()
            fake.local.cloud_native_binding = gates._Row(device='phone')
            fake.local.request = types.SimpleNamespace(path='/api/method/' + method, method='POST', get_data=lambda: raw)
            fake.local.headers = {rules.DECISION_HEADER: f'{document}.{signature}'}
            fake.local.form_dict = {'request_id': request_id}
            return admin_tools.block_person(**body)
        return send

    def late_refused(self, code, send, **later):
        with self.assertRaises(Exception) as caught:
            send(**later)
        self.assertEqual(fake.local.response.get('code'), code, caught.exception)

    def test_a_late_block_does_every_step_and_the_row_says_both_times(self):
        answer = self.made()(hours=5)
        self.assertEqual(answer['code'], 'done')
        self.assertEqual({p['state'] for p in self.phones.values()}, {'Revoked'})
        self.assertEqual([c[0] for c in self.calls], ['suspend', 'end_other'])
        self.assertIn(PERSON, gates.CLEARED)
        row, = [r for r in self.records if r['doctype'] == 'Activity Log']
        self.assertTrue(row['content'].startswith(BOTH_TIMES.format('16:00') + 'face_phones: done'), row['content'])
        self.assertNotIn('Made on the phone', str(self.alerts), 'the alert stays as it is')

    def test_the_owners_are_not_told_just_now_of_a_late_block(self):
        told = []
        owners = [{'user': ADMIN2, 'sub': 's-1'}]
        with mock.patch.dict(fake.conf, {'custom_hr_owners': owners}), \
                mock.patch.object(admin_tools, '_other_enrolled_admin', return_value=True), \
                mock.patch.object(app_settings, 'tell_owners', side_effect=lambda title, detail: told.append(detail) or 1):
            self.made(ADMIN2, 'a' * 20)()
            self.made(ADMIN2, 'b' * 20)(hours=5)
        self.assertEqual(['just now' in each for each in told], [True, False])
        self.assertIn('The admin did it earlier, and it was carried out only now.', told[1])  # by the outbox or a tap: never why
        self.assertNotIn(ADMIN2, str(told))

    def test_a_block_refused_for_now_uses_nothing_up_and_passes_later(self):
        # The app keeps it and sends the same request again (SD25); the refusal is `no_check_in`, then the sign-in service.
        rollbacks = gates.SignedDecisions.rollbacks(self)
        send = self.made(ADMIN2)
        down = mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down'))
        with mock.patch.object(presence, 'checked_in', return_value=False):
            self.late_refused('no_check_in', send, hours=5)
        rollbacks.run()
        with down:
            self.late_refused('key_check_unavailable', send, minutes=5)
            rollbacks.run()
            with mock.patch.object(presence, '_key_of', return_value=self.jwk):
                self.late_refused('signin_service_error', send, minutes=5)
        self.assertEqual((self.revoked, self.calls, self.records), ([], [], []))
        rollbacks.run()
        self.assertEqual(send(minutes=5)['code'], 'done')

    def test_a_key_replaced_since_or_a_clock_ahead_blocks_nobody(self):
        late = self.made()
        with mock.patch.object(self, 'jwk', gates.key_pair()[1]):
            self.late_refused('signature_invalid', late, hours=5)
        gates.NOW[0] += datetime.timedelta(minutes=10)  # the phone's clock at the fingerprint
        ahead = self.made(request_id='c' * 20)
        self.late_refused('signature_expired', ahead, minutes=-10)
        self.assertEqual(fake.local.response.get('reason'), presence.CLOCK_AHEAD)
        self.assertEqual((self.revoked, self.calls, self.records), ([], [], []))

    def test_a_block_at_once_says_no_times(self):
        self.made()(seconds=60)
        self.assertNotIn('Made on the phone', self.records[0]['content'])

    def test_a_person_blocked_already_or_lifted_in_between_is_blocked(self):
        self.made(request_id='a' * 20)()
        late = self.made(request_id='c' * 20)
        answer = late(hours=1)
        self.assertEqual((answer['code'], answer['steps']['face_phones']['outcome']), ('done', 'nothing_to_do'))
        late = self.made(request_id='d' * 20)
        self.phones['FP-1']['state'] = 'Active'  # lifted and registered again after the fingerprint
        self.assertEqual(late(hours=5)['steps']['face_phones'], {'outcome': 'done', 'phones': ['FP-1']})

    def test_every_check_of_a_block_is_made_on_arrival(self):
        cases = {'no_check_in': mock.patch.object(presence, 'checked_in', return_value=False),
                 'away_today': mock.patch.object(presence, 'away_today', return_value='on leave'),
                 'key_suspended': mock.patch.object(presence, 'suspended', return_value=True),
                 'not_allowed': mock.patch.object(self, 'admins', {ADMIN2})}
        for number, (code, patch) in enumerate(cases.items()):
            with self.subTest(code), patch, mock.patch.object(presence, 'open_incident'):
                self.late_refused(code, self.made(request_id=f'{number}' * 20), hours=5)
                gates.NOW[0] = datetime.datetime(2026, 12, 2, 11, 0)
        self.late_refused('own_request', self.made(ADMIN, 'x' * 20), hours=5)
        late = self.made(ADMIN2, 'y' * 20)
        self.enrolled = {ADMIN2}  # nobody but the person to block holds an enrolled key
        with mock.patch.object(presence, '_key_of', return_value=presence._key_of(ADMIN2)):
            self.late_refused('last_admin', late, hours=1)
        self.assertEqual((self.revoked, [c for c in self.calls if c[0] == 'suspend'], self.records), ([], [], []))

    def test_at_most_24_hours_whatever_the_setting_says(self):
        for number, hours in enumerate((24, 72)):
            with self.subTest(hours), mock.patch.dict(gates.SETTINGS, {'decision_resend_hours': hours}):
                self.late_refused('signature_expired', self.made(request_id=f'{number}' * 20), hours=24, minutes=1)
                self.assertEqual(self.records, [])
        self.assertEqual(self.made(request_id='z' * 20)(hours=23, minutes=59)['code'], 'done')


for _name in [n for n in dir(tools.AdminTools) if n.startswith('test')]:
    setattr(LateBlock, _name, None)


class TheOther(unittest.TestCase):
    def test_the_phone_is_told_the_same_hours(self):
        for hours, most in ((24, 24), (72, 24), (2, 2)):
            out = rules.decision_windows(windows.a.resolve({'decision_resend_hours': hours}))
            self.assertEqual((out['hours'][rules.ADMIN_LATE], out['hours'][rules.OTHER]), (most, hours))
        for method in ('admin_setting_set', 'person_block'):
            self.assertEqual(out['methods'][CALL + method], rules.ADMIN_LATE)


if __name__ == '__main__':
    unittest.main()
