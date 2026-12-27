"""No administrator sees personal data (owner, 27 December 2026; it replaces decisions 13 and 26 of 1 December): the roles
that open personal data are the owner's to give, nobody acts as somebody else, and an administrator's role opens none.

What only a real site shows (Frappe applying the rights to lists, forms, reports and files) is in the SOP
docs/sop/personal-data.md, "Checks on the test site".
"""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from owner_site import (A, B, C, OWNER, PERSON, Account, OwnerSite, Row, administrators, fake, owner_rules,  # noqa: E402
                        ownership)
from erpnext_drive_integrations.custom_hr import (access, permissions, personal_data, personal_hooks,  # noqa: E402
                                                   personal_insights, personal_roles, personal_rules)

HEAD, EXEC = 'HR Manager', 'HR User'


class Roles(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()

    def account(self, name=PERSON, **changes):
        doc = Account(self.world, name)
        for field, value in changes.items():
            doc.set(field, value)
        return doc

    def roles_of(self, name, *more):
        return [Row(role=r) for r in [*self.world.committed['User'][name]['roles'], *more]]

    def test_no_administrator_gives_a_role_that_opens_personal_data(self):
        for user in (A, OWNER, 'Administrator'):
            for role in (HEAD, EXEC, 'Interviewer'):
                self.act(user, 'qr')
                self.assertEqual(self.code(self.account(roles=self.roles_of(PERSON, role)).save), 'owner_phone_only', (user, role))
                self.act(user, 'qr')
                self.assertEqual(self.code(Account(self.world, 'second@x', {'enabled': 1, 'roles': [role]}).save), 'owner_phone_only',
                                 'a second account of their own')
                self.act(user, 'qr')
                self.assertEqual(self.code(self.world.event, 'Has Role', 'before_insert',
                                           Row(role=role, parenttype='User', parent=PERSON)), 'owner_phone_only')

    def test_nor_through_a_role_profile(self):
        self.world.profiles['HR'] = ['Employee', EXEC]
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(role_profiles=[Row(role_profile='HR')]).save), 'owner_phone_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Role Profile', 'validate',
                                   Row(role_profile='HR', parent=PERSON, parenttype='User')), 'owner_phone_only')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Role Profile', 'validate', Row(
            name='Clerk', roles=[Row(role=HEAD)], is_new=lambda: True)), 'owner_phone_only')

    def test_an_administrator_gives_himself_no_role_that_opens_records(self):
        for role in (HEAD, EXEC, 'Field Attendance Approver', 'Field Supervisor'):
            self.act(A, 'qr')
            self.assertEqual(self.code(self.account(A, roles=self.roles_of(A, role)).save), 'owner_phone_only', role)
        self.act(A, 'qr')
        self.account(PERSON, roles=self.roles_of(PERSON, 'Field Supervisor')).save()   # daily work for others goes on

    def test_the_owner_gives_it_on_the_phone_and_it_counts(self):
        self.done(OWNER, personal_roles.set_role, PERSON, HEAD, 'add')
        self.assertIn(HEAD, self.roles(PERSON))
        self.done(OWNER, personal_roles.set_role, A, HEAD, 'add')
        self.assertIn(HEAD, self.roles(A))
        self.assertEqual(self.state()['given'][A], [HEAD])
        self.act(A, 'qr')
        self.account(A, full_name='Anna New').save()
        self.world.commit()
        self.assertIn(HEAD, self.roles(A), 'given by the owner, so it stays')
        self.act(A)
        self.assertEqual(self.code(personal_roles.set_role, PERSON, EXEC, 'add'), 'owner_only')
        self.done(OWNER, personal_roles.set_role, A, HEAD, 'remove')
        self.assertNotIn(HEAD, self.roles(A))
        self.assertNotIn(A, self.state()['given'])

    def test_the_owner_gives_only_these_roles_here(self):
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, PERSON, 'System Manager', 'add'), 'role_not_allowed')
        self.act(OWNER)
        self.assertEqual(self.code(personal_roles.set_role, PERSON, personal_rules.OWNER_ROLE, 'add'), 'role_not_allowed')

    def test_an_administrator_takes_no_hr_head_away(self):
        self.done(OWNER, personal_roles.set_role, PERSON, HEAD, 'add')
        self.act(A, 'qr')
        self.assertEqual(self.code(self.account(roles=[Row(role='Employee')]).save), 'owner_phone_only')

    def test_an_old_holder_who_is_an_administrator_waits_for_the_owner(self):
        self.world.committed['User'][A]['roles'].append(HEAD)
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.affected(), {A: [HEAD]})
            self.assertEqual(personal_roles.settle(), {A: [HEAD]})
            self.world.commit()
        self.assertNotIn(HEAD, self.roles(A))
        self.assertIn(HEAD, self.roles(PERSON), 'an HR Head who is no administrator is left alone')
        self.assertEqual(self.state()['waiting'], {A: [HEAD]})
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {}, 'once')
        self.done(OWNER, personal_roles.set_role, A, HEAD, 'add')
        self.assertIn(HEAD, self.roles(A))
        self.assertEqual(self.state()['waiting'], {})
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {}, 'and the next migrate leaves it')
        self.assertIn(HEAD, self.roles(A))

    def test_nothing_is_taken_from_the_owner(self):
        self.done(OWNER, administrators.add, OWNER)
        self.world.committed['User'][OWNER]['roles'].append(HEAD)
        with self.on_server():
            self.world.rollback()
            self.assertEqual(personal_roles.settle(), {})
            self.world.commit()
        self.assertIn(HEAD, self.roles(OWNER))
        self.assertEqual(self.state()['given'], {OWNER: [HEAD]})

    def test_a_profile_never_gives_it_back_to_an_administrator(self):
        self.world.profiles['Old'] = ['System Manager', HEAD]
        self.world.committed['User'][A]['role_profiles'] = ['Old']
        self.act(A, 'qr')
        self.account(A, full_name='Anna New').save()
        self.world.commit()
        self.assertNotIn(HEAD, self.roles(A))

    def test_an_hr_head_made_administrator_keeps_only_what_the_owner_gave(self):
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.done(OWNER, administrators.add, PERSON)
        self.assertNotIn(HEAD, self.roles(PERSON), 'given by nobody known: it waits')
        self.assertEqual(self.state()['waiting'], {PERSON: [HEAD]})
        self.done(OWNER, administrators.remove, PERSON)
        self.done(OWNER, personal_roles.set_role, PERSON, HEAD, 'add')
        self.done(OWNER, administrators.add, PERSON)
        self.assertIn(HEAD, self.roles(PERSON))

    def test_the_first_administrator_of_a_new_site_opens_nothing(self):
        for each in (A, B, C, OWNER):
            self.world.committed['User'][each]['roles'] = ['Employee']
        with self.on_server():
            self.world.rollback()
            self.world.committed['Owner Record'].clear()
            ownership._drop_mirror()
            ownership.setup()
            self.world.commit()
        self.act('Administrator', 'qr')
        Account(self.world, 'first@x', {'enabled': 1, 'roles': ['System Manager', HEAD, EXEC, 'Sales User']}).save()
        self.world.commit()
        self.assertEqual(sorted(self.roles('first@x')), ['Sales User', 'System Manager'])

    def test_a_restored_copy_starts_with_nothing_confirmed(self):
        self.world.committed['User'][A]['roles'].append(HEAD)
        fake.conf['cloud_test_copy'] = True
        self.addCleanup(fake.conf.pop, 'cloud_test_copy', None)
        with self.on_server():
            self.world.rollback()
            ownership.after_test_refresh()
            self.world.commit()
        self.assertNotIn(HEAD, self.roles(A))

    def test_the_hourly_look_sees_a_role_written_past_the_guards(self):
        self.world.committed['User'][A]['roles'].append(HEAD)
        with self.on_server():
            self.world.rollback()
            self.assertEqual(administrators.check(), [A])

    def test_every_role_that_reads_a_listed_type_is_found(self):
        self.world.rollback()
        found = personal_roles.opening_roles()
        self.assertLessEqual({HEAD, EXEC, 'Interviewer', 'Made Up'}, found)
        self.assertFalse(found & {'Employee', 'Leave Approver', 'System Manager', 'Stock Manager', 'All'})


