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
        self.vault = tempfile.mkdtemp()
        self.run = tempfile.mkdtemp()
        self.mod = load(self.folder)
        self.mod.VAULT, self.mod.RUN = self.vault, self.run
        self.pages, self.data = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.mod.PAGES, self.mod.DATA = self.pages, self.data
        self.ready = {'ok': True, 'reason': '', 'text': '', 'station': '/net/connman/iwd/0/3'}

    def open_vault(self):
        Path(self.run, 'vault-status').write_text('open\n', encoding='utf-8')
        return mock.patch.object(self.mod.os.path, 'ismount', side_effect=lambda p: p == self.vault)

    def connect(self, ssid, password, security='psk', bus=(True, None)):
        with mock.patch.object(self.mod, 'card', return_value=self.ready), \
                mock.patch.object(self.mod, 'network_path', return_value='/net/connman/iwd/0/3/x_psk'), \
                mock.patch.object(self.mod, 'bus', return_value=bus) as call:
            return self.mod.connect(ssid, password, security), call

    def test_a_password_is_written_in_memory_only_and_never_logged(self):
        (error, saved), call = self.connect('Office_Net', 'correct horse')
        self.assertEqual((error, saved), ('', False))   # no vault: memory only
        path = Path(self.folder) / 'Office_Net.psk'
        if os.name == 'posix':   # file modes mean nothing on a Windows checkout
            self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')
        self.assertIn('Passphrase=correct horse', path.read_text(encoding='utf-8'))
        self.assertNotIn('correct horse', ' '.join(map(str, call.call_args[0])))

    def test_names_with_spaces_and_dots_get_iwds_own_file_name(self):
        """iwd reads a plain file name only for letters, digits, '-' and '_' (owner, 8 December 2026: a laptop did
        not connect; a name with a space was written under the wrong file name)."""
        self.assertEqual(self.mod.iwd_file('Office_Net-2', 'psk'), 'Office_Net-2.psk')
        self.assertEqual(self.mod.iwd_file('Office Net', 'psk'), '=' + 'Office Net'.encode().hex() + '.psk')
        self.assertEqual(self.mod.iwd_file('café.wifi', 'open'), '=' + 'café.wifi'.encode().hex() + '.open')
        (error, _), _ = self.connect('Office Net 5G', 'longenough')
        self.assertEqual(error, '')
        self.assertTrue((Path(self.folder) / self.mod.iwd_file('Office Net 5G', 'psk')).exists())

    def test_bad_names_and_passwords_are_refused(self):
        for ssid in ('', 'x' * 33, 'name\nx', 'tab\tx'):
            self.assertTrue(self.connect(ssid, 'longenough')[0][0], ssid)
        for password in ('', 'short', 'x' * 64, 'p' * 64 + 'q', 'tab\tinside1'):
            self.assertTrue(self.connect('Net', password)[0][0], password)
        self.assertIn('802.1X', self.connect('Corp', 'longenough', '8021x')[0][0])
        self.assertEqual(os.listdir(self.folder), [])

    def test_an_open_network_needs_no_password(self):
        (error, _), _ = self.connect('Guest', '', 'open')
        self.assertEqual(error, '')
        self.assertTrue((Path(self.folder) / 'Guest.open').exists())

    def test_a_refused_password_is_not_kept_and_the_reason_is_shown(self):
        with self.open_vault():
            (error, saved), _ = self.connect('Office', 'wrongpassword', bus=(False, 'net.connman.iwd.Failed'))
        self.assertIn('Check the password', error)
        self.assertFalse(saved)
        self.assertEqual(os.listdir(self.folder), [])
        self.assertFalse(Path(self.vault, 'wifi').exists())

    def test_an_accepted_network_is_kept_in_the_vault_and_put_back_at_the_next_start(self):
        with self.open_vault():
            (error, saved), _ = self.connect('Office Net', 'correct horse')
            self.assertEqual((error, saved), ('', True))
            name = self.mod.iwd_file('Office Net', 'psk')
            kept = Path(self.vault, 'wifi', name)
            self.assertIn('Passphrase=correct horse', kept.read_text(encoding='utf-8'))
            if os.name == 'posix':
                self.assertEqual(oct(kept.stat().st_mode & 0o777), '0o600')
            os.remove(Path(self.folder, name))           # a new start: memory is empty
            self.assertEqual(self.mod.restore(), 1)
            self.assertTrue(Path(self.folder, name).exists())
            self.assertEqual(self.mod.preferred(), 'Office Net')

    def test_without_an_open_vault_nothing_is_kept_on_the_stick(self):
        Path(self.run, 'vault-status').write_text('locked\n', encoding='utf-8')
        (error, saved), _ = self.connect('Office', 'longenough')
        self.assertEqual((error, saved), ('', False))
        self.assertEqual(os.listdir(self.vault), [])
        self.assertEqual(self.mod.restore(), 0)

    def test_only_the_newest_networks_are_kept(self):
        with self.open_vault():
            for n in range(self.mod.SAVED_MAX + 2):
                self.connect(f'Net{n}', 'longenough')
                os.utime(Path(self.vault, 'wifi', f'Net{n}.psk'), (1000 + n, 1000 + n))
            self.connect('Net99', 'longenough')
        self.assertEqual(len(os.listdir(Path(self.vault, 'wifi'))), self.mod.SAVED_MAX)
        self.assertNotIn('Net0.psk', os.listdir(Path(self.vault, 'wifi')))

    def test_a_card_that_cannot_be_used_is_named_not_an_empty_list(self):
        """Owner, 8 December 2026: the card must be in a working state before networks are shown."""
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=[]), \
                mock.patch.object(self.mod, 'card_without_driver', return_value=True):
            state, found = self.mod.networks()
        self.assertEqual((state['reason'], found), ('no-driver', []))
        with mock.patch.object(self.mod, 'unblock', return_value=True), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']):
            self.assertEqual(self.mod.card()['reason'], 'switched-off')
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=[]), \
                mock.patch.object(self.mod, 'card_without_driver', return_value=False):
            self.assertEqual(self.mod.card()['reason'], 'no-card')
            self.assertTrue(self.mod.connect('Net', 'longenough', 'psk')[0])

    def test_the_card_is_switched_on_before_it_scans(self):
        objs = {'/net/connman/iwd/0': {'net.connman.iwd.Adapter': {'Powered': False}},
                '/net/connman/iwd/0/3': {'net.connman.iwd.Device': {'Powered': False}, 'net.connman.iwd.Station': {}}}
        with mock.patch.object(self.mod, 'unblock', return_value=False), \
                mock.patch.object(self.mod, 'wifi_devices', return_value=['wlan0']), \
                mock.patch.object(self.mod, 'objects', return_value=objs), \
                mock.patch.object(self.mod, 'bus', return_value=(True, None)) as call:
            state = self.mod.card()
        self.assertTrue(state['ok'])
        powered = [c[0] for c in call.call_args_list if 'set-property' in c[0]]
        self.assertEqual({c[3] for c in powered}, {'net.connman.iwd.Adapter', 'net.connman.iwd.Device'})

    def test_the_list_is_strongest_first_without_repeats(self):
        objs = {'/n/a': {'net.connman.iwd.Network': {'Name': 'Office', 'Type': 'psk'}},
                '/n/b': {'net.connman.iwd.Network': {'Name': 'Guest', 'Type': 'open'}},
                '/n/c': {'net.connman.iwd.Network': {'Name': 'Office', 'Type': 'psk'}},
                '/n/d': {'net.connman.iwd.Network': {'Name': 'Corp', 'Type': 'wep'}}}
        ordered = {'type': 'a(on)', 'data': [[['/n/a', -4500], ['/n/c', -5000], ['/n/b', -8000], ['/n/d', -6000]]]}

        def bus(*args, timeout=15):
            if 'GetOrderedNetworks' in args:
                return True, ordered
            if 'Scanning' in args:
                return True, {'type': 'b', 'data': False}
            return True, None
        with mock.patch.object(self.mod, 'card', return_value=self.ready), \
                mock.patch.object(self.mod, 'objects', return_value=objs), mock.patch.object(self.mod, 'bus', bus):
            _, found = self.mod.networks()
        self.assertEqual([(n['name'], n['security']) for n in found], [('Office', 'psk'), ('Guest', 'open')])
        self.assertGreater(found[0]['signal'], found[1]['signal'])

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
            self.assertEqual(ask('GET', '/networks', {'Host': 'evil.example'}), 403)
            self.assertEqual(ask('POST', '/connect', {'Host': own, 'Origin': 'https://evil.example'}, b'{}'), 403)
            self.assertEqual(ask('POST', '/connect', {'Host': own, 'Origin': f'http://{own}'}, b'{}'), 400)
        finally:
            server.shutdown()

    def test_saved_networks_go_back_before_iwd_starts(self):
        """Owner's HP, 9 December 2026: the network saved at the first start was put back only after iwd started, and
        the page asked for the password again at every later start."""
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-wifi-restore.service').read_text(encoding='utf-8')
        self.assertIn('After=local-fs.target thinclient-vault.service', unit)
        self.assertIn('Before=iwd.service thinclient-wifi.service', unit)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-wifi restore', unit)
        self.assertIn('thinclient-wifi-restore.service', (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        with self.open_vault():
            self.connect('Office Net', 'correct horse')
            name = self.mod.iwd_file('Office Net', 'psk')
            os.remove(Path(self.folder, name))
            self.assertEqual(self.mod.main(['thinclient-wifi', 'restore']), 0)
            self.assertTrue(Path(self.folder, name).exists())

    def test_a_stick_with_a_saved_network_waits_longer_before_the_page(self):
        self.assertEqual(self.mod.wait_seconds(), self.mod.WAIT_SECONDS)
        with self.open_vault():
            self.connect('Office', 'longenough')
            self.assertEqual(self.mod.wait_seconds(), self.mod.SAVED_WAIT_SECONDS)
        self.assertGreater(self.mod.SAVED_WAIT_SECONDS, self.mod.WAIT_SECONDS)

    def test_the_start_page_names_the_saved_network_it_connects_to(self):
        with self.open_vault():
            self.connect('Office Net', 'correct horse')
            self.mod.restore()
        hint = Path(self.pages, 'wifi.js').read_text(encoding='utf-8')
        self.assertEqual(hint, 'window.TC_WIFI = {"saved": "Office Net"};\n')
        self.assertNotIn('correct horse', hint)
        page = (MODULE / 'rootfs/usr/share/thinclient/pages/start.html').read_text(encoding='utf-8')
        self.assertIn('<script src="wifi.js"></script>', page)
        self.assertIn("'Connecting to ' + savedWifi", page)
        shipped = (MODULE / 'rootfs/usr/share/thinclient/pages/wifi.js').read_text(encoding='utf-8')
        self.assertEqual(shipped, 'window.TC_WIFI = {"saved": ""};\n')

    def test_a_saved_network_is_on_the_stick_at_once(self):
        with self.open_vault(), mock.patch.object(self.mod.os, 'fsync', wraps=self.mod.os.fsync) as fsync:
            (_, saved), _ = self.connect('Office', 'longenough')
        self.assertTrue(saved)
        # the file, and on Linux (the stick) its folder too; Windows cannot open a folder to sync it
        self.assertGreaterEqual(fsync.call_count, 2 if os.name == 'posix' else 1)
        self.assertEqual(os.listdir(Path(self.vault, 'wifi')), ['Office.psk'])   # no .new left behind

    def test_each_start_leaves_a_note_without_the_password(self):
        mounts = lambda p: p in (self.vault, self.data)
        Path(self.run, 'vault-status').write_text('open\n', encoding='utf-8')
        with mock.patch.object(self.mod.os.path, 'ismount', side_effect=mounts):
            self.connect('Office', 'correct horse')
            self.mod.main(['thinclient-wifi', 'restore'])
        note = Path(self.data, self.mod.NOTE).read_text(encoding='utf-8')
        self.assertIn('saved a network in the vault', note)
        self.assertIn('vault open, 1 saved network(s) put back', note)
        self.assertNotIn('correct horse', note)

    def test_the_page_moves_on_by_itself_once_a_network_is_up(self):
        self.assertIn("setInterval(async()=>{try{const d=await (await fetch('/status')).json();if(d.online)go(d)}",
                      self.mod.PAGE)

    def test_the_page_never_logs(self):
        self.assertIsNone(self.mod.Handler.log_message(None))

    def test_the_vault_opens_before_the_wifi_page_and_waits_for_the_tpm(self):
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-vault.service').read_text(encoding='utf-8')
        self.assertIn('Before=thinclient-wifi-restore.service thinclient-wifi.service thinclient-tailscaled.service', unit)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-tailnet prepare', unit)
        wifi = (MODULE / 'rootfs/etc/systemd/system/thinclient-wifi.service').read_text(encoding='utf-8')
        self.assertIn('thinclient-vault.service', wifi)
        self.assertIn('thinclient-vault.service', (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        tailnet = (MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        self.assertIn('def wait_for_tpm', tailnet)

    def test_the_vault_waits_for_the_settings_that_its_condition_reads(self):
        # P203: with a settings address, tailnet.json is written at start by thinclient-settings; checked before it,
        # the condition failed, the vault stayed shut and a saved network was put back too late.
        unit = (MODULE / 'rootfs/etc/systemd/system/thinclient-vault.service').read_text(encoding='utf-8')
        self.assertIn('ConditionPathExists=/etc/thinclient/tailnet.json', unit)
        after = next(line for line in unit.splitlines() if line.startswith('After='))
        self.assertIn('thinclient-settings.service', after.split('=', 1)[1].split())
        settings = (MODULE / 'rootfs/etc/systemd/system/thinclient-settings.service').read_text(encoding='utf-8')
        # no loop: the settings service is not ordered after the vault, the Wi-Fi or the network
        self.assertNotIn('thinclient-vault', settings)
        self.assertNotRegex(settings, r'(?m)^After=.*(iwd|network|wifi)')
        # and it is that service which writes the file
        self.assertIn("'etc/thinclient/tailnet.json'",
                      (MODULE / 'rootfs/usr/local/lib/thinclient/tcsettings.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
