"""P144 and the owner's decisions 12 and 13 of 1 December 2026 ("all as recommended").

12. The load test's stand-in for the phone hardware check works only on a marked test copy with its own switch on,
    only for made-up accounts, never in production: the production profile refuses the switch and the drift check
    reports it.
13. Pay records (Salary Slip, Salary Structure Assignment, Additional Salary) are seen by the person, HR and the
    admin only, never by a manager through the "reports to" tree.

The project's own modules run for real with Frappe faked (the harness of test_custom_hr_face_rules.py). What only a
real site shows (Frappe applying the hooks to the list and the form, the stand-in on the test site, the load numbers)
is checked on the test site (docs/sop/load-test.md).
"""
import base64
import datetime
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
from tests.test_custom_hr_face_rules import Base, Doc, Refused  # noqa: E402

QA = 'attendance-qa.example.invalid'


def self_signed(curve=True):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP384R1() if curve == 'p384' else ec.SECP256R1()) if curve else \
        rsa.generate_private_key(public_exponent=65537, key_size=1024)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'test')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


class Harness(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import face_phone, pay_privacy
        cls.m.phone, cls.m.pay = face_phone, pay_privacy

    def setUp(self):
        super().setUp()
        self.env = os.environ.get('CLOUD_DEPLOYMENT_TIER')
        self.logged = []
        self.frappe.logger = lambda name=None: types.SimpleNamespace(warning=self.logged.append, info=self.logged.append)

    def tearDown(self):
        super().tearDown()
        if self.env is None:
            os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)
        else:
            os.environ['CLOUD_DEPLOYMENT_TIER'] = self.env

    def test_site(self, switch=True):
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
        self.frappe.conf.update(cloud_test_copy=True)
        if switch:
            self.frappe.conf['custom_hr_face_test_stand_in'] = True


# ---------- 12. the stand-in for the phone hardware check ----------

class StandIn(Harness):
    def test_on_only_on_a_marked_test_copy_with_its_switch(self):
        p = self.m.phone
        self.assertFalse(p.test_stand_in_on())
        self.test_site(switch=False)
        self.assertFalse(p.test_stand_in_on())  # the test site alone is not enough
        self.frappe.conf['custom_hr_face_test_stand_in'] = 'yes'
        self.assertFalse(p.test_stand_in_on())  # only a real true
        self.frappe.conf['custom_hr_face_test_stand_in'] = True
        self.assertTrue(p.test_stand_in_on())
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.assertFalse(p.test_stand_in_on())  # never in production, whatever the site config says
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
        self.frappe.conf['cloud_test_copy'] = False
        self.assertFalse(p.test_stand_in_on())

    def test_only_for_made_up_accounts(self):
        p = self.m.phone
        self.test_site()
        self.assertTrue(p.test_stand_in_for(f'fake-load-supervisor01@{QA}'))
        self.assertTrue(p.test_stand_in_for(f'FAKE-SUPERVISOR@{QA.upper()}'))
        for user in ('real.person@company.example', f'x@{QA}.evil.example', f'{QA}@other.example', '', None):
            self.assertFalse(p.test_stand_in_for(user), user)

    def test_state_for_the_drift_check_is_yes_and_no_only(self):
        p = self.m.phone
        self.assertEqual(p.test_stand_in_state(), {'tier': self.env or '', 'switch': False, 'active': False})
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.frappe.conf['custom_hr_face_test_stand_in'] = True
        self.assertEqual(p.test_stand_in_state(), {'tier': 'production', 'switch': True, 'active': False})

    def register(self, user, der):
        p = self.m.phone
        saved = []
        self.patch(p, 'require_user', lambda: user)
        self.patch(p, 'needs_face_part', lambda u: True)
        self.patch(p, 'revoked_for', lambda **kw: False)
        self.patch(p, '_take_challenge', lambda u, d: b'challenge')
        self.patch(p, '_phone', lambda u, d: None)
        self.patch(p, '_save', saved.append)
        self.patch(p, 'answer_state', lambda doc, limits=None: {'phone_state': {'state': doc.state}})
        self.patch(p, 'current_revocations', lambda limits=None: self.fail('a stand-in never reads Google\'s list'))
        self.frappe.get_doc = lambda values: Doc(values)
        chain = json.dumps([base64.b64encode(der).decode()])
        return p.register('a' * 24, chain), saved

    def test_a_made_up_phone_is_registered_and_marked(self):
        p = self.m.phone
        self.test_site()
        answer, saved = self.register(f'fake-load-supervisor01@{QA}', self_signed())
        doc = saved[0]
        self.assertEqual(answer['phone_state'], {'state': 'Active'})
        self.assertEqual((doc.state, doc.face_granted, doc.attestation_code, doc.key_kind),
                         ('Active', 1, p.STAND_IN_CODE, 'EC'))
        self.assertTrue(doc.public_key and len(doc.key_sha256) == 64)
        self.assertEqual(self.frappe.local.response['attestation_code'], p.STAND_IN_CODE)
        self.assertTrue(any('test stand-in' in str(line) for line in self.logged))

    def test_a_real_person_still_needs_the_hardware_check_on_the_test_site(self):
        p = self.m.phone
        self.test_site()
        self.patch(p, '_attestation_config', lambda: (_ for _ in ()).throw(Refused('real check reached')))
        with self.assertRaises(Refused) as caught:
            self.register('real.person@company.example', self_signed())
        self.assertIn('real check reached', str(caught.exception))

    def test_off_the_test_site_the_real_check_runs_for_made_up_accounts_too(self):
        p = self.m.phone
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.frappe.conf.update(cloud_test_copy=True, custom_hr_face_test_stand_in=True)
        self.patch(p, '_attestation_config', lambda: (_ for _ in ()).throw(Refused('real check reached')))
        with self.assertRaises(Refused):
            self.register(f'fake-load-supervisor01@{QA}', self_signed())

    def test_a_key_the_server_cannot_seal_to_is_refused(self):
        self.test_site()
        self.frappe.local.response.clear()
        try:
            self.register(f'fake-load-supervisor01@{QA}', self_signed('p384'))
        except Refused:
            pass
        self.assertEqual(self.frappe.local.response.get('code'), 'phone_key_unsupported')


