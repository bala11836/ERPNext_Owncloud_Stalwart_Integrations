"""P196: the private network's Devices page. Its settings, who may act, the codes and confirmations, the calls to
the control server (Headscale v0.29's REST API, faked here), and the page's calls on a fake site with the real
module. The API key is never returned, shown or logged."""
import datetime
import io
import json
import sys
import types
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.private_network import headscale, rules  # noqa: E402

KEY = 'hs_' + 'k' * 40
RAW = {'base_url': 'https://vpn.example.com', 'api_key': KEY}


def node(ident, name, tags=('tag:thinclient',), online=True):
    return {'id': str(ident), 'givenName': name, 'name': name, 'user': {'name': 'admin'}, 'tags': list(tags),
            'ipAddresses': [f'100.100.0.{ident}'], 'online': online, 'lastSeen': '2026-12-07T04:00:00Z',
            'expiry': '2027-01-06T04:00:00Z', 'machineKey': 'mkey:secret', 'nodeKey': 'nodekey:secret'}


class Settings(unittest.TestCase):
    def test_off_unless_set(self):
        self.assertIsNone(rules.settings(None))
        self.assertIsNone(rules.settings({}))
        self.assertIsNone(rules.settings(RAW, {'private_network': False}))
        self.assertIsNone(rules.settings(dict(RAW, enabled=False)))

    def test_defaults_and_the_key_stays_out_of_what_the_page_sees(self):
        config = rules.settings(RAW)
        self.assertEqual(config['role'], 'System Manager')
        self.assertEqual(config['service_user'], 'admin')
        self.assertEqual(config['key_hours'], 1)
        self.assertEqual(config['thinclient_expiry_days'], 30)
        self.assertIn('tag:thinclient', config['tags'])
        self.assertNotIn('api_key', rules.public(config))
        self.assertNotIn(KEY, json.dumps(rules.public(config)))

    def test_ranges(self):
        for name, good, bad in (('thinclient_expiry_days', (1, 30, 365), (0, 366, '30', True)),
                                ('key_hours', (1, 24), (0, 25, 1.5))):
            for value in good:
                self.assertEqual(rules.settings(dict(RAW, **{name: value}))[name], value)
            for value in bad:
                with self.assertRaises(rules.SettingsError, msg=(name, value)):
                    rules.settings(dict(RAW, **{name: value}))

    def test_address_https_or_http_on_a_private_address(self):
        for url in ('https://vpn.example.com', 'https://vpn.example.com/', 'http://100.82.1.2:8085',
                    'http://10.0.0.5:8080'):
            self.assertTrue(rules.settings(dict(RAW, base_url=url)))
        for url in ('http://vpn.example.com', 'https://vpn.example.com/api', 'https://u:p@vpn.example.com',
                    'http://127.0.0.1:8080', 'http://8.8.8.8', 'ftp://vpn.example.com', '', None):
            with self.assertRaises(rules.SettingsError, msg=url):
                rules.settings(dict(RAW, base_url=url))

    def test_errors_never_repeat_the_key(self):
        for change in ({'api_key': 'short'}, {'tags': ['admin']}, {'role': 'x' * 200}, {'service_user': 'a b'}):
            with self.assertRaises(rules.SettingsError) as caught:
                rules.settings(dict(RAW, **change))
            self.assertNotIn(KEY, str(caught.exception))

    def test_only_the_role_may_manage(self):
        config = rules.settings(RAW)
        self.assertTrue(rules.may_manage(['System Manager'], config))
        self.assertFalse(rules.may_manage(['HR Manager'], config))
        self.assertFalse(rules.may_manage(['System Manager'], None))


