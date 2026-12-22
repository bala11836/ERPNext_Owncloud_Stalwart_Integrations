"""Admin work on a computer (P364): the real calls of `custom_hr.api`, `computer_changes`, `admin_phone.change_setting`,
the request log, the guard with its signature check and the sign-in registry, on the fake site of
`test_presence_gates`. The database is a few small tables that are put back when a request is refused.

The numbers T1 to T15 are the threats of the design (#225, 22 December 2026). These checks fail if anything a computer calls changes a setting; if
a change is saved without the same person's key phone, its signature, a check-in or the computer sign-in still live; if
it can be saved twice, late, after the setting changed, or with anything but what the phone was shown; if the QR code
holds more than the one-time ID; or if "Not me" is not told to the owner.
"""
import copy
import datetime
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_phone_jobs as jobs  # noqa: E402  (its fake people; imported as a module so its tests run once, there)
import test_presence_gates as gates  # noqa: E402

fake = gates.fake
for _name in ('UniqueValidationError', 'QueryDeadlockError', 'QueryTimeoutError', 'RateLimitExceededError'):
    if not hasattr(fake, _name):
        setattr(fake, _name, type(_name, (Exception,), {}))
if 'frappe.rate_limiter' not in sys.modules:
    sys.modules['frappe.rate_limiter'] = types.ModuleType('frappe.rate_limiter')
    sys.modules['frappe.rate_limiter'].rate_limit = lambda **_: (lambda fn: fn)
for _name, _value in (('nowdate', lambda: str(gates.NOW[0].date())), ('cint', lambda v: int(v or 0)),
                      ('getdate', lambda v=None: gates.utils.get_datetime(v or gates.NOW[0]).date())):
    if not hasattr(gates.utils, _name):
        setattr(gates.utils, _name, _value)

from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    access, admin_phone, api, app_release, app_settings, computer_changes, late_save, presence,
    presence_rules as rules, request_log)
from erpnext_drive_integrations.portal import mobile, sso  # noqa: E402

ADMIN, ADMIN2, PERSON = jobs.ADMIN, jobs.ADMIN2, jobs.PERSON
CHANGE, LOG = computer_changes.DOCTYPE, request_log.LOG
PAGE, KEY, REASON = 'app', 'remind_hours', 'people need more time'
METHOD = 'erpnext_drive_integrations.custom_hr.api.admin_setting_set'
RID = 'p364-request-{:08d}'.format
KEYS = {ADMIN: gates.key_pair(), ADMIN2: gates.key_pair()}


class Page(dict):
    """A settings page: the values the database holds; `save` writes them, `validate` is the page's own check."""

    def __init__(self, site):
        super().__init__(site.values)
        self.site = site

    def set(self, key, value):
        self[key] = value

    def validate(self):
        self.site.validated += 1
        if not str(self.get(KEY) or '1').isdigit() or not 1 <= int(self.get(KEY) or 1) <= 24:
            raise fake.ValidationError('The hours must lie between 1 and 24.')
        self[KEY] = int(self.get(KEY) or 2)

    def save(self, **_):
        self.validate()
        self.site.saves += 1
        self.site.values.update(self)


