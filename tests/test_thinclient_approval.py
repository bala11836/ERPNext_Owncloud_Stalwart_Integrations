"""P234 (owner, 13 December 2026): a thin client approved from the phone app.

Three parts, each with the real module: the approval service next to the control server (it gives tag:thinclient and
nothing else, to the node whose screen was scanned, only for the ERP), the ERP's rules (the QR code, its age, the
service's settings) and the ERP's call on a fake site (the role, the signed-decision guard, the daily limit, the log,
every refusal). Headscale and the presence guard are faked; the typed-code path is tested in test_private_network.py.
"""
import datetime
import hashlib
import importlib
import importlib.util
import io
import json
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SERVICE_FILE = ROOT / 'integrations' / 'headscale' / 'thinclient_approval.py'
UNIT = ROOT / 'integrations' / 'headscale' / 'systemd' / 'headscale-thinclient-approval.service'


def load_service():
    spec = importlib.util.spec_from_file_location('thinclient_approval_service', SERVICE_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = load_service()
from erpnext_drive_integrations.private_network import thinclient_approval as rules  # noqa: E402

API_KEY = 'hskey-api-' + 'a' * 40
TOKEN = 'tok_' + 'b' * 44
CODE = 'LAzpnEyHxUd6DONgq7bDVkLW'
MKEY = '185f9df460a383c487f43f14e18c1750'
FULL_MKEY = 'mkey:' + MKEY + 'c5' * 16
NOW = datetime.datetime(2026, 12, 13, 6, 0, tzinfo=datetime.timezone.utc)


def service_config(**extra):
    folder = Path(tempfile.mkdtemp())
    (folder / 'headscale-api-key').write_text(API_KEY + '\n', encoding='utf-8')
    (folder / 'erp-token-sha256').write_text(hashlib.sha256(TOKEN.encode()).hexdigest(), encoding='utf-8')
    env = {'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9, 172.18.0.4',
           'HEADSCALE_URL': 'http://100.64.0.5:8085', 'THINCLIENT_NAME_PREFIX': 'tc'}
    env.update(extra)
    return svc.settings(env, str(folder)), folder


class FakeHeadscale:
    """Headscale's REST API as the service uses it: register gives the node of the waiting request."""

    def __init__(self, node=None, register_error=None):
        self.node = node if node is not None else {'id': '23', 'machineKey': FULL_MKEY, 'name': 'tc-a1b2c3',
                                                   'givenName': 'tc-a1b2c3', 'tags': [], 'user': {'name': 'x'}}
        self.register_error = register_error
        self.calls = []

    def call(self, method, path, body=None, query=None):
        self.calls.append((method, path, body, query))
        if path == 'auth/register':
            if self.register_error:
                raise svc.Refused(self.register_error, 'headscale_refused', 'x')
            return {'node': dict(self.node)}
        return {'node': dict(self.node)}


class Counter:
    def __init__(self, count=0):
        self.count = count

    def today(self, now):
        return now.strftime('%Y-%m-%d'), self.count

    def add(self, now):
        self.count += 1
        return self.count


class ServiceSettings(unittest.TestCase):
    def test_defaults_and_no_secret_in_the_environment(self):
        config, _ = service_config()
        self.assertEqual((config['port'], config['per_day'], config['expiry_days'], config['user']),
                         (8087, 100, 30, 'thinclient-approvals'))
        self.assertEqual(config['api_key'], API_KEY)
        self.assertEqual([str(a) for a in config['allow']], ['100.64.0.9', '172.18.0.4'])

    def test_ranges_and_refusals(self):
        for bad in ({'APPROVAL_BIND': '0.0.0.0'}, {'APPROVAL_BIND': ''}, {'APPROVAL_ALLOW_FROM': ''},
                    {'APPROVAL_ALLOW_FROM': 'erp.example.com'}, {'APPROVALS_PER_DAY_MAX': '0'},
                    {'APPROVALS_PER_DAY_MAX': '101'}, {'APPROVAL_PORT': '80'}, {'HEADSCALE_URL': 'http://vpn.example.com'},
                    {'HEADSCALE_URL': 'https://vpn.example.com/api'}, {'HEADSCALE_USER': 'a b'},
                    {'THINCLIENT_NAME_PREFIX': 'TC'}, {'HEADSCALE_THINCLIENT_EXPIRY_DAYS': '366'}):
            with self.assertRaises(svc.SettingsError, msg=bad):
                service_config(**bad)
        _, folder = service_config()
        (folder / 'erp-token-sha256').write_text('not a digest', encoding='utf-8')
        with self.assertRaises(svc.SettingsError):
            svc.settings({'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9',
                          'HEADSCALE_URL': 'http://100.64.0.5:8085'}, str(folder))
        with self.assertRaises(svc.SettingsError) as missing:
            svc.settings({'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9',
                          'HEADSCALE_URL': 'http://100.64.0.5:8085'}, str(folder / 'none'))
        self.assertNotIn(API_KEY, str(missing.exception))

    def test_the_unit_holds_the_secrets_as_credentials_and_allows_no_network_by_default(self):
        unit = UNIT.read_text(encoding='utf-8')
        for line in ('DynamicUser=yes', 'IPAddressDeny=any', 'NoNewPrivileges=yes', 'ProtectSystem=strict',
                     'LoadCredential=headscale-api-key:', 'LoadCredential=erp-token-sha256:',
                     'StateDirectory=headscale-thinclient-approval', 'CapabilityBoundingSet=\n'):
            self.assertIn(line, unit)
        self.assertNotIn('Environment=HEADSCALE_API', unit)


class ServiceApproves(unittest.TestCase):
    def setUp(self):
        self.config, _ = service_config()
        self.log = mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)

    def test_a_waiting_thin_client_gets_the_thin_client_tag_and_its_expiry(self):
        hs, counter = FakeHeadscale(), Counter()
        out = svc.approve(self.config, hs, counter, CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual(out, {'ok': True, 'node_id': '23', 'name': 'tc-a1b2c3', 'until': '2027-01-12',
                               'approved_today': 1})
        self.assertEqual(hs.calls[0], ('POST', 'auth/register',
                                       {'user': 'thinclient-approvals', 'authId': 'hskey-authreq-' + CODE}, None))
        self.assertEqual(hs.calls[1], ('POST', 'node/23/tags', {'tags': ['tag:thinclient']}, None))
        self.assertEqual(hs.calls[2], ('POST', 'node/23/expire', None, {'expiry': '2027-01-12T06:00:00Z'}))
        self.assertNotIn(CODE, ' '.join(str(c) for c in self.log.call_args_list))

    def test_only_the_thin_client_tag_is_ever_given(self):
        # no request field names a tag, and a request that adds one is refused before Headscale is asked
        with self.assertRaises(svc.Refused) as refused:
            svc.request_fields(json.dumps({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3',
                                           'tags': ['tag:admin']}).encode())
        self.assertEqual(refused.exception.code, 'bad_request')
        hs = FakeHeadscale()
        svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        given = [c[2]['tags'] for c in hs.calls if c[1].endswith('/tags')]
        self.assertEqual(given, [['tag:thinclient']])
        self.assertEqual(svc.TAG, 'tag:thinclient')
        source = SERVICE_FILE.read_text(encoding='utf-8')
        self.assertEqual(source.count("'tag:"), 1, 'one tag in the whole service')

    def test_another_device_behind_the_code_is_removed(self):
        hs = FakeHeadscale(node={'id': '24', 'machineKey': 'mkey:' + 'f' * 64, 'name': 'tc-a1b2c3', 'tags': []})
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual(refused.exception.code, 'key_mismatch')
        self.assertEqual([c[:2] for c in hs.calls], [('POST', 'auth/register'), ('DELETE', 'node/24')])

    def test_not_a_thin_client_is_refused_and_undone(self):
        cases = ({'name': 'laptop-7'}, {'name': 'tc-a1b2c4'}, {'tags': ['tag:admin']},
                 {'tags': ['tag:thinclient', 'tag:server']})
        for change in cases:
            node = dict(FakeHeadscale().node, **change)
            hs = FakeHeadscale(node=node)
            with self.assertRaises(svc.Refused, msg=change) as refused:
                svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
            self.assertEqual(refused.exception.code, 'not_a_thin_client')
            undo = hs.calls[-1][:2]
            self.assertEqual(undo, ('POST', 'node/23/expire') if node['tags'] else ('DELETE', 'node/23'), change)
            self.assertFalse(any(c[1].endswith('/tags') for c in hs.calls), 'never tagged')
        hs = FakeHeadscale()
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(), CODE, MKEY, 'phone-a1b2c3', NOW)
        self.assertEqual((refused.exception.code, hs.calls), ('not_a_thin_client', []))

    def test_an_expired_thin_client_is_approved_again(self):
        node = dict(FakeHeadscale().node, tags=['tag:thinclient'], name='tc-a1b2c3-weak')
        out = svc.approve(self.config, FakeHeadscale(node=node), Counter(), CODE, MKEY, 'tc-a1b2c3-weak', NOW)
        self.assertEqual(out['name'], 'tc-a1b2c3-weak')

    def test_an_unknown_code_and_the_services_own_daily_limit(self):
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, FakeHeadscale(register_error=500), Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual((refused.exception.status, refused.exception.code), (404, 'unknown_code'))
        hs = FakeHeadscale()
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(100), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual((refused.exception.code, hs.calls), ('daily_limit', []))

    def test_the_counter_starts_again_each_day(self):
        counter = svc.Counter(str(Path(tempfile.mkdtemp()) / 'count.json'))
        self.assertEqual(counter.today(NOW)[1], 0)
        counter.add(NOW)
        counter.add(NOW)
        self.assertEqual(counter.today(NOW)[1], 2)
        self.assertEqual(counter.today(NOW + datetime.timedelta(days=1))[1], 0)


