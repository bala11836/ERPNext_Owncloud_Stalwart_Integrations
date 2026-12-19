"""P295 (owner, 18 December 2026: "yes, build it for next update. purpose of approval is to bind the usb.key. approval
per desk is not necessary"): an approved multi-desk PC gets keys for its own desks; desks never show an approval code.

The desks' keys service (integrations/headscale/thinclient_desks.py): only through the gate, the asker known by its
private-network address only (the PROXY line), only an approved thin client that is not a desk, only its own desks,
single-use short tag:thinclient keys, never logged, limits per PC and per day; the joined desk is found by its key,
named <PC>-d<N>, a desk node from before P295 is kept and renamed; desks the PC no longer has, and desks of a PC that
is gone, are deleted. The thin client: the channel's new asks and answers, the desk's join with the host's key (no
approval page), the PC's enrolment passed to its desk, the host's sync. Headscale and tailscale are faked; the image's
own files are imported for real.

Owner, 19 December 2026: all of that only with the signed setting host.desk_keys, false by default (the service would
need a Headscale API key kept on the server). Off: the host never contacts the service, the desks' report does nothing,
and each desk enrols by itself with its own approval code, as before P295; it still takes the PC's enrolment from its
host. Both values are tested here (OwnCode: off; the other classes: on). Written with AI assistance (Claude Code)."""
import base64
import datetime
import importlib.machinery
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HS = ROOT / 'integrations' / 'headscale'
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(HS))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ.setdefault('THINCLIENT_LIB', str(LIB))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


svc = load('thinclient_desks_service', HS / 'thinclient_desks.py')
import tcdesks  # noqa: E402
import tchost  # noqa: E402

API_KEY = 'hskey-api-' + 'a' * 40
KEY = 'hskey-auth-' + 'k' * 40
NOW = datetime.datetime(2026, 12, 18, 10, 0, tzinfo=datetime.timezone.utc)
HOST_IP, OTHER_IP, DESK_IP, ADMIN_IP = '100.100.0.16', '100.100.0.30', '100.100.0.22', '100.100.0.40'


def config(**extra):
    folder = Path(tempfile.mkdtemp())
    (folder / 'headscale-api-key').write_text(API_KEY + '\n', encoding='utf-8')
    env = {'DESKS_BIND': '10.0.1.1', 'DESKS_ALLOW_FROM': '10.0.1.250', 'HEADSCALE_URL': 'http://100.64.0.5:8085'}
    env.update(extra)
    return svc.settings(env, str(folder))


def node(nid, name, ip, tags=('tag:thinclient',), key=None, expiry=None, given=None):
    out = {'id': nid, 'name': name, 'givenName': given or name, 'ipAddresses': [ip], 'tags': list(tags)}
    if key:
        out['preAuthKey'] = {'id': key, 'used': True}
    if expiry:
        out['expiry'] = expiry
    return out


class FakeHeadscale:
    """Headscale's REST API as the service uses it: nodes, users, keys, rename, delete."""

    def __init__(self, nodes=None):
        self.nodes = nodes if nodes is not None else [
            node('17', 'thinclient-4f0000', HOST_IP), node('18', 'thinclient-aaaaaa', OTHER_IP),
            node('23', 'thinclient-4f39a2', DESK_IP), node('5', 'admin-pc', ADMIN_IP, tags=('tag:admin',))]
        self.calls, self.next_key = [], 41

    def call(self, method, path, body=None, query=None):
        self.calls.append((method, path, body, query))
        if (method, path) == ('GET', 'node'):
            return {'nodes': [dict(n) for n in self.nodes]}
        if (method, path) == ('GET', 'user'):
            return {'users': [{'id': '3', 'name': query['name']}]}
        if (method, path) == ('POST', 'preauthkey'):
            self.next_key += 1
            return {'preAuthKey': {'id': str(self.next_key), 'key': KEY, 'aclTags': body['aclTags']}}
        if method == 'POST' and '/rename/' in path:
            nid, new = path.split('/')[1], path.split('/')[3]
            for n in self.nodes:
                if n['id'] == nid:
                    n['givenName'] = new
            return {}
        if method == 'DELETE':
            self.nodes = [n for n in self.nodes if n['id'] != path.split('/')[1]]
            return {}
        raise AssertionError((method, path))

    def join(self, nid, name, ip, key_id, reuse=None):
        """A desk joins with the key: a new node, or (reuse) the node it had, logged in again."""
        if reuse:
            for n in self.nodes:
                if n['id'] == reuse:
                    n['preAuthKey'], n['name'] = {'id': key_id}, name
            return
        self.nodes.append(node(nid, name, ip, key=key_id))