class Computer(jobs.Jobs):
    def setUp(self):
        self.values = {KEY: '3', 'computer_change_minutes': '5'}
        self.tables = {CHANGE: {}, LOG: {}}
        self.saves = self.validated = self.number = 0
        self.busy = None
        super().setUp()
        self.page = self.values  # what Jobs' tabSingles read answers from
        self.told, self.alerts = [], []
        for patch in (
                mock.patch.dict(gates.SETTINGS, {'computer_change_minutes': 5, 'decision_web_view_unsigned': 'no'}),
                mock.patch.object(fake, 'get_single', side_effect=lambda doctype: Page(self)),
                mock.patch.object(fake.db, 'set_value', side_effect=self.set_value),
                mock.patch.object(fake.db, 'delete', create=True, side_effect=self.delete),
                mock.patch.object(fake.db, 'rollback', side_effect=self.put_back),
                mock.patch.object(fake.db, 'commit', side_effect=self.keep),
                mock.patch.object(jobs.signin_service, 'phone_public_key', side_effect=lambda user: KEYS[user][1]),
                mock.patch.object(app_release, 'qr_svg', side_effect=self.qr),
                mock.patch.object(app_settings, 'tell_owners',
                                  side_effect=lambda title, detail: self.told.append((title, detail)) or 1),
                mock.patch.object(app_settings, 'alert',
                                  side_effect=lambda *a, **k: self.alerts.append((a, k))),
                mock.patch.object(late_save, '_zone', return_value='UTC'),
                mock.patch.object(fake, 'enqueue', side_effect=self.queued),
                mock.patch.object(access, 'is_owner', side_effect=lambda user=None: self.owner)):
            patch.start()
            self.addCleanup(patch.stop)
        self.drawn, self.tried = [], []
        fake.db.employees[ADMIN2] = 'EMP-BOSS'
        self.computer(ADMIN)
        self.keep()

    # ---------- the small database ----------
    def keep(self):
        self.kept = copy.deepcopy((self.tables, self.values, self.records))

    def put_back(self):
        tables, values, records = copy.deepcopy(self.kept)
        self.tables = tables
        self.values.clear()
        self.values.update(values)
        self.records[:] = records

    def get_doc(self, *args, **_):
        if isinstance(args[0], dict) and args[0]['doctype'] in self.tables:
            return self.new_row(args[0])
        return super().get_doc(*args)

    def new_row(self, values):
        table, site = self.tables[values['doctype']], self
        doc = types.SimpleNamespace(flags=types.SimpleNamespace(), name=None)

        def insert(ignore_permissions=False):
            assert doc.flags.field_service is True, 'only the service writes this'
            unique = 'request_id' if values['doctype'] == LOG else None
            for row in table.values():
                if (unique and row[unique] == values[unique]) or (
                        not unique and (row['public_id'] == values['public_id'] or row['open_key'] == values['open_key'])):
                    raise fake.UniqueValidationError('duplicate')
            site.number += 1
            doc.name = f'ROW-{site.number}'
            table[doc.name] = gates.Bag(values, name=doc.name, creation=gates.NOW[0], outcome=None) \
                if values['doctype'] == LOG else gates.Bag(values, name=doc.name, creation=gates.NOW[0])
            return doc
        doc.insert = insert
        return doc

    def rows(self, doctype, filters):
        filters = {'name': filters} if isinstance(filters, str) else filters
        found = []
        for row in self.tables[doctype].values():
            for key, want in filters.items():
                if isinstance(want, (list, tuple)):
                    if not (row.get(key) in want[1] if want[0] == 'in' else row.get(key) < want[1]):
                        break
                elif row.get(key) != want:
                    break
            else:
                found.append(row)
        return found

    def get_value(self, doctype, filters, field=None, as_dict=False, for_update=False, **_):
        if doctype in self.tables:
            if for_update and self.busy:
                raise self.busy
            found = self.rows(doctype, filters)
            return copy.copy(found[0]) if found else None
        return super().get_value(doctype, filters, field)

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        if doctype in self.tables:
            self.tables[doctype][name].update(field)

    def delete(self, doctype, filters):
        for row in self.rows(doctype, filters):
            del self.tables[doctype][row.name]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, **more):
        if doctype in self.tables:
            return [r[pluck] for r in self.rows(doctype, filters)]
        return super().get_all(doctype, filters, fields, pluck, **more)

    def qr(self, text, title=''):
        self.drawn.append((text, title))
        return '<svg/>'

    def queued(self, method, queue=None, enqueue_after_commit=True, **kwargs):
        """The job of a refused try; it runs whatever becomes of the request (the test runs it itself)."""
        if method.endswith('.record_tried'):
            assert enqueue_after_commit is False, 'a refused request never commits'
            return self.tried.append(kwargs)
        return gates.enqueue(method, queue, enqueue_after_commit, **kwargs)

    # ---------- who calls ----------
    def computer(self, user, device='qr', sid=None):
        """A request from a computer's signed-in browser."""
        fake.local.headers = {}
        self.sign_in(device, user=user, sid=sid or f'c-{user}')

    def back_to(self, user, sid=None):
        fake.session = gates.Bag(user=user, sid=sid or f'c-{user}')
        fake.local.headers = {}
        self.forget_device()

    def phone(self, user=ADMIN):
        """A request from the app on the key phone: its token, checked by the gateway rules."""
        self.forget_device()
        fake.session = gates.Bag(user=user, sid='token')
        fake.local.headers = {}
        fake.local.cloud_native_binding = gates._Row(device='phone', browser=f'phone-{user}-0123456789', created=1764652000)

    def sign(self, body, request_id, method=METHOD, key=None, by=None):
        for name in ('p172_passed', presence.SIGNED_DECISION_LOCAL, presence.SIGNED_AGE_LOCAL, presence.DECIDES_LOCAL):
            if hasattr(fake.local, name):
                delattr(fake.local, name)
        raw = json.dumps(body).encode()
        user = fake.session.user
        document, signature = gates.signed((key or KEYS[user])[0], rules.DECISION, dict(
            user=by or user, method=method, request_id=request_id, body_sha256=rules.body_digest(raw),
            signed_at=gates.NOW[0].isoformat(), clock_offset_s=0))
        fake.local.request = types.SimpleNamespace(path='/api/method/' + method, method='POST', get_data=lambda: raw)
        fake.local.headers = {rules.DECISION_HEADER: f'{document}.{signature}', 'X-Request-ID': request_id,
                              'X-App-Version': '9.9.9'}
        fake.local.form_dict = gates.Bag(body)

    # ---------- one request ----------
    def request(self, call, *args, **kwargs):
        """One request as Frappe carries it out: kept when it answers, all of it put back when it is refused."""
        fake.local.response = {}
        self.keep()
        try:
            answer = call(*args, **kwargs)
        except Exception:
            self.put_back()
            raise
        self.keep()
        return answer

    def turned_away(self, code, call, *args, **kwargs):
        with self.assertRaises(Exception) as caught:
            self.request(call, *args, **kwargs)
        self.assertEqual(fake.local.response.get('code'), code, repr(caught.exception))
        return str(caught.exception)

    def start(self, value='5', key=KEY, page=PAGE, reason=REASON):
        return self.request(api.computer_change_start, page, key, value, reason)

    def body(self, change, **other):
        return dict(dict(page=PAGE, key=KEY, value='5', reason=REASON, before='3', computer_request=change), **other)

    def confirm(self, change, request_id=RID(1), key=None, **other):
        body = self.body(change, **other)
        self.sign(body, request_id, key=key)
        return self.request(api.admin_setting_set, **body)

    def confirm_refused(self, code, change, request_id=RID(1), key=None, **other):
        with self.assertRaises(Exception) as caught:
            self.confirm(change, request_id, key, **other)
        self.assertEqual(fake.local.response.get('code'), code, repr(caught.exception))
        self.assertEqual((self.values[KEY], self.saves), ('3', 0), 'nothing was changed')
        return str(caught.exception)

    def row(self, change):
        return self.rows(CHANGE, {'public_id': change})[0]

    def later(self, **delta):
        gates.NOW[0] += datetime.timedelta(**delta)


