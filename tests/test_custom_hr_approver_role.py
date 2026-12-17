"""The approver's role (P291; custom_hr/approver_role.py) over a small fake Frappe.

Who holds the role Request Approver and for whom (the approvers on record without an HR role, enabled, never
Administrator or Guest; their people and their own records as User Permission rows for the two doctypes only), that a
second sync changes nothing, that the role and the rows go when someone stops being an approver, that rows anyone else
made are never touched, that each grant and removal is logged with the user ID only, the hooks and the rights given,
and that an approved Attendance Request's attendance is cancelled for a role holder only. The decisions themselves
(`may_decide` on the phone and the Desk) are tested in tests/test_custom_hr_hr_requests.py (P291 tests there).
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
COMP, ATT = 'Compensatory Leave Request', 'Attendance Request'


def _match(row, filters):
    for key, want in (filters or {}).items():
        if isinstance(want, list):
            assert want[0] == 'in', want
            if row.get(key) not in want[1]:
                return False
        elif (row.get(key) or 0 if want == 0 else row.get(key)) != want:  # a Check column: 0 when never set
            return False
    return True


class Site:
    def __init__(self):
        self.rows = {'Employee': [], 'User': [], 'Has Role': [], 'User Permission': [], 'Activity Log': [],
                     'Attendance': []}
        self.approvers = {}  # (doctype, employee): [user]
        self.cancelled, self.enqueued, self.count = [], [], 0
        self.may_cancel_attendance = False
        f = types.ModuleType('frappe')
        f.flags = types.SimpleNamespace()
        f.flags.get = lambda key: getattr(f.flags, key, None)
        f.db = types.SimpleNamespace(exists=lambda *a, **k: True, delete=self.delete)
        f.get_all = lambda doctype, filters=None, fields=None, pluck=None: [
            row.get(pluck) if pluck else {k: row.get(k) for k in fields}
            for row in self.rows[doctype] if _match(row, filters)]
        f.get_doc = self.get_doc
        f.delete_doc = lambda doctype, name, ignore_permissions=False: self.delete(doctype, {'name': name})
        f.clear_cache = lambda user=None: None
        f.enqueue = lambda *a, **k: self.enqueued.append((a, k))
        f.has_permission = lambda doctype, ptype, doc=None, user=None: self.may_cancel_attendance
        self.frappe = f

    def delete(self, doctype, filters):
        self.rows[doctype] = [row for row in self.rows[doctype] if not _match(row, filters)]

    def get_doc(self, values, name=None):
        site = self
        if isinstance(values, str):
            row = next(r for r in self.rows[values] if r['name'] == name)

            class Stored:
                flags = types.SimpleNamespace(ignore_permissions=False)

                def cancel(self):
                    assert self.flags.ignore_permissions
                    site.cancelled.append(name)
            return Stored()

        class Doc(dict):
            def db_insert(self):
                site.rows[self['doctype']].append(dict(self))

            def insert(self, ignore_permissions=False):
                site.count += 1
                site.rows[self['doctype']].append(dict(self, name=f'UP-{site.count}'))
        return Doc(values)

    def user(self, name, enabled=1, roles=()):
        self.rows['User'].append({'name': name, 'enabled': enabled})
        for role in roles:
            self.rows['Has Role'].append({'parenttype': 'User', 'parent': name, 'role': role})

    def held(self):
        return sorted(r['parent'] for r in self.rows['Has Role'] if r['role'] == 'Request Approver')

    def granted(self, marked=True):
        return sorted((r['user'], r['applicable_for'], r['for_value']) for r in self.rows['User Permission']
                      if bool(r.get('custom_hr_approver_sync')) == marked)


class ApproverRole(unittest.TestCase):
    def setUp(self):
        self.site = site = Site()
        hr_requests = types.SimpleNamespace(
            COMP_OFF=COMP, ATTENDANCE_REQUEST=ATT,
            approvers=lambda doctype, employee: list(site.approvers.get((doctype, employee), [])))
        package = types.ModuleType('erpnext_drive_integrations.custom_hr')
        package.hr_requests = hr_requests
        patch = mock.patch.dict(sys.modules, {
            'frappe': site.frappe, 'erpnext_drive_integrations': types.ModuleType('erpnext_drive_integrations'),
            'erpnext_drive_integrations.custom_hr': package,
            'erpnext_drive_integrations.custom_hr.hr_requests': hr_requests})
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('approver_role_site', HR / 'approver_role.py')
        self.a = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.a)
        for name, user in (('EMP-1', 'worker@x'), ('EMP-2', 'worker2@x'), ('EMP-3', None), ('EMP-PM', 'pm@x')):
            site.rows['Employee'].append({'name': name, 'user_id': user})
        site.user('pm@x', roles=['Employee'])
        site.user('lead@x')
        site.user('hr@x', roles=['HR User'])
        site.user('gone@x', enabled=0)
        site.user('Administrator')
        site.approvers = {(COMP, 'EMP-1'): ['pm@x', 'hr@x'], (ATT, 'EMP-2'): ['lead@x', 'gone@x', 'Administrator'],
                          (COMP, 'EMP-PM'): ['lead@x']}

    def test_an_approver_on_record_without_hr_gets_the_role_for_their_people_and_own_records_only(self):
        self.a.sync()
        self.assertEqual(self.site.held(), ['lead@x', 'pm@x'])  # never HR, a disabled user or Administrator
        self.assertEqual(self.site.granted(), [
            ('lead@x', ATT, 'EMP-2'), ('lead@x', COMP, 'EMP-PM'),
            ('pm@x', ATT, 'EMP-PM'), ('pm@x', COMP, 'EMP-1'), ('pm@x', COMP, 'EMP-PM')])
        for row in self.site.rows['User Permission']:
            self.assertEqual((row['allow'], row['apply_to_all_doctypes']), ('Employee', 0))
        logs = [row['subject'] for row in self.site.rows['Activity Log']]
        self.assertEqual(logs, ['approver role given: lead@x', 'approver role given: pm@x'])

    def test_a_second_sync_changes_nothing(self):
        self.a.sync()
        before = (self.site.held(), self.site.granted(), len(self.site.rows['Activity Log']), self.site.count)
        self.a.sync()
        self.assertEqual((self.site.held(), self.site.granted(), len(self.site.rows['Activity Log']), self.site.count),
                         before)

    def test_no_longer_an_approver_loses_the_role_and_the_rows_others_rows_stay(self):
        self.site.rows['User Permission'].append({'name': 'UP-ADMIN', 'user': 'pm@x', 'allow': 'Employee',
                                                  'for_value': 'EMP-3', 'applicable_for': COMP})
        self.a.sync()
        self.site.approvers[(COMP, 'EMP-1')] = ['lead@x']
        self.a.sync()
        self.assertEqual(self.site.held(), ['lead@x'])
        self.assertNotIn('pm@x', [user for user, _, _ in self.site.granted()])
        self.assertEqual(self.site.granted(marked=False), [('pm@x', COMP, 'EMP-3')])  # made by someone else: kept
        self.assertEqual(self.site.rows['Activity Log'][-1]['subject'], 'approver role taken away: pm@x')

    def test_the_same_row_made_by_someone_else_is_not_made_again(self):
        self.site.rows['User Permission'].append({'name': 'UP-HR', 'user': 'pm@x', 'allow': 'Employee',
                                                  'for_value': 'EMP-1', 'applicable_for': COMP})
        self.a.sync()
        self.assertNotIn(('pm@x', COMP, 'EMP-1'), self.site.granted())
        self.assertIn(('pm@x', COMP, 'EMP-1'), self.site.granted(marked=False))

    def test_given_an_hr_role_the_approver_role_goes(self):
        self.a.sync()
        self.site.rows['Has Role'].append({'parenttype': 'User', 'parent': 'pm@x', 'role': 'HR Manager'})
        self.a.sync()
        self.assertEqual(self.site.held(), ['lead@x'])

    def test_a_change_queues_one_background_sync_never_while_syncing_or_migrating(self):
        self.a.changed(None)
        (job,), kwargs = self.site.enqueued[0]
        self.assertEqual(job, self.a.JOB)
        self.assertTrue(kwargs['deduplicate'] and kwargs['enqueue_after_commit'] and kwargs['job_id'])
        self.site.frappe.flags.in_migrate = True
        self.a.changed(None)
        self.site.frappe.flags.in_migrate = None
        setattr(self.site.frappe.flags, self.a.SYNCING, True)
        self.a.changed(None)
        self.assertEqual(len(self.site.enqueued), 1)

    def test_an_approved_attendance_requests_attendance_is_cancelled_for_a_role_holder_only(self):
        self.site.rows['Attendance'] = [
            {'name': 'ATT-1', 'employee': 'EMP-2', 'attendance_request': 'AR-1', 'docstatus': 1},
            {'name': 'ATT-2', 'employee': 'EMP-2', 'attendance_request': 'AR-2', 'docstatus': 1},
            {'name': 'ATT-3', 'employee': 'EMP-2', 'attendance_request': 'AR-1', 'docstatus': 2}]
        doc = types.SimpleNamespace(doctype=ATT, name='AR-1', get=lambda key: {'employee': 'EMP-2'}.get(key))
        self.a.cancel_own_attendance(doc)
        self.assertEqual(self.site.cancelled, ['ATT-1'])
        self.site.may_cancel_attendance = True  # HR: Frappe HR's own on_cancel does it
        self.a.cancel_own_attendance(doc)
        self.assertEqual(self.site.cancelled, ['ATT-1'])


class Shape(unittest.TestCase):
    def test_the_rights_and_the_hooks(self):
        source = (HR / 'approver_role.py').read_text(encoding='utf-8')
        self.assertIn("RIGHTS = ('read', 'write', 'submit', 'cancel')", source)
        for right in ('create', 'delete', 'amend', 'export', 'share'):
            self.assertNotIn(f"'{right}'", source.split('RIGHTS = ')[1].split('\n')[0])
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        changed = '"erpnext_drive_integrations.custom_hr.approver_role.changed"'
        self.assertIn('"Department": {"on_update": ' + changed + ', "on_trash": ' + changed + '}', hooks)
        for doctype in ('"Employee": {', '"User": {'):
            line = next(line for line in hooks.splitlines() if line.strip().startswith(doctype))
            self.assertEqual(line.count(changed), 2, doctype)
        self.assertIn('"Attendance Request": {"before_cancel": ["erpnext_drive_integrations.custom_hr.hr_requests.'
                      'decider_only_cancels", "erpnext_drive_integrations.custom_hr.approver_role.cancel_own_attendance"]',
                      hooks)
        self.assertIn('approver_role.install()', (HR / 'setup.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