class NobodyActsAsAnother(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()

    def test_no_signed_in_person_takes_on_any_account(self):
        for user in (A, 'Administrator'):
            for whom in (PERSON, B, OWNER):
                self.act(user, 'qr')
                self.assertIn(self.code(administrators.refuse_login, types.SimpleNamespace(user=whom)),
                              ('owner_only', 'administrator_protected'), (user, whom))

    def test_no_key_password_or_sign_in_is_put_on_another_persons_account(self):
        for change in ({'api_key': 'x'}, {'api_secret': 'x'}, {'new_password': 'x'}, {'reset_password_key': 'x'},
                       {'social_logins': [Row(provider='authentik', userid='x')]}):
            self.act(A, 'qr')
            doc = Account(self.world, PERSON)
            for field, value in change.items():
                doc.set(field, value)
            self.assertEqual(self.code(doc.save), 'owner_only', change)
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Social Login', 'validate', Row(parent=PERSON, parenttype='User')), 'owner_only')
        self.act(A, 'qr')
        doc = Account(self.world, PERSON)
        doc.set('enabled', 0)
        doc.set('full_name', 'New Name')
        doc.save()   # the administrators' daily work stays
        self.act(PERSON, 'qr')
        doc = Account(self.world, PERSON)
        doc.set('api_key', 'mine')
        doc.save()

    def test_an_hr_heads_account_is_the_owners(self):
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        for change in ({'email': 'x@x'}, {'username': 'x'}, {'user_type': 'Website User'}):
            self.act(A, 'qr')
            doc = Account(self.world, PERSON)
            for field, value in change.items():
                doc.set(field, value)
            self.assertEqual(self.code(doc.save), 'owner_only', change)
        self.act(A, 'qr')
        doc = Account(self.world, PERSON)
        doc.set('enabled', 0)
        doc.save()   # one who left is switched off at once
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'User Permission', 'validate', Row(user=PERSON, allow='Branch')), 'owner_only')