for _name in [n for n in dir(jobs.Jobs) if n.startswith('test')]:
    setattr(Computer, _name, None)  # the fake people of Jobs are used here; its own tests run once, there


class TheWholeWay(Computer):
    def test_started_on_the_computer_saved_by_the_phone_once(self):
        started = self.start()
        self.assertEqual((started['before'], started['value'], started['expires_in_s'], self.values[KEY], self.saves),
                         ('3', '5', 300, '3', 0))
        self.phone()
        shown = self.request(api.computer_change, started['change'])
        self.assertEqual((shown['page'], shown['key'], shown['before'], shown['value'], shown['reason']),
                         (PAGE, KEY, '3', '5', REASON))
        self.assertEqual(shown['label'], app_settings.BY_KEY[KEY].label)
        self.assertEqual(shown['started_at'], str(gates.NOW[0]))  # T2: when and from which sign-in, for "Not me"
        self.assertRegex(shown['computer_signed_in_at'], r'\A\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\Z')
        self.assertEqual(self.confirm(started['change']),
                         {'code': 'done', 'page': PAGE, 'key': KEY, 'value': 5, 'request_id': RID(1)})
        self.assertEqual((self.values[KEY], self.saves), (5, 1))
        self.back_to(ADMIN)
        self.assertEqual({k: v for k, v in self.request(api.computer_change_status, started['change']).items()
                          if k in ('state', 'because')}, {'state': 'done', 'because': 'saved'})

    def test_the_record_says_who_what_when_from_which_computer_on_which_phone(self):
        change = self.start()['change']
        self.later(minutes=1)
        self.phone()
        self.confirm(change)
        row = self.row(change)
        self.assertEqual((row.user, row.state, row.closed_because, row.phone_mark, row.saved_request_id, row.closed_at),
                         (ADMIN, 'Done', 'saved', f'phone-{ADMIN}-0123456789'[:12], RID(1), gates.NOW[0]))
        self.assertEqual(row.computer_mark, sso.digest(f'c-{ADMIN}')[:12])
        self.assertIsNone(row.open_key)
        log, = [r for r in self.records if r['doctype'] == 'Activity Log']
        self.assertEqual((log['user'], log['subject']), (ADMIN, f'admin-phone: setting {PAGE}.{KEY}: 3 -> 5'))
        for part in (row.computer_mark, row.phone_mark, REASON, 'Started on the computer signed in at 2',
                     'confirmed on the key phone signed in at 2025-12-02'):
            self.assertIn(part, log['content'])


