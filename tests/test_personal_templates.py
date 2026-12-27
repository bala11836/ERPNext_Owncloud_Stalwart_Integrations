"""Text with template code reads no personal data (custom_hr/personal_templates.py). Rendered with the real Jinja."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jinja2 import DebugUndefined
from jinja2.sandbox import SandboxedEnvironment

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from owner_site import A, OwnerSite, Row, fake  # noqa: E402

from erpnext_drive_integrations.custom_hr import personal_templates as templates  # noqa: E402

ROWS = {'tabSalary Slip': 'PAY', 'tabEmployee': 'Asha', 'tabCompany': 'Acme'}


class Database:
    def __init__(self):
        self.seen = []

    def sql(self, query, values=None):
        self.seen.append(query)
        return next((value for table, value in ROWS.items() if f'`{table}`' in query), '')

    def get_value(self, doctype, name, field='name', **_):
        if doctype == 'Bank Account' and field == 'party_type':
            self.sql('SELECT `party_type` FROM `tabBank Account`')
            return 'Employee' if name == 'THEIRS' else 'Supplier'
        return self.sql(f'SELECT `{field}` FROM `tab{doctype}` WHERE name=%s', name)

    def get_list(self, doctype, fields=('name',), **_):
        return self.sql(f'SELECT {", ".join(fields)} FROM `tab{doctype}`')

    def set_value(self, doctype, name, field, value):
        return self.sql(f'UPDATE `tab{doctype}` SET `{field}`=%s', value)

    def exists(self, doctype, name=None):
        return bool(self.sql(f'SELECT name FROM `tab{doctype}`'))

    count = exists


class Templates(OwnerSite):
    def setUp(self):
        super().setUp()
        kind = type('Database', (Database,), {})
        self.db = db = kind()

        def get_doc(doctype, name=None):
            db.sql(f'SELECT * FROM `tab{doctype}` WHERE name=%s', name)
            return Row(doctype=doctype, name=name, employee_name='Asha', date_of_birth='1990-01-01', birth_date='1990-01-01',
                       party_type='Employee' if name == 'THEIRS' else 'Supplier', bank_account_no='123')

        def cached(doctype, name=None):   # from memory: no query is sent
            return Row(doctype=doctype, name=name, net_pay=7, date_of_birth='1990-01-01', employee_name='Asha')

        def restricted():
            return {'frappe': {'get_doc': get_doc, 'get_cached_doc': cached, 'get_last_doc': get_doc, 'get_all': db.get_list,
                               'get_list': db.get_list, 'qb': object(), 'make_get_request': print, 'render_template': self.render,
                               'db': {'sql': db.sql, 'get_value': db.get_value, 'get_all': db.get_list, 'get_list': db.get_list,
                                      'exists': db.exists, 'count': db.count}}}

        def every():
            out = restricted()
            out['frappe']['db']['set_value'] = db.set_value
            return {**out, 'run_script': print, 'FrappeClient': print}

        def get_jenv(restrict_globals=None):
            env = SandboxedEnvironment(undefined=DebugUndefined)
            env.globals.update(every(), app_method=lambda: db.sql('SELECT net_pay FROM `tabSalary Slip`'))
            return env

        class Page:
            def render_template(page):
                return self.render(page.source)
        self.jinja = types.SimpleNamespace(get_jenv=get_jenv)
        self.workflow = types.SimpleNamespace(get_workflow_safe_globals=lambda: {'frappe': {'db': {
            'get_value': db.get_value, 'get_list': db.get_list}}})
        self.page = types.SimpleNamespace(TemplatePage=Page)
        self.search = types.SimpleNamespace(sanitize_searchfield=lambda field: None)
        names = {'frappe.desk': types.SimpleNamespace(search=self.search), 'frappe.desk.search': self.search, 'frappe.utils.jinja': self.jinja, 'frappe.model.workflow': self.workflow,
                 'frappe.utils.safe_exec': types.SimpleNamespace(render_safe_globals=restricted, get_safe_globals=every),
                 'frappe.database.database': types.SimpleNamespace(Database=kind),
                 'frappe.website.page_renderers.template_page': self.page}
        packages = ('frappe.database', 'frappe.model', 'frappe.website', 'frappe.website.page_renderers')
        for name in packages:
            names[name] = types.ModuleType(name)
        names['frappe.model'].workflow, names['frappe.website.page_renderers'].template_page = self.workflow, self.page
        self.app = tempfile.TemporaryDirectory()
        self.addCleanup(self.app.cleanup)
        folder = os.path.join(self.app.name, 'accounts', 'print_format', 'voucher')
        os.makedirs(folder)
        self.standard = "{{ frappe.db.sql('SELECT x FROM `tabGL Entry`') }}-{{ app_method() }}"
        with open(os.path.join(folder, 'voucher.html'), 'w', encoding='utf-8') as file:
            file.write(self.standard + '\n')
        for patch in (mock.patch.dict(sys.modules, names), mock.patch.object(fake.utils, 'jinja', self.jinja, create=True),
                      mock.patch.object(fake.utils, 'safe_exec', names['frappe.utils.safe_exec'], create=True),
                      mock.patch.object(fake, 'db', db), mock.patch.object(templates, '_own', None),
                      mock.patch.dict(templates._classes, clear=True), mock.patch.object(fake, 'get_jenv', get_jenv, create=True),
                      mock.patch.object(fake, 'get_installed_apps', lambda: ['a'], create=True),
                      mock.patch.object(fake, 'get_app_path', lambda app: self.app.name, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        templates.install()

    def render(self, text, **context):
        return self.jinja.get_jenv().from_string(text).render(**context)

    def refused(self, text, **context):
        with self.assertRaises(Exception, msg=text) as caught:
            self.render(text, **context)
        self.assertIn('no personal data', str(caught.exception), text)

    def test_no_text_reads_a_personal_record(self):
        for text in ("{{ frappe.db.sql('SELECT net_pay FROM `tabSalary Slip`') }}", "{{ frappe.db.sql('select amount from `tabSalary Detail`') }}",
                     "{{ frappe.db.get_value('Salary Slip', 'S1', 'net_pay') }}", "{{ frappe.get_all('Leave Application') }}",
                     "{{ frappe.get_doc('Employee Grievance', 'G') }}", "{{ frappe.get_cached_doc('Salary Slip', 'S').net_pay }}",
                     "{{ frappe.db.get_value('Employee', 'E', 'date_of_birth') }}", "{{ frappe.db.get_value('Employee', {'pan_number': 'X'}, 'name') }}",
                     "{{ frappe.db.get_list('Employee', fields=['*']) }}", "{{ frappe.db.get_value('User', 'u', 'birth_date') }}",
                     "{{ frappe.db.sql('select debit from `tabGL Entry`') }}", "{{ frappe.db.sql('select iban from `tabBank Account`') }}",
                     "{{ frappe.db.sql('select sid from tabSessions') }}", "{{ frappe.get_all('Communication') }}",
                     "{{ frappe.get_doc('Bank Account', 'THEIRS') }}", "{{ frappe.db.get_value('Bank Account', {'party': 'E'}, 'iban') }}",
                     "{{ frappe.db.get_value('Bank Account', 'THEIRS', 'iban') }}", "{{ app_method() }}",
                     "{{ frappe.render_template(\"{{ app_method() }}\") }}", "{% set f = frappe.db.sql %}{{ f('SELECT net_pay FROM `tabSalary Slip`') }}"):
            self.refused(text)

    def test_a_document_given_to_the_text_opens_nothing_and_writes_nothing(self):
        doc = types.SimpleNamespace(title='T', db_set=lambda *a: self.db.set_value('User', 'a', 'x', 1),
                                    other=lambda: self.db.get_value('Salary Slip', 'S'))
        self.refused('{{ doc.db_set(1) }}', doc=doc)
        self.refused('{{ doc.other() }}', doc=doc)
        self.assertEqual(self.render('{{ doc.title }}', doc=doc), 'T')

    def test_no_function_that_writes_or_calls_out(self):
        for name in ('frappe.db.set_value', 'frappe.qb', 'frappe.make_get_request', 'run_script', 'FrappeClient'):
            self.assertEqual(self.render('{{ 1 if ' + name + ' else 0 }}'), '0', name)

    def test_what_a_company_prints_goes_on(self):
        for text, shown in (("{{ frappe.db.get_value('Company', 'C', 'phone_no') }}", 'Acme'), ("{{ frappe.get_doc('Employee', 'E').employee_name }}", 'Asha'),
                            ("{{ frappe.db.get_value('Employee', 'E', 'employee_name') }}", 'Asha'), ("{{ frappe.get_doc('Employee', 'E').date_of_birth }}", 'None'),
                            ("{{ frappe.get_doc('User', 'E').birth_date }}", 'None'), ("{{ frappe.get_doc('Bank Account', 'OURS').bank_account_no }}", '123')):
            self.assertIn(self.render(text), (shown, ''), text)
        self.assertEqual(self.render("{{ frappe.get_doc('Bank Account', 'OURS').bank_account_no }}"), '123')

    def test_the_apps_own_formats_print_as_before(self):
        self.assertTrue(self.render(self.standard).endswith('-PAY'))
        self.refused(self.standard + '{{ 1 }}')
        page = self.page.TemplatePage()
        page.source = '{{ app_method() }}'
        self.assertEqual(page.render_template(), 'PAY')

    def test_the_rule_ends_with_the_text_and_follows_an_overlay(self):
        self.refused('{{ app_method() }}')
        self.assertEqual(self.db.get_value('Salary Slip', 'S'), 'PAY')
        with self.assertRaises(Exception):
            self.jinja.get_jenv().overlay(autoescape=False).from_string('{{ app_method() }}').render()
        with self.assertRaises(Exception):
            ''.join(self.jinja.get_jenv().from_string('{{ app_method() }}').generate())

    def test_the_list_of_texts_that_stop(self):
        from erpnext_drive_integrations.custom_hr import personal_data
        texts = {
            'Sums': "{{ frappe.db.sql('select sum(net_pay) from `tabSalary Slip`') }}", 'Booked': "{% set x = frappe.get_all('GL Entry') %}",
            'Licence': "{{ frappe.db.get_value('Driver', doc.driver, 'license_number') }}", 'Born': "{{ frappe.db.get_value('Employee', doc.e, 'date_of_birth') }}",
            'Builder': '[{"html": "{{ frappe.get_doc(\'Salary Slip\', doc.x).net_pay }}"}]', 'Runs': "{{ run_script('x') }}",
            'Any': "{{ frappe.get_doc(doc.doctype, doc.name) }}", 'App': "{{ app_method() }}", 'Broken': '{% if %}',
            'Fine': "{{ doc.name }} {{ frappe.db.get_value('Company', doc.company, 'name') }} {% macro row(x) %}{{ x }}{% endmacro %}{{ row(1) }}",
            'Name': "{{ frappe.db.get_value('Employee', doc.e, 'employee_name') }}", 'Standard': self.standard, 'Plain': 'Dear all'}

        def get_all(kind, **_):
            return sorted(texts) if kind == 'Print Format' else []

        def get_doc(kind, name):
            return types.SimpleNamespace(as_dict=lambda: {'doctype': kind, 'name': name, 'html': texts[name]})
        with mock.patch.multiple(fake, get_all=get_all, get_doc=get_doc, create=True), \
                mock.patch.object(type(self.db), 'exists', lambda *a: True):
            self.act(A, 'qr')
            self.assertEqual(self.code(personal_data.formats_that_stop), 'server_only')
            with self.on_server():
                found = personal_data.formats_that_stop()

        def names(part):
            return {line.split('"')[1] for line in found[part]}
        self.assertEqual(names('stops'), {'Sums', 'Booked', 'Licence', 'Born', 'Builder', 'Runs'}, found)
        self.assertEqual(names('print_one'), {'Any', 'App', 'Broken'}, found)
        for name in names('stops') - {'Builder'}:   # and they do
            with self.assertRaises(Exception, msg=name):
                self.render(texts[name], doc=Row(driver='D', e='E'))
        self.render(texts['Fine'], doc=Row(name='N', company='C'))

    def test_no_search_by_a_hidden_field(self):
        from erpnext_drive_integrations.custom_hr import personal_data
        self.act(A, 'qr')
        with mock.patch.object(personal_data, 'sees_all', lambda user: False), \
                mock.patch.object(fake, 'get_roles', lambda user=None: ['System Manager'], create=True):
            for field in ('bank_ac_no', 'date_of_birth', 'BIRTH_DATE', 'iban'):
                self.assertEqual(self.code(self.search.sanitize_searchfield, field), 'server_only', field)
            for field in ('name', 'employee_name', '', None):
                self.search.sanitize_searchfield(field)
        with mock.patch.object(personal_data, 'sees_all', lambda user: True):
            self.search.sanitize_searchfield('date_of_birth')

    def test_a_workflow_condition_asks_nothing_personal(self):
        ask = self.workflow.get_workflow_safe_globals()['frappe']['db']
        self.assertEqual(ask['get_value']('Company', 'C', 'x'), 'Acme')
        for call in (lambda: ask['get_value']('Salary Slip', 'S', 'net_pay'), lambda: ask['get_list']('Employee', fields=['ctc'])):
            self.assertRaises(Exception, call)


if __name__ == '__main__':
    unittest.main()