class RightsAndLevels(OwnerSite):
    def setUp(self):
        super().setUp()
        self.make_owner()

    def refused(self, doctype, event, doc, **more):
        for user in (A, OWNER):
            self.act(user, 'qr')
            self.assertEqual(self.code(self.world.event, doctype, event, doc, **more), 'server_only', (doctype, event))

    def test_the_rights_on_personal_records_are_not_changed_from_a_screen(self):
        for doctype in ('Salary Slip', 'Employee', 'Employee Grievance', 'Leave Application', 'Field Face Enrolment'):
            self.refused('Custom DocPerm', 'validate', Row(parent=doctype, role='Sales User'))
            self.refused('Custom DocPerm', 'on_trash', Row(parent=doctype, role='Sales User'))
            self.refused('DocType', 'validate', Row(name=doctype))
        self.act(A, 'qr')
        self.world.event('Custom DocPerm', 'validate', Row(parent='Project', role='Sales User'))

    def test_no_field_is_taken_off_its_level(self):
        self.refused('Property Setter', 'validate', Row(doc_type='Employee', field_name='passport_number', property='permlevel', value='0'))
        self.refused('Property Setter', 'on_trash', Row(doc_type='Employee', field_name='bank_ac_no', property='permlevel', value='1'))
        self.refused('Property Setter', 'validate', Row(doc_type='Employee', field_name='department', property='fetch_from'))
        self.refused('Custom Field', 'validate', Row(dt='Employee', fieldname='x', fetch_from='employee.ctc'))
        self.refused('Custom Field', 'on_trash', Row(dt='Employee', fieldname='pan_number'))
        self.refused('Custom Role', 'validate', Row(report='Salary Register', ref_doctype='Salary Slip'))
        self.act(A, 'qr')
        self.world.event('Property Setter', 'validate', Row(doc_type='Employee', field_name='department', property='label'))
        self.world.event('Property Setter', 'validate', Row(doc_type='Task', field_name='subject', property='permlevel'))
        self.world.event('Custom Field', 'validate', Row(dt='Employee', fieldname='shirt_size'))

    def test_the_console_reads_nothing(self):
        for asked in ({'type': 'SQL', 'console': 'select 1'}, {'type': 'Python', 'console': 'x'}, {}):
            self.act(A, 'qr')
            fake.parse_json = json.loads
            self.assertEqual(self.code(administrators.console_execute, json.dumps(asked)), 'server_only')