class TheComputerChangesNothing(Computer):
    """The main promise: what a stolen or left-open computer session can do."""

    def test_every_computer_call_leaves_every_setting_as_it_was(self):
        before = dict(self.values)
        people = {name: [r.role for r in doc.roles] for name, doc in self.users.items()}
        self.request(api.computer_list, 'settings')
        self.request(api.computer_list, 'people', search='x')
        for _round in range(3):
            change = self.start()['change']
            self.request(api.computer_change_status, change)
            self.request(api.computer_change_cancel, change)
            self.request(api.computer_change_status, change)
        self.start('9')
        self.assertEqual((self.values, self.saves), (before, 0))
        self.assertGreater(self.validated, 0, 'the value was tried on a copy')
        self.assertEqual(people, {name: [r.role for r in doc.roles] for name, doc in self.users.items()})
        self.assertEqual([r for r in self.records if r['doctype'] == 'Activity Log'], [])

    def test_the_computer_calls_are_all_the_ones_there_are(self):
        """A new computer call must be added to the test above."""
        self.assertEqual({n for n in dir(api) if n.startswith('computer_') and n != 'computer_changes'},
                         {'computer_list', 'computer_change_start', 'computer_change_status', 'computer_change_cancel',
                          'computer_change', 'computer_change_stop'})

    def test_the_computer_cannot_confirm_what_it_started(self):
        change = self.start()['change']
        body = self.body(change)
        self.turned_away('phone_only', api.admin_setting_set, **body)
        self.turned_away('phone_only', api.computer_change, change)
        self.turned_away('phone_only', api.computer_change_stop, change)
        self.back_to(ADMIN)
        self.sign(body, RID(2))  # even with the person's own signature beside it
        self.turned_away('phone_only', api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.saves), ('3', 0))

    def test_what_changes_something_is_never_a_link(self):
        """T13: a page elsewhere can only make a browser open a link; Frappe checks the token of every POST."""
        source = Path(api.__file__).read_text(encoding='utf-8')
        for name, method in (('computer_change_start', 'POST'), ('computer_change_cancel', 'POST'),
                             ('computer_change_stop', 'POST'), ('computer_list', 'GET'),
                             ('computer_change_status', 'GET'), ('computer_change', 'GET')):
            found = re.search(r"@frappe\.whitelist\((.*)\)\n(?:@.*\n)*def " + name + r'\(', source)
            self.assertEqual(found.group(1), f"methods=['{method}']", name)


class WhichComputer(Computer):
    def test_only_a_computer_signed_in_by_the_key_phone(self):
        for device in ('tablet', 'apple', 'phone', None, 'laptop'):
            self.computer(ADMIN, device, sid=f'd-{device}')
            self.turned_away('computer_only', api.computer_list, 'settings')
            self.turned_away('computer_only', api.computer_change_start, PAGE, KEY, '5', REASON)

    def test_an_app_token_an_api_key_and_a_password_session_are_no_computer(self):
        self.phone()
        self.turned_away('computer_only', api.computer_list, 'settings')
        self.back_to(ADMIN)
        fake.local.headers = {'Authorization': 'token a:b'}
        self.turned_away('computer_only', api.computer_list, 'settings')
        self.back_to(ADMIN, sid='never-signed-in-by-the-service')
        self.turned_away('computer_only', api.computer_list, 'settings')

    def test_only_the_admin(self):
        self.computer(PERSON)
        self.turned_away('not_allowed', api.computer_list, 'settings')
        self.users['Administrator'] = jobs.UserDoc('Administrator', ['System Manager'])
        self.computer('Administrator')
        self.turned_away('not_allowed', api.computer_list, 'settings')

    def test_a_long_forgotten_computer_must_sign_in_again(self):
        with mock.patch('time.time', return_value=sso.time.time() + 4 * 3600 - 60):
            self.request(api.computer_list, 'settings')
        with mock.patch('time.time', return_value=sso.time.time() + 4 * 3600 + 60):
            self.turned_away('sign_in_again', api.computer_list, 'settings')

    def test_only_the_lists_agreed(self):
        for name in ('face_phones', 'blocked_tablets', 'users', None):
            self.turned_away('list_unknown', api.computer_list, name)

    def test_security_settings_are_read_only_for_everyone(self):
        items = {i['key']: i for p in self.request(api.computer_list, 'settings', page='app')['pages'] for i in p['items']}
        self.assertFalse(items['computer_change_minutes']['may_change'])
        self.assertTrue(items[KEY]['may_change'])
        for self.owner in (False, True):
            self.turned_away('owner_only', api.computer_change_start, 'app', 'computer_change_minutes', '10', REASON)
        self.assertEqual(self.tables[CHANGE], {})

    def test_the_minutes_are_the_owners(self):
        setting = app_settings.BY_KEY['computer_change_minutes']
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only, setting.phone),
                         (5, 2, 10, True, False))