class ProductionRefuses(unittest.TestCase):
    def setUp(self):
        self.installed = 'frappe' not in sys.modules
        if self.installed:  # this class runs on its own Frappe stand-in once the harness above has removed its own
            sys.modules['frappe'] = types.ModuleType('frappe')
            sys.modules['frappe'].conf = {}

    def tearDown(self):
        if self.installed:
            sys.modules.pop('frappe', None)

    def test_the_production_profile_cannot_carry_the_switch(self):
        from erpnext_drive_integrations.operations import bootstrap
        self.assertIn('custom_hr_face_test_stand_in', bootstrap.TEST_ONLY_SETTINGS)
        with tempfile.TemporaryDirectory() as folder:
            site_config = Path(folder) / 'site_config.json'
            site_config.write_text('{}')
            profile = Path(folder) / 'profile.json'
            profile.write_text(json.dumps({'tier': 'production', 'host_name': 'https://erp.example',
                                           'sso_url': 'https://sso.example', 'issuer': 'https://sso.example/o/',
                                           'site_settings': {'custom_hr_face_test_stand_in': True}}))
            old = os.environ.get('CLOUD_DEPLOYMENT_TIER')
            os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
            frappe = bootstrap.frappe
            saved = getattr(frappe, 'get_site_path', None)
            frappe.get_site_path = lambda name: str(site_config)
            try:
                with self.assertRaises(RuntimeError) as caught:
                    bootstrap.configure(str(profile))
            finally:
                if old is None:
                    os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)
                else:
                    os.environ['CLOUD_DEPLOYMENT_TIER'] = old
                if saved is None:
                    del frappe.get_site_path
                else:
                    frappe.get_site_path = saved
            self.assertIn('test-site-only', str(caught.exception))
            self.assertEqual(site_config.read_text(), '{}')  # nothing written


class DriftCheck(unittest.TestCase):
    def setUp(self):
        import drift_check
        self.dc = drift_check
        self.saved = drift_check.run

    def tearDown(self):
        self.dc.run = self.saved

    def fake(self, state):
        calls = []

        def run(args):
            calls.append(args)
            if args[:2] == ['docker', 'ps']:
                return 'prod-erp-backend-1\nother\n'
            return 'some bench line\n' + json.dumps(state) + '\n'
        self.dc.run = run
        return calls

    def test_a_switch_on_production_is_drift(self):
        calls = self.fake({'tier': 'production', 'switch': True, 'active': False})
        problems = []
        rows, drift = self.dc.test_only_settings({'test_only_settings': [{'container': 'prod-erp-backend',
                                                                           'site': 'erp.example'}]}, problems)
        self.assertEqual(drift, ['erp.example carries the test-only stand-in for the phone hardware check'])
        self.assertEqual(rows[0]['stand_in_switch'], True)
        self.assertEqual(calls[1][:3], ['docker', 'exec', 'prod-erp-backend-1'])
        self.assertIn(self.dc.STAND_IN_STATE, calls[1])
        self.assertEqual(problems, [])

    def test_clean_and_bad_names(self):
        self.fake({'tier': 'production', 'switch': False, 'active': False})
        problems = []
        rows, drift = self.dc.test_only_settings({'test_only_settings': [
            {'container': 'prod-erp-backend', 'site': 'erp.example'}, {'container': 'x;rm', 'site': 'erp'}]}, problems)
        self.assertEqual(drift, [])
        self.assertEqual(len(problems), 1)
        self.assertIn('error', rows[1])

    def test_check_reports_it(self):
        self.assertIn('test_only_settings(config, problems)', (ROOT / 'tools' / 'drift_check.py').read_text())


