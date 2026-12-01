"""custom-hr: no Return, a rejection without a reason, and the attendance exception it opens (P156; owner,
1 December 2026). One test (or more) per point, each failing without its code.

The services run for real here (service.review_entry and review_many, attendance_exception, exception_rules); only
Frappe, the records, the notification service and the admin alert inbox are faked. The live part runs on the test
site in custom_hr/integration_tests.py.
"""
import json
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
NOW = datetime(2026, 12, 1, 9)
EXCEPTION = 'Field Attendance Exception'
FAKED = ('frappe', 'frappe.utils', 'erpnext_drive_integrations.notifications.service',
         'erpnext_drive_integrations.admin_alerts.api')
# The people of the tests, by name, so a test can say that none of them is named in an alert.
NAMES = ('Asha Worker', 'Sam Supervisor', 'Pat Manager', 'sup@x', 'pm@x', 'EMP-1')


class Refused(Exception):
    pass


class Changed(Refused):
    pass


class Row(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Record(Row):
    """A record that inserts and saves into the test's store."""

    def insert(self, **kw):
        store = self['_store']
        self['name'] = self.get('name') or f'exc{len(store) + 1:03d}'
        store[self['name']] = self
        return self

    def save(self, **kw):
        self['_saved'] = self.get('_saved', 0) + 1
        return self


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='hr@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError = PermissionError, Refused, LookupError
    frappe.TimestampMismatchError, frappe.AuthenticationError = Changed, PermissionError

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.clear_messages = lambda: None
    frappe.log_error = lambda *a, **kw: None
    frappe._dict = Row
    frappe.roles = {}
    frappe.get_roles = lambda user=None: frappe.roles.get(user or frappe.session.user, set())
    utils = types.ModuleType('frappe.utils')
    utils.get_datetime = lambda value=None: value if isinstance(value, datetime) else (
        datetime.fromisoformat(str(value)) if value else NOW)
    utils.now_datetime = lambda: NOW
    utils.getdate = lambda value=None: value or NOW.date()
    utils.nowdate = lambda: str(NOW.date())
    utils.add_days = lambda d, n: d + timedelta(days=n)
    utils.cint = lambda v: int(v or 0)
    frappe.utils = utils
    return frappe, utils


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in FAKED}
        cls.frappe, utils = fake_frappe()
        cls.notices = types.ModuleType('notifications.service')
        cls.alerts = types.ModuleType('admin_alerts.api')
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils,
                            'erpnext_drive_integrations.notifications.service': cls.notices,
                            'erpnext_drive_integrations.admin_alerts.api': cls.alerts})
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr')]:
            del sys.modules[name]
        from erpnext_drive_integrations.custom_hr import attendance_exception, domain, exception_rules, service
        cls.m = types.SimpleNamespace(exc=attendance_exception, rules=exception_rules, domain=domain,
                                      service=service)

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr')]:
            del sys.modules[name]

    def setUp(self):
        f, m = self.frappe, self.m
        f.local.response.clear()
        f.session.user = 'pm@x'
        f.conf = {}
        f.roles = {'hr@x': {'HR Manager'}, 'admin@x': {'System Manager'}, 'pm@x': {'Field Attendance Approver'},
                   'pmhr@x': {'Field Attendance Approver', 'HR Manager'}, 'sup@x': {'Field Supervisor'},
                   'clerk@x': {'Employee'}}
        self.patched, self.exceptions, self.bells, self.inbox, self.resolved, self.raised = [], {}, [], [], [], []
        self.entries, self.singles, self.saved_entries = {}, {}, []
        self.employees = {'EMP-1': None}
        self.notices.notify = lambda users, kind, doctype, name, **kw: self.inbox.append(
            (sorted(users), kind, doctype, name, kw))
        self.notices.resolve = lambda doctype, name, current_state=None: self.resolved.append((doctype, name))
        self.alerts.enabled = lambda: True
        self.alerts.validate = lambda body: dict(body)
        self.alerts.upsert = lambda source, alert: self.raised.append((source, alert))

        def get_value(doctype, filters=None, fields=None, as_dict=False, **kw):
            if doctype == EXCEPTION and isinstance(filters, dict):
                return next((n for n, d in self.exceptions.items() if d['entry'] == filters.get('entry')), None)
            if doctype == 'Employee':
                return self.employees.get(filters)
            if doctype == 'User':
                return 1
            if doctype == 'Field Attendance Entry':
                return Row(self.entries.get(filters) or {})
            return None

        def get_all(doctype, filters=None, pluck=None, fields=None, **kw):
            if doctype == 'Has Role':
                roles = set(filters['role'][1])
                return [u for u, held in f.roles.items() if held & roles]
            if doctype == EXCEPTION:
                states = filters.get('state')
                states = states[1] if isinstance(states, list) else [states]
                return [Row(d) for d in self.exceptions.values() if d['state'] in states
                        and (not filters.get('site') or d['site'] == filters['site'])]
            return []

        def get_doc(arg, name=None):
            if isinstance(arg, dict):
                return Record(arg, _store=self.exceptions, flags=types.SimpleNamespace(field_service=False))
            if arg == EXCEPTION:
                return self.exceptions[name]
            raise LookupError(name)

        f.db = types.SimpleNamespace(
            get_value=get_value, exists=lambda doctype, name=None: (
                name in self.exceptions if doctype == EXCEPTION and isinstance(name, str)
                else any(d['entry'] == name.get('entry') for d in self.exceptions.values())
                if doctype == EXCEPTION else False),
            get_singles_dict=lambda doctype, cast=False: dict(self.singles),
            set_value=lambda doctype, name, field, value=None, **kw: self.exceptions[name].__setitem__(field, value),
            savepoint=lambda name: None, rollback=lambda **k: None)
        f.get_all, f.get_doc = get_all, get_doc
        s = m.service
        self.patch(s, 'require_user', lambda: f.session.user)
        self.patch(m.exc, 'require_user', lambda: f.session.user)
        self.patch(s, 'lock_entry_for_submission', lambda name: self.entries[name])
        self.patch(s, 'approval_access', lambda doc, user: user.startswith('pm'))
        self.patch(s, 'save', lambda doc: self.saved_entries.append(dict(doc)))
        self.patch(s, 'notify', lambda user, title, entry=None: self.bells.append((user, title, entry and entry.name)))
        self.patch(s, 'lock_employee', lambda employee: None)
        self.patch(s, 'existing_attendance', lambda doc: None)
        self.patch(s, 'hr_attendance', lambda doc: (doc.__setitem__('state', 'Approved'),
                                                    doc.__setitem__('attendance', 'ATT-1')))
        self.patch(s, 'lock_doc', lambda doctype, name: self.exceptions[name])

    def tearDown(self):
        for module, name, value in reversed(self.patched):
            setattr(module, name, value)

    def patch(self, module, name, value):
        self.patched.append((module, name, getattr(module, name)))
        setattr(module, name, value)

    def entry(self, name='FAE-1', state='Submitted', **more):
        doc = Row(doctype='Field Attendance Entry', name=name, state=state, site='SITE-1', project='PROJ-1',
                  employee='EMP-1', employee_name='Asha Worker', attendance_date=date(2026, 11, 30),
                  captured_by='sup@x', responsible_supervisor='sup@x', verification_required=0, verified_by=None,
                  revision=2, review_remarks='', attendance=None, **more)
        self.entries[name] = doc
        return doc

    def code(self, call):
        self.frappe.local.response.clear()
        try:
            call()
        except (Refused, PermissionError, LookupError, self.m.domain.RuleError) as error:
            return getattr(error, 'code', None) or self.frappe.local.response.get('code')
        return None

    def refused(self, call):
        """True when the call is refused, with or without a code."""
        try:
            call()
        except (Refused, PermissionError, LookupError, self.m.domain.RuleError):
            return True
        return False

    def rejected(self, name='FAE-1', remarks=''):
        self.entry(name)
        self.frappe.session.user = 'pm@x'
        return self.m.service.review_entry(name, 'Reject', remarks)


