"""The automatic check-out job locks as a batch review does (P332 follow-up, 22 December 2026): each due entry's
Employee row first, then the entry, one entry per transaction, so the job never holds two employees' locks and cannot
deadlock with `review_many`. A failing row is rolled back alone and the job goes on; an entry changed between the list
and the lock is re-checked after both locks and skipped. Real `custom_hr.checkout`, a fake frappe."""
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
fake = types.ModuleType('frappe')
fake.db = SimpleNamespace()
utils = types.ModuleType('frappe.utils')
utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
utils.now_datetime = datetime.now
fake.utils = utils
sys.modules['frappe'] = fake
sys.modules['frappe.utils'] = utils
from erpnext_drive_integrations.custom_hr import checkout  # noqa: E402

CHECK_IN = datetime(2026, 11, 6, 7, 0)


class LockOrder(unittest.TestCase):
    def test_employee_lock_before_entry_lock_one_entry_per_transaction(self):
        steps, logged = [], []
        rows = [SimpleNamespace(name=f'entry-{c}', employee=f'EMP-{n}') for n, c in enumerate('abcd', 1)]

        def doc_for(doctype, name):
            if name == 'entry-b':
                raise RuntimeError('row fails')
            # entry-d was checked out by hand between the list and the lock: skipped, not written
            return SimpleNamespace(state='Submitted', attendance_status='Present', check_in_time=CHECK_IN,
                                   check_out_time=CHECK_IN if name == 'entry-d' else None,
                                   auto_checkout_at=CHECK_IN + timedelta(hours=12))

        fake.get_all = lambda *a, **k: rows
        fake.get_doc = doc_for
        fake.log_error = lambda **k: logged.append(k)
        fake.db.sql = lambda query, values: steps.append(
            ('lock', query.split('`')[1], values if isinstance(values, str) else values[0]))
        fake.db.commit = lambda: steps.append(('commit',))
        fake.db.rollback = lambda: steps.append(('rollback',))
        fake.db.set_value = lambda doctype, name, values: steps.append(('write', name, values['check_out_time']))
        checkout.now_datetime = lambda: CHECK_IN + timedelta(hours=13)
        self.assertEqual(checkout.close_due_entries(), 2)
        due = CHECK_IN + timedelta(hours=12)
        self.assertEqual(steps, [
            ('commit',),
            ('lock', 'tabEmployee', 'EMP-1'), ('lock', 'tabField Attendance Entry', 'entry-a'),
            ('write', 'entry-a', due), ('commit',),
            ('lock', 'tabEmployee', 'EMP-2'), ('lock', 'tabField Attendance Entry', 'entry-b'), ('rollback',),
            ('lock', 'tabEmployee', 'EMP-3'), ('lock', 'tabField Attendance Entry', 'entry-c'),
            ('write', 'entry-c', due), ('commit',),
            ('lock', 'tabEmployee', 'EMP-4'), ('lock', 'tabField Attendance Entry', 'entry-d'), ('commit',),
        ])
        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]['reference_name'], 'entry-b')
        self.assertNotIn('EMP', logged[0]['title'])


if __name__ == '__main__':
    unittest.main()
