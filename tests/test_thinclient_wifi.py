import http.client
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-wifi'


def profile(**extra):
    return tc.check_profile(json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8')) | extra)


def load(folder):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ['THINCLIENT_IWD_DIR'] = folder
    os.environ['THINCLIENT_WIFI_PORT'] = '0'
    loader = importlib.machinery.SourceFileLoader('thinclient_wifi', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_wifi', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class WifiSettings(unittest.TestCase):
    def test_on_by_default(self):
        """A stick built without Wi-Fi showed a blank screen on a PC without a cable (owner, 7 December 2026)."""
        self.assertTrue(profile()['wifi'])
        self.assertIn('iwd', tc.packages(profile()))

    def test_off_when_asked_and_the_image_stays_as_before(self):
        s = profile(wifi=False)
        self.assertFalse(s['wifi'])
        self.assertNotIn('iwd', tc.packages(s))
        self.assertIn('kernel/drivers/net/wireless', s['drop_module_dirs'])
        self.assertNotIn('thinclient-wifi', tc.kiosk_launcher(s))
        self.assertNotIn('127.0.0.1:8766', tc.chromium_policy(s)['URLAllowlist'])

    def test_on_keeps_the_drivers_and_adds_the_page(self):
        s = profile(wifi=True)
        self.assertIn('iwd', tc.packages(s))
        self.assertIn('wireless-regdb', tc.packages(s))
        self.assertNotIn('kernel/drivers/net/wireless', s['drop_module_dirs'])
        self.assertEqual(tc.build_env(s, 'v').count("TC_DROP_WIFI_FIRMWARE=no"), 1)
        self.assertIn('/run/thinclient/wifi-needed', tc.kiosk_launcher(s))
        self.assertIn('http://127.0.0.1:8766', tc.chromium_policy(s)['URLAllowlist'])

    def test_a_wrong_value_is_refused(self):
        with self.assertRaises(tc.ProfileError):
            profile(wifi='yes')

    def test_the_stick_reads_its_system_as_it_runs_and_the_desktop_holds_it_in_memory(self):
        """Copying the whole system into memory first made the stick slow to start (owner, 7 December 2026). The
        desktop keeps toram: its system is on TC_DATA, which must be free for the vault file."""
        args = tc.kernel_args(profile(), 'v', stick=True)
        self.assertNotIn('toram', args)
        self.assertNotIn('fetch=', args)
        self.assertIn('@CMDLINE@ toram', (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8'))

    def test_the_page_starts_where_debian_13_keeps_iwd(self):
        """The old /usr/sbin/iwd path left the page off on a Wi-Fi PC (owner, 7 December 2026)."""
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-wifi.service').read_text(encoding='utf-8')
        self.assertIn('ConditionPathExists=/usr/libexec/iwd', unit)
        self.assertNotIn('/usr/sbin/iwd', unit)

    def test_the_kiosk_starts_without_waiting_for_the_network_or_the_wifi_check(self):
        """The logo shows as early as possible (owner, 7 December 2026); the start page waits for the Desk."""
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-kiosk.service').read_text(encoding='utf-8')
        after = [line for line in unit.splitlines() if line.startswith(('After=', 'Wants='))]
        self.assertFalse([line for line in after if 'network-online' in line or 'time-sync' in line], after)
        self.assertNotIn('thinclient-wifi needed', tc.kiosk_launcher(profile()))
        settings = (MODULE / 'rootfs/etc/systemd/system/thinclient-settings.service').read_text(encoding='utf-8')
        self.assertNotIn('network-online', settings)


class WifiHelper(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.mod = load(self.folder)

    def test_a_password_is_written_in_memory_only_and_never_logged(self):
        with mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']), \
                mock.patch.object(self.mod.subprocess, 'run'), mock.patch.object(self.mod.subprocess, 'Popen') as popen:
            self.assertEqual(self.mod.connect('Office Net', 'correct horse'), '')
        path = Path(self.folder) / 'Office Net.psk'
        if os.name == 'posix':   # file modes mean nothing on a Windows checkout
            self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')
        self.assertIn('Passphrase=correct horse', path.read_text(encoding='utf-8'))
        self.assertNotIn('correct horse', ' '.join(popen.call_args[0][0]))

    def test_bad_names_and_passwords_are_refused(self):
        with mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']):
            for ssid in ('', 'a/b', '../x', 'x' * 33, 'name\nx'):
                self.assertTrue(self.mod.connect(ssid, 'longenough'), ssid)
            for password in ('', 'short', 'x' * 64, 'p' * 64 + 'q', 'tab\tinside1'):
                self.assertTrue(self.mod.connect('Net', password), password)
        self.assertEqual(os.listdir(self.folder), [])

    def test_no_adapter_means_no_file(self):
        with mock.patch.object(self.mod, 'wifi_devices', return_value=[]):
            self.assertTrue(self.mod.connect('Net', 'longenough'))
        self.assertEqual(os.listdir(self.folder), [])

    def test_the_page_answers_only_the_page_itself(self):
        server = self.mod.ThreadingHTTPServer(('127.0.0.1', 0), self.mod.Handler)
        port = server.server_address[1]
        self.mod.PORT = port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            def ask(method, path, headers, body=None):
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request(method, path, body, headers)
                r = conn.getresponse()
                r.read()
                return r.status
            own = f'127.0.0.1:{port}'
            self.assertEqual(ask('GET', '/', {'Host': own}), 200)
            self.assertEqual(ask('GET', '/', {'Host': 'evil.example'}), 403)
            self.assertEqual(ask('POST', '/connect', {'Host': own, 'Origin': 'https://evil.example'}, b'{}'), 403)
            self.assertEqual(ask('POST', '/connect', {'Host': own, 'Origin': f'http://{own}'}, b'{}'), 400)
        finally:
            server.shutdown()

    def test_the_page_never_logs(self):
        self.assertIsNone(self.mod.Handler.log_message(None))


if __name__ == '__main__':
    unittest.main()