class Service(unittest.TestCase):
    def setUp(self):
        self.cfg = config()
        self.hs = FakeHeadscale()
        self.state = svc.State(os.path.join(tempfile.mkdtemp(), 'desks.json'))
        self.logs = []
        mock.patch.object(svc, 'log', side_effect=self.logs.append).start()
        self.addCleanup(mock.patch.stopall)

    def issue(self, desk=1, ip=HOST_IP):
        return svc.issue(self.cfg, self.hs, self.state, ip, desk, now=NOW)

    def test_an_approved_pc_gets_a_single_use_short_thin_client_key_for_its_own_desk(self):
        got = self.issue(1)
        self.assertEqual((got['name'], got['key'], got['minutes']), ('thinclient-4f0000-d1', KEY, 10))
        made = [c for c in self.hs.calls if c[1] == 'preauthkey'][0][2]
        self.assertEqual(made['aclTags'], ['tag:thinclient'])
        self.assertEqual((made['reusable'], made['ephemeral'], made['user']), (False, False, '3'))
        self.assertEqual(made['expiration'], '2026-12-18T10:10:00Z')
        self.assertFalse(any(KEY in line for line in self.logs), 'the key is never logged')
        self.assertNotIn(KEY, json.dumps(self.state.data), 'the key is never kept')

    def test_who_may_not_have_desk_keys(self):
        self.hs.nodes += [node('30', 'thinclient-bbbbbb', '100.100.0.31', expiry='2026-12-01T00:00:00Z'),
                          node('31', 'thinclient-cccccc-d2', '100.100.0.32'),
                          node('32', 'thinclient-dddddd', '100.100.0.33', tags=('tag:thinclient', 'tag:admin'))]
        for ip, code in (('100.100.0.99', 'unknown_node'), (ADMIN_IP, 'not_a_thin_client'),
                         ('100.100.0.31', 'expired'), ('100.100.0.32', 'not_a_host'),
                         ('100.100.0.33', 'not_a_thin_client')):
            with self.assertRaises(svc.Refused, msg=ip) as caught:
                self.issue(1, ip)
            self.assertEqual(caught.exception.code, code)
        for bad in (0, 5, '1', True, None):
            with self.assertRaises(svc.Refused):
                self.issue(bad)
        self.assertFalse([c for c in self.hs.calls if c[1] == 'preauthkey'], 'no key was made')

    def test_a_pc_whose_name_headscale_numbered_is_still_a_pc(self):
        # the virtual-PC round of 18 December 2026: a second node named p281f-123456 became p281f-123456-1
        self.hs.nodes.append(node('60', 'thinclient-123456', '100.100.0.60', given='thinclient-123456-1'))
        self.assertEqual(self.issue(1, '100.100.0.60')['name'], 'thinclient-123456-1-d1')

    def test_a_desk_cannot_ask_for_keys_and_no_one_names_another_pc(self):
        got = self.issue(1)
        self.hs.join('40', 'thinclient-4f0000-d1', '100.100.0.41', '42')
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1, 2], now=NOW)
        with self.assertRaises(svc.Refused) as caught:
            self.issue(1, '100.100.0.41')         # the desk itself, as a node
        self.assertEqual(caught.exception.code, 'not_a_host')
        other = self.issue(1, OTHER_IP)           # another PC gets only its own desk's name
        self.assertEqual(other['name'], 'thinclient-aaaaaa-d1')
        self.assertNotEqual(other['name'], got['name'])

    def test_the_joined_desk_is_found_by_its_key_and_named_after_the_pc(self):
        self.issue(1)
        self.hs.join('40', 'thinclient-4f0000-d1-x', '100.100.0.41', '42')
        got = svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertEqual(got['desks'], {'1': 'thinclient-4f0000-d1'})
        self.assertIn(('POST', 'node/40/rename/thinclient-4f0000-d1', None, None), self.hs.calls)

    def test_a_desk_node_from_before_is_kept_and_renamed(self):
        # node 23 joined before P295 with its own approval code; its desk logs in again with the key on its own
        # machine key: Headscale keeps node 23 (checked on the trial, 18 December 2026), and it becomes desk 1
        self.issue(1)
        self.hs.join(None, 'thinclient-4f0000-d1', DESK_IP, '42', reuse='23')
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertEqual(self.state.data['hosts']['17']['desks']['1']['node'], '23')
        self.assertEqual([n['givenName'] for n in self.hs.nodes if n['id'] == '23'], ['thinclient-4f0000-d1'])
        self.assertFalse([c for c in self.hs.calls if c[0] == 'DELETE'])

    def test_a_desk_made_anew_replaces_its_earlier_node(self):
        self.issue(1)
        self.hs.join('40', 'thinclient-4f0000-d1', '100.100.0.41', '42')
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.issue(1)
        self.hs.join('41', 'thinclient-4f0000-d1', '100.100.0.42', '43')
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertIn(('DELETE', 'node/40', None, None), self.hs.calls)
        self.assertEqual(self.state.data['hosts']['17']['desks']['1']['node'], '41')

    def test_removing_a_desk_deletes_its_node_and_leaving_host_mode_deletes_all(self):
        for desk, nid in ((1, '40'), (2, '41')):
            self.issue(desk)
            self.hs.join(nid, f'thinclient-4f0000-d{desk}', f'100.100.0.{nid}', str(41 + desk))
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1, 2], now=NOW)
        got = svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertEqual((got['removed'], got['desks']), (1, {'1': 'thinclient-4f0000-d1'}))
        self.assertNotIn('41', [n['id'] for n in self.hs.nodes])
        got = svc.sync(self.cfg, self.hs, self.state, HOST_IP, [], now=NOW)
        self.assertEqual(got['removed'], 1)
        self.assertNotIn('40', [n['id'] for n in self.hs.nodes])
        self.assertNotIn('17', self.state.data['hosts'])
        self.assertIn('17', [n['id'] for n in self.hs.nodes], 'the PC itself is never deleted')

    def test_another_pc_cannot_remove_these_desks(self):
        self.issue(1)
        self.hs.join('40', 'thinclient-4f0000-d1', '100.100.0.41', '42')
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        svc.sync(self.cfg, self.hs, self.state, OTHER_IP, [], now=NOW)
        self.assertIn('40', [n['id'] for n in self.hs.nodes])

    def test_the_sweep_deletes_the_desks_of_a_pc_that_is_gone(self):
        self.issue(1)
        self.hs.join('40', 'thinclient-4f0000-d1', '100.100.0.41', '42')
        svc.sweep(self.cfg, self.hs, self.state, now=NOW)
        self.assertEqual(self.state.data['hosts']['17']['desks']['1']['node'], '40')
        self.hs.nodes = [n for n in self.hs.nodes if n['id'] != '17']   # the admin deleted the PC's node
        svc.sweep(self.cfg, self.hs, self.state, now=NOW)
        self.assertNotIn('40', [n['id'] for n in self.hs.nodes])
        self.assertEqual(self.state.data['hosts'], {})

    def test_limits_per_pc_and_per_day(self):
        for _ in range(6):
            self.issue(1)
        with self.assertRaises(svc.Refused) as caught:
            self.issue(1)
        self.assertEqual(caught.exception.code, 'host_limit')
        cfg = config(DESK_KEYS_PER_DAY_MAX='2')
        state = svc.State(os.path.join(tempfile.mkdtemp(), 'desks.json'))
        svc.issue(cfg, self.hs, state, HOST_IP, 1, now=NOW)
        svc.issue(cfg, self.hs, state, OTHER_IP, 1, now=NOW)
        with self.assertRaises(svc.Refused) as caught:
            svc.issue(cfg, self.hs, state, HOST_IP, 2, now=NOW)
        self.assertEqual(caught.exception.code, 'daily_limit')

    def test_a_desk_made_anew_takes_its_name_from_an_offline_node_the_service_lost(self):
        # 19 December 2026: the old desk node kept <PC>-d1 offline; the new one got <PC>-d1-1 from Headscale
        self.hs.nodes.append(node('104', 'thinclient-4f0000-d1', '100.100.0.104'))
        self.hs.nodes[-1]['online'] = False
        self.issue(1)
        self.hs.nodes.append(node('110', 'thinclient-4f0000-d1', '100.100.0.110', key='42',
                                  given='thinclient-4f0000-d1-1'))
        got = svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertIn(('DELETE', 'node/104', None, None), self.hs.calls)
        self.assertEqual([n['givenName'] for n in self.hs.nodes if n['id'] == '110'], ['thinclient-4f0000-d1'])
        self.assertEqual(got['desks'], {'1': 'thinclient-4f0000-d1'})

    def test_an_online_or_other_pcs_holder_of_the_name_is_never_deleted(self):
        self.hs.nodes.append(node('104', 'thinclient-4f0000-d1', '100.100.0.104'))
        self.hs.nodes[-1]['online'] = True
        self.issue(1)
        self.hs.nodes.append(node('110', 'thinclient-4f0000-d1', '100.100.0.110', key='42',
                                  given='thinclient-4f0000-d1-1'))
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertNotIn(('DELETE', 'node/104', None, None), self.hs.calls)

    def test_a_key_given_another_tag_is_undone(self):
        self.issue(1)
        self.hs.nodes.append(node('40', 'thinclient-4f0000-d1', '100.100.0.41', tags=('tag:admin',), key='42'))
        svc.sync(self.cfg, self.hs, self.state, HOST_IP, [1], now=NOW)
        self.assertIn(('DELETE', 'node/40', None, None), self.hs.calls)

    def test_settings_and_their_ranges(self):
        self.assertEqual((self.cfg['port'], self.cfg['desks'], self.cfg['minutes'], self.cfg['per_host_hour'],
                          self.cfg['per_day'], self.cfg['sweep_minutes']), (8088, 4, 10, 6, 200, 15))
        for bad in ({'DESKS_BIND': '0.0.0.0'}, {'DESKS_ALLOW_FROM': ''}, {'DESK_KEY_MINUTES': '61'},
                    {'DESKS_MAX': '5'}, {'DESK_KEYS_PER_HOST_HOUR': '0'}, {'HEADSCALE_URL': 'http://example.com'}):
            with self.assertRaises(svc.SettingsError, msg=bad):
                config(**bad)
        with self.assertRaises(svc.SettingsError):
            svc.settings({'DESKS_BIND': '10.0.1.1', 'DESKS_ALLOW_FROM': '10.0.1.250',
                          'HEADSCALE_URL': 'http://100.64.0.5:8085'}, tempfile.mkdtemp())

    def test_the_proxy_line_names_the_asker(self):
        self.assertEqual(svc.proxy_source(b'PROXY TCP4 100.100.0.16 100.100.0.1 51234 8088\r\n'), '100.100.0.16')
        for bad in (b'PROXY TCP4 10.0.0.5 100.100.0.1 1 8088\r\n', b'PROXY UNKNOWN\r\n', b'GET / HTTP/1.1\r\n',
                    b'PROXY TCP4 100.100.0.16 100.100.0.1 51234 8088\n', b'PROXY TCP4 x y 1 2\r\n'):
            self.assertIsNone(svc.proxy_source(bad), bad)

    def test_the_unit_holds_the_key_as_a_credential(self):
        unit = (HS / 'systemd' / 'headscale-thinclient-desks.service').read_text(encoding='utf-8')
        for line in ('LoadCredential=headscale-api-key:', 'DynamicUser=yes', 'IPAddressDeny=any',
                     'StateDirectory=headscale-thinclient-desks'):
            self.assertIn(line, unit)

    def test_the_gate_and_the_policy_open_port_8088_to_thin_clients_only(self):
        gate = (HS / 'signin-gate-nginx.conf').read_text(encoding='utf-8')
        self.assertIn('listen 8088;', gate)
        self.assertIn('proxy_protocol on;', gate)
        self.assertIn('proxy_pass desk-keys:8088;', gate)
        compose = (HS / 'signin-gate.compose.yml').read_text(encoding='utf-8')
        self.assertIn('desk-keys:${DESK_KEYS_ADDRESS:-host-gateway}', compose)
        policy = (HS / 'policy.hujson').read_text(encoding='utf-8')
        self.assertIn('{"action": "accept", "src": ["tag:thinclient"], "dst": ["tag:signin-gate:8088"]}', policy)