class Insights(OwnerSite):
    """The queries Insights sends itself, past the rights on records."""
    PERSONAL = ('SELECT `t0`.`net_pay` FROM `tabSalary Slip` AS `t0`', 'select date_of_birth from tabEmployee e',
                'select e.* from `tabEmployee` e', 'handler tabEmployee read first', 'select * from `TABLEAVE APPLICATION`',
                'select face_score from `tabField Attendance Entry`', 'select data from tabVersion',
                "prepare s from concat('select * from tab', 'Salary Slip')", 'execute s')
    OPEN = ('select count(*) from `tabEmployee`', 'SELECT `t0`.`department` FROM `tabEmployee` AS `t0`', 'select * from `tabProject`',
            'select grand_total * 2 from `tabSales Invoice`')

    def setUp(self):
        super().setUp()
        self.make_owner()
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.sent = sent = []

        class Connection:
            def query(self, text):
                sent.append(text)

        class Source:
            name, is_site_db = 'Site DB', 1

            def _get_ibis_backend(self):
                return self.made

        class Extended(administrators.InsightsSource, Source):
            made = types.SimpleNamespace(con=Connection(), db_identity='db')
        self.source = Extended

    def tearDown(self):
        for name in ('personal_caller', 'insights_permission_user', 'job'):
            if hasattr(fake.local, name):
                delattr(fake.local, name)
        super().tearDown()

    def ask(self, query):
        return self.source()._get_ibis_backend().con.query(query)

    def test_what_counts_as_personal(self):
        for text in self.PERSONAL:
            self.assertTrue(personal_rules.reads_personal(text), text)
        for text in self.OPEN:
            self.assertFalse(personal_rules.reads_personal(text), text)

    def test_no_administrator_queries_a_personal_table(self):
        for user in (A, 'Administrator'):
            for query in self.PERSONAL:
                self.act(user, 'qr', app=False)
                self.assertEqual(self.code(self.ask, query), 'server_only', (user, query))
        self.assertEqual(self.sent, [])
        self.act(A, 'qr', app=False)
        for query in self.OPEN:
            self.ask(query)
        self.assertEqual(len(self.sent), len(self.OPEN))

    def test_the_hr_heads_own_reports_go_on(self):
        self.act(PERSON, 'qr', app=False)
        for query in self.PERSONAL:
            self.ask(query)
        self.assertEqual(len(self.sent), len(self.PERSONAL))

    def test_not_as_the_owner_of_a_chart_and_not_in_a_job(self):
        self.act(A, 'qr', app=False)
        personal_insights.remember_caller()
        fake.local.insights_permission_user = PERSON
        self.assertEqual(self.code(self.ask, self.PERSONAL[0]), 'server_only')
        fake.session.user = PERSON      # Insights runs a script as the chart's owner
        self.assertEqual(self.code(self.ask, self.PERSONAL[0]), 'server_only')
        fake.local.insights_permission_user = None
        self.act(PERSON, 'qr', app=False)
        personal_insights.remember_caller()
        fake.local.job = object()       # an alert by mail, an import into the data store
        self.assertEqual(self.code(self.ask, self.PERSONAL[0]), 'server_only')

    def test_a_kept_answer_of_the_hr_head_is_nobody_elses(self):
        names = []
        for user in (PERSON, A):
            self.source.made = types.SimpleNamespace(con=types.SimpleNamespace(query=lambda text: None), db_identity='db')
            self.act(user, 'qr', app=False)
            names.append(self.source()._get_ibis_backend().db_identity)
        self.assertEqual(len(set(names)), 2)

    def test_copies_in_the_data_store_are_found(self):
        for name in ('tabsalary_slip', 'public.tabSalary Slip', 'tabemployee', 'tabversion'):
            self.assertTrue(personal_rules.is_personal_table(name), name)
        for name in ('tabproject', 'tabemployee_group', 'tabsales_invoice'):
            self.assertFalse(personal_rules.is_personal_table(name), name)

    def test_the_copies_are_deleted_and_not_made_again(self):
        dropped, sql = [], types.SimpleNamespace(fetchall=lambda: [('site', 'tabsalary_slip'), ('site', 'tabproject'),
                                                                   ('site', 'ibis_duckdb_table_x'), ('site', 'ibis_duckdb_table_y')])
        db = types.SimpleNamespace(raw_sql=lambda text: sql, drop_table=lambda table, **where: dropped.append(table))

        class Open:
            def __enter__(self):
                return db

            def __exit__(self, *_):
                return False
        package = types.ModuleType('insights')
        package.warehouse = types.SimpleNamespace(get_write_connection=Open)
        store = types.SimpleNamespace(get_column_names=lambda db, schema, table: {'name', 'employee'} if table.endswith('x') else {'name'})
        inner = types.ModuleType('insights.insights.doctype.insights_data_source_v3')
        inner.data_warehouse = store
        kept = mock.Mock()
        with mock.patch.dict(sys.modules, {'insights': package, 'insights.insights': types.ModuleType('i'),
                                           'insights.insights.doctype': types.ModuleType('d'),
                                           'insights.insights.doctype.insights_data_source_v3': inner}), \
                mock.patch.object(fake, 'get_installed_apps', lambda: ['insights'], create=True), \
                mock.patch.object(fake, 'cache', kept, create=True), \
                mock.patch.object(fake, 'get_all', lambda *_, **__: [('T1', 'tabSalary Slip'), ('T2', 'tabProject')]), \
                mock.patch.object(fake.db, 'set_value', kept.set_value, create=True):
            personal_insights.clear_copies()
        self.assertEqual(dropped, ['ibis_duckdb_table_x', 'tabsalary_slip'])
        kept.delete_keys.assert_called_once_with('insights:query_results')
        kept.set_value.assert_called_once_with('Insights Table v3', 'T1', 'stored', 0, update_modified=False)

    def test_a_query_report_reads_no_personal_table(self):
        self.act(A, 'qr')
        self.assertEqual(self.code(self.world.event, 'Report', 'validate', Row(query=self.PERSONAL[0])), 'server_only')


