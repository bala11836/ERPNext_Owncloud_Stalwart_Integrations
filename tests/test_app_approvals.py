"""Other approvals in the phone app (P118), on a small fake site: the real `notifications.approvals`, `api` and
`rules` modules, a fake frappe and a fake ERPNext workflow.

These checks fail if a person could approve their own document, take an action the workflow does not give them,
decide on a document that changed or was decided since they opened it, see a document they may not read, get an
amount from anywhere but the document as it is now, or have one request ID carried out twice; and if "what waits for
me" lost its Desk link (point 4.1 of the app's list).
"""
import datetime
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HERE = ROOT / 'erpnext_drive_integrations/notifications'
RECORD = 'Notification Record'


class Row(dict):
    __getattr__ = dict.get


class Refused(Exception):
    pass


fake = types.ModuleType('frappe')
fake.ValidationError = type('ValidationError', (Exception,), {})
fake.TimestampMismatchError = type('TimestampMismatchError', (fake.ValidationError,), {})
fake.PermissionError = type('PermissionError', (Exception,), {})
fake.DoesNotExistError = type('DoesNotExistError', (fake.ValidationError,), {})
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.UniqueValidationError = type('UniqueValidationError', (fake.ValidationError,), {})
fake.session = types.SimpleNamespace(user='pm@x')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.clear_messages = lambda: None


def throw(message, error=None):
    raise (error or fake.ValidationError)(message)


fake.throw = throw
sys.modules['frappe'] = fake
workflow_module = types.ModuleType('frappe.model.workflow')
password_module = types.ModuleType('frappe.utils.password')
password_module.get_encryption_key = lambda: 'the-test-site-secret'
utils_module = types.ModuleType('frappe.utils')
utils_module.get_fullname = lambda user: {'buyer@x': 'Asha Buyer', 'pm@x': 'Pat Manager', 'cfo@x': 'Chris Finance'}.get(
    user, user)
fake.utils = utils_module
sys.modules['frappe.utils'], sys.modules['frappe.utils.password'] = utils_module, password_module
sys.modules['frappe.model'], sys.modules['frappe.model.workflow'] = types.ModuleType('frappe.model'), workflow_module

from erpnext_drive_integrations.notifications import api, approvals, rules  # noqa: E402

T0 = datetime.datetime(2026, 12, 1, 9, 0, 0, 120000)
T1 = datetime.datetime(2026, 12, 1, 9, 30, 0, 450000)


class Meta:
    def __init__(self, fields):
        self.fields = fields

    def has_field(self, name):
        return name in self.fields


class Doc(Row):
    """A document as Frappe gives it, with the few methods the module uses."""

    @property
    def meta(self):
        return Meta(set(self) - {'doctype', 'name', 'owner', 'modified', 'modified_by'})

    def precision(self, field):
        return 2

    def get_title(self):
        return self.get('title')

    def as_dict(self):
        return dict(self)