class ServiceOverHttp(unittest.TestCase):
    """The running service on the loopback: only the gate's address, the asker only from the PROXY line."""

    def setUp(self):
        self.cfg = config(DESKS_BIND='127.0.0.1', DESKS_ALLOW_FROM='127.0.0.1')
        self.hs = FakeHeadscale()
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)
        from http.server import HTTPServer
        state = svc.State(os.path.join(tempfile.mkdtemp(), 'desks.json'))
        server = HTTPServer(('127.0.0.1', 0), svc.handler(self.cfg, self.hs, state))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def raw(self, proxy, body, path='/desk-key'):
        data = json.dumps(body).encode()
        with socket.create_connection(('127.0.0.1', self.port), timeout=5) as sock:
            sock.sendall(proxy + f'POST {path} HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n'
                         f'Content-Length: {len(data)}\r\nConnection: close\r\n\r\n'.encode() + data)
            out = b''
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                out += chunk
        head, _, rest = out.partition(b'\r\n\r\n')
        return int(head.split()[1]), json.loads(rest)

    def test_the_pc_gets_its_key_through_the_gate(self):
        status, body = self.raw(f'PROXY TCP4 {HOST_IP} 100.100.0.1 50000 8088\r\n'.encode(), {'desk': 2})
        self.assertEqual((status, body['name']), (200, 'thinclient-4f0000-d2'))

    def test_no_proxy_line_no_key(self):
        status, body = self.raw(b'', {'desk': 1})
        self.assertEqual((status, body['code']), (403, 'no_private_address'))
        status, body = self.raw(b'PROXY TCP4 100.100.0.99 100.100.0.1 50000 8088\r\n', {'desk': 1})
        self.assertEqual((status, body['code']), (403, 'unknown_node'))
        status, body = self.raw(f'PROXY TCP4 {HOST_IP} 100.100.0.1 50000 8088\r\n'.encode(),
                                {'desk': 1, 'host': 'thinclient-aaaaaa'})
        self.assertEqual((status, body['code']), (400, 'bad_request'))


