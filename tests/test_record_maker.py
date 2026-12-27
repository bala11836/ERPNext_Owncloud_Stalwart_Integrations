"""Who made a record, and when, is never written again (custom_hr/record_maker.py): a save that sends both, one test for each kind of rule that
rests on them. Run: python -m unittest test_record_maker  (no Frappe needed). `Sent.save` has the order of Frappe v16.63.1's `Document._save`."""
import datetime
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from owner_site import A, OWNER, PERSON, Bag, OwnerSite, Row, fake, gates  # noqa: E402
from erpnext_drive_integrations import hooks  # noqa: E402
from erpnext_drive_integrations.custom_hr import hr_requests, hr_writes, personal_people, personal_told, presence, record_maker, work_from_home  # noqa: E402
from erpnext_drive_integrations.notifications import approvals  # noqa: E402
for name, stand_in in (('add_days', None), ('escape_html', str)):   # respond.py reads them when it is imported
    if not hasattr(gates.utils, name):
        setattr(gates.utils, name, stand_in)
from erpnext_drive_integrations.onboarding import respond  # noqa: E402

HR, LONG_AGO = 'hr@x', datetime.datetime(2020, 1, 1)
OURS = 'erpnext_drive_integrations.custom_hr.record_maker.'


class Sent:
    """A record as a client sent it. Its rows are in `rows`."""

    def __init__(self, world, doctype, name, **sent):
        self.world, self.doctype, self.name, self.flags, self.before = world, doctype, name, Bag(), None
        self.data = dict(world.rows(doctype).get(name) or {}, doctype=doctype, name=name, modified='now', **sent)

    def get(self, field, default=None):
        return self.data.get(field, default)

    def set(self, field, value):
        self.data[field] = value

    def __getattr__(self, field):
        try:
            return self.__dict__['data'][field]
        except KeyError:
            raise AttributeError(field) from None

    def is_new(self):
        return self.name not in self.world.rows(self.doctype)

    def get_doc_before_save(self):
        return self.before

    def get_all_children(self):
        return self.data.get('rows') or []

    def allowed(self, ptype, if_owner=False):
        """`get_doc_permissions`: the hooks of "*" first, then those of the record type, then who made it."""
        asked = hooks.has_permission
        for path in reversed([*([asked[self.doctype]] if isinstance(asked.get(self.doctype), str) else asked.get(self.doctype, [])), *asked['*']]):
            module, name = path.rsplit('.', 1)
            if not getattr(__import__(module, fromlist=[name]), name)(self, ptype=ptype, user=fake.session.user):
                return False
        return not if_owner or self.get('owner') == fake.session.user

    def save(self, action='before_validate', asks=True):
        if asks and not self.allowed('write'):
            raise fake.PermissionError('write')
        stored = self.world.rows(self.doctype).get(self.name)
        self.before = stored and Sent(self.world, self.doctype, self.name)
        for handler in hooks.doc_events['*'][action]:
            if handler.startswith(OURS):
                getattr(record_maker, handler.rsplit('.', 1)[1])(self, action)
        self.world.write(self.doctype, self.name, {k: v for k, v in self.data.items() if k not in ('doctype', 'name')})
        self.world.commit()
        return self