class NoReturn(Base):
    def test_return_is_refused_and_changes_nothing(self):
        self.entry()
        self.assertEqual(self.code(lambda: self.m.service.review_entry('FAE-1', 'Return', 'Fix it')), 'return_off')
        self.assertEqual((self.saved_entries, self.exceptions), ([], {}))
        self.assertEqual(self.entries['FAE-1'].state, 'Submitted')

    def test_return_is_refused_in_a_batch_too(self):
        self.entry('FAE-1')
        results = self.m.service.review_many(['FAE-1'], 'Return', 'Fix it')
        self.assertEqual((results[0]['ok'], results[0]['code']), (False, 'refused'))
        self.assertEqual(self.saved_entries, [])

    def test_save_site_no_longer_takes_the_setting(self):
        api = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertNotIn('return_for_correction', api)
        self.assertFalse(hasattr(self.m.service, 'return_allowed'))

    def test_an_old_returned_entry_can_still_be_corrected(self):
        self.assertIsNone(self.code(lambda: self.m.domain.may_correct('Self', 'a@x', 'a@x', 'Returned', 'fixed')))


class RejectWithoutReason(Base):
    def test_a_rejection_without_a_remark_is_accepted(self):
        answer = self.rejected(remarks='   ')
        self.assertEqual(answer['state'], 'Rejected')
        self.assertEqual(self.saved_entries[-1]['review_remarks'], '')

    def test_remarks_stay_optional_and_limited(self):
        self.assertEqual(self.m.service.review_remarks('', 'Reject'), '')
        self.assertEqual(self.m.service.review_remarks(' Not on site ', 'Reject'), 'Not on site')
        self.assertTrue(self.refused(lambda: self.m.service.review_remarks('x' * 2001, 'Reject')))

    def test_the_engineers_return_still_says_what_to_correct(self):
        self.assertTrue(self.refused(lambda: self.m.service.review_remarks('', 'Return')))