class Channel(unittest.TestCase):
    """The desk's channel: the desk asks, the host answers; the key and name are kept for thinclient-tailnet."""

    def setUp(self):
        self.run = Path(tempfile.mkdtemp())
        for name in ('JOIN_WANTED', 'JOIN_FILE', 'KEY_FILE', 'ENROL_WANTED', 'ENROL_FILE'):
            mock.patch.object(tcdesks, name, str(self.run / Path(getattr(tcdesks, name)).name)).start()
        self.addCleanup(mock.patch.stopall)

    def test_the_host_takes_the_new_asks_only(self):
        self.assertEqual(tchost.parse_agent_line('{"join":"want"}', 1), ('join', 'want'))
        self.assertEqual(tchost.parse_agent_line('{"enrol":"want"}', 1), ('enrol', 'want'))
        for bad in ('{"join":"thinclient-x-d3"}', '{"join":{"desk":3}}', '{"enrol":"give"}'):
            self.assertIsNone(tchost.parse_agent_line(bad, 1), bad)

    def test_the_answer_is_kept_only_while_the_desk_waits(self):
        line = json.dumps({'join': {'name': 'thinclient-4f0000-d1', 'key': KEY}})
        got = tcdesks.answer(line)
        self.assertEqual(got[0], 'join')
        self.assertFalse(tcdesks.take(*got), 'nothing is kept when the desk did not ask')
        (self.run / 'desk-join-wanted').touch()
        self.assertEqual(tcdesks.wanted(), ['join'])
        self.assertTrue(tcdesks.take(*got))
        self.assertEqual((self.run / 'tailnet-authkey').read_text(encoding='utf-8'), KEY)
        self.assertEqual(oct((self.run / 'tailnet-authkey').stat().st_mode & 0o777), oct(0o600)) \
            if os.name == 'posix' else None
        self.assertEqual(json.loads((self.run / 'desk-join.json').read_text())['name'], 'thinclient-4f0000-d1')
        self.assertEqual(tcdesks.wanted(), [])
        for bad in ({'join': {'name': 'Bad Name', 'key': KEY}}, {'join': {'name': 'x', 'key': 'short'}},
                    {'join': {'name': 'x', 'key': KEY, 'tags': ['tag:admin']}}, {'enrol': {'bundle': 'x'}}):
            self.assertIsNone(tcdesks.answer(json.dumps(bad)), bad)

    def test_the_host_asks_the_gate_and_reads_the_code(self):
        class Conn:
            def __init__(self, host, port, timeout):
                Conn.where = (host, port)

            def request(self, method, path, body, headers):
                Conn.sent = (method, path, json.loads(body))

            def getresponse(self):
                return mock.Mock(status=200, read=lambda n: json.dumps(
                    {'ok': True, 'name': 'thinclient-4f0000-d2', 'key': KEY}).encode())

            def close(self):
                pass
        self.assertEqual(tcdesks.desk_key(2, address='100.100.0.1', connect=Conn), ('thinclient-4f0000-d2', KEY))
        self.assertEqual(Conn.where, ('100.100.0.1', 8088))
        self.assertEqual(Conn.sent, ('POST', '/desk-key', {'desk': 2}))
        with self.assertRaises(tcdesks.DeskKeyError) as caught:
            tcdesks.desk_key(2, address='')
        self.assertEqual(caught.exception.code, 'no_gate')

    def test_the_pcs_enrolment_goes_to_its_desk(self):
        base = Path(tempfile.mkdtemp())
        self.assertIsNone(tcdesks.host_enrolment([str(base)]))
        folder = base / 'enrolment'
        folder.mkdir()
        (folder / 'enrol.json').write_bytes(b'{"format": 1}\n')
        (folder / 'enrol.json.sig').write_bytes(b'SIG')
        (folder / 'enrolment.json').write_text(json.dumps({'code': 'ABCD', 'server': 'vpn.example.com',
                                                           'source': 'approved'}), encoding='utf-8')
        got = tcdesks.host_enrolment([str(base)])
        self.assertEqual(base64.b64decode(got['bundle']), b'{"format": 1}\n')
        self.assertEqual((got['server'], got['source']), ('vpn.example.com', 'approved'))
        self.assertEqual(tcdesks.answer(json.dumps({'enrol': got})), ('enrol', got))