# ---------- 13. pay records ----------

class PayPrivacy(Harness):
    def setUp(self):
        super().setUp()
        f = self.frappe
        f.db.escape = lambda value: "'" + str(value).replace("'", "''") + "'"
        self.employees = {'pm@x': ['EMP-PM'], 'worker@x': ['EMP-W'], 'nobody@x': []}
        f.get_all = lambda doctype, filters=None, pluck=None, **kw: (
            self.employees.get(filters['user_id'], []) if doctype == 'Employee' else [])

    def test_the_same_list_as_the_hooks(self):
        hooks = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'hooks.py').read_text(encoding='utf-8')
        listed = hooks.split('for _doctype in (', 1)[1].split(')', 1)[0]
        self.assertEqual(tuple(x.strip().strip('"') for x in listed.split(',')), self.m.pay.PAY_DOCTYPES)
        self.assertIn('pay_privacy.query', hooks)
        self.assertIn('pay_privacy.has_permission', hooks)

    def test_a_manager_lists_only_their_own(self):
        pay = self.m.pay
        self.frappe.roles = {'pm@x': {'Employee', 'Leave Approver', 'Field Attendance Approver'}}
        self.assertEqual(pay.query('pm@x', doctype='Salary Slip'), "`tabSalary Slip`.`employee` in ('EMP-PM')")
        self.assertEqual(pay.query('pm@x', doctype='Additional Salary'),
                         "`tabAdditional Salary`.`employee` in ('EMP-PM')")
        self.assertEqual(pay.query('nobody@x', doctype='Salary Slip'), '1=0')

    def test_hr_and_the_admin_are_not_narrowed(self):
        pay = self.m.pay
        self.frappe.roles = {'hr@x': {'HR User'}, 'head@x': {'HR Manager'}, 'admin@x': {'System Manager'}}
        for user in ('hr@x', 'head@x', 'admin@x', 'Administrator'):
            self.assertEqual(pay.query(user, doctype='Salary Slip'), '', user)
            self.assertIs(pay.has_permission(Doc(doctype='Salary Slip', employee='EMP-W'), 'read', user), True, user)

    def test_a_manager_cannot_open_a_report_s_slip(self):
        pay = self.m.pay
        self.frappe.roles = {'pm@x': {'Employee'}, 'worker@x': {'Employee'}}
        slip = Doc(doctype='Salary Slip', employee='EMP-W')
        self.assertIs(pay.has_permission(slip, 'read', 'pm@x'), False)
        self.assertIs(pay.has_permission(slip, 'read', 'worker@x'), True)  # True, not None: Frappe denies on falsy
        self.assertIs(pay.has_permission(Doc(doctype='Salary Slip'), 'read', 'worker@x'), False)
        self.assertIs(pay.has_permission(slip, 'read', 'Guest'), False)

    def test_an_odd_employee_name_is_escaped(self):
        self.employees['odd@x'] = ["EMP-'1"]
        self.frappe.roles = {'odd@x': {'Employee'}}
        self.assertEqual(self.m.pay.query('odd@x', doctype='Salary Slip'), "`tabSalary Slip`.`employee` in ('EMP-''1')")


    def test_the_pay_doctypes_the_employee_role_reads(self):
        """Frappe HR v16.60.0: the Employee role reads these, so the "reports to" tree opens them (checked 1 December
        2026 against the pinned release); Employee Advance stays out (its Expense Approver must read it)."""
        for doctype in ('Salary Slip', 'Salary Structure Assignment', 'Employee Tax Exemption Declaration',
                        'Employee Tax Exemption Proof Submission', 'Employee Benefit Application',
                        'Employee Benefit Claim', 'Salary Withholding', 'Employee Incentive', 'Retention Bonus',
                        'Leave Encashment'):
            self.assertIn(doctype, self.m.pay.PAY_DOCTYPES)
        self.assertNotIn('Employee Advance', self.m.pay.PAY_DOCTYPES)

    def test_a_manager_cannot_submit_or_delete_a_report_s_declaration(self):
        pay = self.m.pay
        self.frappe.roles = {'pm@x': {'Employee'}}
        declaration = Doc(doctype='Employee Tax Exemption Declaration', employee='EMP-W')
        for ptype in ('read', 'write', 'create', 'submit', 'cancel', 'delete'):
            self.assertIs(pay.has_permission(declaration, ptype, 'pm@x'), False, ptype)
        own = Doc(doctype='Employee Tax Exemption Declaration', employee='EMP-PM')
        self.assertIs(pay.has_permission(own, 'submit', 'pm@x'), True)  # one's own, as Frappe HR allows