class Codes(unittest.TestCase):
    def test_the_code_a_stick_shows(self):
        self.assertEqual(rules.auth_id('L0UD CCUT yW71 Tak7 QcHw 44TZ'), 'hskey-authreq-L0UDCCUTyW71Tak7QcHw44TZ')
        self.assertEqual(rules.auth_id('hskey-authreq-L0UDCCUTyW71'), 'hskey-authreq-L0UDCCUTyW71')
        for bad in ('', 'short', 'has;semicolon12', None, 5):
            self.assertIsNone(rules.auth_id(bad), bad)

    def test_confirmation_repeats_exactly(self):
        self.assertTrue(rules.confirmed('L0UD CCUT', 'L0UDCCUT'))
        self.assertTrue(rules.confirmed('thinclient-1a2b3c', 'thinclient-1a2b3c'))
        self.assertFalse(rules.confirmed('thinclient-1a2b3d', 'thinclient-1a2b3c'))
        self.assertFalse(rules.confirmed('', ''))
        self.assertFalse(rules.confirmed(None, 'x'))

    def test_node_ids_and_key_hours(self):
        config = rules.settings(RAW)
        self.assertEqual(rules.node_id(12), '12')
        self.assertIsNone(rules.node_id('12; drop'))
        self.assertEqual(rules.key_hours(None, config), 1)
        self.assertEqual(rules.key_hours('24', config), 24)
        self.assertIsNone(rules.key_hours(25, config))
        self.assertIsNone(rules.key_hours('x', config))

    def test_a_device_for_the_page_has_no_keys_and_shows_a_weak_pc(self):
        row = rules.device(node(3, 'thinclient-1a2b3c-weak'))
        self.assertTrue(row['weak_fingerprint'])
        self.assertNotIn('secret', json.dumps(row))
        self.assertFalse(rules.device(node(4, 'thinclient-1a2b3c'))['weak_fingerprint'])
        listed = rules.devices([node(1, 'b', online=False), node(2, 'a'), 'junk'])
        self.assertEqual([d['name'] for d in listed], ['a', 'b'])


class FakeAnswer:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self.body).encode()


class FakeServer:
    """The control server's REST API, as far as the page uses it."""

    def __init__(self):
        self.calls, self.nodes = [], {'1': node(1, 'thinclient-aaaaaa'), '2': node(2, 'phone-bbbbbb', ('tag:phone',))}
        self.fail = None

    def __call__(self, request, timeout=None):
        self.calls.append((request.get_method(), request.full_url, request.headers.get('Authorization'),
                           json.loads(request.data) if request.data else None))
        if self.fail:
            raise urllib.error.HTTPError(request.full_url, self.fail, 'x', {}, io.BytesIO(b'{"message":"no"}'))
        path = request.full_url.split('/api/v1/', 1)[1].split('?')[0]
        method = request.get_method()
        if method == 'GET' and path == 'node':
            return FakeAnswer({'nodes': list(self.nodes.values())})
        if method == 'GET' and path == 'user':
            return FakeAnswer({'users': [{'id': '1', 'name': 'admin'}]})
        if method == 'POST' and path == 'auth/register':
            new = node(9, 'thinclient-cccccc', tags=())
            self.nodes['9'] = new
            return FakeAnswer({'node': new})
        if method == 'POST' and path.endswith('/tags'):
            self.nodes[path.split('/')[1]]['tags'] = json.loads(request.data)['tags']
            return FakeAnswer({'node': self.nodes[path.split('/')[1]]})
        if method == 'POST' and path.endswith('/expire'):
            return FakeAnswer({'node': self.nodes[path.split('/')[1]]})
        if method == 'DELETE' and path.startswith('node/'):
            self.nodes.pop(path.split('/')[1])
            return FakeAnswer({})
        if method == 'POST' and path == 'preauthkey':
            return FakeAnswer({'preAuthKey': {'key': 'one-time-key-value', 'aclTags': json.loads(request.data)['aclTags']}})
        raise AssertionError(path)