class DeskJoins(unittest.TestCase):
    """thinclient-tailnet in a desk VM whose PC gets its desks' keys (host.desk_keys true: tc_desk_keys=1): never the
    approval page; the host's key, then the saved state."""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.run, self.data = tmp / 'run', tmp / 'data'
        self.run.mkdir()
        self.data.mkdir()
        conf = tmp / 'tailnet.json'
        conf.write_text(json.dumps({'login_server': 'https://vpn.example.com', 'hostname_prefix': 'thinclient'}),
                        encoding='utf-8')
        os.environ.update(THINCLIENT_TAILNET_CONF=str(conf), THINCLIENT_DATA=str(self.data),
                          THINCLIENT_RUN=str(self.run), THINCLIENT_CMDLINE=str(tmp / 'cmdline'))
        (tmp / 'cmdline').write_text('boot=live quiet tc_desk=1 tc_desk_gl=0\n', encoding='utf-8')
        self.mod = load('thinclient_tailnet_p295', RFS / 'usr/local/sbin/thinclient-tailnet')
        for name in ('JOIN_WANTED', 'JOIN_FILE', 'KEY_FILE'):
            mock.patch.object(tcdesks, name, str(self.run / Path(getattr(tcdesks, name)).name)).start()
        mock.patch.object(tcdesks, 'desk_number', return_value=1).start()
        mock.patch.object(tcdesks, 'keys_from_host', return_value=True).start()
        mock.patch.object(self.mod, 'state_dir', return_value=str(self.data / 'state')).start()
        mock.patch.object(self.mod, 'firewall').start()
        mock.patch.object(self.mod, 'signin_route').start()
        mock.patch.object(self.mod, 'vault_status', return_value='open').start()
        mock.patch.object(self.mod, 'hostname', return_value='thinclient-4f39a2').start()
        mock.patch.object(self.mod, 'log').start()
        self.addCleanup(mock.patch.stopall)
        self.calls = []

    def fake(self, backend):
        def run(args, **kw):
            self.calls.append(list(args))
            out = b''
            if 'status' in args:
                out = json.dumps({'BackendState': backend}).encode()
            elif args[-2:] == ['ip', '-4']:
                out = b'100.100.0.22\n'
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        return run

    def host_answers(self):
        """The desk's channel, as thinclient-desk run does when the host answers."""
        def wait():
            for _ in range(200):
                if os.path.exists(tcdesks.JOIN_WANTED):
                    tcdesks.take('join', {'name': 'thinclient-4f0000-d1', 'key': KEY})
                    return
                threading.Event().wait(0.02)
        threading.Thread(target=wait, daemon=True).start()

    def test_a_new_desk_joins_with_the_hosts_key_and_never_waits_for_an_approval(self):
        self.host_answers()
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('NeedsLogin')), \
                mock.patch.object(self.mod, 'wait_for_approval') as approval:
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertFalse(approval.called, 'a desk never shows the approval page')
        up = [c for c in self.calls if 'up' in c][0]
        self.assertIn('--hostname=thinclient-4f0000-d1', up)
        self.assertIn(f'--auth-key=file:{tcdesks.KEY_FILE}', up)
        self.assertNotIn('--force-reauth', up)
        self.assertFalse(any(KEY in ' '.join(c) for c in self.calls), 'the key is passed by file only')
        self.assertFalse(os.path.exists(tcdesks.KEY_FILE), 'the spent key is removed')
        self.assertEqual((self.data / 'state' / 'desk-name').read_text().strip(), 'thinclient-4f0000-d1')

    def test_a_desk_from_before_logs_in_again_with_the_key(self):
        self.host_answers()
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('Running')):
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c for c in self.calls if 'up' in c][0]
        self.assertIn('--force-reauth', up)
        self.assertIn('--hostname=thinclient-4f0000-d1', up)

    def test_a_joined_desk_starts_with_its_saved_state_and_name(self):
        (self.data / 'state').mkdir()
        (self.data / 'state' / 'desk-name').write_text('thinclient-4f0000-d1\n')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('Running')):
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c for c in self.calls if 'up' in c][0]
        self.assertIn('--hostname=thinclient-4f0000-d1', up)
        self.assertFalse(any(a.startswith('--auth-key') for a in up))
        self.assertFalse(os.path.exists(tcdesks.JOIN_WANTED))

    def test_no_key_in_time_is_a_retry_not_an_approval_page(self):
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('NeedsLogin')), \
                mock.patch.object(self.mod, 'wait_for_approval') as approval, \
                mock.patch.object(self.mod, 'DESK_KEY_WAIT', 0):
            self.assertEqual(self.mod.desk_join(['t', '--socket', 's', 'up'], 'NeedsLogin', wait=0), 1)
        self.assertFalse(approval.called)

    def test_a_pc_that_is_not_a_desk_is_unchanged(self):
        tcdesks.desk_number.return_value = 0
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('NeedsLogin')), \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=False) as approval:
            self.assertEqual(self.mod.cmd_up(), 1)
        self.assertTrue(approval.called, 'a PC still waits for its one approval code')
        self.assertFalse(os.path.exists(tcdesks.JOIN_WANTED))

    # -- host.desk_keys off (the default; owner, 19 December 2026): the desk enrols by itself --
    def test_off_a_new_desk_shows_its_own_approval_code_and_never_asks_its_host(self):
        tcdesks.keys_from_host.return_value = False
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('NeedsLogin')), \
                mock.patch.object(self.mod, 'desk_join') as desk_join, \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=False) as approval:
            self.assertEqual(self.mod.cmd_up(), 1, 'not approved yet: the unit tries again, the page stays')
        self.assertTrue(approval.called, 'the desk waits for its own approval, on its own monitor')
        self.assertIn('--hostname=thinclient-4f39a2', approval.call_args.args[0], 'named as any thin client')
        self.assertFalse(desk_join.called)
        self.assertFalse(os.path.exists(tcdesks.JOIN_WANTED), 'nothing is asked of the host')

    def test_off_an_approved_desk_joins_and_later_starts_need_no_code(self):
        tcdesks.keys_from_host.return_value = False
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('NeedsLogin')), \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=True) as approval:
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertTrue(approval.called)
        self.calls.clear()
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=self.fake('Running')), \
                mock.patch.object(self.mod, 'wait_for_approval') as approval:
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertFalse(approval.called, 'a joined desk starts with its saved state')
        up = [c for c in self.calls if 'up' in c][0]
        self.assertIn('--hostname=thinclient-4f39a2', up)
        self.assertFalse(any(a.startswith('--auth-key') or a == '--force-reauth' for a in up))
        self.assertFalse(os.path.exists(tcdesks.JOIN_WANTED))


