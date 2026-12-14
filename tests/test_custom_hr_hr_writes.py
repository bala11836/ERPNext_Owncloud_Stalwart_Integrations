"""HR's work for other people from the key phone (P2xx, R29; custom_hr/hr_writes.py).

The rules without Frappe: the leave fields HR may set, the day and status of a marked day, the reason, the contact
fields that may change, what cancelling a leave does. Then the calls' shape: each write a signed decision guarded
first, read with GET and written with POST, kept once per request ID, and the contract renewed. The live part
(Frappe HR's own permissions and rules, guards.validate_attendance) runs on the test site.
"""
import ast
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
sys.path.insert(0, str(ROOT))

sys.modules.setdefault('frappe', types.ModuleType('frappe'))
_spec = importlib.util.spec_from_file_location('hr_writes_rules', HR / 'hr_writes.py')
w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w)


def code(fn, *args):
    try:
        fn(*args)
    except w.Invalid as error:
        return error.code
    raise AssertionError('not refused')


class LeaveFields(unittest.TestCase):
    def sent(self, **extra):
        return dict(dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22'), **extra)

    def test_only_the_listed_fields_are_taken(self):
        got = w.leave_fields(self.sent(employee='HR-EMP-9', status='Approved', company='X', description=' ill '))
        self.assertEqual(got, dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22',
                                   half_day=0, description='ill'))

    def test_a_half_day_is_a_day_of_the_leave(self):
        self.assertEqual(w.leave_fields(self.sent(to_date='2026-12-20', half_day=1))['half_day_date'], '2026-12-20')
        self.assertEqual(w.leave_fields(self.sent(half_day='1', half_day_date='2026-12-21'))['half_day_date'],
                         '2026-12-21')
        self.assertEqual(code(w.leave_fields, self.sent(half_day=1)), 'leave_dates_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(half_day=1, half_day_date='2026-12-25')), 'leave_dates_invalid')

    def test_bad_values_are_refused_with_their_code(self):
        self.assertEqual(code(w.leave_fields, self.sent(leave_type='')), 'leave_type_needed')
        self.assertEqual(code(w.leave_fields, self.sent(to_date=None)), 'leave_dates_needed')
        self.assertEqual(code(w.leave_fields, self.sent(to_date='2026-12-19')), 'leave_dates_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(from_date='20/12/2026')), 'hr_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(leave_type=5)), 'hr_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(description='x' * 2001)), 'hr_invalid')
        self.assertEqual(code(w.leave_fields, ['not', 'a', 'dict']), 'hr_invalid')


class Day(unittest.TestCase):
    def test_a_day_up_to_today_with_a_known_status(self):
        self.assertEqual(w.day('2026-12-14', '2026-12-14'), '2026-12-14')
        self.assertEqual(code(w.day, '2026-12-15', '2026-12-14'), 'day_invalid')
        self.assertEqual(code(w.day, '', '2026-12-14'), 'day_invalid')
        for status in w.STATUSES:
            self.assertEqual(w.status_of(status), status)
        self.assertNotIn('On Leave', w.STATUSES)
        for bad in ('On Leave', 'present', None):
            self.assertEqual(code(w.status_of, bad), 'status_unknown')


class Reason(unittest.TestCase):
    def test_five_to_a_thousand_characters_trimmed(self):
        self.assertEqual(w.reason_of('  came late  '), 'came late')
        self.assertEqual(code(w.reason_of, ' abc '), 'reason_needed')
        self.assertEqual(code(w.reason_of, None), 'reason_needed')
        self.assertEqual(code(w.reason_of, 'x' * 1001), 'reason_too_long')
        self.assertEqual(code(w.reason_of, 12345), 'hr_invalid')


class Contact(unittest.TestCase):
    NOW = {'relation': 'Brother', 'current_address': 'Old street 1', 'person_to_be_contacted': None}

    def test_only_the_safe_fields_that_change(self):
        got = w.contact_changes({'relation': ' Brother ', 'current_address': 'New street 2', 'person_to_be_contacted': None},
                                self.NOW)
        self.assertEqual(got, {'current_address': 'New street 2'})
        self.assertEqual(w.contact_changes({'current_address': ''}, self.NOW), {'current_address': ''})
        self.assertEqual(w.contact_changes({'relation': 'Brother'}, self.NOW), {})

    def test_never_money_identity_or_access(self):
        for field in ('cell_number', 'personal_email', 'bank_ac_no', 'ctc', 'user_id', 'status', 'company',
                      'department', 'leave_approver', 'date_of_joining'):
            self.assertNotIn(field, w.CONTACT_FIELDS)
            self.assertEqual(code(w.contact_changes, {field: 'x'}, {}), 'field_not_allowed')

    def test_bad_values(self):
        self.assertEqual(code(w.contact_changes, {}, {}), 'hr_invalid')
        self.assertEqual(code(w.contact_changes, {'relation': 5}, {}), 'hr_invalid')
        self.assertEqual(code(w.contact_changes, {'relation': 'x' * 141}, {}), 'too_long')


class LeaveStep(unittest.TestCase):
    def test_what_cancelling_does(self):
        self.assertEqual(w.leave_step(0, 'Open'), 'withdraw')
        self.assertEqual(w.leave_step(1, 'Approved'), 'cancel')
        self.assertEqual(w.leave_step(1, 'Rejected'), 'cancel')
        self.assertEqual(w.leave_step(2, 'Approved'), 'already')
        self.assertEqual(w.leave_step(0, 'Cancelled'), 'already')
        self.assertEqual(code(w.leave_step, 0, 'Approved'), 'leave_decided')


class Shape(unittest.TestCase):
    WRITES = ('leave_apply', 'leave_cancel', 'attendance_mark', 'attendance_correct', 'contact_save')

    def test_every_write_is_a_signed_decision_guarded_first(self):
        tree = ast.parse((HR / 'hr_writes.py').read_text(encoding='utf-8'))
        found = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name in self.WRITES:
            first = [ast.unparse(s) for s in found[name].body[:4]]
            self.assertIn("presence.guard('approve')", first, name)
            self.assertLess(first.index("presence.guard('approve')"),
                            next(i for i, s in enumerate(found[name].body) if 'require_hr' in ast.unparse(s)), name)

    def test_no_business_document_skips_permissions(self):
        source = (HR / 'hr_writes.py').read_text(encoding='utf-8')
        # Only the Activity Log line is written past permissions.
        self.assertEqual(source.count('ignore_permissions=True'), 1)
        self.assertIn("'doctype': 'Activity Log'", source)

    def test_reads_with_get_writes_with_post_once_per_request_id(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef hr_employee_contact(", source)
        for name in ('hr_leave_apply', 'hr_leave_cancel', 'hr_attendance_mark', 'hr_attendance_correct',
                     'hr_employee_contact_save'):
            self.assertIn(f"@frappe.whitelist(methods=['POST'])\ndef {name}(", source)
            self.assertIn(f"request_log.once('{name}', request_id,", source)

    def test_the_fingerprint_is_renewed(self):
        spec = importlib.util.spec_from_file_location('contract_now', HR / 'contract.py')
        contract = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(contract)
        self.assertEqual(contract.compute(), contract.FINGERPRINT)


# ---------- the real calls over a small fake Frappe ----------

class Refused(Exception):
    http_status_code = 417


class Denied(Refused):
    http_status_code = 403


class Changed(Refused):
    pass


class Locked(Refused):
    pass


class Missing(Refused):
    http_status_code = 404


def _match(row, filters):
    for key, want in filters.items():
        have = row.get(key)
        if isinstance(want, list):
            op, value = want
            ok = {'<': lambda: have is not None and have < value, '<=': lambda: have is not None and str(have) <= value,
                  '>=': lambda: have is not None and str(have) >= value, 'in': lambda: have in value}[op]()
            if not ok:
                return False
        elif have != want:
            return False
    return True


class Site:
    """The documents of one fake site, and the Frappe calls hr_writes makes on them."""

    def __init__(self):
        self.docs, self.logs, self.count = {}, [], 0
        self.turn_status = None  # HRMS saving a day with another status
        self.refuse_insert = None  # a Frappe HR rule refusing the insert
        frappe = types.ModuleType('frappe')
        frappe.ValidationError, frappe.PermissionError, frappe.TimestampMismatchError = Refused, Denied, Changed
        frappe.DocumentLockedError, frappe.DoesNotExistError = Locked, Missing
        frappe.local = types.SimpleNamespace(response={})
        frappe.parse_json = __import__('json').loads
        frappe.clear_messages = lambda: None
        frappe.utils = types.SimpleNamespace(nowdate=lambda: '2026-12-14')
        frappe.db = types.SimpleNamespace(get_value=self.get_value, exists=self.exists)
        frappe.get_doc = self.get_doc
        frappe.copy_doc = lambda doc: self.new(dict((k, v) for k, v in doc.items() if k not in ('name', 'docstatus', 'modified')))
        self.frappe = frappe

    def put(self, **values):
        values.setdefault('docstatus', 0)
        values.setdefault('modified', '2026-12-10 10:00:00')
        self.docs[(values['doctype'], values['name'])] = dict(values)

    def rows(self, doctype):
        return [d for (t, _), d in self.docs.items() if t == doctype]

    def find(self, doctype, which):
        if isinstance(which, dict):
            return next((r for r in self.rows(doctype) if _match(r, which)), None)
        return self.docs.get((doctype, which))

    def exists(self, doctype, which=None):
        row = self.find(doctype, which)
        return row and row['name']

    def get_value(self, doctype, which, fields='name', as_dict=False, for_update=False):
        row = self.find(doctype, which)
        if not row:
            return None
        if isinstance(fields, list):
            return {f: row.get(f) for f in fields}
        return row.get(fields)

    def get_doc(self, first, name=None, for_update=False):
        if isinstance(first, dict):
            return self.new(first)
        row = self.docs.get((first, name))
        if not row:
            raise Missing(name)
        return self.new(dict(row))

    def new(self, values):
        site = self

        class Doc(dict):
            def __getattr__(self, key):
                return self.get(key)

            def __setattr__(self, key, value):
                self[key] = value

            def check_permission(self, ptype):
                pass

            def insert(self, ignore_permissions=False):
                if self.doctype == 'Activity Log':
                    site.logs.append(dict(self))
                    return
                if site.refuse_insert:
                    raise Refused(site.refuse_insert)
                site.count += 1
                self.name = self.get('name') or f'NEW-{site.count}'
                self.docstatus, self.modified = 0, '2026-12-14 09:00:00'
                site.docs[(self.doctype, self.name)] = dict(self)

            def stored(self, **values):
                self.update(values, modified='2026-12-14 09:30:00')
                site.docs[(self.doctype, self.name)] = dict(self)

            def submit(self):
                self.stored(docstatus=1, status=site.turn_status or self.status)

            def cancel(self):
                self.stored(docstatus=2)

            def discard(self):
                self.stored(docstatus=2, status='Cancelled')

            def save(self):
                self.stored()

            def reload(self):
                key = (self.doctype, self.name)
                self.clear()
                dict.update(self, site.docs[key])

        return Doc(values)


class Calls(unittest.TestCase):
    """leave_apply, leave_cancel, attendance_mark, attendance_correct, contact and contact_save as they run."""

    def setUp(self):
        self.site = site = Site()
        site.put(doctype='Employee', name='EMP-1', company='Co', status='Active', user_id='worker@x',
                 company_email='worker@x', cell_number='9000000001', leave_approver='boss@x', relation='Mother',
                 current_address='Street 1')
        site.put(doctype='Employee', name='EMP-HR', company='Co', status='Active', user_id='hr@x')
        site.put(doctype='Employee', name='EMP-HR2', company='Co', status='Active', user_id=None,
                 personal_email='hr@x')
        site.put(doctype='Employee', name='EMP-HR3', company='Co', status='Active', user_id=None, cell_number='+91 90000 00009')
        self.decided = []

        def stop(message, code='refused', exc=None):
            site.frappe.local.response['code'] = code
            raise (exc or Refused)(message)

        def same_human(user, employee):
            row = site.find('Employee', employee) or {}
            return (row.get('user_id') == user or user in (row.get('personal_email'), row.get('company_email'))
                    or (user == 'hr@x' and str(row.get('cell_number') or '').replace(' ', '')[-10:] == '9000000009'))

        presence = types.SimpleNamespace(
            guard=lambda action: self.decided.append(action),
            decides=lambda doctype, name, field=None, protective=False: self.decided.append((doctype, name, field, protective)),
            same_value=lambda sent, current, moment=False: sent is not None and str(sent) == str(current))
        modules = {
            'frappe': site.frappe,
            'erpnext_drive_integrations': types.ModuleType('erpnext_drive_integrations'),
            'erpnext_drive_integrations.custom_hr': types.SimpleNamespace(
                presence=presence, service=types.SimpleNamespace(stop=stop, lock_employee=lambda e: None),
                work_from_home=types.SimpleNamespace(same_human=same_human, approvers_on_record=lambda e: ['boss@x'])),
            'erpnext_drive_integrations.custom_hr.access': types.SimpleNamespace(
                is_hr=lambda user: user == 'hr@x', require_user=lambda: 'hr@x'),
        }
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('hr_writes_site', HR / 'hr_writes.py')
        self.w = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.w)

    def refused(self, fn, *args):
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused):
            fn(*args)
        return self.site.frappe.local.response.get('code')

    LEAVE = '{"leave_type": "Casual Leave", "from_date": "2026-12-20", "to_date": "2026-12-21"}'

    def test_leave_is_asked_for_the_other_employee_with_their_approver_and_logged(self):
        got = self.w.leave_apply('EMP-1', self.LEAVE, 'Asked at the office')
        doc = self.site.docs[('Leave Application', got['name'])]
        self.assertEqual((doc['employee'], doc['company'], doc['status'], doc['leave_approver']), ('EMP-1', 'Co', 'Open', 'boss@x'))
        self.assertEqual(self.decided[:2], [('Employee', 'EMP-1', None, True), 'approve'])
        self.assertIn('Asked at the office', self.site.logs[-1]['content'])

    def test_own_record_under_any_account_is_refused(self):
        for employee in ('EMP-HR', 'EMP-HR2', 'EMP-HR3'):
            self.assertEqual(self.refused(self.w.leave_apply, employee, self.LEAVE, 'Asked at the office'), 'own_record', employee)
            self.assertEqual(self.refused(self.w.attendance_mark, employee, '2026-12-14', 'Present', 'Came in'), 'own_record')
            self.assertTrue(self.w.contact(employee)['own'], employee)
        self.assertFalse(self.w.contact('EMP-1')['own'])

    def test_frappe_hrs_refusal_comes_with_its_code_and_sentence(self):
        self.site.refuse_insert = 'Overlapping leave'
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1', self.LEAVE, 'Asked at the office'), 'refused')

    def test_a_day_is_marked_and_a_second_one_refused(self):
        got = self.w.attendance_mark('EMP-1', '2026-12-14', 'Absent', 'Phoned in sick')
        self.assertEqual((got['status'], got['docstatus']), ('Absent', 1))
        self.assertIn('marked Absent', self.site.logs[-1]['subject'])
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Phoned in sick'), 'attendance_exists')
        self.assertEqual(self.site.frappe.local.response['attendance_record'], got['name'])

    def test_a_field_worker_is_refused(self):
        self.site.put(doctype='Field Worker Assignment', name='FWA-1', employee='EMP-1')
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'field_managed')

    def test_a_day_saved_with_another_status_is_refused(self):
        self.site.turn_status = 'On Leave'
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'status_changed')

    def test_payroll_done_is_refused_for_every_write_on_those_days(self):
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-12-01', end_date='2026-12-31')
        self.site.put(doctype='Attendance', name='ATT-9', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.site.put(doctype='Leave Application', name='LA-9', employee='EMP-1', from_date='2026-12-04', to_date='2026-12-05',
                      status='Approved', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'payroll_done')
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-9', 'Absent', '2026-12-10 10:00:00', 'Was away'), 'payroll_done')
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1', self.LEAVE, 'Asked at the office'), 'payroll_done')
        self.assertEqual(self.refused(self.w.leave_cancel, 'LA-9', '2026-12-10 10:00:00', 'Came to work'), 'payroll_done')
        # A slip of another month does not count.
        self.site.docs[('Salary Slip', 'SS-1')].update(start_date='2026-11-01', end_date='2026-11-30')
        self.assertEqual(self.w.attendance_mark('EMP-1', '2026-12-14', 'Present', 'Came in')['status'], 'Present')

    def test_a_correction_saved_with_another_status_is_refused(self):
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.site.turn_status = 'Half Day'
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Absent', '2026-12-10 10:00:00', 'Was away'), 'status_changed')

    def test_a_draft_slip_or_one_ending_the_day_before_does_not_block(self):
        self.site.put(doctype='Salary Slip', name='SS-2', employee='EMP-1', docstatus=0, start_date='2026-12-01', end_date='2026-12-31')
        self.site.put(doctype='Salary Slip', name='SS-3', employee='EMP-1', docstatus=1, start_date='2026-11-20', end_date='2026-12-19')
        self.assertTrue(self.w.leave_apply('EMP-1', self.LEAVE, 'Asked at the office')['name'])  # the leave starts 20 Dec
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1',
                                      '{"leave_type": "Casual Leave", "from_date": "2026-12-19", "to_date": "2026-12-19"}',
                                      'Asked at the office'), 'payroll_done')

    def test_a_day_is_corrected_by_cancel_and_amend_only_when_unchanged(self):
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Absent', '2026-12-09 10:00:00', 'Was away'), 'changed')
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Present', '2026-12-10 10:00:00', 'Was away'), 'nothing_to_do')
        got = self.w.attendance_correct('ATT-1', 'Absent', '2026-12-10 10:00:00', 'Was away')
        self.assertEqual((got['status'], got['amended_from']), ('Absent', 'ATT-1'))
        self.assertEqual(self.site.docs[('Attendance', 'ATT-1')]['docstatus'], 2)
        self.assertIn(('Attendance', 'ATT-1', None, False), self.decided)

    def test_a_leave_is_withdrawn_or_cancelled_and_a_repeat_is_already_done(self):
        self.site.put(doctype='Leave Application', name='LA-1', employee='EMP-1', from_date='2026-12-20', to_date='2026-12-21',
                      status='Open', docstatus=0)
        self.assertEqual(self.refused(self.w.leave_cancel, 'LA-1', 'old', 'Not needed'), 'changed')
        got = self.w.leave_cancel('LA-1', '2026-12-10 10:00:00', 'Not needed')
        self.assertEqual((got['status'], got['already']), ('Cancelled', False))
        self.assertTrue(self.w.leave_cancel('LA-1', 'any', 'Not needed')['already'])
        self.assertIn(('Leave Application', 'LA-1', None, False), self.decided)

    def test_contact_save_writes_only_the_safe_fields_that_changed(self):
        got = self.w.contact_save('EMP-1', '2026-12-10 10:00:00', '{"current_address": "Street 2", "relation": "Mother"}', 'Moved house')
        self.assertEqual(got['changed'], ['current_address'])
        self.assertEqual(self.site.docs[('Employee', 'EMP-1')]['current_address'], 'Street 2')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-10 10:00:00', '{"cell_number": "1"}', 'Moved house'), 'changed')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-14 09:30:00', '{"cell_number": "1"}', 'Moved house'), 'field_not_allowed')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-14 09:30:00', '{"relation": "Mother"}', 'Moved house'), 'nothing_to_do')


if __name__ == '__main__':
    unittest.main()
