"""LocalSend on the thin client (P308; owner, 20 December 2026): the protocol against a fake peer (a second copy of our
own service, and raw protocol requests over HTTPS on this machine), the settings and their ranges, the firewall rule,
file names and types, discovery and the Desk page's local API. The image's own files are imported for real; nft,
tailscale and thinclient-profile-ctl are not run. What needs a real network and a real LocalSend app (multicast across
the office network, Android and Windows apps) is checked on the test site. Written with AI assistance (Claude)."""
import hashlib
import http.client
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import thinclient as tc  # noqa: E402
import tclocalsend as ls  # noqa: E402
import tcsettings  # noqa: E402

GUIDE = (ROOT / 'docs/guides/thin-client-localsend.md').read_text(encoding='utf-8')
README = (MODULE / 'README.md').read_text(encoding='utf-8')
SERVICE = RFS / 'usr/local/sbin/thinclient-localsend'
OPENSSL = shutil.which('openssl')
ORIGIN = 'https://desk.example.com'


def load_service():
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader('thinclient_localsend', str(SERVICE))
    spec = importlib.util.spec_from_loader('thinclient_localsend', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def settings(**changes):
    s = dict(tcsettings.DEFAULTS['localsend'])
    s.update(changes)
    return s


class NamesAndTypes(unittest.TestCase):
    def test_a_senders_name_is_never_a_path(self):
        cases = {
            '../../etc/passwd': 'passwd', '..\\..\\boot.ini': 'boot.ini', '/abs/report.pdf': 'report.pdf',
            '.hidden.pdf': 'hidden.pdf', '..': 'file', '': 'file', '   ': 'file', 'a\x00b\x1f.pdf': 'ab.pdf',
            'folder/': 'file', 'Bill 2026 (copy).pdf': 'Bill 2026 (copy).pdf', None: 'file', 42: 'file',
        }
        for given, want in cases.items():
            self.assertEqual(ls.safe_file_name(given), want, repr(given))
        long = ls.safe_file_name('é' * 300 + '.pdf')
        self.assertLessEqual(len(long.encode('utf-8')), 255)
        long.encode('utf-8').decode('utf-8')     # never cut inside a character

    def test_the_alias_is_ls_and_the_name_before_the_at(self):
        self.assertEqual(ls.alias_for('asha.rao@example.com'), 'LS_asha.rao')
        self.assertEqual(ls.alias_for('Administrator'), 'LS_Administrator')
        self.assertEqual(ls.alias_for('x"; rm -rf /@a'), 'LS_xrm-rf')
        for nobody in ('', None, '@example.com'):
            self.assertEqual(ls.alias_for(nobody), '')

    def test_file_types(self):
        default = tcsettings.DEFAULTS['localsend']['allowed_types']
        self.assertEqual(default, ['documents', 'images'])
        ok = [('a.pdf', 'application/pdf'), ('a.PDF', ''), ('b.docx',
              'application/vnd.openxmlformats-officedocument.wordprocessingml.document'), ('c.jpg', 'image/jpeg'),
              ('d.png', 'application/octet-stream'), ('e.xlsx', None)]
        for name, mime in ok:
            self.assertTrue(ls.type_allowed(name, mime, default), name)
        refused = [('a.exe', ''), ('a.svg', 'image/svg+xml'), ('noext', ''), ('a.pdf', 'application/x-msdownload'),
                   ('a.mp4', 'video/mp4'), ('a.zip', 'application/zip'), ('a.jpg', 'text/html')]
        for name, mime in refused:
            self.assertFalse(ls.type_allowed(name, mime, default), name)
        self.assertTrue(ls.type_allowed('a.mp4', 'video/mp4', ['video']))
        self.assertTrue(ls.type_allowed('a.zip', '', ['archives']))
        self.assertTrue(ls.type_allowed('noext', '', ['any']))
        self.assertEqual(set(ls.TYPES), set(tcsettings.LOCALSEND_TYPES))

    def test_every_type_is_in_the_guide(self):
        for category, (exts, _mimes) in ls.TYPES.items():
            self.assertIn(f'`{category}`', GUIDE)
            row = next(line for line in GUIDE.splitlines() if line.startswith(f'| `{category}`'))
            for ext in exts:
                self.assertIn(ext, row, f'{ext} of {category} is missing from the guide')


class Settings(unittest.TestCase):
    def check(self, **changes):
        return tcsettings.check({'localsend': changes})

    def bad(self, **changes):
        with self.assertRaises(tcsettings.SettingsError):
            self.check(**changes)

    def test_defaults_are_the_owners(self):
        self.assertEqual(self.check()['localsend'], {'receive': True, 'send': True, 'max_mb': 10,
                                                     'allowed_types': ['documents', 'images'], 'peers': 'all'})
        self.assertNotIn('send_folders', tcsettings.DEFAULTS['localsend'], 'owner: not only from Downloads')

    def test_ranges(self):
        for value in (0, 101, '10', True, 1.5):
            self.bad(max_mb=value)
        self.assertEqual(self.check(max_mb=1)['localsend']['max_mb'], 1)
        self.assertEqual(self.check(max_mb=100)['localsend']['max_mb'], 100)
        for value in ('yes', 1, None):
            self.bad(receive=value)
            self.bad(send=value)
        for value in ('everyone', '', None):
            self.bad(peers=value)
        self.check(peers='organization')
        for value in ([], ['documents', 'documents'], ['exe'], ['any', 'images'], 'documents', [None]):
            self.bad(allowed_types=value)
        self.check(allowed_types=['any'])
        self.check(allowed_types=list(tcsettings.LOCALSEND_TYPES))
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'localsend': {'send_folders': ['Downloads']}})

    def test_the_file_and_the_signed_file(self):
        files = tcsettings.files(self.check(max_mb=20))
        text, group = files['etc/thinclient/localsend.json']
        self.assertEqual(group, 'localsend')
        self.assertEqual(json.loads(text)['max_mb'], 20)
        self.assertNotIn('localsend', tc.settings_file(tc.check_profile({}), 3), 'images before P308 still take it')
        signed = tc.settings_file(tc.check_profile({'localsend': {'peers': 'organization'}}), 3)
        self.assertEqual(signed['localsend'], {'peers': 'organization'})
        older = []
        tcsettings.check({'localsend': {'max_mb': 5, 'later': 1}}, older)
        self.assertEqual(older, ['localsend.later'])

    def test_every_setting_is_in_the_readme_and_the_guide(self):
        for key in tcsettings.DEFAULTS['localsend']:
            self.assertIn(f'`localsend.{key}`', README)
            self.assertIn(f'`localsend.{key}`', GUIDE)

    def test_nothing_restarts(self):
        text = (RFS / 'usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'localsend': [],", text)


class Firewall(unittest.TestCase):
    def test_modes(self):
        on = settings()
        self.assertEqual(ls.firewall_mode(on, signed_in=False), 'closed')
        self.assertEqual(ls.firewall_mode(on, signed_in=True, running=False), 'closed')
        self.assertEqual(ls.firewall_mode(on, signed_in=True), 'open')
        self.assertEqual(ls.firewall_mode(settings(receive=False), True), 'udp')
        self.assertEqual(ls.firewall_mode(settings(receive=False, send=False), True), 'closed')
        self.assertEqual(ls.firewall_mode(settings(peers='organization'), True), 'org-open')
        self.assertEqual(ls.firewall_mode(settings(peers='organization', receive=False), True), 'org-udp')

    def test_rules(self):
        closed = ls.firewall_rules('closed')
        self.assertNotIn('accept\n', closed.replace('policy accept;', ''))
        self.assertIn('tcp dport 53317 drop', closed)
        self.assertIn('udp dport 53317 drop', closed)
        opened = ls.firewall_rules('open')
        for iface in ('en*', 'eth*', 'wl*', 'tailscale0'):
            self.assertIn(f'iifname "{iface}" tcp dport 53317 accept', opened)
            self.assertIn(f'iifname "{iface}" udp dport 53317 accept', opened)
        self.assertLess(opened.index('accept', opened.index('policy accept;') + 14), opened.index('tcp dport 53317 drop'))
        udp = ls.firewall_rules('udp')
        self.assertNotIn('tcp dport 53317 accept', udp)
        self.assertIn('iifname "wl*" udp dport 53317 accept', udp)
        org = ls.firewall_rules('org-open')
        self.assertIn('iifname "tailscale0" tcp dport 53317 accept', org)
        self.assertNotIn('en*', org)
        for mode in ('closed', 'udp', 'open', 'org-udp', 'org-open'):
            rules = ls.firewall_rules(mode)
            self.assertTrue(rules.startswith('table inet thinclient_localsend\ndelete table inet thinclient_localsend'))

    def test_desks_ports(self):
        """P326 with P281: each desk's port open to the PC itself always, to the office network only while that desk is
        announced, never from the private network; UDP 53317 on the office network while a desk is announced."""
        rules = ls.firewall_rules('closed', (53318, 53319), (53319,))
        for port in (53318, 53319):
            self.assertIn(f'iifname "lo" tcp dport {port} accept', rules)
            self.assertIn(f'tcp dport {port} drop', rules)
            self.assertNotIn(f'iifname "tailscale0" tcp dport {port}', rules)
        self.assertNotIn('iifname "en*" tcp dport 53318 accept', rules)
        self.assertIn('iifname "en*" tcp dport 53319 accept', rules)
        self.assertIn('iifname "wl*" tcp dport 53319 accept', rules)
        self.assertLess(rules.index('iifname "wl*" tcp dport 53319 accept'), rules.index('tcp dport 53319 drop'))
        for iface in ls.LAN_IFACES:
            self.assertIn(f'iifname "{iface}" udp dport 53317 accept', rules)
        self.assertNotIn('iifname "tailscale0" udp dport 53317 accept', rules)
        none_open = ls.firewall_rules('closed', (53318, 53319), ())
        self.assertNotIn('udp dport 53317 accept', none_open)
        self.assertNotIn('tcp dport 53319 accept', none_open.replace('iifname "lo" tcp dport 53319 accept', ''))
        self.assertEqual(ls.firewall_rules('open', (), ()), ls.firewall_rules('open'))
        self.assertEqual(ls.firewall_rules('open', (53318,), (53318,)).count('iifname "en*" udp dport 53317 accept'), 1)

    def test_the_unit_closes_the_port_when_it_stops(self):
        unit = (RFS / 'etc/systemd/system/thinclient-localsend.service').read_text(encoding='utf-8')
        self.assertIn('ExecStopPost=/usr/local/sbin/thinclient-localsend close', unit)
        self.assertIn('CapabilityBoundingSet=CAP_NET_ADMIN CAP_DAC_READ_SEARCH', unit)
        self.assertIn('ProtectSystem=strict', unit)
        self.assertIn('MemoryMax=400M', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-localsend"', customize)
        self.assertIn('in_root systemctl enable thinclient-localsend.service', customize)
        self.assertIn('openssl', tc.CORE_PACKAGES)


class Discovery(unittest.TestCase):
    def core(self, **changes):
        core = ls.Core('ab' * 32, port=53317)
        core.alias, core.settings = 'LS_me', settings(**changes)
        return core

    def announcement(self, **changes):
        data = {'alias': 'Nice Orange', 'version': '2.0', 'deviceModel': 'Samsung', 'deviceType': 'mobile',
                'fingerprint': 'f' * 64, 'port': 53317, 'protocol': 'https', 'download': False, 'announce': True}
        data.update(changes)
        return json.dumps(data).encode()

    def test_an_announcement_is_answered_by_register_else_by_multicast(self):
        core, calls, replies = self.core(), [], []
        core.on_datagram(self.announcement(), '192.168.1.20', calls.append, replies.append)
        self.assertEqual([(p.address, p.port, p.protocol, p.fp) for p in calls],
                         [('192.168.1.20', 53317, 'https', 'f' * 64)])
        self.assertEqual(replies, [])
        peers = core.peer_list()
        self.assertEqual((peers[0]['alias'], peers[0]['source'], peers[0]['device_type']),
                         ('Nice Orange', 'lan', 'mobile'))

        def fails(_peer):
            raise OSError('refused')
        core.on_datagram(self.announcement(fingerprint='e' * 64), '192.168.1.21', fails, replies.append)
        answer = json.loads(replies[0])
        self.assertIs(answer['announce'], False)
        self.assertEqual((answer['alias'], answer['fingerprint'], answer['port'], answer['protocol']),
                         ('LS_me', 'ab' * 32, 53317, 'https'))

    def test_a_reply_and_our_own_echo_are_not_answered(self):
        core, calls = self.core(), []
        core.on_datagram(self.announcement(announce=False), '192.168.1.20', calls.append, calls.append)
        core.on_datagram(self.announcement(fingerprint='ab' * 32), '192.168.1.9', calls.append, calls.append)
        core.on_datagram(b'not json', '192.168.1.9', calls.append, calls.append)
        self.assertEqual(calls, [])
        self.assertEqual(len(core.peer_list()), 1)

    def test_silent_while_nobody_is_signed_in(self):
        core, calls = self.core(), []
        core.alias = ''
        core.on_datagram(self.announcement(), '192.168.1.20', calls.append, calls.append)
        self.assertEqual((calls, core.peer_list()), ([], []))

    def test_organization_means_the_private_network_only(self):
        core, calls = self.core(peers='organization'), []
        core.on_datagram(self.announcement(alias='LS_colleague'), '192.168.1.20', calls.append, calls.append)
        self.assertEqual(core.peer_list(), [], 'a LAN name proves nothing')
        core.tailnet = {'100.64.0.7'}
        core.on_datagram(self.announcement(fingerprint='d' * 64), '100.64.0.7', calls.append, calls.append)
        self.assertEqual([p['source'] for p in core.peer_list()], ['lan'], 'a multicast source is never trusted')
        self.assertFalse(core.allowed_address('100.64.0.8'), 'not in this private network\'s list')

    def test_verified_only_for_our_thin_clients_over_the_private_network(self):
        core = self.core()
        core.tailnet, core.thin_clients = {'100.64.0.5', '100.64.0.9'}, {'100.64.0.5'}
        colleague = {'alias': 'LS_asha', 'fingerprint': 'd' * 64, 'fullName': 'Asha Rao'}
        core.note_peer(ls.clean_info(colleague), '100.64.0.5', 'private-network')
        core.note_peer(ls.clean_info(colleague), '192.168.1.30', 'lan')      # the same alias on the office network
        core.note_peer(ls.clean_info({'alias': 'LS_asha', 'fingerprint': 'e' * 64, 'fullName': 'Asha Rao'}),
                       '100.64.0.9', 'private-network')                       # on the private network, not a thin client
        rows = {p['address']: p for p in core.peer_list()}
        self.assertEqual(set(rows), {'100.64.0.5', '192.168.1.30', '100.64.0.9'}, 'listed separately')
        self.assertEqual((rows['100.64.0.5']['verified'], rows['100.64.0.5']['full_name']), (True, 'Asha Rao'))
        for address in ('192.168.1.30', '100.64.0.9'):
            self.assertEqual((rows[address]['verified'], rows[address]['full_name']), (False, ''), address)
        self.assertEqual(rows['100.64.0.5']['to'], 'd' * 64 + '@100.64.0.5')
        peer, _alias = core.resolve(rows['192.168.1.30']['to'])
        self.assertEqual(peer.address, '192.168.1.30', 'the row the person picked')
        with self.assertRaises(ls.Refusal):
            core.resolve('d' * 64 + '@10.9.9.9')

    def test_the_full_name_goes_to_our_thin_clients_only(self):
        core = self.core()
        core.tailnet, core.thin_clients = {'100.64.0.5', '100.64.0.7'}, {'100.64.0.5'}
        self.assertNotIn('fullName', core.info_for('100.64.0.5'), 'none given yet')
        with self.assertRaises(ls.Refusal):
            core.set_full_name('asha.rao@example.com')
        self.assertEqual(core.set_full_name('Asha Rao'), {'full_name': 'Asha Rao'})
        self.assertEqual(core.info_for('100.64.0.5')['fullName'], 'Asha Rao')
        for caller in ('192.168.1.30', '100.64.0.6', '100.64.0.7'):     # 100.64.0.7: on the private network, untagged
            self.assertNotIn('fullName', core.info_for(caller), caller)
        self.assertNotIn('fullName', core.register({'alias': 'X', 'fingerprint': 'c' * 64}, '192.168.1.30'))
        self.assertEqual(core.register({'alias': 'X', 'fingerprint': 'c' * 64}, '100.64.0.5')['fullName'], 'Asha Rao')
        self.assertEqual(ls.clean_info({'alias': 'a', 'fingerprint': 'f', 'fullName': 'x@y.z'})['full_name'], '')
        core.end()
        self.assertEqual(core.full_name, '', 'forgotten at sign-out')
        core.alias = ''
        with self.assertRaises(ls.Refusal):
            core.set_full_name('Asha Rao')

    def test_the_incoming_offer_carries_the_same_mark_as_the_send_list(self):
        core = self.core()
        core.tailnet, core.thin_clients = {'100.64.0.5', '100.64.0.9'}, {'100.64.0.5'}

        def offer(address, full_name='', fp='d' * 64):
            info = ls.clean_info({'alias': 'LS_asha', 'fingerprint': fp, 'fullName': full_name})
            core.offer = {'id': 'o1', 'info': info, 'address': address, 'files': [], 'total': 0,
                          'created': core.clock(), 'decision': None, 'alias': core.alias}
            one = core.status()['incoming'][0]
            return one['verified'], one['full_name']

        self.assertEqual(offer('100.64.0.5', 'Asha Rao'), (True, 'Asha Rao'))
        self.assertEqual(offer('100.64.0.5'), (True, ''), 'no name known yet')
        core.note_peer(ls.clean_info({'alias': 'LS_asha', 'fingerprint': 'd' * 64, 'fullName': 'Asha Rao'}),
                       '100.64.0.5', 'private-network')
        self.assertEqual(offer('100.64.0.5'), (True, 'Asha Rao'), 'the name from its row')
        for address in ('192.168.1.30', '100.64.0.9', '100.64.0.6'):   # office network; untagged; not in the list
            self.assertEqual(offer(address, 'Asha Rao'), (False, ''), address)

    def test_the_private_networks_thin_clients_by_the_administrators_tag(self):
        tag = ['tag:thinclient']
        status = {'Self': {'HostName': 'thinclient-aaaaaa'}, 'Peer': {
            'k1': {'HostName': 'pc-at-desk', 'Online': True, 'Tags': tag,
                   'TailscaleIPs': ['100.64.0.5', 'fd7a:115c:a1e0::5']},
            'k2': {'HostName': 'thinclient-9f9f9f', 'Online': False, 'Tags': tag, 'TailscaleIPs': ['100.64.0.6']},
            'k3': {'HostName': 'laptop', 'Online': True, 'TailscaleIPs': ['100.64.0.9']},
            # a member's own device that calls itself a thin client: no tag, so not one of ours
            'k4': {'HostName': 'thinclient-1a2b3c', 'Online': True, 'TailscaleIPs': ['100.64.0.10']},
            'k5': {'HostName': 'thinclient-4d4d4d', 'Online': True, 'Tags': ['tag:phone'],
                   'TailscaleIPs': ['100.64.0.11']}}}
        addresses, thin = ls.tailnet_peers(status)
        self.assertEqual(thin, [{'name': 'pc-at-desk', 'address': '100.64.0.5'}])
        self.assertIn('100.64.0.9', addresses)
        core = self.core()
        core.tailnet, core.thin_clients = addresses, {p['address'] for p in thin}
        fake = {'alias': 'LS_boss', 'fingerprint': '9' * 64, 'fullName': 'The Boss'}
        core.note_peer(ls.clean_info(fake), '100.64.0.10', 'private-network')
        row = core.peer_list()[0]
        self.assertEqual((row['verified'], row['full_name']), (False, ''), 'a name it gives itself proves nothing')

    def test_a_multicast_source_is_never_the_private_network(self):
        core = self.core()
        core.tailnet, core.thin_clients = {'100.64.0.5'}, {'100.64.0.5'}
        core.on_datagram(self.announcement(fullName='Spoofed'), '100.64.0.5', lambda p: None, lambda d: None)
        row = core.peer_list()[0]
        self.assertEqual((row['source'], row['verified'], row['full_name']), ('lan', False, ''))
        self.assertEqual(ls.tailnet_peers({}), (set(), []))


class Desks(unittest.TestCase):
    """LocalSend for desks (P326 with P281; owner, 21 December 2026): the PC announces each desk that is announcing,
    with the PC's port for it, and answers other devices' announcements for it; a desk does not announce itself."""

    DESK = {'alias': 'LS_ravi', 'fingerprint': 'd' * 64}

    def announcement(self, **changes):
        data = {'alias': 'Laptop', 'version': '2.0', 'deviceModel': 'Windows', 'deviceType': 'desktop',
                'fingerprint': 'f' * 64, 'port': 53317, 'protocol': 'https', 'download': False, 'announce': True}
        data.update(changes)
        return json.dumps(data).encode()

    def test_a_desk_knows_it_is_one(self):
        self.assertTrue(ls.is_desk('boot=live live-media=/dev/vda quiet tc_desk=2 tc_desks=2'))
        self.assertFalse(ls.is_desk('boot=live tc_desks=2'))
        self.assertFalse(ls.is_desk(''))

    def test_the_ports_come_from_the_hosts_mode_file(self):
        self.assertEqual(ls.desk_ports({'mode': 'host', 'localsend_ports': {'1': 53318, '2': 53319}}),
                         {1: 53318, 2: 53319})
        self.assertEqual(ls.desk_ports({'mode': 'native', 'localsend_ports': {'1': 53318}}), {})
        self.assertEqual(ls.desk_ports({'mode': 'host'}), {})
        self.assertEqual(ls.desk_ports(None), {})
        self.assertEqual(ls.desk_ports({'mode': 'host', 'localsend_ports': {
            '1': 53317, '2': True, '3': '53320', '5': 53322, 'x': 53323, '4': 1024}}), {})

    def test_only_desks_that_answer_are_announced(self):
        relay = ls.DeskRelay()
        found = relay.check({1: 53318, 2: 53319}, lambda port: dict(self.DESK) if port == 53319 else None)
        self.assertEqual(found, {2: dict(self.DESK, port=53319)})
        [message] = ls.DeskRelay.messages(relay.snapshot(), True)
        info = json.loads(message)
        self.assertEqual((info['alias'], info['fingerprint'], info['port'], info['protocol'], info['announce']),
                         ('LS_ravi', 'd' * 64, 53319, 'https', True))
        self.assertNotIn('fullName', info, 'never a full name on the office network')
        relay.check({1: 53318, 2: 53319}, lambda port: None)
        self.assertEqual(relay.snapshot(), {}, 'signed out there: no longer announced')

    def test_other_devices_announcements_are_answered_for_the_desks(self):
        relay, replies = ls.DeskRelay(), []
        relay.on_datagram(self.announcement(), '192.168.1.20', replies.append)
        self.assertEqual(replies, [], 'no desk announced: nothing to answer')
        relay.check({1: 53318}, lambda port: dict(self.DESK))
        relay.on_datagram(self.announcement(), '192.168.1.20', replies.append)
        answer = json.loads(replies[0])
        self.assertEqual((answer['alias'], answer['port'], answer['announce']), ('LS_ravi', 53318, False))
        replies.clear()
        relay.on_datagram(self.announcement(announce=False), '192.168.1.20', replies.append)
        relay.on_datagram(self.announcement(fingerprint='d' * 64), '192.168.1.20', replies.append)
        relay.on_datagram(b'not json', '192.168.1.20', replies.append)
        self.assertEqual(replies, [], 'a reply, our own desk and noise are not answered')
        for _ in range(ls.RATE_PER_MINUTE + 5):
            relay.on_datagram(self.announcement(), '192.168.1.21', replies.append)
        self.assertEqual(len(replies), ls.RATE_PER_MINUTE)

    def test_the_service_announces_the_desks_once_their_ports_are_open(self):
        service = load_service()
        sent = []
        multicast = type('M', (), {'send': lambda _self, data: sent.append(json.loads(data))})()
        state = {'desks_shown': None, 'desks_announce': 0.0}
        desks = {1: dict(self.DESK, port=53318)}
        service.announce_desks(multicast, state, 1000.0, desks)
        self.assertEqual([(m['alias'], m['port'], m['announce']) for m in sent], [('LS_ravi', 53318, True)])
        service.announce_desks(multicast, state, 1001.0, desks)
        self.assertEqual(len(sent), 1, 'not again until ANNOUNCE_SECONDS')
        service.announce_desks(multicast, state, 1000.0 + ls.ANNOUNCE_SECONDS, desks)
        self.assertEqual(len(sent), 2)
        service.announce_desks(multicast, state, 1001.0 + ls.ANNOUNCE_SECONDS, {})
        self.assertEqual(len(sent), 2, 'nobody left to announce')
        text = SERVICE.read_text(encoding='utf-8')
        self.assertIn("pass            # a desk: its PC announces it on the office network", text)
        self.assertIn("if ports and state['mode'] == want:", text, 'announced only once the firewall has the port')
        self.assertIn("firewall('closed', host_desk_ports().values())", text)


@unittest.skipUnless(OPENSSL, 'needs openssl for the certificates')
class Protocol(unittest.TestCase):
    """A thin client against a fake peer over real HTTPS on this machine."""

    @classmethod
    def setUpClass(cls):
        cls.service = load_service()
        cls.tmp = tempfile.mkdtemp()
        cls.certs = {}
        for name in ('a', 'b'):
            cert, key = os.path.join(cls.tmp, name + '.pem'), os.path.join(cls.tmp, name + '.key')
            subprocess.run([OPENSSL, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj',
                            '/CN=LocalSend User', '-keyout', key, '-out', cert], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with open(cert, encoding='ascii') as handle:
                fp = ls.fingerprint(ls.ssl.PEM_cert_to_DER_cert(handle.read()))
            cls.certs[name] = (cert, key, fp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.offer_seconds = ls.OFFER_SECONDS
        self.servers = []

    def tearDown(self):
        ls.OFFER_SECONDS = self.offer_seconds
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def start(self, name, **changes):
        cert, key, fp = self.certs[name]
        server_ctx = ls.ssl.SSLContext(ls.ssl.PROTOCOL_TLS_SERVER)
        server_ctx.load_cert_chain(cert, key)
        core = ls.Core(fp, ctx=ls.client_context(cert, key))
        core.alias, core.settings = 'LS_' + name, settings(**changes)
        server_class = type('Server', (self.service.TLSServer,), {'tls': server_ctx})
        server = server_class(('127.0.0.1', 0), ls.lan_handler(core))
        core.port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        return core

    def peer(self, core, fp=None):
        return ls.Peer('127.0.0.1', core.port, 'https', core.fp if fp is None else fp)

    def desk(self, core, answer, wait=5):
        """The Desk page: answers the first offer that shows up."""
        def run():
            end = time.monotonic() + wait
            while time.monotonic() < end:
                offers = core.status()['incoming']
                if offers:
                    if answer is not None:
                        core.decide(offers[0]['id'], answer)
                    return
                time.sleep(0.05)
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    def prepare(self, core, files, info=None):
        body = {'info': info or {'alias': 'Phone', 'version': '2.0', 'deviceModel': None, 'deviceType': 'mobile',
                                 'fingerprint': 'c' * 64, 'port': 53317, 'protocol': 'https', 'download': False},
                'files': files}
        status, raw, _ = ls.call(self.peer(core), 'POST', ls.BASE + 'prepare-upload', body, timeout=10)
        return status, (json.loads(raw) if raw else None)

    @staticmethod
    def one(name='report.pdf', data=b'%PDF-1.4 hello', mime='application/pdf', sha=True):
        return {'f1': {'id': 'f1', 'fileName': name, 'size': len(data), 'fileType': mime,
                       'sha256': hashlib.sha256(data).hexdigest() if sha else None, 'preview': None}}

    def upload(self, core, sid, fid, token, data):
        path = f'{ls.BASE}upload?sessionId={quote(sid)}&fileId={quote(fid)}&token={quote(token)}'
        status, _, _ = ls.call(self.peer(core), 'POST', path, data, ctype='application/octet-stream')
        return status

    def test_info_and_register(self):
        a = self.start('a')
        status, raw, seen = ls.call(self.peer(a), 'GET', ls.BASE + 'info')
        info = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(seen, a.fp, 'the fingerprint is the certificate\'s SHA-256')
        self.assertEqual((info['alias'], info['version'], info['deviceType'], info['fingerprint']),
                         ('LS_a', '2.0', 'desktop', a.fp))
        status, raw, _ = ls.call(self.peer(a), 'POST', ls.BASE + 'register',
                                 {'alias': 'Laptop', 'version': '2.0', 'deviceModel': 'Windows', 'deviceType': 'desktop',
                                  'fingerprint': 'c' * 64, 'port': 53317, 'protocol': 'https', 'download': False})
        self.assertEqual(status, 200)
        self.assertNotIn('port', json.loads(raw))
        self.assertEqual([p['alias'] for p in a.peer_list()], ['Laptop'])

    def test_the_pc_asks_a_desk_through_its_port(self):
        """P326 with P281: the PC's check of a desk (GET /info through the desk's port) names it while someone is
        signed in there, with the fingerprint its certificate has, and nothing otherwise."""
        a = self.start('a')
        self.assertEqual(ls.desk_info(a.port), {'alias': 'LS_a', 'fingerprint': a.fp})
        a.alias = ''
        self.assertIsNone(ls.desk_info(a.port), 'nobody signed in on the desk')
        a.alias = 'LS_a'
        a.settings = settings(receive=False, send=False)
        self.assertIsNone(ls.desk_info(a.port), 'both switches off on the desk')
        a.settings = settings()
        a.fp = 'e' * 64
        self.assertIsNone(ls.desk_info(a.port), 'a fingerprint its certificate does not have')

    def test_receive_after_accept(self):
        a = self.start('a')
        data = b'%PDF-1.4 hello'
        self.desk(a, True)
        status, answer = self.prepare(a, self.one(name='../../etc/report.pdf', data=data))
        self.assertEqual(status, 200)
        self.assertEqual(set(answer['files']), {'f1'})
        self.assertEqual(self.upload(a, answer['sessionId'], 'f1', 'wrong', data), 403)
        self.assertEqual(self.upload(a, answer['sessionId'], 'f1', answer['files']['f1'], data), 200)
        received = a.status()['received']
        self.assertEqual([(r['name'], r['size'], r['from_alias']) for r in received], [('report.pdf', len(data), 'Phone')])
        self.assertEqual(a.held_file(received[0]['id']), data)
        self.assertEqual(a.saved(received[0]['id']), {'id': received[0]['id'], 'saved': True})
        self.assertEqual(a.status()['received'], [])
        self.assertEqual(self.upload(a, answer['sessionId'], 'f1', answer['files']['f1'], data), 403, 'once only')

    def test_checksum_mismatch(self):
        a = self.start('a')
        self.desk(a, True)
        status, answer = self.prepare(a, self.one(data=b'%PDF-1.4 hello'))
        self.assertEqual(self.upload(a, answer['sessionId'], 'f1', answer['files']['f1'], b'%PDF-1.4 HELLO'), 422)
        self.assertEqual(a.status()['received'], [])

    def test_refusals(self):
        a = self.start('a', max_mb=1)
        self.desk(a, False)
        self.assertEqual(self.prepare(a, self.one())[0], 403, 'declined')
        ls.OFFER_SECONDS = 1
        self.assertEqual(self.prepare(a, self.one())[0], 403, 'no answer in time')
        self.assertEqual(a.status()['incoming'], [])
        big = {'f1': {'id': 'f1', 'fileName': 'big.pdf', 'size': 1024 * 1024 + 1, 'fileType': 'application/pdf'}}
        self.assertEqual(self.prepare(a, big)[0], 403, 'over max_mb, refused before the person is asked')
        self.assertEqual(self.prepare(a, self.one(name='setup.exe', mime='application/x-msdownload'))[0], 403)
        self.assertEqual(self.prepare(a, {})[0], 400)
        status, _ = self.prepare(a, self.one(), info={'alias': ''})
        self.assertEqual(status, 400)
        a.alias = ''
        self.assertEqual(self.prepare(a, self.one())[0], 403, 'nobody signed in')
        a.alias, a.settings = 'LS_a', settings(receive=False)
        self.assertEqual(self.prepare(a, self.one())[0], 403, 'receive off')
        a.settings = settings(peers='organization')
        self.assertEqual(self.prepare(a, self.one())[0], 403, 'not on the private network')

    def test_one_transfer_at_a_time(self):
        a = self.start('a')
        results = []
        first = threading.Thread(target=lambda: results.append(self.prepare(a, self.one())[0]), daemon=True)
        first.start()
        end = time.monotonic() + 5
        while not a.status()['incoming'] and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(self.prepare(a, self.one())[0], 409)
        a.decide(a.status()['incoming'][0]['id'], False)
        first.join(5)
        self.assertEqual(results, [403])

    def test_too_many_requests(self):
        a = self.start('a')
        body = {'alias': 'X', 'fingerprint': 'c' * 64}
        codes = [ls.call(self.peer(a), 'POST', ls.BASE + 'register', body)[0] for _ in range(ls.RATE_PER_MINUTE + 1)]
        self.assertEqual(codes[-1], 429)

    def wait(self, core, tid, states=('done', 'declined', 'failed', 'cancelled')):
        end = time.monotonic() + 15
        while time.monotonic() < end:
            t = core.transfer(tid)
            if t['state'] in states:
                return t
            time.sleep(0.05)
        self.fail('the transfer did not finish')

    def test_send_to_another_thin_client(self):
        a, b = self.start('a'), self.start('b')
        self.desk(a, True)
        data = b'\x89PNG' + os.urandom(5000)
        started = b.start_send(f'127.0.0.1:{a.port}', 'photo.png', data)
        self.assertEqual(started['state'], 'waiting')
        t = self.wait(b, started['id'])
        self.assertEqual((t['state'], t['sent'], t['to']['alias']), ('done', len(data), 'LS_a'))
        self.assertEqual(a.held_file(a.status()['received'][0]['id']), data)
        self.assertIn(a.fp, [p['fingerprint'] for p in b.peer_list()], 'the address was asked and noted')

    def test_send_declined_and_wrong_certificate(self):
        a, b = self.start('a'), self.start('b')
        b.note_peer(ls.clean_info({'alias': 'LS_a', 'fingerprint': a.fp, 'port': a.port}), '127.0.0.1')
        self.desk(a, False)
        t = self.wait(b, b.start_send(a.fp, 'notes.txt', b'hello')['id'])
        self.assertEqual((t['state'], t['message']), ('declined', 'the other person declined'))
        b.note_peer(ls.clean_info({'alias': 'LS_fake', 'fingerprint': '0' * 64, 'port': a.port}), '127.0.0.1')
        t = self.wait(b, b.start_send('0' * 64, 'notes.txt', b'hello')['id'])
        self.assertEqual(t['state'], 'failed')
        self.assertIn('different certificate', t['message'])
        self.assertEqual(a.status()['incoming'], [], 'nothing was sent to a device with another certificate')

    def test_send_refusals(self):
        b = self.start('b', max_mb=1)
        with self.assertRaises(ls.Refusal) as exc:
            b.start_send('127.0.0.1:1', 'tool.exe', b'MZ')
        self.assertEqual((exc.exception.status, exc.exception.code), (415, 'type-not-allowed'))
        for name in ('../x.pdf', '', '.x.pdf', 'a/b.pdf'):
            with self.assertRaises(ls.Refusal) as exc:
                b.start_send('127.0.0.1:1', name, b'x')
            self.assertEqual(exc.exception.code, 'bad-name')
        with self.assertRaises(ls.Refusal) as exc:
            b.start_send('127.0.0.1:1', 'a.pdf', b'x' * (1024 * 1024 + 1))
        self.assertEqual(exc.exception.code, 'too-large')
        with self.assertRaises(ls.Refusal) as exc:
            b.start_send('somewhere', 'a.pdf', b'x')
        self.assertEqual(exc.exception.code, 'unknown-peer')
        b.settings = settings(peers='organization')
        with self.assertRaises(ls.Refusal) as exc:
            b.start_send('192.168.1.5', 'a.pdf', b'x')
        self.assertEqual(exc.exception.code, 'unknown-peer')
        b.settings = settings(send=False)
        with self.assertRaises(ls.Refusal) as exc:
            b.start_send('127.0.0.1:1', 'a.pdf', b'x')
        self.assertEqual(exc.exception.code, 'off')
        b.alias = ''
        with self.assertRaises(ls.Refusal) as exc:
            b.start_send('127.0.0.1:1', 'a.pdf', b'x')
        self.assertEqual(exc.exception.code, 'not-signed-in')

    # ----- P311: the transfer record -----

    def recorded(self, core):
        events = []
        core.record = events.append
        return events

    def test_a_received_file_is_recorded_with_its_drive_copy(self):
        a = self.start('a')
        events = self.recorded(a)
        data = b'%PDF-1.4 hello'
        self.desk(a, True)
        _status, answer = self.prepare(a, self.one(data=data))
        self.upload(a, answer['sessionId'], 'f1', answer['files']['f1'], data)
        self.assertEqual(events, [], 'nothing until the Desk saved it')
        hid = a.status()['received'][0]['id']
        a.saved(hid, {'result': 'accepted', 'drive_path': 'Personal/Downloads/report.pdf',
                      'drive_link': 'https://drive.example.com/f/1'})
        [e] = events
        self.assertEqual((e['direction'], e['result'], e['file_name'], e['file_size'], e['sha256']),
                         ('received', 'accepted', 'report.pdf', len(data), hashlib.sha256(data).hexdigest()))
        self.assertEqual((e['peer_alias'], e['peer_address'], e['peer_fingerprint'], e['peer_verified']),
                         ('Phone', '127.0.0.1', 'c' * 64, False))
        self.assertEqual((e['drive_path'], e['drive_link']), ('Personal/Downloads/report.pdf',
                                                              'https://drive.example.com/f/1'))
        self.assertRegex(e['id'], r'^[0-9a-f]{32}$')
        self.assertNotIn(data, json.dumps(e).encode(), 'never a copy of the file')

    def test_declined_unanswered_virus_failed_and_signed_out(self):
        a = self.start('a')
        events = self.recorded(a)
        self.desk(a, False)
        self.prepare(a, self.one())
        ls.OFFER_SECONDS = 1
        self.prepare(a, self.one(name='late.pdf'))
        self.assertEqual([(e['result'], e['file_name'], e['detail']) for e in events],
                         [('declined', 'report.pdf', 'declined by the person'),
                          ('declined', 'late.pdf', 'no answer in 1 seconds')])
        events.clear()
        for name in ('virus.pdf', 'refused.pdf', 'held.pdf'):
            data = name.encode()
            self.desk(a, True)
            _status, answer = self.prepare(a, self.one(name=name, data=data))
            self.upload(a, answer['sessionId'], 'f1', answer['files']['f1'], data)
        held = {r['name']: r['id'] for r in a.status()['received']}
        a.saved(held['virus.pdf'], {'result': 'virus'})
        a.failed(held['refused.pdf'], 'upload-507')
        a.end()
        self.assertEqual([(e['result'], e['file_name']) for e in events],
                         [('virus', 'virus.pdf'), ('failed', 'refused.pdf'), ('failed', 'held.pdf')])
        self.assertEqual(events[2]['detail'], 'signed out before it was saved in Drive')

    def test_offers_refused_before_the_person_is_asked_are_recorded_and_capped(self):
        """Coordinator, 20 December 2026, on the owner's "who sent whom and what": a refused offer is recorded too."""
        a = self.start('a', max_mb=1)
        events = self.recorded(a)
        self.assertEqual(self.prepare(a, self.one(name='tool.exe', mime=''))[0], 403)
        self.assertEqual(self.prepare(a, self.one(data=b'x' * (1024 * 1024 + 1)))[0], 403)
        a.settings = settings(receive=False)
        self.prepare(a, self.one(name='off.pdf'))
        a.settings = settings(peers='organization')
        self.prepare(a, self.one(name='outside.pdf'))
        a.settings = settings()
        a.alias = ''
        self.prepare(a, self.one(name='nobody.pdf'))
        a.alias = 'LS_a'
        self.assertEqual([(e['result'], e['file_name'], e['sha256'], e['peer_alias'], e['peer_address']) for e in events],
                         [('refused-type', 'tool.exe', '', 'Phone', '127.0.0.1'),
                          ('refused-size', 'report.pdf', '', 'Phone', '127.0.0.1'),
                          ('refused-off', 'off.pdf', '', 'Phone', '127.0.0.1'),
                          ('refused-outside', 'outside.pdf', '', 'Phone', '127.0.0.1'),
                          ('refused-signed-out', 'nobody.pdf', '', 'Phone', '127.0.0.1')])
        self.assertEqual(events[1]['file_size'], 1024 * 1024 + 1)
        self.assertEqual(events[0]['detail'], 'file type not allowed')
        events.clear()
        body = {'info': {'alias': 'Flood', 'fingerprint': 'd' * 64}, 'files': self.one(name='x.exe', mime='')}
        a.counted = lambda address: True                     # the protocol's own limit (also 20) set aside here
        for _ in range(ls.REFUSED_PER_MINUTE + 5):
            with self.assertRaises(ls.Refusal):
                a.prepare_upload(body, '10.0.0.9')
        self.assertEqual(len(events), ls.REFUSED_PER_MINUTE)
        self.assertEqual(a.status()['refused_not_recorded'], 5)
        a.refused_times['10.0.0.9'] = []                    # a minute later
        with self.assertRaises(ls.Refusal):
            a.prepare_upload(body, '10.0.0.9')
        self.assertTrue(events[-1]['detail'].endswith('; 5 more refused from this address were not recorded'))
        a.counted = lambda address: False                    # too many requests (429): not recorded
        n = len(events)
        with self.assertRaises(ls.Refusal) as caught:
            a.prepare_upload(body, '10.0.0.8')
        self.assertEqual((caught.exception.code, len(events)), ('too-many', n))

    def test_a_send_is_recorded_once_at_its_end(self):
        a, b = self.start('a'), self.start('b')
        events = self.recorded(b)
        b.note_peer(ls.clean_info({'alias': 'LS_a', 'fingerprint': a.fp, 'port': a.port}), '127.0.0.1')
        self.desk(a, False)
        self.wait(b, b.start_send(a.fp, 'notes.txt', b'hello')['id'])
        self.desk(a, True)
        tid = b.start_send(a.fp, 'notes.txt', b'hello')['id']
        self.wait(b, tid)
        b.cancel_send(tid)                                    # already done: no second record
        self.assertEqual([(e['direction'], e['result'], e['peer_alias'], e['peer_fingerprint']) for e in events],
                         [('sent', 'declined', 'LS_a', a.fp), ('sent', 'sent', 'LS_a', a.fp)])
        self.assertEqual(events[1]['sha256'], hashlib.sha256(b'hello').hexdigest())

    def test_sign_out_wipes(self):
        a = self.start('a')
        self.desk(a, True)
        data = b'%PDF-1.4'
        _status, answer = self.prepare(a, self.one(data=data))
        self.upload(a, answer['sessionId'], 'f1', answer['files']['f1'], data)
        self.assertEqual(len(a.status()['received']), 1)
        a.end()
        self.assertEqual((a.status()['received'], a.status()['incoming'], a.status()['sending']), ([], [], []))


class LocalApi(unittest.TestCase):
    """The Desk page's calls on 127.0.0.1 (the guide's "The local API for the Desk page")."""

    def setUp(self):
        from http.server import ThreadingHTTPServer
        self.core = ls.Core('ab' * 32)
        self.core.alias, self.core.settings = 'LS_me', settings()
        self.uid = 1000
        handler = ls.api_handler(self.core, lambda: ORIGIN, lambda: 1000, lambda client, port: self.uid,
                                 lambda: 'tok')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def ask(self, method, path, body=None, origin=ORIGIN, token='tok', host=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Host': host or f'127.0.0.1:{self.port}'}
        if origin:
            headers['Origin'] = origin
        if token:
            headers['X-Thinclient-Web-Token'] = token
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, raw, resp

    def test_only_the_desk_may_ask(self):
        for kwargs in ({'origin': 'https://evil.example.org'}, {'origin': None}, {'token': 'old'}, {'token': None},
                       {'host': 'localhost:8770'}):
            status, raw, _ = self.ask('GET', '/localsend/status', **kwargs)
            self.assertEqual((status, json.loads(raw)['error']), (403, 'not-allowed'), kwargs)
        self.uid = 0
        self.assertEqual(self.ask('GET', '/localsend/status')[0], 403, 'not the kiosk user')

    def test_status_and_cors(self):
        status, raw, resp = self.ask('GET', '/localsend/status')
        data = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(resp.getheader('Access-Control-Allow-Origin'), ORIGIN)
        for key in ('available', 'signed_in', 'alias', 'fingerprint', 'receive', 'send', 'max_mb', 'allowed_types',
                    'peers', 'full_name', 'incoming', 'received', 'sending', 'save_failed'):
            self.assertIn(key, data)
            self.assertIn(f'"{key}"', GUIDE)
        status, _, resp = self.ask('OPTIONS', '/localsend/status', token=None)
        self.assertEqual((status, resp.getheader('Access-Control-Allow-Private-Network')), (204, 'true'))

    def test_calls_and_refusal_codes(self):
        self.assertEqual(json.loads(self.ask('GET', '/localsend/peers')[1]), {'peers': []})
        self.assertEqual(json.loads(self.ask('POST', '/localsend/peers/refresh')[1]), {'started': True})
        self.assertTrue(self.core.refresh.is_set())
        status, raw, _ = self.ask('POST', '/localsend/send?to=127.0.0.1&name=' + quote('tool.exe'), b'MZ')
        self.assertEqual((status, json.loads(raw)['error']), (415, 'type-not-allowed'))
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)    # refused before the bytes are read
        conn.putrequest('POST', '/localsend/send?to=127.0.0.1&name=a.pdf', skip_host=True)
        for key, value in (('Host', f'127.0.0.1:{self.port}'), ('Origin', ORIGIN), ('X-Thinclient-Web-Token', 'tok'),
                           ('Content-Length', str(10 * 1024 * 1024 + 1))):
            conn.putheader(key, value)
        conn.endheaders()
        resp = conn.getresponse()
        self.assertEqual((resp.status, json.loads(resp.read())['error']), (413, 'too-large'))
        conn.close()
        status, raw, _ = self.ask('POST', '/localsend/incoming/nope/accept')
        self.assertEqual((status, json.loads(raw)['error']), (404, 'unknown'))
        self.assertEqual(self.ask('GET', '/localsend/received/nope')[0], 404)
        self.assertEqual(json.loads(self.ask('POST', '/localsend/end')[1]), {'ended': True})

    def test_the_desk_gives_the_full_name(self):
        status, raw, _ = self.ask('POST', '/localsend/me', json.dumps({'full_name': 'Asha Rao'}))
        self.assertEqual((status, json.loads(raw)), (200, {'full_name': 'Asha Rao'}))
        self.assertEqual(json.loads(self.ask('GET', '/localsend/status')[1])['full_name'], 'Asha Rao')
        status, raw, _ = self.ask('POST', '/localsend/me', json.dumps({'full_name': 'asha@example.com'}))
        self.assertEqual((status, json.loads(raw)['error']), (400, 'bad-request'))
        for key in ('verified', 'full_name', 'to'):
            self.assertIn(f'"{key}"', GUIDE)
        self.assertIn('/localsend/me', GUIDE)

    def test_a_file_drive_did_not_save_is_forgotten_and_reported(self):
        self.core.held['h1'] = {'id': 'h1', 'name': 'report.pdf', 'size': 3, 'type': 'application/pdf',
                                'from_alias': 'Phone', 'time': 1, 'data': b'abc', 'kept': self.core.clock()}
        status, raw, _ = self.ask('POST', '/localsend/received/h1/failed', json.dumps({'reason': 'upload-507\x00'}))
        self.assertEqual((status, json.loads(raw)), (200, {'id': 'h1', 'failed': True}))
        self.assertNotIn('h1', self.core.held, 'nothing stays held')
        self.assertEqual(self.ask('GET', '/localsend/received/h1')[0], 404)
        data = json.loads(self.ask('GET', '/localsend/status')[1])
        self.assertEqual(data['received'], [])
        self.assertEqual([(f['id'], f['name'], f['reason']) for f in data['save_failed']],
                         [('h1', 'report.pdf', 'upload-507')])
        status, raw, _ = self.ask('POST', '/localsend/received/h1/failed', '{}')
        self.assertEqual((status, json.loads(raw)['error']), (404, 'unknown'))
        self.assertEqual(self.ask('POST', '/localsend/received/h1/failed', 'not json')[0], 400)
        self.core.end()
        self.assertEqual(self.core.status()['save_failed'], [], 'gone at sign-out')
        self.assertIn('/localsend/received/<file_id>/failed', GUIDE)
        self.assertIn('"save_failed"', GUIDE)
        for code in ('not-allowed', 'not-signed-in', 'off', 'busy', 'too-large', 'type-not-allowed', 'bad-name',
                     'bad-request', 'unknown-peer', 'unknown'):
            self.assertIn(f'`{code}`', GUIDE, code)
        for call in ('/localsend/status', '/localsend/incoming/<id>/accept', '/localsend/incoming/<id>/decline',
                     '/localsend/received/<file_id>', '/localsend/received/<file_id>/saved', '/localsend/peers',
                     '/localsend/peers/refresh', '/localsend/send?to=', '/localsend/send/<id>',
                     '/localsend/send/<id>/cancel', '/localsend/end'):
            self.assertIn(call, GUIDE, call)


class Reports(unittest.TestCase):
    """P311 (owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"): the reports wait on
    the data partition until the ERP has them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.now = 1_800_000_000
        self.journal = ls.Journal(os.path.join(self.tmp, 'localsend'), wall=lambda: self.now)

    def event(self, n, at=None):
        return {'id': f'{n:032x}', 'at': self.now if at is None else at, 'direction': 'sent', 'result': 'sent',
                'file_name': f'{n}.pdf', 'file_size': 1, 'sha256': '', 'detail': ''}

    def test_kept_across_a_restart_and_sent_later_in_order(self):
        self.journal.add(self.event(1), 'ann@example.com', 'v1.t.s', 'thinclient-abcdef')
        self.journal.add(self.event(2), 'ann@example.com', 'v1.t.s', 'thinclient-abcdef')
        path = os.path.join(self.tmp, 'localsend', 'reports.json')
        self.assertEqual(oct(os.stat(path).st_mode & 0o777) if os.name == 'posix' else '0o600', '0o600')
        again = ls.Journal(os.path.join(self.tmp, 'localsend'), wall=lambda: self.now)     # the service restarted
        self.assertEqual(again.waiting(), 2)
        self.assertEqual(again.send(lambda item: 'retry'), (0, 2))                         # the ERP is away
        posted = []
        self.assertEqual(again.send(lambda item: posted.append(item['id']) or 'ok'), (2, 0))
        self.assertEqual(posted, [f'{1:032x}', f'{2:032x}'])
        self.assertEqual(ls.Journal(os.path.join(self.tmp, 'localsend')).waiting(), 0)

    def test_capped_the_oldest_go_first(self):
        maximum, ls.REPORTS_MAX = ls.REPORTS_MAX, 3
        self.addCleanup(setattr, ls, 'REPORTS_MAX', maximum)
        for n in range(5):
            self.journal.add(self.event(n), 'ann@example.com', 'v1.t.s', '')
        self.assertEqual([i['id'][-1] for i in self.journal.items], ['2', '3', '4'])
        self.assertEqual(self.journal.dropped, 2)

    def test_a_refused_report_is_dropped_and_an_old_one_expires(self):
        self.journal.add(self.event(1), 'ann@example.com', 'v1.t.s', '')
        self.journal.add(self.event(2, at=self.now - (ls.REPORT_DAYS + 1) * 86400), 'ann@example.com', 'v1.t.s', '')
        self.assertEqual(self.journal.send(lambda item: 'drop'), (1, 0))

    def test_a_report_waits_for_its_persons_ticket(self):
        self.journal.add(self.event(1), 'ann@example.com', '', '')
        self.journal.add(self.event(2), 'bob@example.com', '', '')
        self.assertEqual(self.journal.send(lambda item: 'ok'), (0, 2))
        self.assertEqual(self.journal.attach('ann@example.com', 'v1.ann.s', 'thinclient-abcdef'), 1)
        posted = []
        self.assertEqual(self.journal.send(lambda item: posted.append(item) or 'ok'), (1, 1))
        self.assertEqual((posted[0]['user'], posted[0]['ticket'], posted[0]['device']),
                         ('ann@example.com', 'v1.ann.s', 'thinclient-abcdef'))

    def test_the_post(self):
        import io
        import urllib.error

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        seen = []

        def opener(status=200, body=b'{"message": {"ok": true}}', error=None):
            def call(request, timeout=None):
                seen.append((request.full_url, json.loads(request.data)))
                if error:
                    raise error
                if status != 200:
                    raise urllib.error.HTTPError(request.full_url, status, 'no', {}, io.BytesIO(b'{}'))
                return Answer(body)
            return call
        item = dict(self.event(1), ticket='v1.t.s', user='ann@example.com', device='thinclient-abcdef')
        self.assertEqual(ls.post_report(ORIGIN, item, opener=opener()), 'ok')
        self.assertEqual(seen[0], (ORIGIN + '/api/method/erpnext_drive_integrations.thinclient_sessions.'
                                   'localsend_api.report', item))
        for status in (400, 403, 409):
            self.assertEqual(ls.post_report(ORIGIN, item, opener=opener(status)), 'drop', status)
        for status in (429, 500, 502):
            self.assertEqual(ls.post_report(ORIGIN, item, opener=opener(status)), 'retry', status)
        self.assertEqual(ls.post_report(ORIGIN, item, opener=opener(error=OSError('down'))), 'retry')
        self.assertEqual(ls.post_report('', item), 'retry')

    def test_the_service_attaches_the_session_current_when_it_happened(self):
        service = load_service()
        reporter = service.Reporter(self.journal, lambda: ORIGIN)
        reporter.update({}, 'ann@example.com')                        # signed in; the Desk's ticket not yet through
        reporter.record(self.event(1))
        reporter.update({'ticket': 'v1.ann.s', 'user': 'ann@example.com', 'device': 'thinclient-abcdef'},
                        'ann@example.com')
        reporter.record(self.event(2))
        reporter.update({'ticket': 'v1.ann.s', 'user': 'ann@example.com'}, 'bob@example.com')   # a stale answer
        reporter.record(self.event(3))
        self.assertEqual([(i['user'], i['ticket']) for i in self.journal.items],
                         [('ann@example.com', 'v1.ann.s'), ('ann@example.com', 'v1.ann.s'), ('bob@example.com', '')])

    def test_the_place_and_the_unit(self):
        self.assertEqual(ls.reports_dir(self.tmp, '/run/thinclient'), '/run/thinclient/localsend-reports')
        unit = (RFS / 'etc/systemd/system/thinclient-localsend.service').read_text(encoding='utf-8')
        self.assertIn('ReadWritePaths=-/run/thinclient -/run/thinclient-vault -/run/thinclient-data', unit)
        source = SERVICE.read_text(encoding='utf-8')
        self.assertIn("core.record = reporter.record", source)
        self.assertIn("client.call('work-ticket')", source)
        for text in ('localsend_api.report', 'work-ticket', 'reports.json', 'TC_DATA'):
            self.assertIn(text, GUIDE, text)


if __name__ == '__main__':
    unittest.main()


class Limits(unittest.TestCase):
    """A flood never takes the service down, and memory stays bounded (independent review, 20 December 2026)."""

    def core(self):
        core = ls.Core('ab' * 32)
        core.alias, core.settings = 'LS_me', settings(max_mb=100)
        return core

    def test_memory_budget(self):
        core = self.core()
        core.held['h'] = {'id': 'h', 'name': 'a.pdf', 'size': 100 * 1024 * 1024, 'type': 'application/pdf',
                          'from_alias': 'x', 'time': 1, 'data': bytearray(100 * 1024 * 1024), 'kept': core.clock()}
        files = {'f1': {'id': 'f1', 'fileName': 'b.pdf', 'size': 70 * 1024 * 1024, 'fileType': 'application/pdf'}}
        body = {'info': {'alias': 'Phone', 'fingerprint': 'c' * 64}, 'files': files}
        with self.assertRaises(ls.Refusal) as exc:
            core.prepare_upload(body, '192.168.1.20')
        self.assertEqual((exc.exception.status, exc.exception.code), (409, 'busy'))
        with self.assertRaises(ls.Refusal) as exc:
            core.room(70 * 1024 * 1024)
        self.assertEqual(exc.exception.code, 'busy')
        with self.assertRaises(ls.Refusal) as exc:
            core.start_send('192.168.1.5', 'c.pdf', bytearray(70 * 1024 * 1024), run=False)
        self.assertEqual(exc.exception.code, 'busy')
        core.room(10 * 1024 * 1024)
        core.start_send('192.168.1.5', 'c.pdf', bytearray(10 * 1024 * 1024), run=False)
        self.assertEqual(core.in_memory(), 110 * 1024 * 1024)

    def test_no_second_copy_of_a_file(self):
        source = Path(LIB / 'tclocalsend.py').read_text(encoding='utf-8')
        self.assertNotIn('bytes(data)', source)

    def test_a_thread_that_cannot_start_refuses_the_send_only(self):
        core = self.core()
        real = threading.Thread.start

        def no_thread(self):
            raise RuntimeError("can't start new thread")
        threading.Thread.start = no_thread
        try:
            with self.assertRaises(ls.Refusal) as exc:
                core.start_send('192.168.1.5', 'c.pdf', b'x')
        finally:
            threading.Thread.start = real
        self.assertEqual(exc.exception.code, 'busy')
        self.assertEqual(core.status()['sending'], [])

    def test_the_multicast_pool_drops_a_flood_and_restarts_workers(self):
        pool = ls.Pool(workers=2, size=3)
        gate, done = threading.Event(), []
        pool.ensure()
        accepted = [pool.submit(lambda: (gate.wait(5), done.append(1))) for _ in range(10)]
        self.assertLessEqual(sum(accepted), 2 + 3, 'a few run, a few wait, the rest are dropped')
        self.assertIn(False, accepted)
        gate.set()
        end = time.monotonic() + 5
        while len(done) < sum(accepted) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(len(done), sum(accepted))
        pool.submit(lambda: 1 / 0)          # an error never stops a worker
        time.sleep(0.2)
        self.assertEqual(sum(t.is_alive() for t in pool.threads), 2)
        pool.threads = pool.threads[:1]
        pool.ensure()
        self.assertEqual(len(pool.threads), 2, 'a missing worker is started again')

    def test_the_server_caps_its_connections(self):
        import socket
        from http.server import BaseHTTPRequestHandler

        class Slow(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

        server_class = type('Server', (ls.CappedServer,), {'connections_max': 2})
        server = server_class(('127.0.0.1', 0), Slow)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        idle = [socket.create_connection(server.server_address) for _ in range(2)]    # two idle connections
        try:
            time.sleep(0.3)
            third = socket.create_connection(server.server_address)
            third.settimeout(5)
            self.assertEqual(third.recv(1), b'', 'one too many is closed at once')
            third.close()
        finally:
            for sock in idle:
                sock.close()
        time.sleep(0.3)
        conn = http.client.HTTPConnection(*server.server_address, timeout=5)
        conn.request('GET', '/')
        self.assertEqual(conn.getresponse().status, 200, 'served again once the idle ones went')
        conn.close()
        server.shutdown()
        server.server_close()

    def test_the_service_keeps_its_threads_and_loop_alive(self):
        text = SERVICE.read_text(encoding='utf-8')
        self.assertIn('def keep_running', text)
        self.assertIn("log(f'tick failed", text)
        self.assertIn('class TLSServer(ls.CappedServer)', text)
        self.assertIn('self.pool.submit(', text)
        self.assertNotIn('threading.Thread(target=self.core.on_datagram', text)
        unit = (RFS / 'etc/systemd/system/thinclient-localsend.service').read_text(encoding='utf-8')
        need = ls.LAN_CONNECTIONS_MAX + ls.API_CONNECTIONS_MAX + ls.DATAGRAM_WORKERS + ls.SENDS_MAX + 10
        self.assertLessEqual(need, int(re.search(r'TasksMax=(\d+)', unit).group(1)))