@unittest.skipUnless(os.name == 'posix', 'thinclient-host needs a POSIX system')
class HostSync(unittest.TestCase):
    """The PC tells the service its desks after each join: its desks as a host, none otherwise, nothing in a desk."""

    def setUp(self):
        self.host = load('thinclient_host_p295', RFS / 'usr/local/sbin/thinclient-host')
        mock.patch.object(self.host, 'log').start()
        mock.patch.object(self.host, 'desk_keys_on', return_value=True).start()   # host.desk_keys true
        self.addCleanup(mock.patch.stopall)

    def sync(self, info, line='boot=live quiet'):
        with mock.patch.object(self.host, 'mode_info', return_value=info), \
                mock.patch.object(self.host.tchost, 'cmdline', return_value=line), \
                mock.patch.object(self.host.tcdesks, 'sync', return_value={'ok': True, 'removed': 0}) as sync:
            self.assertEqual(self.host.cmd_desks_sync(), 0)
        return sync

    def test_what_the_pc_tells(self):
        self.assertEqual(self.sync({'mode': 'host', 'desks': 2}).call_args.args[0], [1, 2])
        self.assertEqual(self.sync({'mode': 'native'}).call_args.args[0], [])
        self.assertFalse(self.sync({'mode': 'desk'}, 'boot=live tc_desk=1').called)

    def test_not_reached_yet_is_tried_again_and_an_unknown_mode_tells_nothing(self):
        # 19 December 2026: a PC that came back as one desk sent nothing; right after a join the gate may not answer
        answers = [tcdesks.DeskKeyError('unreachable'), tcdesks.DeskKeyError('unreachable'), {'ok': True, 'removed': 2}]
        slept = []
        with mock.patch.object(self.host, 'mode_info', return_value={'mode': 'native'}), \
                mock.patch.object(self.host.tchost, 'cmdline', return_value=''), \
                mock.patch.object(self.host.tcdesks, 'sync', side_effect=answers) as sync:
            self.assertEqual(self.host.cmd_desks_sync(tries=5, wait=1, sleep=slept.append), 0)
        self.assertEqual((sync.call_count, slept), (3, [1, 1]))
        self.assertEqual(sync.call_args.args[0], [])
        with mock.patch.object(self.host, 'mode_info', return_value={}), \
                mock.patch.object(self.host.tchost, 'cmdline', return_value=''), \
                mock.patch.object(self.host.tcdesks, 'sync') as sync:
            self.assertEqual(self.host.cmd_desks_sync(tries=3, wait=0, sleep=lambda s: None), 0)
        self.assertFalse(sync.called, 'an unknown mode never tells the service "no desks"')
        with mock.patch.object(self.host, 'mode_info', return_value={'mode': 'host', 'desks': 2}), \
                mock.patch.object(self.host.tchost, 'cmdline', return_value=''), \
                mock.patch.object(self.host.tcdesks, 'sync', side_effect=tcdesks.DeskKeyError('not_a_host')) as sync:
            self.host.cmd_desks_sync(tries=5, wait=0, sleep=lambda s: None)
        self.assertEqual(sync.call_count, 1, 'a refusal is not retried')

    def test_an_unreachable_service_never_fails_the_join(self):
        with mock.patch.object(self.host, 'mode_info', return_value={'mode': 'host', 'desks': 2}), \
                mock.patch.object(self.host.tchost, 'cmdline', return_value=''), \
                mock.patch.object(self.host.tcdesks, 'sync', side_effect=tcdesks.DeskKeyError('unreachable')):
            self.assertEqual(self.host.cmd_desks_sync(tries=3, wait=0, sleep=lambda s: None), 0)


@unittest.skipUnless(os.name == 'posix', 'thinclient-host needs a POSIX system')
class KeptSettings(unittest.TestCase):
    """P295 (owner, 18 December 2026): a PC that runs one desk because of its kept host settings picks up newly
    published ones, so publishing the setting back brings its desks back at the next start."""

    def setUp(self):
        self.host = load('thinclient_host_p295_keep', RFS / 'usr/local/sbin/thinclient-host')
        mock.patch.object(self.host, 'log').start()
        self.addCleanup(mock.patch.stopall)
        self.tmp = Path(tempfile.mkdtemp())
        self.mount = self.tmp / 'desks'
        self.mount.mkdir()
        self.applied = self.tmp / 'host.json'
        self.kept = self.mount / 'host-settings.json'
        self.kept.write_text(json.dumps(dict(copy_defaults(), desks_max=1)), encoding='utf-8')

    def keep(self, applied, mounted=True, line='boot=live quiet'):
        self.applied.write_text(json.dumps(applied), encoding='utf-8')
        with mock.patch.object(self.host, 'HOST_FILE', str(self.applied)), \
                mock.patch.object(self.host.tchost, 'DESKS_MOUNT', str(self.mount)), \
                mock.patch.object(self.host.os.path, 'ismount', return_value=mounted), \
                mock.patch.object(self.host.tchost, 'cmdline', return_value=line):
            return self.host.cmd_keep_settings()

    def kept_value(self, key):
        return json.loads(self.kept.read_text(encoding='utf-8'))[key]

    def test_one_desk_by_its_settings_takes_the_new_ones_and_decides_with_them(self):
        self.assertEqual(self.keep({'desks_max': 2}), 0)
        self.assertEqual(self.kept_value('desks_max'), 2)
        self.assertEqual(tchost.settings(str(self.kept))['desks_max'], 2, 'the next start decides with 2 desks')
        self.keep({'enabled': False})
        self.assertFalse(self.kept_value('enabled'))
        self.keep({})
        self.assertTrue(self.kept_value('enabled'), 'published back: the host is on again')

    def test_nothing_kept_in_a_desk_an_install_start_without_tc_desks_or_with_bad_settings(self):
        for kwargs in ({'line': 'boot=live tc_desk=1'}, {'line': 'boot=live tc_mode=makestick'}, {'mounted': False}):
            self.keep({'desks_max': 3}, **kwargs)
            self.assertEqual(self.kept_value('desks_max'), 1, kwargs)
        self.keep({'desks_max': 9})
        self.assertEqual(self.kept_value('desks_max'), 1, 'a value out of range is never kept')