class ServiceOverHttp(unittest.TestCase):
    """The running service on the loopback: only the ERP's address with the ERP's token, only POST /approve."""

    def start(self, allow):
        config, _ = service_config(APPROVAL_BIND='127.0.0.1', APPROVAL_ALLOW_FROM=allow)
        self.hs = FakeHeadscale()
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)
        from http.server import HTTPServer
        server = HTTPServer(('127.0.0.1', 0), svc.handler(config, self.hs, Counter()))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f'http://127.0.0.1:{server.server_address[1]}'

    def post(self, body, token=TOKEN, path='/approve', method='POST'):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method=method,
                                         headers={'Authorization': 'Bearer ' + token,
                                                  'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_the_erp_approves(self):
        self.start('127.0.0.1')
        status, body = self.post({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
        self.assertEqual((status, body['ok'], body['node_id']), (200, True, '23'))

    def test_a_wrong_token_or_another_address_or_another_path_does_nothing(self):
        self.start('127.0.0.1')
        self.assertEqual(self.post({'code': CODE}, token='wrong-token-' + 'x' * 30), (401, {'ok': False,
                                                                                          'code': 'unauthorised'}))
        self.assertEqual(self.post({}, path='/register')[0], 404)
        self.assertEqual(self.post({}, method='PUT')[0], 405)
        self.assertEqual(self.post({'code': CODE, 'machine_key': MKEY})[1]['code'], 'bad_request')
        self.assertEqual(self.hs.calls, [])
        with urllib.request.urlopen(self.base + '/healthz', timeout=5) as answer:
            self.assertEqual(json.loads(answer.read()), {'ok': True})

    def test_only_from_the_erps_address(self):
        self.start('100.64.0.9')
        status, body = self.post({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
        self.assertEqual((status, body['code']), (403, 'not_allowed_from'))
        self.assertEqual(self.hs.calls, [])


class Rules(unittest.TestCase):
    QR = f'UFTC1:{CODE}:{MKEY}:1797134880:tc-a1b2c3'

    def test_the_qr_code(self):
        self.assertEqual(rules.parse_qr(self.QR), {'code': CODE, 'machine_key': MKEY, 'time': 1797134880,
                                                   'name': 'tc-a1b2c3'})
        for bad in ('', None, 'https://example.com', self.QR.replace('UFTC1', 'UFTC2'), self.QR + ':x',
                    self.QR.replace(MKEY, MKEY[:-1]), self.QR.replace('tc-a1b2c3', 'TC'), 'U' * 400, 42):
            with self.assertRaises(rules.RuleError, msg=bad) as refused:
                rules.parse_qr(bad)
            self.assertEqual(refused.exception.code, 'not_a_thin_client')

    def test_the_codes_age(self):
        parsed = rules.parse_qr(self.QR)
        self.assertEqual(rules.check_age(parsed, 1797134880 + 600, 10), 600)
        for now, minutes, code in ((1797134880 + 601, 10, 'code_expired'), (1797134880 + 121, 2, 'code_expired'),
                                   (1797134880 - 121, 10, 'code_time_wrong')):
            with self.assertRaises(rules.RuleError) as refused:
                rules.check_age(parsed, now, minutes)
            self.assertEqual(refused.exception.code, code)
        self.assertEqual(rules.check_age(parsed, 1797134880 - 120, 10), 0)

    def test_the_service_settings(self):
        self.assertIsNone(rules.service_config(None))
        self.assertIsNone(rules.service_config({'enabled': False, 'url': 'x'}))
        self.assertEqual(rules.service_config({'url': 'http://100.64.0.5:8087/', 'token': TOKEN}),
                         {'url': 'http://100.64.0.5:8087', 'token': TOKEN})
        for bad in ({'url': 'http://example.com:8087', 'token': TOKEN}, {'url': 'http://127.0.0.1:8087', 'token': TOKEN},
                    {'url': 'https://approve.example.com/x', 'token': TOKEN}, {'url': 'http://100.64.0.5:8087'},
                    {'url': 'http://100.64.0.5:8087', 'token': 'short'}, 'x'):
            with self.assertRaises(rules.RuleError, msg=bad) as refused:
                rules.service_config(bad)
            self.assertNotIn(TOKEN, str(refused.exception))

    def test_the_client_names_the_services_refusals(self):
        def opener_for(status, body):
            def opener(request, timeout=None):
                self.assertEqual(request.get_header('Authorization'), 'Bearer ' + TOKEN)
                self.assertEqual(json.loads(request.data), {'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
                if status != 200:
                    raise urllib.error.HTTPError(request.full_url, status, 'x', {}, io.BytesIO(json.dumps(body).encode()))
                return io.BytesIO(json.dumps(body).encode())
            return opener
        config = {'url': 'http://100.64.0.5:8087', 'token': TOKEN}
        parsed = rules.parse_qr(self.QR)
        out = rules.Service(config, opener_for(200, {'ok': True, 'node_id': '23', 'name': 'tc-a1b2c3',
                                                     'until': '2027-01-12'})).approve(parsed)
        self.assertEqual(out, {'node_id': '23', 'name': 'tc-a1b2c3', 'until': '2027-01-12'})
        for status, code, want in ((404, 'unknown_code', 'unknown_code'), (409, 'key_mismatch', 'key_mismatch'),
                                   (409, 'not_a_thin_client', 'not_a_thin_client'), (429, 'daily_limit', 'daily_limit'),
                                   (401, 'unauthorised', 'approval_service_error'),
                                   (502, 'headscale_unreachable', 'approval_service_error')):
            with self.assertRaises(rules.RuleError) as refused:
                rules.Service(config, opener_for(status, {'ok': False, 'code': code})).approve(parsed)
            self.assertEqual(refused.exception.code, want)
            self.assertNotIn(TOKEN, str(refused.exception))


class Refused(Exception):
    pass


def fake_frappe(conf, roles, user='approver@example.com'):
    frappe = types.ModuleType('frappe')
    frappe.conf = conf
    frappe.session = types.SimpleNamespace(user=user)
    frappe.local = types.SimpleNamespace(response={})
    frappe.PermissionError = type('PermissionError', (Refused,), {})
    frappe.ValidationError = type('ValidationError', (Refused,), {})
    frappe.logs, frappe.committed, frappe.errors, frappe.roles_made, frappe.sql = [], [], [], [], []

    def throw(message, kind=None):
        raise (kind or Refused)(message)
    frappe.throw = throw
    frappe.get_roles = lambda user=None: list(roles)
    frappe.whitelist = lambda **_: (lambda fn: fn)
    frappe.log_error = lambda title=None, message=None: frappe.errors.append(title)
    frappe.utils = types.SimpleNamespace(today=lambda: '2026-12-13')

    class Doc(dict):
        def insert(self, ignore_permissions=False):
            (frappe.logs if self['doctype'] == 'Activity Log' else frappe.roles_made).append(dict(self))
            frappe.pending.append(dict(self))
            return self
    frappe.pending = []
    frappe.get_doc = lambda data: Doc(data)

    def rollback():
        frappe.logs[:] = [row for row in frappe.logs if row in frappe.committed]
    frappe.db = types.SimpleNamespace(
        exists=lambda doctype, name=None: False,
        count=lambda doctype, filters: sum(1 for row in frappe.logs if row['status'] == 'Success'
                                           and row['subject'].startswith('Thin client approval: approved: ')),
        sql=lambda query, values=None: (frappe.sql.append(query), [[1]])[1],
        rollback=rollback,
        commit=lambda: frappe.committed.extend(row for row in frappe.logs if row not in frappe.committed))
    return frappe


CONF = {'cloud_thinclient_approval': {'url': 'http://100.64.0.5:8087', 'token': TOKEN}}


class ErpCall(unittest.TestCase):
    """approve_thinclient on a fake site, with the real module, the real request_log.refuse and app_settings."""

    def load(self, roles=(rules.ROLE,), conf=CONF, settings=None, now=1797134880 + 30):
        self.frappe = fake_frappe(conf, roles)
        sys.modules['frappe'] = self.frappe
        self.addCleanup(sys.modules.pop, 'frappe', None)
        for name in ('erpnext_drive_integrations.private_network.phone_approval',
                     'erpnext_drive_integrations.custom_hr.request_log',
                     'erpnext_drive_integrations.private_network.api'):
            sys.modules.pop(name, None)
            self.addCleanup(sys.modules.pop, name, None)
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.private_network as package
        for attr in ('phone_approval', 'api'):
            package.__dict__.pop(attr, None)
        custom_hr.__dict__.pop('request_log', None)
        module = importlib.import_module('erpnext_drive_integrations.private_network.phone_approval')
        from erpnext_drive_integrations.custom_hr import app_settings, request_log
        # request_log.once keeps a call once per request ID in the database; here it simply carries the call out.
        mock.patch.object(request_log, 'once', lambda method, request_id, action, **kw: action()).start()
        values = dict(app_settings.DEFAULTS, **(settings or {}))
        mock.patch.object(app_settings, 'value', lambda key: values[key]).start()
        mock.patch.object(module.time, 'time', return_value=now).start()
        self.addCleanup(mock.patch.stopall)
        # P172 and P217's guard, faked: called once with 'approve', after the role and the site's setup.
        self.guard_calls, self.guard_refuses = [], None
        presence = types.ModuleType('erpnext_drive_integrations.custom_hr.presence')

        def guard(action, *args, **kwargs):
            self.guard_calls.append(action)
            if self.guard_refuses:
                request_log.refuse('signature', self.guard_refuses, self.frappe.ValidationError)
        presence.guard = guard
        sys.modules['erpnext_drive_integrations.custom_hr.presence'] = presence
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.presence', None)
        custom_hr.presence = presence
        self.addCleanup(custom_hr.__dict__.pop, 'presence', None)
        self.service_calls = []
        self.service_answer = {'node_id': '23', 'name': 'tc-a1b2c3', 'until': '2027-01-12'}

        class Service:
            def __init__(inner, config):
                inner.config = config

            def approve(inner, parsed):
                self.service_calls.append((inner.config, parsed))
                if isinstance(self.service_answer, Exception):
                    raise self.service_answer
                return dict(self.service_answer)
        module._service = Service
        return module

    QR = f'UFTC1:{CODE}:{MKEY}:1797134880:tc-a1b2c3'

    def refused(self, module, code, qr=None):
        with self.assertRaises(Refused):
            module.approve_thinclient(qr or self.QR, 'r' * 20)
        self.assertEqual(self.frappe.local.response.get('code'), code)
        row = self.frappe.logs[-1]
        self.assertEqual((row['status'], row['user']), ('Failed', 'approver@example.com'))
        self.assertTrue(row['subject'].startswith(f'Thin client approval: {code}: '), row['subject'])
        self.assertIn(row, self.frappe.committed, 'a refused attempt is kept')
        return row

    def test_approved_and_logged(self):
        module = self.load()
        out = module.approve_thinclient(self.QR, 'r' * 20)
        self.assertEqual(out, {'ok': True, 'name': 'tc-a1b2c3', 'node_id': '23', 'until': '2027-01-12',
                               'approved_today': 1, 'per_day': 10})
        self.assertEqual(self.guard_calls, ['approve'])
        config, parsed = self.service_calls[0]
        self.assertEqual(config, {'url': 'http://100.64.0.5:8087', 'token': TOKEN})
        self.assertEqual(parsed['name'], 'tc-a1b2c3')
        row = self.frappe.logs[-1]
        self.assertEqual((row['subject'], row['status'], row['user']),
                         ('Thin client approval: approved: tc-a1b2c3', 'Success', 'approver@example.com'))
        self.assertEqual(json.loads(row['content'])['node_id'], '23')
        self.assertNotIn(CODE, row['content'], 'the code is never logged')
        self.assertNotIn(TOKEN, json.dumps(self.frappe.logs))
        self.assertTrue(any('GET_LOCK' in q for q in self.frappe.sql) and any('RELEASE_LOCK' in q for q in self.frappe.sql))

    def test_without_the_role_nothing_is_checked_further(self):
        module = self.load(roles=('System Manager', 'HR Manager'))
        self.refused(module, 'not_allowed')
        self.assertEqual((self.guard_calls, self.service_calls), ([], []))

    def test_the_built_in_administrator_is_refused(self):
        module = self.load()
        self.frappe.session.user = 'Administrator'
        with self.assertRaises(self.frappe.PermissionError):
            module.approve_thinclient(self.QR, 'r' * 20)
        self.assertEqual((self.guard_calls, self.service_calls), ([], []))

    def test_not_set_up_on_this_site(self):
        for conf in ({}, {'cloud_thinclient_approval': {'enabled': False}},
                     {'cloud_thinclient_approval': {'url': 'http://example.com', 'token': TOKEN}}):
            module = self.load(conf=conf)
            self.refused(module, 'not_available')
            self.assertEqual(self.service_calls, [])

    def test_no_or_a_bad_signature_is_refused_by_the_guard(self):
        for code in ('signature_needed', 'signature_invalid', 'signature_expired', 'phone_only', 'no_check_in'):
            module = self.load()
            self.guard_refuses = code
            self.refused(module, code)
            self.assertEqual(self.service_calls, [], code)

    def test_not_a_thin_client(self):
        module = self.load()
        self.refused(module, 'not_a_thin_client', qr='https://example.com/anything')
        self.assertEqual(self.service_calls, [])
        module = self.load()
        self.service_answer = rules.RuleError('not ours', 'not_a_thin_client')
        row = self.refused(module, 'not_a_thin_client')
        self.assertEqual(row['subject'], 'Thin client approval: not_a_thin_client: tc-a1b2c3')

    def test_a_code_older_than_the_setting(self):
        module = self.load(now=1797134880 + 601)
        self.refused(module, 'code_expired')
        self.assertEqual(self.service_calls, [])
        module = self.load(now=1797134880 + 601, settings={'thinclient_code_minutes': 11})
        module.approve_thinclient(self.QR, 'r' * 20)
        module = self.load(now=1797134880 - 300)
        self.refused(module, 'code_time_wrong')

    def test_the_daily_limit(self):
        module = self.load(settings={'thinclient_approvals_per_day': 2})
        module.approve_thinclient(self.QR, 'r' * 20)
        self.frappe.committed.extend(self.frappe.logs)
        module.approve_thinclient(self.QR, 's' * 20)
        self.frappe.committed.extend(self.frappe.logs)
        self.refused(module, 'daily_limit')
        self.assertEqual(len(self.service_calls), 2)
        self.assertEqual(sum('RELEASE_LOCK' in q for q in self.frappe.sql), 3, 'the lock is released every time')

    def test_the_services_refusals_reach_the_app(self):
        for code in ('unknown_code', 'key_mismatch', 'daily_limit', 'approval_service_error'):
            module = self.load()
            self.service_answer = rules.RuleError('x', code)
            self.refused(module, code)

    def test_the_role_is_made_once(self):
        module = self.load()
        module.ensure_role()
        self.assertEqual(self.frappe.roles_made, [{'doctype': 'Role', 'role_name': 'Approves Thin Clients',
                                                   'desk_access': 0}])


class AdminSettings(unittest.TestCase):
    def test_defaults_and_ranges(self):
        from erpnext_drive_integrations.custom_hr import app_settings as a
        minutes, per_day = a.BY_KEY['thinclient_code_minutes'], a.BY_KEY['thinclient_approvals_per_day']
        self.assertEqual((minutes.default, minutes.low, minutes.high), (10, 2, 30))
        self.assertEqual((per_day.default, per_day.low, per_day.high), (10, 1, 100))
        for setting, good, bad in ((minutes, (2, 30, '15'), (1, 31, 'x', True)), (per_day, (1, 100), (0, 101, 2.5))):
            self.assertFalse(setting.owner_only or setting.phone, 'the admin sets it; the server applies it')
            for value in good:
                self.assertEqual(a.check(setting, value), int(value))
            for value in bad:
                with self.assertRaises(a.SettingError, msg=(setting.key, value)):
                    a.check(setting, value)


if __name__ == '__main__':
    unittest.main()