class WhatIsAsked(Computer):
    def test_a_wrong_value_no_reason_and_no_difference(self):
        self.assertIn('between 1 and 24', self.turned_away('setting_invalid', api.computer_change_start, PAGE, KEY, '99', REASON))
        self.turned_away('setting_invalid', api.computer_change_start, PAGE, KEY, {'a': 1}, REASON)
        self.turned_away('setting_invalid', api.computer_change_start, PAGE, KEY, '5' * 5000, REASON)
        self.turned_away('reason_needed', api.computer_change_start, PAGE, KEY, '5', ' ')
        self.turned_away('nothing_to_change', api.computer_change_start, PAGE, KEY, '3', REASON)
        self.turned_away('page_unknown', api.computer_change_start, 'none', KEY, '5', REASON)
        self.turned_away('setting_unknown', api.computer_change_start, PAGE, 'none', '5', REASON)
        self.assertEqual(self.tables[CHANGE], {})

    def test_without_a_drawn_code_nothing_waits(self):
        with mock.patch.object(app_release, 'qr_svg', return_value=None):
            self.turned_away('qr_unavailable', api.computer_change_start, PAGE, KEY, '5', REASON)
        self.assertEqual(self.tables[CHANGE], {})

    def test_the_code_holds_only_a_random_id(self):
        """T7: a photo of the code shows no setting, value or name, and opens nothing by itself."""
        ids = [self.start(value)['change'] for value in ('5', '6', '7')]
        self.assertEqual(len(set(ids)), 3)
        for (text, title), change in zip(self.drawn, ids):
            self.assertEqual(text, 'ERP-CHANGE:1:' + change)
            self.assertRegex(change, r'\A[A-Za-z0-9_-]{22}\Z')  # 128 bits
            self.assertNotIn('http', text + title)

    def test_one_waiting_change_a_person(self):
        """T8: two computers, or two tabs: the newest counts, the older code is dead."""
        first = self.start()['change']
        self.computer(ADMIN, sid='second-computer')
        second = self.start('6')['change']
        self.assertEqual((self.row(first).state, self.row(first).closed_because), ('Cancelled', 'replaced'))
        self.phone()
        self.turned_away('change_gone', api.computer_change, first)
        self.confirm_refused('change_gone', first)
        self.assertEqual(self.request(api.computer_change, second)['value'], '6')

    def test_two_starts_at_the_same_moment(self):
        self.start()
        with mock.patch.object(fake, 'get_all', side_effect=lambda *a, **k: []):  # the other one's row is not seen yet
            self.turned_away('in_progress', api.computer_change_start, PAGE, KEY, '6', REASON)
        self.assertEqual(len(self.tables[CHANGE]), 1)

    def test_status_and_cancel_are_for_the_computer_that_started_it(self):
        change = self.start()['change']
        self.computer(ADMIN2)
        for call in (api.computer_change_status, api.computer_change_cancel):
            self.turned_away('change_unknown', call, change)
        self.back_to(ADMIN)
        self.assertEqual(self.request(api.computer_change_cancel, change)['state'], 'cancelled')
        self.phone()
        self.confirm_refused('change_gone', change)

    def test_a_second_computer_of_the_same_person(self):
        """T8: signing in on a second computer ends the first (P172), so its waiting change is dead too."""
        change = self.start()['change']
        self.computer(ADMIN, sid='second-computer')
        for call in (api.computer_change_status, api.computer_change_cancel):
            self.turned_away('change_unknown', call, change)
        self.phone()
        self.confirm_refused('computer_signed_out', change)


    def test_a_reason_with_markup_stays_text(self):
        """T6: kept and answered as typed; the page and the phone show it as text (their pull requests)."""
        reason = '<b>approved by the owner</b>'
        change = self.start(reason=reason)['change']
        self.phone()
        self.assertEqual(self.request(api.computer_change, change)['reason'], reason)
        self.assertEqual(self.confirm(change, reason=reason)['code'], 'done')


