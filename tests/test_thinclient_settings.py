"""The thin client's settings from a signed file (P194; owner, 7 December 2026). A bad signature is refused; a missing
file keeps the last good copy; a changed Desk address reaches a running thin client within the set time; an
out-of-range value is refused; an older file never replaces a newer one; the image carries only the address and the
key. tcsettings, thinclient-settings, thinclient.py and sign_settings.py are used for real; the signatures are real
(gpg with a throwaway key); only the network fetch and systemctl are replaced. Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402
import sign_settings  # noqa: E402

# The thin client and CI run on Linux; Git for Windows' gpg wants its own path form, so these skip there.
HAVE_GPG = bool(shutil.which('gpg') and shutil.which('gpgv')) and os.name != 'nt'


def load_service(env):
    with mock.patch.dict(os.environ, env):
        loader = importlib.machinery.SourceFileLoader('thinclient_settings',
                                                      str(MODULE / 'rootfs/usr/local/sbin/thinclient-settings'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


def make_key(home, name):
    os.makedirs(home, mode=0o700, exist_ok=True)
    env = dict(os.environ, GNUPGHOME=home)
    subprocess.run(['gpg', '--batch', '--pinentry-mode', 'loopback', '--passphrase', '', '--quick-gen-key', name, 'ed25519', 'sign', 'never'],
                   env=env, check=True, capture_output=True)
    keyring = os.path.join(home, 'public.gpg')
    subprocess.run(['gpg', '--batch', '--yes', '--export', '--output', keyring, name], env=env, check=True,
                   capture_output=True)
    return keyring


class Checks(unittest.TestCase):
    def test_defaults_pass_and_every_range_is_enforced(self):
        self.assertEqual(tcsettings.check({})['settings_interval_minutes'], 5)
        for bad in ({'settings_interval_minutes': 0}, {'settings_interval_minutes': 61},
                    {'support': {'consent_timeout_seconds': 5}}, {'support': {'max_session_minutes': 1000}},
                    {'display_scale': 9}, {'desk_url': 'http://desk.example.com/'},
                    {'desk_url': 'https://desk.example.com/"; rm -rf /'}, {'tailnet': {'vnc_port': 41641}},
                    {'tailnet': {'login_server': 'https://vpn.example.com/path'}}, {'serial': -1}, {'unknown': 1},
                    {'printers': [{'name': 'P', 'address': 'not a host'}]}, {'update_url': 'ftp://x.example.com/'}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check(bad)

    def test_the_image_carries_only_the_address_and_the_key(self):
        profile = {'desk_url': 'https://desk.example.org/', 'printers': [{'name': 'Office', 'address': '192.0.2.21'}],
                   'tailnet': {'login_server': 'https://vpn.example.org'},
                   'settings': {'url': 'http://192.0.2.10:8090/thinclient/settings/settings.json',
                                'keyring_b64': 'bWFkZSB1cCBrZXlyaW5n'}}
        files = tc.rootfs_files(tc.check_profile(profile))
        for operational in ('etc/thinclient/desk-url', 'etc/thinclient/printers.conf', 'etc/thinclient/tailnet.json',
                            'etc/chromium/policies/managed/thinclient.json', 'etc/thinclient/browser-flags'):
            self.assertNotIn(operational, files)
        everything = ''.join(files.values())
        for value in ('desk.example.org', '192.0.2.21', 'vpn.example.org'):
            self.assertNotIn(value, everything, 'no operational value is written into the image')
        self.assertEqual(json.loads(files['etc/thinclient/settings-source.json']),
                         {'url': 'http://192.0.2.10:8090/thinclient/settings/settings.json'})
        with self.assertRaises(tc.ProfileError):   # an address without the key that signs it
            tc.check_profile({'settings': {'url': 'https://settings.example.com/settings.json'}})

    def test_the_image_has_the_signature_checker(self):
        # The first build with a signed settings file had no gpgv (only apt's method of that name): every signature
        # check would have failed. gpgv is a core package now.
        self.assertIn('gpgv', tc.packages(tc.check_profile({})))

    def test_the_settings_file_is_made_from_the_profile(self):
        s = tc.settings_file(tc.check_profile({'desk_url': 'https://desk.example.org/'}), 42)
        self.assertEqual((s['serial'], s['desk_url'], s['allowed_hosts']), (42, 'https://desk.example.org/',
                                                                            ['example.org']))
        self.assertNotIn('settings', s, 'the address and key are not in the file')


@unittest.skipUnless(HAVE_GPG, 'needs gpg and gpgv')
class Signed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, 'admin-gnupg')
        self.keyring = make_key(self.home, 'thin client settings (test)')
        self.root = os.path.join(self.tmp, 'root')
        self.data = os.path.join(self.tmp, 'data')
        self.run_dir = os.path.join(self.tmp, 'run')
        os.makedirs(os.path.join(self.root, 'etc/thinclient'))
        Path(self.root, 'etc/thinclient/settings-source.json').write_text(
            json.dumps({'url': 'http://192.0.2.10:8090/thinclient/settings/settings.json'}), encoding='utf-8')
        self.svc = load_service({'THINCLIENT_SETTINGS_SOURCE': os.path.join(self.root, 'etc/thinclient/settings-source.json'),
                                 'THINCLIENT_SETTINGS_KEYRING': self.keyring, 'THINCLIENT_ROOT': self.root,
                                 'THINCLIENT_RUN': self.run_dir, 'THINCLIENT_DATA': self.data,
                                 'THINCLIENT_BUILD_INFO': os.path.join(self.root, 'etc/thinclient/build.json')})
        self.served = {}

    def publish(self, serial, desk='https://desk.example.org/', home=None, **more):
        out = os.path.join(self.tmp, f'pub-{serial}-{len(self.served)}')
        profile = dict({'desk_url': desk}, **more)
        settings = sign_settings.make(profile, serial)
        key = 'thin client settings (test)' if home is None else 'someone else'
        sign_settings.sign(settings, key, out, home or self.home)
        self.served = {'data': Path(out, 'settings.json').read_bytes(), 'sig': Path(out, 'settings.json.sig').read_bytes()}

    def fetch(self, _url):
        return (self.served['data'], self.served['sig']) if self.served else None

    def step(self, current):
        with mock.patch.object(self.svc, 'fetch', self.fetch), mock.patch.object(self.svc, 'run_command') as run:
            result = self.svc.step({'url': 'x'}, self.svc.keep_dir(), current)
        return result, [c.args[0] for c in run.call_args_list]

    def desk(self):
        return Path(self.root, 'etc/thinclient/desk-url').read_text(encoding='utf-8').strip()

    def test_a_good_file_is_applied_and_kept(self):
        self.publish(10)
        current, _ = self.step(None)
        self.assertEqual(current['serial'], 10)
        self.assertEqual(self.desk(), 'https://desk.example.org/')
        self.assertTrue(Path(self.data, 'settings', 'settings.json.sig').exists(), 'the last good copy is kept')

    def test_a_bad_signature_is_refused(self):
        other = os.path.join(self.tmp, 'other-gnupg')
        make_key(other, 'someone else')
        self.publish(10, home=other)
        current, restarts = self.step(None)
        self.assertIsNone(current)
        self.assertFalse(Path(self.root, 'etc/thinclient/desk-url').exists())
        self.served = dict(self.served, data=self.served['data'].replace(b'desk.example.org', b'evil.example.net'))
        self.publish(11)
        tampered = dict(self.served, data=self.served['data'].replace(b'desk.example.org', b'evil.example.net'))
        self.served = tampered
        self.assertIsNone(self.step(None)[0], 'a changed file with the old signature is refused')

    def test_a_missing_file_keeps_the_last_good_copy(self):
        self.publish(10)
        current, _ = self.step(None)
        self.served = {}
        still, _ = self.step(current)
        self.assertEqual(still['serial'], 10)
        self.assertEqual(self.svc.last_good(self.svc.keep_dir())['serial'], 10, 'the kept copy is read back at start')
        with mock.patch.object(self.svc, 'fetch', lambda _u: None):
            self.assertEqual(self.svc.main(['thinclient-settings', 'once']), 0)
        self.assertEqual(self.desk(), 'https://desk.example.org/')

    def test_a_changed_desk_address_reaches_a_running_client_within_the_interval(self):
        self.publish(10, settings_interval_minutes=2)
        current, _ = self.step(None)
        self.publish(11, desk='https://desk2.example.org/', settings_interval_minutes=2)
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) > 1:
                raise KeyboardInterrupt

        with mock.patch.object(self.svc, 'fetch', self.fetch), mock.patch.object(self.svc, 'run_command') as run, \
                mock.patch.object(self.svc.time, 'sleep', sleep), \
                mock.patch.object(self.svc, 'last_good', lambda _f: current):
            with self.assertRaises(KeyboardInterrupt):
                self.svc.main(['thinclient-settings', 'run'])
        self.assertEqual(sleeps[0], 120, 'the next fetch comes after settings_interval_minutes')
        self.assertEqual(self.desk(), 'https://desk2.example.org/')
        self.assertIn(['systemctl', 'restart', 'thinclient-kiosk.service'], [c.args[0] for c in run.call_args_list])

    def test_an_out_of_range_value_is_refused_even_when_signed(self):
        self.publish(10)
        good, _ = self.step(None)
        data = json.loads(self.served['data'])
        data['serial'] = 11
        data['support']['consent_timeout_seconds'] = 1
        raw = json.dumps(data).encode()
        src = os.path.join(self.tmp, 'raw.json')
        Path(src).write_bytes(raw)
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', 'thin client settings (test)', '--detach-sign',
                        '--output', src + '.sig', src], env=dict(os.environ, GNUPGHOME=self.home), check=True,
                       capture_output=True)
        self.served = {'data': raw, 'sig': Path(src + '.sig').read_bytes()}
        still, _ = self.step(good)
        self.assertEqual(still['serial'], 10, 'a signed file with a value out of range is not applied')

    def test_an_older_file_never_replaces_a_newer_one(self):
        self.publish(20)
        current, _ = self.step(None)
        self.publish(19, desk='https://old.example.org/')
        still, _ = self.step(current)
        self.assertEqual(still['serial'], 20)
        self.assertEqual(self.desk(), 'https://desk.example.org/')


if __name__ == '__main__':
    unittest.main()