class Site:
    """Documents, who may read them, the workflow's transitions per person, and the waiting records."""

    def __init__(self):
        self.docs = {('Purchase Order', 'PO-1'): Doc(
            doctype='Purchase Order', name='PO-1', owner='buyer@x', modified=T0, modified_by='buyer@x',
            workflow_state='Pending', grand_total=12500.5, currency='INR', company='C1', title='Cement, 200 bags'),
            ('Leave Application', 'HR-LAP-1'): Doc(
                doctype='Leave Application', name='HR-LAP-1', owner='hr@x', modified=T0, modified_by='hr@x',
                workflow_state='Open', employee='EMP-PM', title='Leave, 2 days')}
        self.workflows = {'Purchase Order': 'PO Approval', 'Leave Application': 'Leave Approval'}
        self.readable = {('pm@x', 'PO-1'), ('cfo@x', 'PO-1'), ('pm@x', 'HR-LAP-1')}
        self.transitions = {('pm@x', 'PO-1'): ['Approve', 'Reject'], ('cfo@x', 'PO-1'): ['Approve', 'Reject'],
                            ('pm@x', 'HR-LAP-1'): ['Approve']}
        self.records = [Row(user='pm@x', kind='decide', reference_doctype='Purchase Order', reference_name='PO-1',
                            open_key='k1', waiting_since=T0),
                        Row(user='cfo@x', kind='decide', reference_doctype='Purchase Order', reference_name='PO-1',
                            open_key='k2', waiting_since=T0),
                        Row(user='pm@x', kind='decide', reference_doctype='Field Attendance Entry',
                            reference_name='FAE-1', open_key='k3', waiting_since=T0),
                        Row(user='pm@x', kind='decide', reference_doctype='Leave Application',
                            reference_name='HR-LAP-1', open_key='k4', waiting_since=T1)]
        self.applied, self.locked = [], []
        fake.session.user, fake.local.response = 'pm@x', {}
        fake.db = types.SimpleNamespace(exists=self.exists, get_value=self.get_value)
        fake.get_doc, fake.get_all = self.get_doc, self.get_all
        fake.has_permission = lambda doctype, ptype, name, user: (user, name) in self.readable
        fake.get_cached_value = self.cached
        workflow_module.get_workflow_name = lambda doctype: self.workflows.get(doctype)
        workflow_module.get_transitions = self.get_transitions
        workflow_module.apply_workflow = self.apply_workflow

    def cached(self, doctype, name, field):
        if doctype == 'Workflow':
            return 'workflow_state'
        if doctype == 'Company':
            return 'INR'
        raise AssertionError((doctype, name, field))

    def exists(self, doctype, name):
        return (doctype, name) in self.docs

    def get_value(self, doctype, name, fields, as_dict=False):
        if doctype == 'Employee':
            return {'EMP-PM': 'pm@x'}.get(name)
        doc = self.docs[(doctype, name)]
        return Row({f: doc.get(f) for f in fields}) if as_dict else doc.get(fields)

    def get_doc(self, doctype, name, for_update=False):
        if for_update:
            self.locked.append(name)
        return Doc(self.docs[(doctype, name)])

    def get_all(self, doctype, filters=None, fields=None, order_by=None):
        assert doctype == RECORD, doctype
        rows = [r for r in self.records if all(
            (r.get(k) is not None) if v == ['is', 'set'] else r.get(k) == v for k, v in filters.items())]
        return sorted(rows, key=lambda r: r.waiting_since)

    def get_transitions(self, doc):
        return [{'action': a, 'next_state': a + 'd'} for a in self.transitions.get((fake.session.user, doc.name), [])]

    def apply_workflow(self, doc, action):
        stored = self.docs[(doc['doctype'], doc['name'])]
        stored.update(workflow_state='Approved' if action == 'Approve' else 'Rejected', modified=T1,
                      modified_by=fake.session.user)
        self.applied.append((fake.session.user, doc['name'], action))
        return Doc(stored)


def code():
    return fake.local.response.get('code')


class WhatTheScreenShows(unittest.TestCase):
    def test_one_approval_with_the_amount_from_the_document_and_the_actions_this_person_may_take(self):
        Site()
        self.assertEqual(api.approval('Purchase Order', 'PO-1'), {
            'doctype': 'Purchase Order', 'name': 'PO-1', 'about': 'purchase', 'title': 'Cement, 200 bags',
            'state': 'Pending', 'version': '2026-12-01 09:00:00.120000',
            'sent_by': {'user': 'buyer@x', 'name': 'Asha Buyer'}, 'since': '2026-12-01 09:00:00.120000',
            'amount': '12500.50', 'currency': 'INR', 'actions': ['Approve', 'Reject'], 'own': False,
            'path': '/desk/purchase-order/PO-1', 'others': [{'user': 'cfo@x', 'name': 'Chris Finance'}]})

    def test_the_list_leaves_out_attendance_and_what_the_person_may_no_longer_read(self):
        site = Site()
        site.readable.discard(('pm@x', 'HR-LAP-1'))
        answer = api.approvals()
        self.assertEqual([(i['doctype'], i['name']) for i in answer['items']], [('Purchase Order', 'PO-1')])
        self.assertFalse(answer['more'])
        self.assertEqual(answer['items'][0]['mark'], rules.mark('the-test-site-secret', 'pm@x', 'Purchase Order',
                                                                 'PO-1'), 'the same mark as the phone alert')

    def test_on_ones_own_document_no_action_and_nobody_else_is_named(self):
        Site()
        view = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((view['own'], view['actions'], view['others']), (True, [], []),
                         "the employee's own leave, whatever the workflow allows")
        self.assertIsNone(view['amount'], 'leave has no amount')

    def test_a_document_the_person_may_not_read_is_refused(self):
        Site()
        fake.session.user = 'stranger@x'
        with self.assertRaises(fake.PermissionError):
            api.approval('Purchase Order', 'PO-1')
        self.assertEqual(code(), 'not_allowed')

    def test_attendance_and_documents_without_a_workflow_have_their_own_answer(self):
        Site()
        with self.assertRaises(fake.ValidationError):
            api.approval('Field Attendance Entry', 'FAE-1')
        self.assertEqual(code(), 'own_screen')
        with self.assertRaises(fake.ValidationError):
            api.approval('Sales Order', 'SO-1')
        self.assertEqual(code(), 'no_workflow')

    def test_a_guest_is_turned_away(self):
        Site()
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.approvals()