class OneExceptionPerEntry(Base):
    def test_a_rejection_opens_one_and_the_answer_names_it(self):
        answer = self.rejected(remarks='Not on site')
        self.assertEqual(len(self.exceptions), 1)
        exc = self.exceptions[answer['exception']]
        self.assertEqual((exc.entry, exc.site, exc.project, exc.employee, exc.captured_by, exc.rejected_by),
                         ('FAE-1', 'SITE-1', 'PROJ-1', 'EMP-1', 'sup@x', 'pm@x'))
        self.assertEqual((exc.state, exc.revision, exc.rejection_remarks, exc.rejected_at), ('Open', 1, 'Not on site', NOW))
        self.assertTrue(exc.flags.field_service, 'written by the service, not through the form')

    def test_a_repeated_reject_answers_the_same_exception_and_opens_no_second(self):
        first = self.rejected()
        bells = len(self.bells)
        again = self.m.service.review_entry('FAE-1', 'Reject', '')
        self.assertEqual((again['state'], again['exception']), ('Rejected', first['exception']))
        self.assertEqual(len(self.exceptions), 1)
        self.assertEqual(len(self.bells), bells, 'nobody is told twice')

    def test_an_entry_that_already_has_one_gets_no_second(self):
        self.rejected()
        self.entry('FAE-1')  # as if the entry were rejected again by another path
        self.m.service.review_entry('FAE-1', 'Reject', '')
        self.assertEqual(len(self.exceptions), 1)

    def test_each_entry_of_a_batch_rejection_opens_its_own(self):
        self.entry('FAE-1')
        self.entry('FAE-2')
        results = self.m.service.review_many(['FAE-1', 'FAE-2'], 'Reject')
        self.assertEqual([r['ok'] for r in results], [True, True])
        self.assertEqual(sorted(d.entry for d in self.exceptions.values()), ['FAE-1', 'FAE-2'])
        self.assertTrue(all(r['exception'] for r in results))

    def test_an_approval_opens_none(self):
        self.entry()
        answer = self.m.service.review_entry('FAE-1', 'Approve')
        self.assertEqual((answer['state'], self.exceptions), ('Approved', {}))
        self.assertNotIn('exception', answer)


class Alerts(Base):
    def test_hr_and_the_admin_are_told_with_no_names_and_a_link(self):
        answer = self.rejected(remarks='Asha Worker was not on site, Sam Supervisor marked her')
        name = answer['exception']
        told = {user for user, _, ref in self.bells if ref == name}
        self.assertEqual(told, {'hr@x', 'admin@x', 'pmhr@x'}, 'the reviewers, not the project manager who rejected')
        texts = [title for _, title, ref in self.bells if ref == name]
        source, alert = self.raised[0]
        self.assertEqual((source, alert['severity'], alert['state']), ('custom_hr', 'warning', 'open'))
        self.assertEqual(alert['link'], '/app/field-attendance-exception/' + name)
        self.assertRegex(alert['key'], r'^[a-z0-9._:-]{1,80}$')
        texts += [alert['title'], alert['detail']]
        for text in texts:
            for who in NAMES:
                self.assertNotIn(who, text)
        self.assertIn(name, alert['detail'])

    def test_the_exception_waits_in_the_inbox_of_the_reviewers(self):
        name = self.rejected()['exception']
        users, kind, doctype, docname, more = self.inbox[0]
        self.assertEqual((users, kind, doctype, docname), (['admin@x', 'hr@x', 'pmhr@x'], 'decide', EXCEPTION, name))
        self.assertEqual(more['reason'], 'verify')
        from erpnext_drive_integrations.notifications import rules as notice_rules
        self.assertEqual(notice_rules.about(EXCEPTION), 'attendance', 'the phone says "Attendance waiting"')

    def test_with_the_notification_service_off_the_bell_and_the_alert_still_tell(self):
        self.frappe.conf = {'cloud_features': {'notifications': False}}
        self.rejected()
        self.assertEqual(self.inbox, [])
        self.assertTrue(self.bells and self.raised)

    def test_a_broken_alert_inbox_does_not_undo_the_rejection(self):
        def broken(source, alert):
            raise RuntimeError('inbox down')
        self.alerts.upsert = broken
        self.assertEqual(self.rejected()['state'], 'Rejected')
        self.assertEqual(len(self.exceptions), 1)