class Records(OwnerSite):
    """Who sees the records themselves, their copies and their papers."""
    def setUp(self):
        super().setUp()
        self.make_owner()
        self.done(OWNER, administrators.add, OWNER)
        self.world.committed['User'][PERSON]['roles'].append(HEAD)
        self.world.rollback()
        self.own = {A: ['EMP-A']}
        patch = mock.patch.object(personal_data, 'own_employees', lambda user: self.own.get(user, []))
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_owner_keeps_what_they_saw_and_no_administrator_does(self):
        self.assertTrue(access.sees_people(OWNER))
        self.assertFalse(access.sees_people(A))
        self.assertTrue(personal_data.sees_all(PERSON))
        self.assertFalse(personal_data.sees_all(A))
        self.assertTrue(personal_data.may_see('EMP-A', A), 'their own')
        self.assertFalse(personal_data.may_see('EMP-1', A))

    def test_an_owner_who_is_no_administrator_saw_nothing_before_either(self):
        self.done(OWNER, administrators.remove, OWNER)
        self.assertFalse(access.sees_people(OWNER))

    def test_copies_of_personal_records(self):
        for doctype, field in personal_data.KEPT.items():
            if not field:
                continue
            for about, seen in (('Salary Slip', False), ('Employee', False), ('Biometric Consent', False), ('Project', True)):
                self.assertIs(bool(personal_data.kept_permission(Row({'doctype': doctype, field: about}), 'read', A)), seen, (doctype, about))
                self.assertTrue(personal_data.kept_permission(Row({'doctype': doctype, field: about}), 'read', PERSON))
            self.assertIn("'Salary Slip'", personal_data.kept_query(A, doctype))
            self.assertEqual(personal_data.kept_query(PERSON, doctype), '')
        self.assertIn('ref_doctype', personal_data.kept_query(A, 'Prepared Report'))
        self.assertTrue(personal_data.kept_permission(Row(doctype='Comment', reference_doctype='Leave Application', owner='x@x'), 'read', 'worker@x'),
                        'whoever may open the record goes by Frappe\'s own rule')

    def test_a_form_brings_no_old_value_of_a_hidden_field(self):
        fields = [Row(fieldname='department', permlevel=0), Row(fieldname='bank_ac_no', permlevel=1), Row(fieldname='documents', permlevel=2)]
        meta = types.SimpleNamespace(fields=fields, get_permlevel_access=lambda kind, user=None: [0] if user == A else [0, 1, 2])
        rows = [Row(name='V1', data=json.dumps({'changed': [['department', 'a', 'b'], ['bank_ac_no', '1', '2']],
                                                'row_changed': [['documents', 0, 'r', [['number', 'x', 'y']]]], 'added': [['documents', {'number': 'z'}]]})),
                Row(name='V2', data=json.dumps({'changed': [['bank_ac_no', '2', '3']]})), Row(name='V3', data='broken')]
        with mock.patch.object(fake, 'get_meta', lambda doctype: meta, create=True):
            seen = personal_data._shown_versions(rows, 'Employee', A)
            self.assertEqual([r['name'] for r in seen], ['V1'])
            self.assertEqual(json.loads(seen[0]['data']), {'changed': [['department', 'a', 'b']], 'row_changed': [], 'added': []})
            self.assertEqual(len(personal_data._shown_versions(rows, 'Employee', PERSON)), 3)

    def test_the_papers_of_an_employee(self):
        paper = Row(doctype='File', attached_to_doctype='Employee', attached_to_name='EMP-1', owner='hr@x', file_url='/private/files/id.pdf')
        with mock.patch.object(fake.db, 'get_value', lambda *a, **k: '/files/photo.jpg', create=True):
            self.assertFalse(personal_data.may_open_file(paper, A))
            self.assertFalse(personal_data.may_open_file(Row(paper, owner=A), A), 'nor one an administrator put there')
            self.assertTrue(personal_data.may_open_file(Row(paper, attached_to_name='EMP-A'), A))
            self.assertTrue(personal_data.may_open_file(paper, PERSON))
            self.assertTrue(personal_data.may_open_file(Row(paper, file_url='/files/photo.jpg'), A), 'the photo stands on the record')
            self.assertTrue(personal_data.may_open_file(Row(paper, attached_to_doctype='Project'), A))

            class Theirs:
                def is_downloadable(self):
                    return True
            file = type('File', (personal_data.FileGuard, Theirs), dict(get=lambda s, k: paper.get(k)))()
            self.act(A)
            self.assertFalse(file.is_downloadable())
        self.assertIn("'Employee'", personal_data.file_query(A))

    def test_nothing_sends_personal_records_out(self):
        for kind, field in personal_data.SENDS.items():
            self.act(A, 'qr')
            self.assertEqual(self.code(personal_data.guard_about, Row({'doctype': kind, field: 'Salary Slip'})), 'server_only', kind)
            self.act(A, 'qr')
            personal_data.guard_about(Row({'doctype': kind, field: 'Project'}))
        self.act(A, 'qr')
        self.assertEqual(self.code(personal_data.guard_script, Row(doctype='Client Script', dt='Task')), 'server_only')

    def test_faces_pictures_and_places(self):
        entry = Row(doctype='Field Attendance Entry', name='E', site='S', state='Submitted', captured_by='x@x', responsible_supervisor='x@x')
        with mock.patch.object(access, 'member_site_ids', lambda user, role=None: []), \
                mock.patch.object(access, 'supervised_users', lambda site, user: []):
            self.assertFalse(access.entry_access(entry, A))
            self.assertTrue(access.entry_access(entry, OWNER))
        self.assertEqual(permissions.record_query(A), '1=0')
        self.assertEqual(permissions.record_query(OWNER), '')
        self.assertFalse(permissions.record_permission(Row(), 'read', A))
        self.assertTrue(permissions.record_permission(Row(), 'read', PERSON))

    def test_the_lists_agree(self):
        self.assertEqual(set(personal_hooks.KEPT), set(personal_data.KEPT))
        self.assertLessEqual(set(personal_hooks.FACES), set(personal_rules.FACE_TYPES))
        from erpnext_drive_integrations.custom_hr import pay_privacy
        self.assertEqual(personal_rules.PAY_OF_A_PERSON, pay_privacy.PAY_DOCTYPES)
        self.assertLessEqual(set(pay_privacy.EMPLOYEE_PAY_FIELDS), set(personal_rules.EMPLOYEE_PAY_FIELDS))