class Maker(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()
        self.metas = {}
        for patch in (mock.patch.object(fake, 'get_meta', lambda doctype: self.metas.get(doctype, {}), create=True),
                      mock.patch.object(personal_people, '_below', lambda user, own: set())):
            patch.start()
            self.addCleanup(patch.stop)

    def made(self, doctype, name='R-1', by=PERSON, **values):
        self.world.committed.setdefault(doctype, {})[name] = {'owner': by, 'creation': gates.NOW[0], **values}
        self.world.rollback()

    def sends(self, doctype, name='R-1', by=PERSON, **values):
        self.act(by)
        return Sent(self.world, doctype, name, **{'owner': 'other@x', 'creation': LONG_AGO, **values})

    def stored(self, doctype, name='R-1'):
        self.world.rollback()
        return self.world.rows(doctype)[name]

    def test_every_way_of_saving_keeps_both_with_and_without_asking_for_rights(self):
        for action in ('before_validate', 'before_cancel', 'before_update_after_submit'):
            for asks in (True, False):
                with self.subTest(action, asks=asks):
                    self.made('Purchase Order')
                    self.sends('Purchase Order', note='x').save(action, asks)
                    row = self.stored('Purchase Order')
                    self.assertEqual((row['owner'], row['creation'], row['note']), (PERSON, gates.NOW[0], 'x'))
        self.assertTrue(all(any(h.startswith(OURS) for h in hooks.doc_events['*'][each]) for each in ('before_validate', 'before_cancel', 'before_update_after_submit')))

    def test_only_work_on_the_server_writes_them(self):
        self.made('Purchase Order')
        record = self.sends('Purchase Order')
        with self.on_server():
            record.save()
        self.assertEqual(self.stored('Purchase Order')['owner'], 'other@x')
        self.made('Purchase Order')
        record = self.sends('Purchase Order')
        with self.on_server(), mock.patch.object(fake.local, 'job', object(), create=True):   # a data import works in a job
            record.save()
        self.assertEqual(self.stored('Purchase Order')['owner'], PERSON)

    def test_a_different_person_approves(self):
        """onboarding/respond.py: vendors and their amendments."""
        self.made('Vendor Onboarding')
        record = self.sends('Vendor Onboarding').save()
        with mock.patch.object(respond, 'get_rule', lambda doctype: None), mock.patch.object(respond.frappe, 'throw', side_effect=fake.PermissionError, create=True), \
                mock.patch.object(respond, '_', str):
            self.assertRaises(fake.PermissionError, respond.check_different_approver, 'Vendor Onboarding', record)

    def test_who_made_it_decides_no_workflow_and_no_leave_for_somebody(self):
        """notifications/approvals.py."""
        self.made('Purchase Order')
        self.assertIn(PERSON, approvals.owners_of(self.sends('Purchase Order').save()))
        self.made('Leave Application', by=HR, employee='EMP-x')
        with mock.patch.dict(hooks.has_permission, {'Leave Application': []}):
            self.assertTrue(approvals.raised_for_someone(self.sends('Leave Application', by=HR).save(), HR))

    def test_who_asked_for_a_request(self):
        """custom_hr/hr_requests.py."""
        self.made('Shift Assignment', by=HR)
        with mock.patch.dict(hooks.has_permission, {'Shift Assignment': []}), mock.patch.object(hr_requests, 'made_by', lambda doc: None):
            record = self.sends('Shift Assignment', by=HR).save('before_update_after_submit')
            self.assertTrue(hr_requests.asked_it(record, HR))

    def test_who_linked_an_account_and_who_set_a_field_of_a_staff_record(self):
        """custom_hr/hr_writes.py and work_from_home.py: a record made since the stamp began never counts as an older one."""
        self.made('Employee', 'EMP-9', by=HR, user_id='foreign@x', leave_approver='boss@x', status='Active')
        with mock.patch.dict(hooks.has_permission, {'Employee': []}):
            self.sends('Employee', 'EMP-9', by=HR).save()
        with mock.patch.object(presence, 'setting', lambda key: str(gates.NOW[0] - datetime.timedelta(days=1))):
            self.assertEqual(hr_writes.link_setter('EMP-9'), (None, 'unstamped'))
        with mock.patch.object(work_from_home, '_last_change_by', lambda *a: None):
            self.assertEqual(work_from_home.field_set_by('EMP-9', 'leave_approver', creator=True), HR)

    def test_an_account_linked_on_a_staff_record_dated_back_is_still_news(self):
        """custom_hr/personal_told.py: the 90 days."""
        self.made('Employee', 'EMP-9', by=HR, user_id='foreign@x', status='Active')
        self.world.committed['Personal Data Case'] = {}
        with mock.patch.dict(hooks.has_permission, {'Employee': []}):
            self.sends('Employee', 'EMP-9', by=HR).save()
        with mock.patch.object(personal_told, '_moved_in', lambda *a: False):
            self.assertTrue(personal_told._links('EMP-9', 'foreign@x')['linked'])

    def test_nobody_reads_or_writes_by_saying_that_they_made_it(self):
        """personal_people.py, personal_data.py (copies, papers) and Frappe's own "if owner"."""
        rules = {'Appraisal': {'employee': 'EMP-x'}, 'Data Import': {'reference_doctype': 'Employee'},
                 'File': {'attached_to_doctype': 'Appraisal', 'attached_to_name': 'R-9', 'is_private': 1}, 'Purchase Order': {}}
        from erpnext_drive_integrations.custom_hr import personal_window
        for doctype, values in rules.items():
            for ptype in ('read', 'write', 'print', None):
                for claimed in (PERSON, PERSON.upper(), None):
                    with self.subTest(doctype, ptype=ptype, claimed=claimed), mock.patch.object(personal_window, 'live_for', lambda *a: doctype == 'Data Import'), \
                            mock.patch.object(fake, 'has_permission', lambda *a, **k: False, create=True):
                        self.made(doctype, by=HR, **values)
                        record = self.sends(doctype, owner=claimed, **values)
                        self.assertFalse(record.allowed(ptype, if_owner=doctype == 'Purchase Order'))
                        self.assertEqual((record.owner, record.creation), (HR, gates.NOW[0]))
        self.made('Appraisal', by=PERSON, employee='EMP-x')
        self.assertTrue(self.sends('Appraisal', owner=PERSON, employee='EMP-x').allowed('read'), 'who did make it')

    def test_the_permission_check_leaves_new_single_and_virtual_records_and_asks_little_for_reading(self):
        self.act(PERSON)
        self.assertTrue(record_maker.may(Row(doctype='Purchase Order', name='NEW', owner=PERSON), 'write'))
        self.metas = {'Settings': {'issingle': 1}, 'Seen': {'is_virtual': 1}}
        with mock.patch.object(fake.db, 'get_value', side_effect=AssertionError('asked')):
            for record, ptype in ((Row(doctype='Settings', name='Settings', owner=PERSON), 'write'), (Row(doctype='Seen', name='S', owner=PERSON), 'write'),
                                  (Row(doctype='Purchase Order', name='R', owner=PERSON), 'create'), (Row(doctype='Purchase Order', name='R', owner=HR), 'read')):
                self.assertTrue(record_maker.may(record, ptype))

    def test_the_rows_of_a_record(self):
        """work_from_home._row_hands: who put an approver on a department."""
        old = {'doctype': 'Department Approver', 'name': 'ROW-1', 'owner': HR, 'creation': gates.NOW[0]}
        for new in (True, False):
            with self.subTest(new=new):
                self.world.committed['Department'] = {}
                if not new:
                    self.made('Department', by=OWNER, rows=[Row(old)])
                sent = [Row(old, owner='other@x', creation=LONG_AGO), Row(old, name='ROW-2', owner='other@x', creation=LONG_AGO)]
                record = self.sends('Department', by=A, rows=sent)
                if new:   # as `set_user_and_timestamp` has done by then
                    record.data.update(owner=A, creation='now')
                record.save()
                self.assertEqual([(r['owner'], r['creation']) for r in record.rows], [(A, 'now')] * 2 if new else [(HR, gates.NOW[0]), (A, 'now')])


if __name__ == '__main__':
    unittest.main()
