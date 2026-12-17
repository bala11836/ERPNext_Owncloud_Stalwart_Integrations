"""P287 (owner, 17 December 2026: "you should be able to probe and see inside without waiting forever"): the admin's look
inside a thin client. Private network only, a request signed with an admin key from the signed settings (public keys
only on the thin client), a single-use challenge, read-only sections, every request logged with its source."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import thinclient as tc  # noqa: E402
import tcsettings  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-diagnostics'
ADMIN = MODULE / 'admin/thinclient-diagnose.py'
UNITS = MODULE / 'rootfs/etc/systemd/system'
KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8g admin@laptop'


def load(path, name):
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Settings(unittest.TestCase):
    def test_no_key_by_default_and_left_out_of_the_signed_file(self):
        s = tcsettings.check({})
        self.assertEqual(s['diagnostics'], {'admin_keys': []})
        self.assertNotIn('diagnostics', tc.leave_out_defaults(s), 'images before P287 still take the file')
        with_key = tcsettings.check({'diagnostics': {'admin_keys': [KEY]}})
        self.assertEqual(tc.leave_out_defaults(with_key)['diagnostics'], {'admin_keys': [KEY]})
        files = tcsettings.files(with_key)
        text, group = files['etc/thinclient/diagnostics.json']
        self.assertEqual(group, 'diagnostics')
        self.assertEqual(json.loads(text)['admin_keys'], [KEY])

    def test_only_ed25519_public_key_lines_each_once(self):
        for bad in (['ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQ x'], ['-----BEGIN OPENSSH ' + 'PRIVATE KEY-----'],
                    ['from="1.2.3.4" ' + KEY], [KEY, KEY], [KEY + ' two words'], 'x', [KEY] * 11):
            with self.assertRaises(tcsettings.SettingsError, msg=repr(bad)[:60]):
                tcsettings.check({'diagnostics': {'admin_keys': bad}})
        tcsettings.check({'diagnostics': {'admin_keys': [KEY.rsplit(' ', 1)[0]]}})   # no comment is fine

    def test_vnc_never_takes_the_diagnostics_port(self):
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'tailnet': {'vnc_port': tcsettings.DIAGNOSTICS_PORT}})

    def test_a_profile_carries_the_keys_into_the_signed_settings(self):
        profile = {'diagnostics': {'admin_keys': [KEY]}}
        s = tc.merged(profile)
        self.assertEqual(tc.operational(s)['diagnostics'], {'admin_keys': [KEY]})

    def test_a_settings_change_restarts_the_service(self):
        text = (MODULE / 'rootfs/usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'diagnostics': [['systemctl', '--no-block', 'restart', 'thinclient-diagnostics.service']]", text)


class Units(unittest.TestCase):
    def test_the_service_is_in_every_image_read_only_and_never_in_the_install_modes(self):
        unit = (UNITS / 'thinclient-diagnostics.service').read_text(encoding='utf-8')
        for line in ('ExecStart=/usr/local/sbin/thinclient-diagnostics serve', 'PrivateMounts=true',
                     'NoNewPrivileges=true', 'ProtectHome=true', 'ExecCondition=/usr/local/sbin/thinclient-tailnet enabled'):
            self.assertIn(line, unit)
        for mode in ('install', 'remove', 'makestick', 'erase', 'reset'):
            self.assertIn(f'ConditionKernelCommandLine=!tc_mode={mode}', unit)
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-diagnostics.service', custom)
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-diagnostics"', custom)
        tailnet = (UNITS / 'thinclient-tailnet.service').read_text(encoding='utf-8')
        self.assertIn('try-restart thinclient-diagnostics.service', tailnet)

    def test_the_policy_template_names_the_rule(self):
        policy = (ROOT / 'integrations/headscale/policy.hujson').read_text(encoding='utf-8')
        self.assertIn('{"action": "accept", "src": ["group:admins", "tag:admin"], "dst": ["tag:thinclient:8771"]}',
                      policy)

    def test_the_support_report_carries_the_services_requests(self):
        report = (MODULE / 'rootfs/usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("'thinclient-diagnostics'", report)


class Requests(unittest.TestCase):
    def setUp(self):
        self.mod = load(HELPER, 'thinclient_diagnostics')

    def test_a_request_is_parsed_strictly(self):
        admin = load(ADMIN, 'thinclient_diagnose')
        text = admin.request_text('thinclient-aabbcc', 'ab' * 16, ['storage', 'disks'], 300)
        self.assertEqual(self.mod.parse_request(text), {'node': 'thinclient-aabbcc', 'nonce': 'ab' * 16,
                                                        'sections': ['storage', 'disks'], 'lines': 300})
        for bad in (text.replace('thinclient-diagnostics 1', 'thinclient-diagnostics 2'),
                    text.replace('storage,disks', 'storage,shell'), text.replace('lines 300', 'lines 5'),
                    text.replace('lines 300', 'lines 99999'), text + 'run rm\n', text.replace('nonce', 'nonse'),
                    text.replace('storage,disks', 'disks,disks')):
            with self.assertRaises(ValueError):
                self.mod.parse_request(bad)

    def test_challenges_are_single_use_and_expire(self):
        state = self.mod.State()
        nonce = state.issue()
        self.assertTrue(state.spend(nonce))
        self.assertFalse(state.spend(nonce), 'used once only')
        self.assertFalse(state.spend('00' * 16), 'never issued')
        late = state.issue()
        with mock.patch.object(self.mod.time, 'monotonic', return_value=10 ** 9):
            self.assertFalse(state.spend(late), 'too old')
        for _ in range(self.mod.MAX_CHALLENGES * 2):
            state.issue()
        self.assertLessEqual(len(state.nonces), self.mod.MAX_CHALLENGES)

    def test_only_the_private_network_may_ask(self):
        for ok in ('100.100.0.19', '100.64.0.1', 'fd7a:115c:a1e0::1'):
            self.assertTrue(self.mod.private(ok), ok)
        for no in ('192.168.1.10', '127.0.0.1', '10.0.0.1', '100.128.0.1', 'garbage'):
            self.assertFalse(self.mod.private(no), no)

    def test_the_storage_mode_says_whether_the_disks_are_seen(self):
        lines = '\n'.join(self.mod.storage_mode([
            ('0000:00:0e.0', '8086', '9a0b', '010400', 'vmd'),
            ('0000:00:0e.1', '8086', 'a77f', '010400', ''),
            ('0000:00:17.0', '8086', '282a', '010400', 'ahci'),
            ('0000:00:17.1', '8086', 'a352', '010601', 'ahci'),
            ('0000:01:00.0', '144d', 'a808', '010802', 'nvme'),
            ('0000:02:00.0', '10de', '1234', '030000', 'nouveau')]))
        self.assertIn('Intel VMD (RST with VMD): the vmd driver holds it', lines)
        self.assertIn('Intel VMD (RST with VMD) WITHOUT A DRIVER', lines)
        self.assertIn('NVMe disks remapped behind it are hidden', lines)
        self.assertIn('AHCI (SATA): seen', lines)
        self.assertIn('NVMe, direct: seen', lines)
        self.assertNotIn('10de', lines, 'only disk controllers')

    def test_the_hardware_section_names_the_model_and_firmware_never_a_serial(self):
        with tempfile.TemporaryDirectory() as root:
            dmi = Path(root, 'class/dmi/id')
            dmi.mkdir(parents=True)
            for name, value in (('sys_vendor', 'LENOVO'), ('product_name', '82XX'), ('product_version', 'IdeaPad 5'),
                                ('bios_version', 'LZCN30WW'), ('bios_date', '05/06/2025'), ('product_serial', 'PF4SECRET'),
                                ('board_serial', 'BOARDSECRET'), ('product_uuid', '4c4c4544-0042-3510-8051-b4c04f4d3132')):
                (dmi / name).write_text(value + '\n', encoding='utf-8')
            self.mod.SYS = root
            with mock.patch.object(self.mod, 'run', return_value='slot A 20261216-8eecb06'):
                text = self.mod.section_hardware()
        for want in ('sys_vendor: LENOVO', 'product_name: 82XX', 'product_version: IdeaPad 5',
                     'bios_version: LZCN30WW', 'bios_date: 05/06/2025', 'start: BIOS', 'TPM: none seen'):
            self.assertIn(want, text)
        for secret in ('PF4SECRET', 'BOARDSECRET', '4c4c4544'):
            self.assertNotIn(secret, text)

    def test_the_windows_files_are_read_whatever_their_case_and_encoding(self):
        with tempfile.TemporaryDirectory() as c:
            state = Path(c, 'ProgramData', 'ThinClient')
            state.mkdir(parents=True)
            (state / 'install.json').write_bytes('{"stage": "done"}'.encode('utf-16'))
            (state / 'install-log.txt').write_text('storage: RAID\n', encoding='utf-8-sig')
            text = self.mod.read_windows(c)
            self.assertIn('"stage": "done"', text)
            self.assertIn('storage: RAID', text)
            self.assertNotIn('install-errors.log ---', text)
        with tempfile.TemporaryDirectory() as c:
            self.assertIn('never ran here', self.mod.read_windows(c))

    def test_windows_partitions_are_mounted_read_only_and_never_the_stick(self):
        parts = [{'path': '/dev/nvme0n1p1', 'parttype': self.mod.ESP_TYPE, 'fstype': 'vfat', '_disk': {'tran': 'nvme'}},
                 {'path': '/dev/nvme0n1p3', 'parttype': 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7', 'fstype': 'ntfs',
                  'label': 'Windows', '_disk': {'tran': 'nvme'}},
                 {'path': '/dev/nvme0n1p4', 'fstype': 'BitLocker', '_disk': {'tran': 'nvme'}},
                 {'path': '/dev/sda5', 'fstype': 'ntfs', '_disk': {'tran': 'usb', 'rm': True}}]
        mounts = []

        def fake_run(command, **kw):
            mounts.append(command)
            return subprocess.CompletedProcess(command, 0, '', '')
        with mock.patch.object(self.mod, 'blockdevs', return_value=parts), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run), \
                mock.patch.object(self.mod, 'read_windows', return_value='WINDOWS FILES'), \
                mock.patch.object(self.mod, 'read_esp', return_value='ESP FILES'):
            text = self.mod.section_windows()
        mount_lines = [m for m in mounts if m[0] == 'mount']
        self.assertEqual([m[-2] for m in mount_lines], ['/dev/nvme0n1p1', '/dev/nvme0n1p3'])
        self.assertTrue(all(m[m.index('-o') + 1].startswith('ro,') for m in mount_lines))
        self.assertEqual(len([m for m in mounts if m[0] == 'umount']), 2, 'unmounted at once')
        self.assertIn('WINDOWS FILES', text)
        self.assertIn('BitLocker: not readable', text)
        self.assertNotIn('sda5', text)


def keygen():
    return shutil.which('ssh-keygen') and shutil.which('openssl')


@unittest.skipUnless(keygen(), 'needs ssh-keygen and openssl')
class Signed(unittest.TestCase):
    """The whole exchange, with real keys: the admin script's request and signature, the thin client's check."""

    def setUp(self):
        self.mod = load(HELPER, 'thinclient_diagnostics')
        self.admin = load(ADMIN, 'thinclient_diagnose')
        self.dir = Path(tempfile.mkdtemp())
        for name in ('admin', 'other'):
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', f'{name}@test', '-f',
                            str(self.dir / name)], check=True)
        conf = self.dir / 'diagnostics.json'
        conf.write_text(json.dumps({'admin_keys': [(self.dir / 'admin.pub').read_text().strip()]}), encoding='utf-8')
        self.mod.CONF = str(conf)
        self.mod.OPENSSL = shutil.which('openssl')
        self.keys = self.mod.admin_keys()

    def test_only_an_admin_keys_signature_for_this_purpose_and_this_text_passes(self):
        text = self.admin.request_text('thinclient-aabbcc', 'cd' * 16, ['disks'], 100)
        good = self.admin.sign(text, str(self.dir / 'admin'))
        self.assertEqual(self.mod.verify(text.encode(), good, self.keys), 'admin@test')
        with self.assertRaisesRegex(ValueError, 'does not match'):
            self.mod.verify(text.replace('disks', 'boot').encode(), good, self.keys)
        with self.assertRaisesRegex(ValueError, 'not signed by an admin key'):
            self.mod.verify(text.encode(), self.admin.sign(text, str(self.dir / 'other')), self.keys)
        other_purpose = subprocess.run(['ssh-keygen', '-Y', 'sign', '-f', str(self.dir / 'admin'), '-n', 'file'],
                                       input=text.encode(), capture_output=True, check=True).stdout.decode()
        with self.assertRaisesRegex(ValueError, 'another purpose'):
            self.mod.verify(text.encode(), other_purpose, self.keys)
        with self.assertRaises(ValueError):
            self.mod.verify(text.encode(), 'not a signature', self.keys)

    def test_the_service_answers_the_admin_and_refuses_the_rest_logging_each(self):
        state = self.mod.State()
        server = ThreadingHTTPServer(('127.0.0.1', 0), self.mod.handler(state, self.keys, 'thinclient-aabbcc'))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        log = io.StringIO()
        with mock.patch.object(self.mod, 'private', return_value=True), \
                mock.patch.object(self.mod, 'source_name', return_value='admin-laptop tags tag:admin'), \
                mock.patch.object(self.mod, 'collect', return_value=b'DISKS\n'), \
                contextlib.redirect_stdout(log):
            self.assertEqual(self.admin.main(['127.0.0.1', '--port', str(port), '--key', str(self.dir / 'admin'),
                                              '--sections', 'disks', '--out', str(self.dir / 'out.txt')]), 0)
            self.assertEqual((self.dir / 'out.txt').read_bytes(), b'DISKS\n')
            with self.assertRaises(SystemExit) as refused:
                self.admin.main(['127.0.0.1', '--port', str(port), '--key', str(self.dir / 'other')])
            self.assertIn('not signed by an admin key', str(refused.exception))
            # a captured request sent again: its challenge is spent
            status, body = self.admin.call(f'http://127.0.0.1:{port}/challenge')
            nonce = json.loads(body)['nonce']
            text = self.admin.request_text('thinclient-aabbcc', nonce, ['boot'], 100)
            payload = json.dumps({'request': text, 'signature': self.admin.sign(text, str(self.dir / 'admin'))}).encode()
            self.assertEqual(self.admin.call(f'http://127.0.0.1:{port}/diagnose', payload)[0], 200)
            self.assertEqual(self.admin.call(f'http://127.0.0.1:{port}/diagnose', payload)[0], 403)
            # signed for another thin client
            nonce = json.loads(self.admin.call(f'http://127.0.0.1:{port}/challenge')[1])['nonce']
            text = self.admin.request_text('thinclient-ffffff', nonce, ['boot'], 100)
            payload = json.dumps({'request': text, 'signature': self.admin.sign(text, str(self.dir / 'admin'))}).encode()
            status, body = self.admin.call(f'http://127.0.0.1:{port}/diagnose', payload)
            self.assertEqual((status, body), (403, b'refused: signed for another thin client\n'))
        with mock.patch.object(self.mod, 'private', return_value=False), \
                mock.patch.object(self.mod, 'source_name', return_value=''), contextlib.redirect_stdout(log):
            self.assertEqual(self.admin.call(f'http://127.0.0.1:{port}/challenge')[0], 403)
        lines = log.getvalue().splitlines()
        self.assertTrue(any('request from 127.0.0.1 (admin-laptop tags tag:admin): diagnose disks -> 200 (key admin@test'
                            in line for line in lines), lines)
        self.assertTrue(any('-> 403 (not from the private network)' in line for line in lines))
        self.assertTrue(any('-> 403 (the challenge is unknown, used or too old)' in line for line in lines))

    def test_without_an_admin_key_nothing_listens(self):
        Path(self.mod.CONF).write_text('{"admin_keys": []}', encoding='utf-8')
        with mock.patch.object(self.mod, 'firewall') as firewall, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(self.mod.serve(), 0)
        firewall.assert_not_called()
        self.assertIn('off: no admin key', out.getvalue())


if __name__ == '__main__':
    unittest.main()