class AStoredChoice(unittest.TestCase):
    def test_the_administrators_role_leaves_the_face_reports_setting(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        from erpnext_drive_integrations.custom_hr.patches import face_reports_without_administrators as patch
        for stored, wanted in (('HR Manager\nSystem Manager', ['HR Manager']), ('System Manager', ['HR Manager']), ('HR Manager', []), (None, [])):
            saved = []
            with mock.patch.object(app_settings, '_stored', lambda stored=stored: ({'face_report_roles': stored}, None)), \
                    mock.patch.object(fake.db, 'set_single_value', lambda *a: saved.append(a[2]), create=True):
                patch.execute()
            self.assertEqual(saved, wanted, stored)


class TheBuiltInAccount(OwnerSite):
    """Once an owner exists, nobody uses the built-in Administrator over the web (owner, 25 and 27 December 2026)."""
    def setUp(self):
        super().setUp()
        self.jobs, kept = [], set()

        def once(key, value, ex=None, nx=None):
            return not (key in kept or kept.add(key))
        cache = types.SimpleNamespace(set=once, make_key=lambda key: key, get_value=lambda *a, **k: None, set_value=lambda *a, **k: None,
                                      delete_value=lambda *a, **k: None, hget=lambda *a, **k: None, hdel=lambda *a, **k: None)
        self.headers = {}
        for patch in (mock.patch.object(fake, 'cache', cache, create=True),
                      mock.patch.object(fake, 'enqueue', lambda method, **values: self.jobs.append((method, values)), create=True),
                      mock.patch.object(fake, 'get_request_header', lambda key, default=None: self.headers.get(key, default), create=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, user):
        self.act(user, 'qr', app=False)

    def log_in(self, user='Administrator', before='Guest'):
        """Frappe runs on_login for a password, a reset link, a mailed link, another sign-in service and "Impersonate"."""
        self.ask(before)
        return self.code(administrators.refuse_login, types.SimpleNamespace(user=user))

    def test_no_sign_in(self):
        self.make_owner()
        for before in ('Guest', 'Administrator', PERSON, A, OWNER):
            for name in ('Administrator', 'administrator'):
                self.assertEqual(self.log_in(name, before), 'server_only', (name, before))

    def test_not_even_with_the_sign_in_services_own_proof(self):
        self.make_owner()
        fake.flags['cloud_oidc_claims'] = {'sub': 'x'}
        self.addCleanup(fake.flags.pop, 'cloud_oidc_claims', None)
        self.assertEqual(self.log_in(), 'server_only')

    def test_no_request_with_a_key_a_token_or_an_old_session(self):
        self.make_owner()
        for headers in ({}, {'Authorization': 'token a:b'}, {'Authorization': 'Basic YTpi'}, {'Authorization': 'Bearer x'}):
            self.headers = headers
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only', headers)

    def test_the_browser_is_signed_out(self):
        """Frappe clears the cookies for exactly this class, so the person can sign in as themselves."""
        self.make_owner()
        self.ask('Administrator')
        with self.assertRaises(fake.AuthenticationError) as caught:
            administrators.check_request()
        self.assertIs(type(caught.exception), fake.AuthenticationError)

    def test_the_wizard_works_until_there_is_an_owner(self):
        self.ask('Administrator')
        administrators.check_request()
        administrators.refuse_login(types.SimpleNamespace(user='Administrator'))
        self.make_owner()
        self.ask('Administrator')
        self.assertEqual(self.code(administrators.check_request), 'server_only')

    def test_a_record_that_cannot_be_read_opens_nothing(self):
        with mock.patch.object(ownership, 'read', lambda: ownership.UNREADABLE):
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only')
            self.assertEqual(self.log_in(), 'server_only')

    def test_an_owner_of_the_site_config_counts_and_the_account_is_never_the_owner(self):
        with mock.patch.dict(fake.conf, {access.OWNERS_KEY: [{'user': 'Administrator', 'sub': 's'}]}):
            self.assertFalse(ownership.is_owner_account('Administrator'))
            self.assertEqual(ownership.users(), [])
        with mock.patch.dict(fake.conf, {access.OWNERS_KEY: [{'user': OWNER, 'sub': 's'}]}):
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only')

    def test_the_server_and_its_jobs_go_on(self):
        self.make_owner()
        with self.on_server():
            fake.session.user = 'Administrator'
            administrators.check_request()
            fake.local.job = {'method': 'a nightly job'}
            administrators.check_request()
            administrators.refuse_login(types.SimpleNamespace(user='Administrator'))
            fake.local.job = None

    def test_the_owner_hears_at_once_and_is_not_flooded(self):
        self.make_owner()
        for _ in range(5):
            self.ask('Administrator')
            self.code(administrators.check_request)
        self.log_in()
        self.assertEqual([values['way'] for _method, values in self.jobs], ['an open session', 'a sign-in'])
        self.assertIs(self.jobs[0][1]['enqueue_after_commit'], False, 'the refusal undoes the request')
        told = []
        with mock.patch.object(ownership, 'tell', lambda people, code, **_: told.append((people, code))):
            administrators.tell_built_in('a sign-in', '203.0.113.7')
        self.assertEqual(told, [([OWNER], 'notice_tampering')])
        self.assertIn('203.0.113.7', self.world.alerts[-1][3])

    def test_every_attempt_goes_to_the_record(self):
        self.make_owner()
        lines, record = [], types.ModuleType('erpnext_drive_integrations.admin_record')
        record.service = types.SimpleNamespace(note=lambda *a, **k: lines.append((a, k)))
        with mock.patch.dict(sys.modules, {record.__name__: record}):
            for _ in range(2):
                self.ask('Administrator')
                self.code(administrators.check_request)
        self.assertEqual(len(lines), 2)
        self.assertEqual((lines[0][0][0], lines[0][1]['user']), ('refused', 'Administrator'))

    def test_a_queue_that_is_down_opens_nothing(self):
        self.make_owner()
        with mock.patch.object(fake, 'enqueue', side_effect=OSError()), \
                mock.patch.object(fake, 'logger', lambda *_: types.SimpleNamespace(error=lambda *_: None), create=True):
            self.ask('Administrator')
            self.assertEqual(self.code(administrators.check_request), 'server_only')


if __name__ == '__main__':
    unittest.main()