# ---------- custom_hr/permissions.has_permission: Frappe sends `ptype` ----------

class FieldRecordPermissions(Harness):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import permissions
        cls.m.perms = permissions

    def setUp(self):
        super().setUp()
        p = self.m.perms
        self.patch(p, 'is_manager', lambda user: user == 'admin@x')
        self.patch(p, 'site_ids', lambda user, role=None: ['SITE-1'] if user in ('sup@x', 'admin@x') else [])
        self.patch(p, 'entry_access', lambda doc, user: user in ('sup@x', 'admin@x'))
        from erpnext_drive_integrations.custom_hr import attendance_exception
        self.patch(attendance_exception, 'may_see_entry', lambda name, user: False)

    def check(self, doc, user, **kw):
        """As Frappe 16 calls a controller hook: frappe.call(method, doc=doc, ptype=..., user=..., debug=...), which
        passes only the names the function takes."""
        return self.m.perms.has_permission(doc=doc, user=user, **kw)

    def test_frappe_s_keyword_reaches_the_function(self):
        import inspect
        self.assertIn('ptype', inspect.signature(self.m.perms.has_permission).parameters)

    def test_reading_follows_the_sites(self):
        for doctype in ('Field Worker Assignment', 'Field Shift Allocation', 'Field Assignment Event'):
            doc = Doc(doctype=doctype, site='SITE-1')
            for ptype in (None, 'read', 'select', 'print', 'report', 'export'):
                self.assertIs(self.check(doc, 'sup@x', ptype=ptype), True, (doctype, ptype))
                self.assertIs(self.check(doc, 'other@x', ptype=ptype), False, (doctype, ptype))
        self.assertIs(self.check(Doc(doctype='Field Site', name='SITE-1'), 'sup@x', ptype='read'), True)

    def test_nothing_is_written_through_frappe_s_forms(self):
        """Before the fix these were judged as reads: a supervisor 'could' write their site's records as far as this
        hook went (role permissions and the controlled records still refused it)."""
        for doctype in ('Field Attendance Entry', 'Field Worker Assignment', 'Field Shift Allocation',
                        'Field Assignment Event', 'Field Face Capture'):
            doc = Doc(doctype=doctype, site='SITE-1', captured_by='sup@x')
            for ptype in ('write', 'create', 'delete', 'submit', 'cancel', 'amend', 'share', 'email', 'import'):
                for user in ('sup@x', 'admin@x'):
                    self.assertIs(self.check(doc, user, ptype=ptype), False, (doctype, ptype, user))

    def test_the_admin_keeps_the_site_form_only(self):
        site = Doc(doctype='Field Site', name='SITE-1')
        self.assertIs(self.check(site, 'admin@x', ptype='write'), True)
        self.assertIs(self.check(site, 'admin@x', ptype='create'), True)
        for ptype in ('delete', 'submit', 'cancel', 'share'):
            self.assertIs(self.check(site, 'admin@x', ptype=ptype), False, ptype)
        self.assertIs(self.check(site, 'sup@x', ptype='write'), False)

    def test_the_old_keyword_still_counts_and_a_guest_gets_nothing(self):
        doc = Doc(doctype='Field Worker Assignment', site='SITE-1')
        self.assertIs(self.check(doc, 'sup@x', permission_type='write'), False)
        self.assertIs(self.check(doc, 'Guest', ptype='read'), False)


class LoadTool(unittest.TestCase):
    def test_refuses_plain_http_and_never_prints_a_key(self):
        import load_test_field
        with self.assertRaises(SystemExit):
            load_test_field.main(['--base', 'http://test.example', '--keys', 'none.json'])
        text = (ROOT / 'tools' / 'load_test_field.py').read_text(encoding='utf-8')
        self.assertNotIn('print(self.auth', text)
        self.assertNotIn("print(u['api_secret']", text)

    def test_the_report(self):
        import io
        import load_test_field
        out = io.StringIO()
        load_test_field.report({'face_sync': [(10.0, 200, '200'), (30.0, 500, 'ServerError'), (20.0, 200, '200')]}, out)
        line = out.getvalue()
        self.assertIn('n=  3 errors=  1', line)
        self.assertIn('"ServerError": 1', line)

    def test_a_self_signed_key_the_server_accepts(self):
        import load_test_field
        from erpnext_drive_integrations.custom_hr import face_crypto
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        der = base64.b64decode(load_test_field.self_signed_chain()[0])
        spki = x509.load_der_x509_certificate(der).public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.assertEqual(face_crypto.key_kind(spki), 'EC')


if __name__ == '__main__':
    unittest.main()