class Client(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        self.client = headscale.Headscale(rules.settings(RAW), opener=self.server)

    def test_every_call_carries_the_key_as_a_bearer_and_errors_never_do(self):
        self.client.nodes()
        self.assertEqual(self.server.calls[0][2], 'Bearer ' + KEY)
        self.server.fail = 401
        with self.assertRaises(headscale.HeadscaleError) as caught:
            self.client.nodes()
        self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(caught.exception.status, 401)

    def test_unreachable(self):
        def down(*_args, **_kwargs):
            raise urllib.error.URLError('refused')
        with self.assertRaises(headscale.HeadscaleError):
            headscale.Headscale(rules.settings(RAW), opener=down).nodes()

    def test_register_tag_expire(self):
        new = self.client.register('hskey-authreq-ABCDEFGH')
        self.assertEqual(self.server.calls[-1][3], {'user': 'admin', 'authId': 'hskey-authreq-ABCDEFGH'})
        self.client.set_tags(new['id'], ['tag:thinclient'])
        until = datetime.datetime(2027, 1, 6, tzinfo=datetime.timezone.utc)
        self.client.expire(new['id'], until)
        self.assertIn('expiry=2027-01-06T00%3A00%3A00Z', self.server.calls[-1][1])

    def test_one_time_key_is_single_use_and_tagged(self):
        key, _ = self.client.one_time_key('tag:thinclient', 2)
        body = self.server.calls[-1][3]
        self.assertEqual(key, 'one-time-key-value')
        self.assertEqual((body['reusable'], body['ephemeral'], body['aclTags'], body['user']),
                         (False, False, ['tag:thinclient'], '1'))


class Refused(Exception):
    pass


def fake_frappe(conf, roles, user='admin@example.com'):
    frappe = types.ModuleType('frappe')
    frappe.conf = conf
    frappe.session = types.SimpleNamespace(user=user)
    frappe.PermissionError = type('PermissionError', (Refused,), {})
    frappe.logged = []

    def throw(message, kind=None):
        raise (kind or Refused)(message)
    frappe.throw = throw
    frappe.get_roles = lambda: list(roles)
    frappe.whitelist = lambda **_: (lambda fn: fn)
    frappe.log_error = lambda title=None, message=None: frappe.logged.append((title, message))
    return frappe


class Page(unittest.TestCase):
    """The page's calls with the real module on a fake site."""

    def load(self, roles=('System Manager',), conf=None):
        self.frappe = fake_frappe({'cloud_private_network': conf or RAW}, roles)
        sys.modules['frappe'] = self.frappe
        self.addCleanup(sys.modules.pop, 'frappe', None)
        sys.modules.pop('erpnext_drive_integrations.private_network.api', None)
        import importlib
        import erpnext_drive_integrations.private_network as package
        package.__dict__.pop('api', None)
        api = importlib.import_module('erpnext_drive_integrations.private_network.api')
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.private_network.api', None)
        self.server = FakeServer()
        api._client = lambda settings: headscale.Headscale(settings, opener=self.server)
        # P172's presence rule, faked: the page must call it, after the role check and before anything changes.
        self.guard_calls, self.guard_refuses = [], False
        presence = types.ModuleType('erpnext_drive_integrations.custom_hr.presence')

        def guard(action, *args, **kwargs):
            self.guard_calls.append(action)
            if self.guard_refuses:
                raise Refused('presence')
        presence.guard = guard
        self.in_request = True
        presence.in_request = lambda: self.in_request
        import erpnext_drive_integrations.custom_hr as custom_hr
        sys.modules['erpnext_drive_integrations.custom_hr.presence'] = presence
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.presence', None)
        custom_hr.presence = presence
        self.addCleanup(custom_hr.__dict__.pop, 'presence', None)
        return api

    def test_only_administrators(self):
        api = self.load(roles=('HR Manager',))
        with self.assertRaises(self.frappe.PermissionError):
            api.devices()

    def test_every_change_is_held_to_the_presence_rule_and_the_list_is_not(self):
        calls = (lambda api: api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL'), lambda api: api.remove('1', 'thinclient-aaaaaa'),
                 lambda api: api.expire('2', 'phone-bbbbbb'), lambda api: api.one_time_key('tag:thinclient', 1, 'tag:thinclient'))
        for call in calls:
            api = self.load()
            self.guard_refuses = True
            with self.assertRaises(Refused):
                call(api)
            self.assertEqual(self.guard_calls, ['approve'])
            self.assertEqual(self.server.calls, [], 'nothing reaches the control server when the rule refuses')
        api = self.load()
        api.devices()
        self.assertEqual(self.guard_calls, [], 'reading the list needs the role only')
        api = self.load()
        calls[1](api)
        self.assertEqual(self.guard_calls, ['approve'])

    def test_the_built_in_administrator_changes_nothing_in_a_web_request(self):
        # The presence rule skips that account as system work; the page must not let it through (owner, 7 December).
        calls = (lambda api: api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL'), lambda api: api.remove('1', 'thinclient-aaaaaa'),
                 lambda api: api.expire('2', 'phone-bbbbbb'), lambda api: api.one_time_key('tag:thinclient', 1, 'tag:thinclient'))
        for call in calls:
            api = self.load()
            self.frappe.session.user = 'Administrator'
            with self.assertRaises(self.frappe.PermissionError):
                call(api)
            self.assertEqual(self.server.calls, [], 'nothing reaches the control server')
        api = self.load()
        self.frappe.session.user = 'Administrator'
        api.devices()  # reading the list is still allowed

    def test_the_server_console_is_not_a_web_request(self):
        api = self.load()
        self.frappe.session.user = 'Administrator'
        self.in_request = False
        api.remove('1', 'thinclient-aaaaaa')
        self.assertEqual(self.guard_calls, ['approve'])

    def test_the_role_is_checked_before_the_presence_rule(self):
        api = self.load(roles=('HR Manager',))
        with self.assertRaises(self.frappe.PermissionError):
            api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL')
        self.assertEqual(self.guard_calls, [])

    def test_list_has_no_key_and_no_node_keys(self):
        api = self.load()
        answer = api.devices()
        text = json.dumps(answer)
        self.assertEqual(len(answer['devices']), 2)
        self.assertNotIn(KEY, text)
        self.assertNotIn('secret', text)

    def test_approve_needs_the_code_twice_and_gives_the_thin_client_tag_and_the_expiry(self):
        api = self.load(conf=dict(RAW, thinclient_expiry_days=30))
        with self.assertRaises(Refused):
            api.approve('ABCD EFGH IJKL', 'ABCD EFGH IJKX')
        done = api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL')
        self.assertEqual(done['id'], '9')
        self.assertEqual(self.server.nodes['9']['tags'], ['tag:thinclient'])
        expiry = [c for c in self.server.calls if c[1].endswith('expire') or '/expire?' in c[1]]
        self.assertTrue(expiry, 'the approved device gets its 30-day expiry')
        self.assertTrue(self.frappe.logged, 'the action is recorded (here: the error log, as the inbox is absent)')
        self.assertIn('admin@example.com', self.frappe.logged[-1][1])

    def test_remove_and_expire_need_the_device_name(self):
        api = self.load()
        with self.assertRaises(Refused):
            api.remove('1', 'thinclient-aaaaab')
        api.remove('1', 'thinclient-aaaaaa')
        self.assertNotIn('1', self.server.nodes)
        with self.assertRaises(Refused):
            api.expire('99', 'x')
        api.expire('2', 'phone-bbbbbb')
        self.assertTrue(any(c[1].endswith('node/2/expire') for c in self.server.calls))

    def test_one_time_key_offered_tags_and_hours_only_and_the_key_is_not_recorded(self):
        api = self.load(conf=dict(RAW, tags=['tag:thinclient']))
        with self.assertRaises(Refused):
            api.one_time_key('tag:admin', 1, 'tag:admin')
        with self.assertRaises(Refused):
            api.one_time_key('tag:thinclient', 48, 'tag:thinclient')
        made = api.one_time_key('tag:thinclient', 2, 'tag:thinclient')
        self.assertEqual(made['key'], 'one-time-key-value')
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.logged))

    def test_the_page_and_its_menu_entry_exist(self):
        www = ROOT / 'erpnext_drive_integrations/www'
        self.assertTrue((www / 'private-network.html').exists())
        self.assertIn('private_network import desk', (www / 'place_holder.py').read_text())
        script = (ROOT / 'erpnext_drive_integrations/public/private_network/devices.js').read_text()
        self.assertNotIn('innerHTML', script, 'device names are shown as text only')


if __name__ == '__main__':
    unittest.main()