class Reviewers(Base):
    def setUp(self):
        super().setUp()
        self.name = self.rejected()['exception']

    def as_user(self, user):
        self.frappe.session.user = user

    def test_only_a_review_role_lists_reads_and_reviews(self):
        x = self.m.exc
        for user in ('clerk@x', 'sup@x', 'pm@x'):
            self.as_user(user)
            self.assertEqual(self.code(lambda: x.listing()), 'not_allowed', user)
            self.assertEqual(self.code(lambda: x.read(self.name)), 'not_allowed', user)
            self.assertEqual(self.code(lambda: x.review(self.name, 'Process', 'Fixed')), 'not_allowed', user)
        self.as_user('hr@x')
        rows = x.listing()
        self.assertEqual([(r['name'], r['can_review']) for r in rows], [(self.name, True)])
        self.as_user('admin@x')
        self.assertEqual(x.read(self.name)['causes'], ['Supervisor', 'Process', 'Technical', 'Other'])

    def test_the_project_manager_who_rejected_cannot_review_it_even_with_the_hr_role(self):
        self.entry('FAE-9')
        self.as_user('pmhr@x')
        name = self.m.service.review_entry('FAE-9', 'Reject', '')['exception']
        self.assertEqual(self.code(lambda: self.m.exc.review(name, 'Supervisor', 'Talked to them')), 'not_allowed')
        self.assertFalse(self.m.exc.read(name)['can_review'])
        self.assertFalse(self.m.exc.has_permission(self.exceptions[name], 'write', 'pmhr@x'))
        self.assertTrue(self.m.exc.has_permission(self.exceptions[name], 'read', 'pmhr@x'))

    def test_the_worker_themself_cannot_review_their_own(self):
        self.employees['EMP-1'] = 'hr@x'
        self.as_user('hr@x')
        self.assertEqual(self.code(lambda: self.m.exc.review(self.name, 'Other', 'x')), 'not_allowed')

    def test_the_admin_setting_decides_the_roles(self):
        self.singles = {'review_roles': 'HR Manager'}
        self.as_user('admin@x')
        self.assertEqual(self.code(lambda: self.m.exc.listing()), 'not_allowed')
        self.assertEqual(self.m.exc.query('admin@x'), '1=0')
        self.assertEqual(self.m.exc.query('hr@x'), '')
        self.assertFalse(self.m.exc.has_permission(self.exceptions[self.name], 'read', 'admin@x'))

    def test_a_stored_setting_out_of_range_falls_back_to_the_defaults(self):
        self.singles = {'review_roles': 'Field Supervisor', 'reminder_days': 99}
        self.assertEqual(self.m.exc.settings(), {'review_roles': ('HR Manager', 'System Manager'),
                                                 'reminder_days': 3})