class Deciding(unittest.TestCase):
    def test_a_decision_on_what_the_person_saw_is_carried_out_under_a_lock(self):
        site = Site()
        answer = api.approval_decide('Purchase Order', 'PO-1', 'Approve', version='2026-12-01 09:00:00.120000',
                                     state='Pending')
        self.assertEqual(answer, {'code': 'done', 'doctype': 'Purchase Order', 'name': 'PO-1', 'action': 'Approve',
                                  'state': 'Approved', 'version': '2026-12-01 09:30:00.450000'})
        self.assertEqual(site.applied, [('pm@x', 'PO-1', 'Approve')])
        self.assertEqual(site.locked, ['PO-1'], 'a second approver waits for the first')

    def test_someone_else_decided_first(self):
        site = Site()
        fake.session.user = 'cfo@x'
        api.approval_decide('Purchase Order', 'PO-1', 'Approve', version='2026-12-01 09:00:00.120000',
                            state='Pending')
        fake.session.user, fake.local.response = 'pm@x', {}
        with self.assertRaises(fake.TimestampMismatchError):
            api.approval_decide('Purchase Order', 'PO-1', 'Reject', version='2026-12-01 09:00:00.120000',
                                state='Pending')
        self.assertEqual(code(), 'decided')
        self.assertEqual(fake.local.response['now'], {
            'state': 'Approved', 'version': '2026-12-01 09:30:00.450000',
            'decided_by': {'user': 'cfo@x', 'name': 'Chris Finance'}, 'decided_at': '2026-12-01 09:30:00.450000'})
        self.assertEqual(site.applied, [('cfo@x', 'PO-1', 'Approve')], 'the late decision did nothing')

    def test_a_document_changed_since_it_was_opened_is_not_decided(self):
        site = Site()
        site.docs[('Purchase Order', 'PO-1')].update(modified=T1, grand_total=99999)
        with self.assertRaises(fake.TimestampMismatchError):
            api.approval_decide('Purchase Order', 'PO-1', 'Approve', version='2026-12-01 09:00:00.120000',
                                state='Pending')
        self.assertEqual(code(), 'changed')
        self.assertEqual(site.applied, [])

    def test_nobody_approves_their_own_document(self):
        site = Site()
        with self.assertRaises(fake.PermissionError):
            api.approval_decide('Leave Application', 'HR-LAP-1', 'Approve')
        self.assertEqual(code(), 'own_document')
        self.assertEqual(site.applied, [], 'even when the workflow would let them')

    def test_an_action_the_workflow_does_not_give_this_person_is_refused(self):
        site = Site()
        with self.assertRaises(fake.PermissionError):
            api.approval_decide('Purchase Order', 'PO-1', 'Cancel')
        self.assertEqual(code(), 'not_allowed')
        with self.assertRaises(fake.ValidationError):
            api.approval_decide('Purchase Order', 'PO-1', '  ')
        self.assertEqual(code(), 'action_missing')
        self.assertEqual(site.applied, [])

    def test_erpnext_refusing_comes_back_with_its_sentence(self):
        site = Site()

        def refuse(doc, action):
            raise fake.ValidationError('Budget exceeded for this cost centre.')
        workflow_module.apply_workflow = refuse
        with self.assertRaises(fake.ValidationError) as caught:
            api.approval_decide('Purchase Order', 'PO-1', 'Approve')
        self.assertEqual((str(caught.exception), code()), ('Budget exceeded for this cost centre.', 'refused'))
        self.assertEqual(site.applied, [])

    def test_a_save_that_lost_the_race_inside_erpnext_is_changed(self):
        Site()

        def late(doc, action):
            raise fake.TimestampMismatchError('Document has been modified after you have opened it')
        workflow_module.apply_workflow = late
        with self.assertRaises(fake.TimestampMismatchError):
            api.approval_decide('Purchase Order', 'PO-1', 'Approve')
        self.assertEqual(code(), 'changed')

    def test_the_decision_goes_through_the_request_log_once(self):
        source = (HERE / 'api.py').read_text(encoding='utf-8')
        self.assertRegex(source, r"@frappe\.whitelist\(methods=\['POST'\]\)\s*def approval_decide\(")
        self.assertIn("request_log.once('approval_decide', request_id,", source)
        for name in ('approvals', 'approval'):
            self.assertRegex(source, r"@frappe\.whitelist\(methods=\['GET'\]\)\s*def %s\(" % name)