def copy_defaults():
    import copy
    import tcsettings
    return copy.deepcopy(tcsettings.DEFAULTS['host'])


class OwnCodeSetting(unittest.TestCase):
    """host.desk_keys: a signed setting, false by default; old settings files and older images are not disturbed."""

    def test_the_default_is_off_and_only_true_or_false_passes(self):
        import tcsettings
        self.assertIs(tcsettings.DEFAULTS['host']['desk_keys'], False)
        self.assertIs(tcsettings.check({})['host']['desk_keys'], False, 'a file without the key: off')
        self.assertIs(tcsettings.check({'host': {'desks_max': 3}})['host']['desk_keys'], False)
        self.assertIs(tcsettings.check({'host': {'desk_keys': True}})['host']['desk_keys'], True)
        for bad in (1, 0, 'true', 'yes', None, []):
            with self.assertRaises(tcsettings.SettingsError, msg=repr(bad)) as raised:
                tcsettings.check({'host': {'desk_keys': bad}})
            self.assertIn('host.desk_keys must be true or false', str(raised.exception))

    def test_the_signed_file_carries_it_only_when_it_is_on(self):
        # an image from before this setting never meets the name while it is off (production)
        sys.path.insert(0, str(MODULE))
        import thinclient as tc
        self.assertNotIn('host', tc.leave_out_defaults(tc.operational(tc.merged({}))))
        self.assertNotIn('host', tc.leave_out_defaults(tc.operational(tc.merged({'host': {'desk_keys': False}}))))
        self.assertEqual(tc.leave_out_defaults(tc.operational(tc.merged({'host': {'desk_keys': True}})))['host'],
                         {'desk_keys': True})

    def test_an_image_that_does_not_know_the_name_leaves_it_out_and_takes_the_rest(self):
        # what a released thin client does with a signed file (thinclient-settings passes a list, P222): shown here
        # with a name this version does not know either, through the very same code path
        import tcsettings
        ignored = []
        out = tcsettings.check({'host': {'desks_max': 3, 'desk_keys_of_a_later_version': True}}, ignored)
        self.assertEqual((ignored, out['host']['desks_max']), (['host.desk_keys_of_a_later_version'], 3))

    def test_host_json_and_the_kept_copy(self):
        import tcsettings
        text = tcsettings.files(tcsettings.check({'host': {'desk_keys': True}}))['etc/thinclient/host.json'][0]
        self.assertIs(tchost.checked_settings(json.loads(text))['desk_keys'], True)
        self.assertIs(tchost.checked_settings({'desks_max': 2})['desk_keys'], False, 'a kept copy from before: off')
        self.assertIsNone(tchost.checked_settings({'desk_keys': 'yes'}))

    def test_the_desks_kernel_line(self):
        self.assertNotIn('tc_desk_keys', tchost.desk_cmdline('boot=live', 1, False))
        self.assertIn('tc_desk_keys=1', tchost.desk_cmdline('boot=live', 1, False, keys=True).split())
        self.assertNotIn('tc_desk_keys', tchost.desk_cmdline('boot=live tc_desk_keys=1', 1, False),
                         "never taken over from the host's own line")
        self.assertFalse(tcdesks.keys_from_host('boot=live quiet tc_desk=1 tc_desk_gl=0'))
        self.assertTrue(tcdesks.keys_from_host('boot=live quiet tc_desk=1 tc_desk_gl=0 tc_desk_keys=1'))
        self.assertFalse(tcdesks.keys_from_host('boot=live tc_desk=1 tc_desk_keys=0'))