class Review(Base):
    def setUp(self):
        super().setUp()
        self.name = self.rejected()['exception']
        self.frappe.session.user = 'hr@x'

    def review(self, **kw):
        return self.m.exc.review(self.name, kw.get('cause'), kw.get('action'), kw.get('state'), kw.get('revision'))

    def test_closing_needs_a_cause_and_the_action_taken(self):
        self.assertEqual(self.code(lambda: self.review(state='Closed', action='Retrained')), 'cause_needed')
        self.assertEqual(self.code(lambda: self.review(state='Closed', cause='Supervisor')), 'action_needed')
        self.assertEqual(self.exceptions[self.name].state, 'Open', 'a refused close changes nothing')
        answer = self.review(state='Closed', cause='Supervisor', action='Retrained the supervisor', revision=1)
        self.assertEqual((answer['state'], answer['cause'], answer['reviewed_by'], answer['revision']),
                         ('Closed', 'Supervisor', 'hr@x', 2))
        self.assertEqual(self.resolved, [(EXCEPTION, self.name)], 'its Inbox items close')
        self.assertEqual(self.raised[-1][1]['state'], 'resolved', 'its admin alert is resolved')

    def test_a_first_review_puts_it_under_review_and_keeps_what_is_not_sent(self):
        self.assertEqual(self.review(cause='Technical')['state'], 'Under review')
        answer = self.review(action='The phone clock was wrong; fixed')
        self.assertEqual((answer['cause'], answer['state']), ('Technical', 'Under review'))
        self.assertEqual(self.review(state='Closed')['state'], 'Closed', 'cause and action recorded before')

    def test_a_closed_exception_is_final(self):
        self.review(state='Closed', cause='Process', action='Changed the shift list')
        self.assertEqual(self.code(lambda: self.review(action='more')), 'exception_closed')

    def test_a_review_on_an_older_revision_is_refused(self):
        self.review(cause='Other')
        self.assertEqual(self.code(lambda: self.review(cause='Process', revision=1)), 'changed')
        self.assertEqual(self.exceptions[self.name].cause, 'Other')

    def test_unknown_values_are_refused(self):
        self.assertEqual(self.code(lambda: self.review(cause='Weather')), 'cause_unknown')
        self.assertEqual(self.code(lambda: self.review(state='Open')), 'state_unknown')
        self.assertEqual(self.code(lambda: self.review(action='x' * 2001)), 'action_too_long')
        self.assertEqual(self.code(lambda: self.m.exc.read('nope')), 'not_found')
        self.assertEqual(self.code(lambda: self.m.exc.listing(state='Maybe')), 'state_unknown')

    def test_the_desk_form_changes_only_the_review(self):
        doc = self.exceptions[self.name]
        before = Row(doc)
        changed = Record(doc, rejected_by='someone@x')
        changed.get_doc_before_save = lambda: before
        changed.is_new = lambda: False
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(changed)), 'what the rejection wrote is fixed')
        good = Record(doc, cause='Supervisor', action_taken='Talked to the team', state='Closed')
        good.get_doc_before_save = lambda: before
        good.is_new = lambda: False
        self.m.exc.desk_review(good)
        self.assertEqual((good.state, good.reviewed_by, good.revision), ('Closed', 'hr@x', 2))
        no_cause = Record(doc, cause=None, state='Closed')
        no_cause.get_doc_before_save = lambda: before
        no_cause.is_new = lambda: False
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(no_cause)))
        self.frappe.session.user = 'pm@x'
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(good)), 'the project manager cannot edit it')

    def test_reminders_after_the_set_days(self):
        x = self.m.exc
        self.assertEqual(x.remind(), 0, 'not yet')
        self.exceptions[self.name]['rejected_at'] = NOW - timedelta(days=3)
        before = len(self.bells)
        self.assertEqual(x.remind(), 1)
        self.assertEqual(self.exceptions[self.name]['last_reminder_at'], NOW)
        titles = [t for _, t, _ in self.bells[before:]]
        self.assertTrue(titles and all('3 days' in t for t in titles))
        self.assertEqual(x.remind(), 0, 'once every set number of days')
        self.singles = {'reminder_days': 1}
        self.exceptions[self.name]['last_reminder_at'] = NOW - timedelta(days=1)
        self.assertEqual(x.remind(), 1)


