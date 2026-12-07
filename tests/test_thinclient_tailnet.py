"""P194: every thin-client image carries the private-network client and a VNC server, with no switch; the node
joins only with a login server and a key or saved state, spends its single-use key, and VNC never answers off the
private network."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet'
UNITS = MODULE / 'rootfs/etc/systemd/system'


def load(conf, data, run):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ.update(THINCLIENT_TAILNET_CONF=str(conf), THINCLIENT_DATA=str(data), THINCLIENT_RUN=str(run))
    loader = importlib.machinery.SourceFileLoader('thinclient_tailnet', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_tailnet', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Settings(unittest.TestCase):
    def test_defaults_never_join(self):
        s = tc.check_profile({})
        self.assertEqual(s['tailnet'], {'login_server': '', 'hostname_prefix': 'thinclient', 'vnc_port': 5900})

    def test_ranges(self):
        for bad in ({'login_server': 'http://vpn.example.com'}, {'login_server': 'https://vpn.example.com/x'},
                    {'login_server': 'https://user:pw@vpn.example.com'}, {'vnc_port': 41641}, {'vnc_port': 80},
                    {'vnc_port': True}, {'hostname_prefix': 'Thin'}, {'hostname_prefix': ''}, {'unknown': 1}):
            with self.assertRaises(tc.ProfileError, msg=bad):
                tc.check_profile({'tailnet': bad})
        ok = tc.check_profile({'tailnet': {'login_server': 'https://vpn.example.com', 'vnc_port': 5901}})
        self.assertEqual(ok['tailnet']['vnc_port'], 5901)

    def test_built_in_for_every_image_with_no_switch(self):
        for profile in ({}, {'stick': True}, {'bluetooth': False, 'wifi': True}):
            s = tc.check_profile(profile)
            self.assertIn('wayvnc', tc.packages(s))
            self.assertIn('nftables', tc.packages(s))
            env = tc.build_env(s, 'v1')
            self.assertIn(f"TC_TAILSCALE_SHA256={tc.TAILSCALE['sha256']}", env)
            self.assertIn(f"tailscale_{tc.TAILSCALE['version']}_amd64.tgz", env)
            self.assertIn('etc/thinclient/tailnet.json', tc.rootfs_files(s))
        self.assertRegex(tc.TAILSCALE['sha256'], r'^[0-9a-f]{64}$')
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('thinclient-tailscaled.service thinclient-tailnet.service thinclient-vnc.service', customize)
        self.assertIn('is not the pinned', customize, 'the download is checked against the pinned SHA-256')

    def test_the_login_server_reaches_the_image(self):
        s = tc.check_profile({'tailnet': {'login_server': 'https://vpn.example.com'}})
        conf = json.loads(tc.rootfs_files(s)['etc/thinclient/tailnet.json'])
        self.assertEqual(conf['login_server'], 'https://vpn.example.com')


class Units(unittest.TestCase):
    def test_every_service_needs_a_login_server(self):
        for name in ('thinclient-tailscaled.service', 'thinclient-tailnet.service', 'thinclient-vnc.service'):
            text = (UNITS / name).read_text(encoding='utf-8')
            self.assertIn('ExecCondition=/usr/local/sbin/thinclient-tailnet enabled', text, name)

    def test_vnc_runs_as_the_kiosk_user_on_the_tailnet_address_only(self):
        unit = (UNITS / 'thinclient-vnc.service').read_text(encoding='utf-8')
        self.assertIn('User=kiosk', unit)
        script = (MODULE / 'rootfs/usr/local/sbin/thinclient-vnc').read_text(encoding='utf-8')
        self.assertIn('exec /usr/bin/wayvnc "$ip" "$port"', script)
        self.assertIn('/run/thinclient/tailnet-ip', script)
        self.assertNotIn('0.0.0.0', script)


class Helper(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.conf = self.root / 'tailnet.json'
        self.data, self.run = self.root / 'data', self.root / 'run'
        self.data.mkdir()
        self.run.mkdir()
        self.conf.write_text(json.dumps({'login_server': 'https://vpn.example.com', 'hostname_prefix': 'tc',
                                         'vnc_port': 5900}), encoding='utf-8')
        self.mod = load(self.conf, self.data, self.run)

    def test_enabled_follows_the_login_server(self):
        self.assertEqual(self.mod.cmd_enabled(), 0)
        self.conf.write_text(json.dumps({'login_server': ''}), encoding='utf-8')
        self.assertEqual(self.mod.cmd_enabled(), 1)

    def test_firewall_drops_vnc_off_the_private_network(self):
        with mock.patch.object(self.mod.subprocess, 'run') as run:
            self.mod.firewall(5900)
        rules = run.call_args.kwargs['input'].decode()
        self.assertIn('tcp dport 5900 iifname != "tailscale0" drop', rules)
        self.assertIn('hook input', rules)

    def test_the_key_is_used_once_and_removed(self):
        key = self.data / 'tailnet-authkey'
        key.write_text('k' * 40, encoding='utf-8')
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            out = b''
            if 'status' in args:
                out = json.dumps({'BackendState': 'NeedsLogin'}).encode()
            elif args[-2:] == ['ip', '-4']:
                out = b'100.100.0.9\n'
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run):
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c for c in calls if 'up' in c][0]
        self.assertIn(f'--auth-key=file:{key}', up)
        self.assertIn('--accept-dns=false', up)
        self.assertFalse(key.exists(), 'the spent key is removed')
        self.assertEqual((self.run / 'tailnet-ip').read_text(encoding='utf-8').strip(), '100.100.0.9')
        self.assertFalse(any('k' * 40 in ' '.join(c) for c in calls), 'the key is passed by file, never inline')

    def test_no_key_and_no_state_waits_for_an_administrator(self):
        # owner, 7 December 2026: a moved or expired stick is released by an administrator's command, no fresh key
        def fake_run(args, **kwargs):
            out = json.dumps({'BackendState': 'NeedsLogin'}).encode() if 'status' in args else b''
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run) as run, \
                mock.patch.object(self.mod, 'wait_for_approval', return_value=False) as wait:
            self.assertEqual(self.mod.cmd_up(), 1)
        self.assertTrue(wait.called)
        self.assertFalse(any(a.startswith('--auth-key') for c in run.call_args_list for a in c.args[0]))
        self.assertFalse((self.run / 'tailnet-ip').exists())

    def test_the_approval_code_is_the_part_an_administrator_types(self):
        url = 'https://vpn.example.com/register/hskey-authreq-L0UDCCUTyW71Tak7QcHw44TZ'
        self.assertEqual(self.mod.approval_code(url), 'L0UD CCUT yW71 Tak7 QcHw 44TZ')
        self.assertEqual(self.mod.approval_code(''), '')
        page = self.mod.approval_page('ABCD EFGH')
        self.assertIn("administrator's approval", page)
        self.assertIn('ABCD EFGH', page)

    def test_the_kiosk_shows_the_approval_page(self):
        launcher = tc.rootfs_files(tc.check_profile({'stick': True}))['usr/local/bin/thinclient-browser']
        self.assertIn('/run/thinclient/approval-needed', launcher)
        self.assertIn('127.0.0.1:8767', launcher)

    def test_saved_state_rejoins_without_a_key(self):
        def fake_run(args, **kwargs):
            out = b''
            if 'status' in args:
                out = json.dumps({'BackendState': 'Stopped'}).encode()
            elif args[-2:] == ['ip', '-4']:
                out = b'100.100.0.9\n'
            return mock.Mock(returncode=0, stdout=out, stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=fake_run) as run:
            self.assertEqual(self.mod.cmd_up(), 0)
        up = [c.args[0] for c in run.call_args_list if 'up' in c.args[0]][0]
        self.assertFalse(any(a.startswith('--auth-key') for a in up))


class Vault(unittest.TestCase):
    """The stick's node state is in a LUKS2 vault sealed to the PC's TPM 2.0 (owner, 7 December 2026)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        conf = self.root / 'tailnet.json'
        self.data, self.run = self.root / 'data', self.root / 'run'
        self.data.mkdir()
        self.run.mkdir()
        conf.write_text(json.dumps({'login_server': 'https://vpn.example.com'}), encoding='utf-8')
        self.mod = load(conf, self.data, self.run)
        self.part, self.tpm = self.root / 'vault-part', self.root / 'tpmrm0'
        self.part.write_bytes(b'')
        self.tpm.write_bytes(b'')
        self.mod.VAULT_PART, self.mod.TPM_DEVICE = str(self.part), str(self.tpm)
        self.mod.VAULT = str(self.root / 'vault')

    def fake(self, is_luks, opens=True):
        calls = []

        def run(args, **kwargs):
            calls.append(list(args))
            code = 0
            if args[1:2] == ['isLuks']:
                code = 0 if is_luks else 1
            elif args[1:3] == ['open', '--token-only']:
                code = 0 if opens else 1
            return mock.Mock(returncode=code, stdout=b'', stderr=b'')
        return calls, run

    def test_first_start_makes_the_vault_and_seals_it_to_the_tpm(self):
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run):
            self.assertEqual(self.mod.open_vault(), 'open')
        names = [' '.join(c[:2]) for c in calls]
        fmt = [c for c in calls if 'luksFormat' in c][0]
        self.assertIn('luks2', fmt)
        enroll = [c for c in calls if c[0].endswith('systemd-cryptenroll')][0]
        self.assertIn('--tpm2-device=auto', enroll)
        self.assertIn('--tpm2-pcrs=7', enroll)
        self.assertIn('--wipe-slot=password', enroll, 'the random key is removed: only the TPM opens it')
        self.assertLess(names.index(' '.join(fmt[:2])), names.index(' '.join(enroll[:2])))
        self.assertTrue(any(c[1:3] == ['open', '--token-only'] for c in calls))
        self.assertFalse((self.run / '.vault-key').exists(), 'the random key never stays on disk')

    def test_another_pc_gets_a_new_vault_sealed_to_its_own_tpm(self):
        # owner, 7 December 2026: the old state is useless there; the stick then waits for an administrator
        state = {'luks': True}

        def run(args, **kwargs):
            code = 0
            if args[1:2] == ['isLuks']:
                code = 0 if state['luks'] else 1
            elif args[1:3] == ['open', '--token-only']:
                code = 1 if state['luks'] is True else 0
            elif args[0] == 'wipefs':
                state['luks'] = False
            elif 'luksFormat' in args:
                state['luks'] = 'new'
            return mock.Mock(returncode=code, stdout=b'', stderr=b'')
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run) as sub:
            self.assertEqual(self.mod.open_vault(), 'open')
        seq = [c.args[0] for c in sub.call_args_list]
        self.assertEqual(seq[1][1:3], ['open', '--token-only'])
        self.assertTrue(any(c[0] == 'wipefs' for c in seq))
        self.assertTrue(any('luksFormat' in c for c in seq))
        self.assertTrue(any('--tpm2-pcrs=7' in c for c in seq))

    def test_no_tpm_keeps_nothing_and_does_not_join(self):
        self.tpm.unlink()
        calls, run = self.fake(is_luks=False)
        with mock.patch.object(self.mod.subprocess, 'run', side_effect=run):
            self.assertEqual(self.mod.open_vault(), 'no-tpm')
        self.assertEqual(calls, [])
        self.mod.set_vault_status('no-tpm')
        self.assertIsNone(self.mod.state_dir())
        (self.data / 'tailnet-authkey').write_text('k' * 40, encoding='utf-8')
        with mock.patch.object(self.mod.subprocess, 'run') as sub:
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertFalse(any('up' in c.args[0] for c in sub.call_args_list), 'no join without a TPM')
        self.assertTrue((self.data / 'tailnet-authkey').exists(), 'the key is not spent')

    def test_a_locked_vault_does_not_join(self):
        self.mod.set_vault_status('locked')
        with mock.patch.object(self.mod.subprocess, 'run') as sub:
            self.assertEqual(self.mod.cmd_up(), 0)
        self.assertFalse(any('up' in c.args[0] for c in sub.call_args_list))

    def test_open_vault_holds_the_state(self):
        self.mod.set_vault_status('open')
        with mock.patch.object(self.mod, 'mounted', return_value=True):
            self.assertEqual(self.mod.state_dir(), os.path.join(self.mod.VAULT, 'tailscale'))

    def test_the_stick_has_a_vault_partition(self):
        text = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('-c 5:TC_VAULT', text)
        for pkg in ('cryptsetup-bin', 'systemd-cryptsetup', 'libtss2-tcti-device0t64'):
            self.assertIn(pkg, tc.packages(tc.check_profile({'stick': True})))


if __name__ == '__main__':
    unittest.main()
