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
from erpnext_drive_integrations.custom_hr import personal_insights, personal_roles, personal_rules  # noqa: E402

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


if __name__ == '__main__':
    unittest.main()