class AnotherPerson(Computer):
    """T1: someone sends the admin the code of THEIR change."""

    def test_another_admins_phone_sees_and_changes_nothing(self):
        change = self.start()['change']
        self.phone(ADMIN2)
        text = self.turned_away('change_not_yours', api.computer_change, change)
        self.assertNotRegex(text, r'\d|' + ADMIN)
        self.confirm_refused('change_not_yours', change)
        self.phone(ADMIN2)
        self.turned_away('change_not_yours', api.computer_change_stop, change, request_id=RID(3))
        self.assertEqual(self.row(change).state, 'Waiting')

    def test_the_owner_is_no_exception(self):
        change = self.start()['change']
        self.owner = True
        self.phone(ADMIN2)
        self.confirm_refused('change_not_yours', change)

    def test_the_try_is_written_down(self):
        change = self.start()['change']
        self.phone(ADMIN2)
        self.turned_away('change_not_yours', api.computer_change, change)
        self.confirm_refused('change_not_yours', change)
        self.phone()
        self.confirm_refused('change_mismatch', change, value='6')
        self.assertEqual([], self.records, 'the request itself is undone')
        self.assertEqual([(t['user'], t['what']) for t in self.tried],
                         [(ADMIN2, 'change_not_yours'), (ADMIN2, 'change_not_yours'), (ADMIN, 'change_mismatch')])
        computer_changes.record_tried(**self.tried[0])  # the background job
        log, = self.records
        self.assertEqual((log['user'], log['subject']), (ADMIN2, 'computer-change: change_not_yours'))
        self.assertIn(ADMIN, log['content'])

    def test_a_change_of_a_person_who_is_no_admin_any_more(self):
        change = self.start()['change']
        self.users[ADMIN].roles = []
        self.phone()
        self.confirm_refused('not_allowed', change)


class WhatIsSigned(Computer):
    """T4 and T5: what was shown is what is signed is what is saved."""

    def test_any_other_value_than_the_one_started_is_refused(self):
        change = self.start()['change']
        self.phone()
        for number, other in enumerate((dict(value='6'), dict(key='computer_change_minutes'), dict(before='4'),
                                        dict(before=None), dict(reason='another reason'), dict(page='face'))):
            self.confirm_refused('change_mismatch', change, RID(10 + number), **other)
        self.assertEqual(self.row(change).state, 'Waiting')

    def test_a_body_changed_after_the_signature(self):
        change = self.start()['change']
        self.phone()
        self.sign(self.body(change, value='4'), RID(1))
        fake.local.request.get_data = lambda: json.dumps(self.body(change)).encode()
        self.turned_away('signature_mismatch', api.admin_setting_set, **self.body(change))
        self.assertEqual(self.saves, 0)

    def test_no_signature_a_wrong_key_and_signatures_switched_off(self):
        change = self.start()['change']
        self.phone()
        self.confirm_refused('signature_invalid', change, key=KEYS[ADMIN2])
        fake.local.headers = {'X-Request-ID': RID(1)}
        self.turned_away('signature_needed', api.admin_setting_set, **self.body(change))
        self.phone()
        with mock.patch.dict(gates.SETTINGS, {'decision_signature': 'no'}):
            self.confirm_refused('signature_needed', change)

    def test_no_check_in_no_change(self):
        change = self.start()['change']
        self.phone()
        with mock.patch.object(presence, 'checked_in', return_value=False):
            self.confirm_refused('no_check_in', change)

    def test_a_web_page_on_the_phone_is_not_the_app(self):
        change = self.start()['change']
        self.computer(ADMIN, 'phone', sid='phone-browser')
        self.turned_away('phone_only', api.computer_change, change)
        with mock.patch.dict(gates.SETTINGS, {'decision_web_view_unsigned': 'yes'}):
            self.turned_away('phone_only', api.admin_setting_set, **self.body(change))
        self.assertEqual(self.saves, 0)

    def test_the_settings_page_still_decides(self):
        """The page's own check runs again at the save, whatever was stored."""
        change = self.start()['change']
        self.row(change).new_value = '99'
        self.phone()
        self.confirm_refused('setting_invalid', change, value='99')

    def test_a_setting_that_became_the_owners_meanwhile(self):
        change = self.start()['change']
        self.phone()
        real = admin_phone.known_setting
        with mock.patch.object(admin_phone, 'known_setting', side_effect=lambda p, k: (*real(p, k)[:4], True)):
            self.owner = True
            self.confirm_refused('owner_only', change)