class Rules(unittest.TestCase):
    def test_amounts_are_decimal_text(self):
        self.assertEqual(rules.amount_text(12500.5, 2), '12500.50')
        self.assertEqual(rules.amount_text('0.005', 2), '0.01')
        self.assertEqual(rules.amount_text(7, 0), '7')
        self.assertIsNone(rules.amount_text(None))
        self.assertEqual(rules.amount_field('Payment Entry'), ('paid_amount', 'paid_from_account_currency'))
        self.assertEqual(rules.amount_field('Stock Entry'), (None, None))

    def test_stale(self):
        self.assertIsNone(rules.stale(None, None, 'v2', 'Approved'), 'an older app decides as ERPNext does')
        self.assertIsNone(rules.stale('v1', 'Pending', 'v1', 'Pending'))
        self.assertEqual(rules.stale('v1', 'Pending', 'v2', 'Approved'), 'decided')
        self.assertEqual(rules.stale('v1', 'Pending', 'v2', 'Pending'), 'changed')
        self.assertEqual(rules.stale('v1', None, 'v2', 'Approved'), 'changed')

    def test_own_document(self):
        self.assertTrue(rules.own_document('a@x', 'a@x'))
        self.assertTrue(rules.own_document('a@x', 'hr@x', 'a@x'))
        self.assertFalse(rules.own_document('a@x', 'hr@x', None))
        self.assertFalse(rules.own_document('', '', None))

    def test_the_desk_link(self):
        self.assertEqual(rules.desk_path('Purchase Order', 'PO/2026/1'), '/desk/purchase-order/PO%2F2026%2F1')



class AttendanceReview(unittest.TestCase):
    """Point 4.3 of the app's list, confirmed for attendance: each entry's revision is checked, a request ID decides
    once, `review_many` answers per entry, and one's own entry is refused."""
    SERVICE = (ROOT / 'erpnext_drive_integrations/custom_hr/service.py').read_text(encoding='utf-8')
    API = (ROOT / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')

    @staticmethod
    def body(source, name):
        return source.split('def %s(' % name, 1)[1].split('\ndef ', 1)[0]

    def test_ones_own_entry_or_submission_is_refused(self):
        from erpnext_drive_integrations.custom_hr import domain
        for actor, captured_by, employee_user in (('pm@x', 'pm@x', 'w@x'), ('pm@x', 'sup@x', 'pm@x')):
            with self.assertRaises(domain.RuleError) as caught:
                domain.validate_reviewer(actor, captured_by, employee_user, True)
            self.assertEqual(caught.exception.code, 'own_record')
        domain.validate_reviewer('pm@x', 'sup@x', 'w@x', True)

    def test_the_review_checks_the_reviewer_and_the_revision_on_the_locked_entry(self):
        review = self.body(self.SERVICE, 'review_entry')
        for step in ('lock_entry_for_submission(name)', 'domain.validate_reviewer', 'check_revision(doc, revision)'):
            self.assertIn(step, review)
        self.assertLess(review.index('lock_entry_for_submission'), review.index('domain.validate_reviewer'))
        self.assertLess(review.index('domain.validate_reviewer'), review.index('check_revision(doc, revision)'))
        self.assertIn('review_entry(name,decision,remarks,revision)', self.body(self.SERVICE, 'review_many'),
                      'review_many decides each entry by the same rules and answers per entry')
        for call in ('review', 'review_many'):
            self.assertIn("request_log.once('%s', request_id," % call, self.body(self.API, call))

if __name__ == '__main__':
    unittest.main()
