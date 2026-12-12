import contextlib
import hashlib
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
import stick_manifest  # noqa: E402
import thinclient as tc  # noqa: E402

HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-stick'


def load(cmdline):
    sys.dont_write_bytecode = True   # a compiled copy must never land in the folder that is copied into the image
    os.environ['THINCLIENT_CMDLINE'] = cmdline
    loader = importlib.machinery.SourceFileLoader('thinclient_stick', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_stick', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Stick(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live toram tc_slot=A quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for name, path in self.parts.items():
            path.mkdir()
        (self.parts['TC_EFI'] / 'EFI/debian').mkdir(parents=True)
        self.state = self.parts['TC_EFI'] / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1', 'version_b': ''})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])
        self.patch = mock.patch.object(self.mod, 'mounted', mounted)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def serve(self, version='v2', corrupt=None):
        site = self.root / 'site'
        (site / version).mkdir(parents=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (site / version / name).write_bytes(data)
        info = stick_manifest.manifest(site, version)
        if corrupt:
            (site / version / corrupt).write_bytes(b'tampered' * 5)
        (site / 'latest.json').write_text(json.dumps(info), encoding='utf-8')
        (site / 'latest.json.sig').write_bytes(b'sig')
        return {'update_url': site.as_uri(), 'update_max_kbps': 0}

    def test_the_state_file_is_exactly_1024_bytes_and_round_trips(self):
        self.assertEqual(self.state.stat().st_size, 1024)
        self.assertEqual(self.mod.read_state(str(self.state))['version_a'], 'v1')
        self.assertTrue(self.state.read_bytes().startswith(b'# GRUB Environment Block\n'))

    def test_good_clears_a_trial_of_this_slot(self):
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.mod.good()
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries']), ('A', '', '0'))

    def test_a_signed_update_goes_into_the_idle_slot_as_a_trial(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries'], state['version_b']), ('A', 'B', '2', 'v2'))
        self.assertTrue((self.parts['TC_B'] / 'live/filesystem.squashfs').exists())
        self.assertEqual((self.parts['TC_B'] / 'version').read_text(encoding='utf-8').strip(), 'v2')
        self.assertEqual(list(self.parts['TC_A'].iterdir()), [])   # the good slot is never touched

    def test_an_unsigned_update_is_refused_and_nothing_is_written(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=False):
            self.assertEqual(self.mod.update(conf), 3)
        self.assertEqual(list(self.parts['TC_B'].iterdir()), [])
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_a_file_that_does_not_match_its_checksum_is_refused_and_cleared(self):
        conf = self.serve(corrupt='filesystem.squashfs')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 3)
        self.assertEqual(list(self.parts['TC_B'].iterdir()), [])
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_no_second_update_while_a_trial_runs_or_when_already_there(self):
        conf = self.serve()
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.mod.update(conf)
            before = sorted(p.name for p in self.parts['TC_B'].rglob('*'))
            self.assertEqual(self.mod.update(conf), 0)
        self.assertEqual(sorted(p.name for p in self.parts['TC_B'].rglob('*')), before)

    def test_the_manifest_lists_sizes_and_checksums(self):
        self.serve()
        info = json.loads((self.root / 'site/latest.json').read_text(encoding='utf-8'))
        data = (self.root / 'site/v2/vmlinuz').read_bytes()
        self.assertEqual(info['files']['vmlinuz'], {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})


class Desktop(unittest.TestCase):
    """The office desktop (owner, 10 December 2026: updates for the Windows option too): its slots are folders on its
    one partition, TC_DATA, and nothing else on that partition is touched."""
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live toram tc_route=desktop tc_slot=A tc_data=1A2B-3C4D quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.data = self.root / 'TC_DATA'
        (self.data / 'live').mkdir(parents=True)
        for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs'):
            (self.data / 'live' / name).write_bytes(b'old')
        (self.data / 'vault.img').write_bytes(b'v' * 64)
        (self.data / 'wifi-start.log').write_text('note\n', encoding='utf-8')
        self.state = self.data / 'grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1', 'version_b': ''})
        seen = self.seen = []

        @contextlib.contextmanager
        def mounted(label, rw=True):
            seen.append(label)
            yield str(self.data)
        self.patch = mock.patch.object(self.mod, 'mounted', mounted)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_the_partition_is_found_by_its_id(self):
        self.assertTrue(self.mod.desktop())
        self.assertEqual(self.mod.data_device(), '/dev/disk/by-uuid/1A2B-3C4D')
        self.assertEqual(self.mod.state_path(str(self.data)), str(self.state))

    def test_an_update_goes_into_live_b_as_a_trial_and_keeps_everything_else(self):
        conf = Stick.serve(self, 'v2')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 0)
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['slot'], state['trial'], state['tries'], state['version_b']), ('A', 'B', '2', 'v2'))
        for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs', 'version'):
            self.assertTrue((self.data / 'live-b' / name).exists(), name)
        self.assertEqual((self.data / 'live' / 'vmlinuz').read_bytes(), b'old', 'the slot in use is never touched')
        self.assertEqual((self.data / 'vault.img').read_bytes(), b'v' * 64, 'the vault, so the approval, is kept')
        self.assertTrue((self.data / 'wifi-start.log').exists())
        self.assertEqual(set(self.seen), {'TC_DATA'}, 'no stick partition is ever mounted on a desktop')

    def test_a_bad_file_clears_only_the_idle_folder(self):
        conf = Stick.serve(self, 'v2', corrupt='vmlinuz')
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True):
            self.assertEqual(self.mod.update(conf), 3)
        self.assertEqual(list((self.data / 'live-b').iterdir()), [])
        self.assertTrue((self.data / 'vault.img').exists())
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')

    def test_good_marks_the_desktop_slot(self):
        self.mod.write_state(str(self.state), {'slot': 'B', 'trial': 'A', 'tries': '1'})
        self.mod.good()
        self.assertEqual(self.mod.read_state(str(self.state))['slot'], 'A')

    def test_a_desktop_set_up_before_the_state_file_counts_as_slot_a(self):
        self.state.unlink()
        self.assertEqual(self.mod.read_state(str(self.state)), {})


class StickDrivers(unittest.TestCase):
    def profile(self, **extra):
        base = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        return tc.check_profile(base | extra)

    def test_a_stick_image_has_the_disk_drivers_and_a_network_image_does_not(self):
        self.assertNotIn('etc/initramfs-tools/modules', tc.rootfs_files(self.profile()))
        text = tc.rootfs_files(self.profile(stick=True))['etc/initramfs-tools/modules']
        for name in ('usb_storage', 'sd_mod', 'ext4', 'xhci_pci'):
            self.assertIn(name, text.split())


class UpdateSettings(unittest.TestCase):
    def profile(self, **extra):
        base = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
        return tc.check_profile(base | extra)

    def test_no_update_address_means_no_update_file(self):
        self.assertNotIn('etc/thinclient/update.json', tc.rootfs_files(self.profile()))

    def test_an_update_address_needs_https_and_a_key(self):
        for bad in ({'update_url': 'http://u.example.com/x', 'update_keyring_b64': 'aw=='},
                    {'update_url': 'https://u.example.com/x'}, {'update_max_kbps': -1}):
            with self.assertRaises(tc.ProfileError):
                self.profile(**bad)
        s = self.profile(update_url='https://u.example.com/x', update_keyring_b64='aw==')
        self.assertEqual(json.loads(tc.rootfs_files(s)['etc/thinclient/update.json'])['update_max_kbps'], 512)


if __name__ == '__main__':
    unittest.main()
