"""Checkout timing and exclusion checks; no attendance fixtures or real worker writes."""
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
from erpnext_drive_integrations.custom_hr import checkout


class CheckoutTests(TestCase):
    def test_night_shift_crosses_midnight(self):
        self.assertEqual(checkout.due_time('2026-11-06 19:15:00'), datetime(2026,11,7,7,15))

    def run_job(self, state='Submitted', status='Present', hours=12, already_closed=False):
        check_in=datetime(2026,11,6,7,0)
        doc=SimpleNamespace(state=state, attendance_status=status, check_in_time=check_in,
                            check_out_time=check_in+timedelta(hours=12) if already_closed else None)
        with patch.object(checkout,'now_datetime',return_value=check_in+timedelta(hours=hours)), \
             patch.object(checkout.frappe,'get_all',return_value=[SimpleNamespace(name='test-entry',employee='EMP-1')]), \
             patch.object(checkout.frappe,'get_doc',return_value=doc), \
             patch.object(checkout.frappe.db,'sql'), \
             patch.object(checkout.frappe.db,'commit'), \
             patch.object(checkout.frappe.db,'set_value') as write:
            count=checkout.close_due_entries()
            return count,write.call_args

    def test_checkout_at_exact_boundary(self):
        count,call=self.run_job()
        self.assertEqual(count,1)
        self.assertEqual(call.args[2]['check_out_time'],datetime(2026,11,6,19))
        self.assertNotIn('state',call.args[2])
        self.assertNotIn('attendance',call.args[2])

    def test_late_scheduler_keeps_due_time(self):
        count,call=self.run_job(state='Approved',hours=15)
        self.assertEqual(count,1)
        self.assertEqual(call.args[2]['check_out_time'],datetime(2026,11,6,19))

    def test_never_checkout_early(self):
        self.assertEqual(self.run_job(hours=11)[0],0)

    def test_do_not_overwrite_existing_checkout(self):
        self.assertEqual(self.run_job(already_closed=True)[0],0)

    def test_exclude_absent_and_unsubmitted(self):
        for state,status in [('Draft','Present'),('Returned','Present'),('Submitted','Absent')]:
            self.assertEqual(self.run_job(state=state,status=status)[0],0)

    def test_employee_lock_before_entry_lock_and_commit_per_row(self):
        """P332 follow-up: the job locks as a batch does (Employee, then entry) and holds one employee at a time."""
        check_in=datetime(2026,11,6,7,0)
        rows=[SimpleNamespace(name='entry-a',employee='EMP-1'),SimpleNamespace(name='entry-b',employee='EMP-2'),
              SimpleNamespace(name='entry-c',employee='EMP-3'),SimpleNamespace(name='entry-d',employee='EMP-4')]
        steps=[]
        def doc_for(doctype,name):
            if name=='entry-b':raise RuntimeError('row fails')
            # entry-d was checked out by hand between the list and the lock: skipped, not written
            return SimpleNamespace(state='Submitted',attendance_status='Present',check_in_time=check_in,
                                   check_out_time=check_in if name=='entry-d' else None,auto_checkout_at=None)
        sql=lambda query,values:steps.append(('lock',query.split('`')[1],values if isinstance(values,str) else values[0]))
        with patch.object(checkout,'now_datetime',return_value=check_in+timedelta(hours=13)), \
             patch.object(checkout.frappe,'get_all',return_value=rows), \
             patch.object(checkout.frappe,'get_doc',side_effect=doc_for), \
             patch.object(checkout.frappe.db,'sql',side_effect=sql), \
             patch.object(checkout.frappe.db,'commit',side_effect=lambda:steps.append(('commit',))), \
             patch.object(checkout.frappe.db,'rollback',side_effect=lambda:steps.append(('rollback',))), \
             patch.object(checkout.frappe,'log_error') as log, \
             patch.object(checkout.frappe.db,'set_value',side_effect=lambda dt,name,values:steps.append(('write',name))):
            self.assertEqual(checkout.close_due_entries(),2)
        self.assertEqual(steps,[('commit',),
            ('lock','tabEmployee','EMP-1'),('lock','tabField Attendance Entry','entry-a'),('write','entry-a'),('commit',),
            ('lock','tabEmployee','EMP-2'),('lock','tabField Attendance Entry','entry-b'),('rollback',),
            ('lock','tabEmployee','EMP-3'),('lock','tabField Attendance Entry','entry-c'),('write','entry-c'),('commit',),
            ('lock','tabEmployee','EMP-4'),('lock','tabField Attendance Entry','entry-d'),('commit',)])
        self.assertEqual(log.call_args.kwargs['reference_name'],'entry-b')
        self.assertNotIn('EMP',log.call_args.kwargs['title'])