class OnlyOnce(Computer):
    """T3 and T9: a replay, a lost answer, two at once."""

    def test_a_lost_answer_sent_again_gets_the_first_answer(self):
        change = self.start()['change']
        self.phone()
        first = self.confirm(change)
        self.values[KEY] = '8'  # changed again since: the repeat must not touch it
        again = self.confirm(change)
        self.assertEqual({k: again[k] for k in first}, first)
        self.assertEqual((self.values[KEY], self.saves), ('8', 1))

    def test_the_same_change_under_a_new_request(self):
        change = self.start()['change']
        self.phone()
        self.confirm(change)
        self.values[KEY] = '3'
        body = self.body(change)
        self.sign(body, RID(2))
        self.turned_away('change_gone', api.admin_setting_set, **body)
        self.turned_away('change_gone', api.computer_change, change)
        self.assertEqual((self.values[KEY], self.saves), ('3', 1))

    def test_one_request_id_with_another_change(self):
        first = self.start()['change']
        self.phone()
        self.confirm(first)
        self.values[KEY] = '3'
        self.back_to(ADMIN)
        second = self.start()['change']
        self.phone()
        body = self.body(second)
        self.sign(body, RID(1))
        self.turned_away('request_id_mismatch', api.admin_setting_set, **body)
        self.assertEqual(self.saves, 1)

    def test_two_confirmations_at_the_same_moment(self):
        """The second waits at the row; the database then gives it the row as the first left it, or breaks the wait."""
        change = self.start()['change']
        self.phone()
        waited = computer_changes._locked

        def after_the_first(filters):
            row = self.row(change)
            if row.state == 'Waiting':  # the other request ends first
                row.update(state='Done', closed_because='saved', open_key=None)
            return waited(filters)
        with mock.patch.object(computer_changes, '_locked', side_effect=after_the_first):
            self.confirm_refused('change_gone', change)
        for error in (fake.QueryDeadlockError(), fake.QueryTimeoutError()):
            self.busy = error
            self.confirm_refused('in_progress', change)
        self.busy = None
        self.assertEqual(self.tables[LOG], {}, 'a refused request keeps nothing, so it can be sent again')
        self.assertEqual(self.confirm(change)['code'], 'done')
        self.assertEqual(self.saves, 1)

    def test_the_row_is_read_with_a_lock_before_anything_is_compared(self):
        change = self.start()['change']
        self.phone()
        asked, real = [], self.get_value

        def seen(doctype, filters, field=None, **more):
            if doctype == CHANGE:
                asked.append(bool(more.get('for_update')))
            return real(doctype, filters, field, **more)
        with mock.patch.object(fake.db, 'get_value', side_effect=seen):
            self.confirm(change)
        self.assertEqual(asked, [True])


class InTime(Computer):
    """T7, T9, T14 and "changed meanwhile"."""

    def test_the_last_second_and_the_first_too_late(self):
        change = self.start()['change']
        self.later(minutes=4, seconds=59)
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'waiting')
        self.phone()
        self.assertEqual(self.request(api.computer_change, change)['expires_in_s'], 1)
        self.later(seconds=1)
        self.turned_away('change_gone', api.computer_change, change)
        self.confirm_refused('change_gone', change)
        self.back_to(ADMIN)
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'expired')
        gates.NOW[0] -= datetime.timedelta(seconds=1)
        self.phone()
        self.assertEqual(self.confirm(change)['code'], 'done')

    def test_the_owners_minutes_count(self):
        for minutes in (2, 10):
            gates.SETTINGS['computer_change_minutes'] = minutes
            self.back_to(ADMIN)
            started = self.start()
            self.assertEqual(started['expires_in_s'], minutes * 60)
            self.assertEqual(self.row(started['change']).expires_at, gates.NOW[0] + datetime.timedelta(minutes=minutes))

    def test_the_value_changed_meanwhile(self):
        change = self.start()['change']
        self.values[KEY] = '4'
        self.phone()
        self.turned_away('stale_decision', api.computer_change, change)
        body = self.body(change)
        self.sign(body, RID(1))
        self.turned_away('stale_decision', api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.saves, self.row(change).state), ('4', 0, 'Waiting'))

    def test_the_computer_was_signed_out(self):
        change = self.start()['change']
        session = sso.digest(f'c-{ADMIN}')
        self.phone()
        self.request(api.computer_change, change)
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=1 WHERE id=(SELECT browser FROM sessions WHERE hash=?)', (session,))
        self.turned_away('computer_signed_out', api.computer_change, change)
        self.confirm_refused('computer_signed_out', change)
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=0')
            db.execute('INSERT INTO revoked_oidc VALUES (?, 0)', (f'oidc-c-{ADMIN}',))
        self.confirm_refused('computer_signed_out', change)
        with sso.registry() as db:
            db.execute('DELETE FROM revoked_oidc')
            db.execute('DELETE FROM sessions WHERE hash=?', (session,))
        self.confirm_refused('computer_signed_out', change)


