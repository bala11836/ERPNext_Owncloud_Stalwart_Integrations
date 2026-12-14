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


class Calls(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