class Settings(Base):
    def test_reminder_days_default_and_range(self):
        r = self.m.rules
        self.assertEqual(r.reminder_days(None), 3)
        self.assertEqual(r.reminder_days(''), 3)
        self.assertEqual((r.reminder_days(1), r.reminder_days('14')), (1, 14))
        for bad in (0, 15, 2.5, True, 'x', float('nan'), float('inf')):
            with self.assertRaises(self.m.domain.RuleError, msg=repr(bad)) as caught:
                r.reminder_days(bad)
            self.assertEqual(caught.exception.code, 'reminder_days_range')

    def test_review_roles_default_and_floor(self):
        r = self.m.rules
        existing = {'HR Manager', 'System Manager', 'Field Attendance Manager', 'Field Supervisor'}
        self.assertEqual(r.settings({})['review_roles'], ('HR Manager', 'System Manager'))
        self.assertEqual(r.settings({'review_roles': 'HR Manager, Field Attendance Manager\nHR Manager'},
                                    existing)['review_roles'], ('HR Manager', 'Field Attendance Manager'))
        cases = (('Field Supervisor', 'role_not_allowed'), ('Field Attendance Approver', 'role_not_allowed'),
                 ('Guest', 'role_not_allowed'), ('Nobody Role', 'role_unknown'))
        for roles, code in cases:
            with self.assertRaises(self.m.domain.RuleError) as caught:
                r.settings({'review_roles': roles}, existing)
            self.assertEqual(caught.exception.code, code, roles)
        with self.assertRaises(self.m.domain.RuleError) as caught:
            r.check_review_roles([f'Role {i}' for i in range(11)])
        self.assertEqual(caught.exception.code, 'roles_too_many')
        with self.assertRaises(self.m.domain.RuleError):
            r.check_review_roles('  ')

    def test_the_settings_doctype_ships_the_same_defaults_and_is_checked_on_save(self):
        data = json.loads((HR / 'doctype/field_attendance_exception_settings/'
                                'field_attendance_exception_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual((data['issingle'], data['track_changes']), (1, 1))
        self.assertEqual(fields['review_roles']['default'].split('\n'), list(self.m.rules.DEFAULT_REVIEW_ROLES))
        self.assertEqual(int(fields['reminder_days']['default']), self.m.rules.REMINDER_DAYS_DEFAULT)
        controller = (HR / 'doctype/field_attendance_exception_settings/'
                           'field_attendance_exception_settings.py').read_text(encoding='utf-8')
        self.assertIn("exception_rules.settings(stored, set(frappe.get_all('Role', pluck='name')))", controller)
        self.assertEqual([p['role'] for p in data['permissions'] if p.get('write')], ['System Manager'])
        readme = (HR / 'README.md').read_text(encoding='utf-8')
        for key in ('review_roles', 'reminder_days'):
            self.assertIn(f'`{key}`', readme)


class Records(unittest.TestCase):
    def test_the_exception_doctype(self):
        data = json.loads((HR / 'doctype/field_attendance_exception/field_attendance_exception.json')
                          .read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual((data['module'], data['track_changes']), ('Custom HR', 1))
        self.assertEqual(fields['entry']['unique'], 1, 'one per entry, also in the database')
        self.assertEqual(fields['cause']['options'], '\nSupervisor\nProcess\nTechnical\nOther')
        self.assertEqual(fields['state']['options'], 'Open\nUnder review\nClosed')
        for name in ('site', 'cause', 'state'):
            self.assertEqual(fields[name].get('in_standard_filter'), 1, name)
        for name in ('entry', 'site', 'project', 'employee', 'captured_by', 'rejected_by', 'rejected_at',
                     'rejection_remarks', 'reviewed_by', 'reviewed_at', 'revision'):
            self.assertEqual(fields[name].get('read_only'), 1, name)
        self.assertEqual(sorted(p['role'] for p in data['permissions']), ['HR Manager', 'System Manager'])
        for p in data['permissions']:
            self.assertFalse(p.get('create') or p.get('delete'), 'only a rejection opens one; nobody deletes one')
        self.assertEqual(set(data['field_order']), set(fields))

    def test_hooks_and_calls(self):
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        for part in ('"Field Attendance Exception": "erpnext_drive_integrations.custom_hr.attendance_exception.query"',
                     'has_permission["Field Attendance Exception"] = '
                     '"erpnext_drive_integrations.custom_hr.attendance_exception.has_permission"',
                     '"erpnext_drive_integrations.custom_hr.attendance_exception.remind"'):
            self.assertIn(part, hooks)
        api = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef attendance_exceptions(site=None, state=None):", api)
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef attendance_exception_detail(name):", api)
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef attendance_exception_review(name, cause=None, "
                      "action_taken=None, state=None, revision=None, request_id=None):", api)
        self.assertIn("request_log.once('attendance_exception_review', request_id,", api)
        docs = (HR / 'API.md').read_text(encoding='utf-8')
        for call in ('attendance_exceptions', 'attendance_exception_detail', 'attendance_exception_review'):
            self.assertIn(f'### `{call}`', docs)

    def test_the_sops_are_listed_and_say_no_return_and_no_reason(self):
        sops = ROOT / 'docs' / 'sop'
        self.assertTrue((sops / 'attendance-exception-review.md').exists())
        self.assertIn('attendance-exception-review.md', (sops / 'README.md').read_text(encoding='utf-8'))
        approval = (sops / 'attendance-approval.md').read_text(encoding='utf-8')
        self.assertNotIn('Return for correction** appears', approval)


if __name__ == '__main__':
    unittest.main()