class GuessedIds(Computer):
    """T11 and T15."""

    def test_unknown_used_and_late_look_the_same(self):
        change = self.start()['change']
        self.phone()
        answers = {self.turned_away('change_gone', api.computer_change, 'x' * 22),
                   self.turned_away('change_gone', api.computer_change, ''),
                   self.turned_away('change_gone', api.computer_change, {'like': '%'})}
        self.later(minutes=6)
        answers.add(self.turned_away('change_gone', api.computer_change, change))
        self.assertEqual(len(answers), 1)

    def test_the_calls_are_limited_a_person(self):
        asked = []

        def rate_limit(**options):
            asked.append(options)

            def decorate(fn):
                def refused(*args, **kwargs):
                    raise fake.RateLimitExceededError()
                return refused
            return decorate
        with mock.patch.object(sys.modules['frappe.rate_limiter'], 'rate_limit', rate_limit):
            self.turned_away('limit_reached', api.computer_change_start, PAGE, KEY, '5', REASON)
            self.turned_away('limit_reached', api.computer_change, 'x')
            self.turned_away('limit_reached', api.computer_change_stop, 'x')
        self.assertEqual([(o['limit'], o['seconds'], o['methods'], o['ip_based'], o['user_based']) for o in asked],
                         [(60, 3600, ['POST'], False, True), (120, 3600, ['GET'], False, True),
                          (120, 3600, ['POST'], False, True)])


class NotMe(Computer):
    def stop(self, change, request_id=RID(5)):
        fake.local.headers = {'X-Request-ID': request_id}
        return self.request(api.computer_change_stop, change, request_id=request_id)

    def test_it_is_stopped_and_the_owner_and_the_admins_are_told(self):
        change = self.start()['change']
        self.phone()
        self.assertEqual(self.stop(change)['code'], 'done')
        self.assertEqual((self.row(change).state, self.row(change).closed_because), ('Cancelled', 'not_me'))
        self.confirm_refused('change_gone', change)
        self.assertEqual((len(self.told), len(self.alerts)), (1, 1))
        self.assertEqual(self.alerts[0][1], {'severity': 'critical'})
        for text in (*self.told[0], *self.alerts[0][0]):  # no name, no setting, no value
            for private in (ADMIN, ADMIN.upper(), KEY, PAGE, REASON):
                self.assertNotIn(private, text)
        self.assertEqual([r['subject'] for r in self.records if r['doctype'] == 'Activity Log'],
                         ['computer-change: stopped with "Not me"'])
        self.back_to(ADMIN)
        self.assertEqual(self.request(api.computer_change_status, change)['because'], 'not_me')

    def test_sent_again_it_is_told_once(self):
        change = self.start()['change']
        self.phone()
        self.stop(change)
        self.stop(change)
        self.stop(change, RID(6))
        self.assertEqual((len(self.told), len(self.alerts)), (1, 1))

    def test_after_the_time_it_is_still_told(self):
        change = self.start()['change']
        self.later(minutes=30)
        self.phone()
        self.stop(change)
        self.assertEqual((self.row(change).closed_because, len(self.told)), ('not_me', 1))

    def test_a_saved_change_cannot_be_stopped_any_more(self):
        change = self.start()['change']
        self.phone()
        self.confirm(change)
        with self.assertRaises(fake.ValidationError):
            self.stop(change, RID(7))
        self.assertEqual((fake.local.response['code'], self.told), ('change_gone', []))

    def test_it_is_stopped_even_when_nobody_can_be_told(self):
        change = self.start()['change']
        self.phone()
        with mock.patch.object(app_settings, 'tell_owners', side_effect=OSError('mail')):
            self.stop(change)
        self.assertEqual(self.row(change).closed_because, 'not_me')
        self.assertIn('No owner could be told', self.alerts[0][0][2])


class TheOldWay(Computer):
    """`admin_setting_set` without the computer's ID is as before, its kept fingerprints too."""

    def test_the_phone_changes_a_setting_by_itself(self):
        body = dict(page=PAGE, key=KEY, value='5', reason=REASON, before='3')
        self.phone()
        self.sign(body, RID(1))
        self.assertEqual(self.request(api.admin_setting_set, **body)['value'], 5)
        row, = self.tables[LOG].values()
        self.assertEqual(row.content_digest, request_log.fingerprint(body))
        log, = [r for r in self.records if r['doctype'] == 'Activity Log']
        self.assertEqual(log['content'], f'setting {PAGE}.{KEY}: 3 -> 5. {REASON}')


class Kept(Computer):
    def test_only_what_nobody_confirmed_goes_after_thirty_days(self):
        saved = self.start()['change']
        self.phone()
        self.confirm(saved)
        self.values[KEY] = '3'
        self.back_to(ADMIN)
        not_me = self.start()['change']
        self.row(not_me).update(state='Cancelled', closed_because='not_me', open_key=None)
        self.start('6'), self.start('7')
        self.later(days=29)
        computer_changes.purge()
        self.assertEqual(len(self.tables[CHANGE]), 4)
        self.later(days=2)
        computer_changes.purge()
        self.assertEqual({r.public_id for r in self.tables[CHANGE].values()}, {saved, not_me})


if __name__ == '__main__':
    unittest.main()