@unittest.skipUnless(os.name == 'posix', 'thinclient-host needs a POSIX system')
class OwnCodeHost(unittest.TestCase):
    """host.desk_keys off (the default): nothing on the PC contacts the desks' keys service."""

    def setUp(self):
        self.host = load('thinclient_host_p295_off', RFS / 'usr/local/sbin/thinclient-host')
        self.said = []
        mock.patch.object(self.host, 'log', lambda *a: self.said.append(' '.join(str(x) for x in a))).start()
        self.addCleanup(mock.patch.stopall)
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / 'desks').mkdir()
        mock.patch.object(self.host, 'HOST_FILE', str(self.tmp / 'host.json')).start()
        mock.patch.object(self.host.tchost, 'DESKS_MOUNT', str(self.tmp / 'desks')).start()

    def applied(self, **host):
        (self.tmp / 'host.json').write_text(json.dumps(dict(copy_defaults(), **host)), encoding='utf-8')

    def kept(self, **host):
        (self.tmp / 'desks' / self.host.SETTINGS_KEPT).write_text(json.dumps(host), encoding='utf-8')

    def test_where_the_switch_is_read(self):
        self.assertFalse(self.host.desk_keys_on(), 'no settings at all: off')
        self.applied()
        self.kept(desks_max=2)
        self.assertFalse(self.host.desk_keys_on(), 'settings from before the key: off')
        self.applied(desk_keys=True)
        self.assertTrue(self.host.desk_keys_on())
        self.applied()
        self.kept(desk_keys=True)
        self.assertTrue(self.host.desk_keys_on(), 'on in the kept copy, before the settings arrive at a start')
        self.kept(desk_keys=False)
        self.assertFalse(self.host.desk_keys_on())

    def test_the_desks_report_does_nothing_and_ends_well(self):
        self.applied()
        slept = []
        for info in ({'mode': 'host', 'desks': 2}, {'mode': 'native'}, {}):
            with mock.patch.object(self.host, 'mode_info', return_value=info), \
                    mock.patch.object(self.host.tchost, 'cmdline', return_value='boot=live quiet'), \
                    mock.patch.object(self.host.tcdesks, 'ask') as ask:
                self.assertEqual(self.host.cmd_desks_sync(sleep=slept.append), 0)
            self.assertFalse(ask.called, info)
        self.assertEqual(slept, [], 'no waiting, no retries')
        self.assertEqual(set(self.said), {"desks' keys service: not used (host.desk_keys is off); nothing told"})

    def host_object(self, **cfg):
        host = self.host.Host.__new__(self.host.Host)
        host.cfg = dict(copy_defaults(), **cfg)
        host.desks = 2
        host.ready, host.failed, host.hello, host.stopping = set(), set(), set(), {}
        host.key_asks, host.key_answers, host.key_after = set(), [], {}
        host.key_lock, host.key_off_said, host.last_sync = threading.Lock(), set(), None
        host.told = []
        host.tell = lambda desk, kind, value: host.told.append((desk, kind, value))
        return host

    def test_the_host_never_asks_the_service_and_tells_it_nothing(self):
        joined = self.tmp / 'tailnet-ip'
        joined.write_text('100.100.0.16\n', encoding='utf-8')
        host = self.host_object()
        with mock.patch.object(self.host.tchost, 'JOINED_FILE', str(joined)), \
                mock.patch.object(self.host.tcdesks, 'ask') as ask, \
                mock.patch.object(self.host.threading, 'Thread') as thread:
            for _ in range(3):
                host.keys_round()
        self.assertFalse(ask.called)
        self.assertFalse(thread.called, 'no hourly report of the desks')
        self.assertIsNone(host.last_sync)
        on = self.host_object(desk_keys=True)
        with mock.patch.object(self.host.tchost, 'JOINED_FILE', str(joined)), \
                mock.patch.object(self.host.threading, 'Thread') as thread:
            on.keys_round()
        self.assertTrue(thread.called, 'on: the desks are reported as before')

    def test_the_source_gates_every_contact_with_the_service(self):
        # the three places thinclient-host reaches the service from, each behind the setting; one line at the start
        text = (RFS / 'usr/local/sbin/thinclient-host').read_text(encoding='utf-8')
        self.assertIn("            if self.cfg.get('desk_keys'):\n                self.key_ask(desk)\n", text)
        self.assertIn("        if self.cfg.get('desk_keys') and os.path.exists(tchost.JOINED_FILE) and (", text)
        self.assertIn("    if not desk_keys_on():\n        log(\"desks' keys service: not used", text)
        self.assertEqual(text.count('tcdesks.desk_key('), 1)
        self.assertEqual(text.count('tcdesks.sync('), 2)
        self.assertIn('keys=desk_keys_on()', text)
        self.assertIn('desks enrol with their own approval code (host.desk_keys is off)', text)

    def test_a_desk_that_asks_while_it_is_off_is_said_once_and_the_service_is_not_asked(self):
        host = self.host_object()
        with mock.patch.object(self.host.tcdesks, 'ask') as ask, \
                mock.patch.object(self.host.threading, 'Thread') as thread:
            for _ in range(3):
                host.message(1, '{"join":"want"}')
            host.message(2, '{"join":"want"}')
        self.assertFalse(ask.called or thread.called)
        self.assertEqual(len(self.said), 2, self.said)
        self.assertIn('desk 1: asked for a key, but host.desk_keys is off', self.said[0])
        on = self.host_object(desk_keys=True)
        with mock.patch.object(self.host.threading, 'Thread') as thread:
            on.message(1, '{"join":"want"}')
        self.assertTrue(thread.called, 'on: the service is asked, in the background')

    def test_the_pcs_enrolment_still_goes_to_its_desk(self):
        # kept from P295 in both cases: it needs no service, and the desk shows no first-start page
        host = self.host_object()
        with mock.patch.object(self.host.tcdesks, 'host_enrolment', return_value={'server': 'https://erp.example.com'}):
            host.message(2, '{"enrol":"want"}')
        self.assertEqual(host.told, [(2, 'enrol', {'server': 'https://erp.example.com'})])

    def test_the_kept_copy_holds_the_name_only_when_it_is_on(self):
        # an earlier image started again (a rollback) drops a kept copy with a name it does not know
        kept = self.tmp / 'desks' / self.host.SETTINGS_KEPT
        with mock.patch.object(self.host.os.path, 'ismount', return_value=True):
            self.applied(desks_max=3)
            self.assertIs(self.host.keep_host_settings()['desk_keys'], False)
            self.assertNotIn('desk_keys', json.loads(kept.read_text(encoding='utf-8')))
            self.said.clear()
            self.host.keep_host_settings()
            self.assertEqual(self.said, [], 'nothing new: not written again')
            self.applied(desks_max=3, desk_keys=True)
            self.host.keep_host_settings()
            self.assertIs(json.loads(kept.read_text(encoding='utf-8'))['desk_keys'], True)
            self.applied(desks_max=3)
            self.host.keep_host_settings()
            self.assertNotIn('desk_keys', json.loads(kept.read_text(encoding='utf-8')))
        self.assertEqual(tchost.settings(str(kept))['desks_max'], 3)


class Units(unittest.TestCase):
    def test_the_desk_channel_starts_before_the_enrolment_and_the_pc_syncs_after_each_join(self):
        desk = (RFS / 'etc/systemd/system/thinclient-desk.service').read_text(encoding='utf-8')
        self.assertIn('Before=thinclient-enrol.service shutdown.target', desk)
        self.assertIn('DefaultDependencies=no', desk)
        tailnet = (RFS / 'etc/systemd/system/thinclient-tailnet.service').read_text(encoding='utf-8')
        self.assertIn('ExecStartPost=-/usr/bin/systemctl --no-block start thinclient-desks-sync.service', tailnet)
        sync = (RFS / 'etc/systemd/system/thinclient-desks-sync.service').read_text(encoding='utf-8')
        for line in ('ExecStart=/usr/local/sbin/thinclient-host desks-sync', 'ConditionKernelCommandLine=!tc_desk',
                     'After=thinclient-tailnet.service thinclient-host-mode.service'):
            self.assertIn(line, sync)


if __name__ == '__main__':
    unittest.main()
