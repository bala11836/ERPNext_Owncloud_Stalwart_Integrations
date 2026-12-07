"""P195 (owner, 7 December 2026): an office desktop without a stick. The bundle carries the signed boot files, the
system and two PowerShell scripts; it holds no key; the install is undone by the uninstall script; the risks are
handled (BitLocker suspended for one restart, the signed shim, the boot order restored after a Windows update)."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
WIN = MODULE / 'windows'


class Bundle(unittest.TestCase):
    def test_the_menu_starts_the_thin_client_and_offers_windows(self):
        cfg = (MODULE / 'templates' / 'desktop-grub.cfg').read_text(encoding='utf-8')
        self.assertTrue(cfg.startswith('# thinclient-desktop'), 'the uninstaller recognises its own menu by this line')
        self.assertIn('live-media=/dev/disk/by-label/TC_DATA', cfg)
        self.assertIn('set timeout=@SECONDS@', cfg)
        self.assertIn('chainloader /EFI/Microsoft/Boot/bootmgfw.efi', cfg)
        self.assertLess(cfg.index('menuentry "Thin client"'), cfg.index('menuentry "Windows"'))

    def test_the_builder_checks_its_setting_and_ships_no_key(self):
        text = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('--menu-seconds: 1 to 30', text)
        self.assertIn('shimx64.efi.signed', text)
        self.assertIn('SHA256SUMS', text)
        self.assertNotIn('authkey', text, 'no key in a desktop bundle: the first join is approved by an administrator')
        for name in ('build_desktop.sh', 'desktop_in_container.sh'):
            if subprocess.run(['bash', '-n', str(MODULE / name)], capture_output=True).returncode not in (0,):
                self.fail(name + ' does not parse')

    def test_the_builder_refuses_a_bad_menu_time(self):
        with tempfile.TemporaryDirectory() as out:
            for bad in ('0', '31', 'x'):
                done = subprocess.run(['bash', str(MODULE / 'build_desktop.sh'), '--out', out, '--version', 'v1',
                                       '--menu-seconds', bad], capture_output=True, text=True)
                self.assertNotEqual(done.returncode, 0, bad)


class Windows(unittest.TestCase):
    def setUp(self):
        self.install = (WIN / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.uninstall = (WIN / 'uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def test_runs_as_administrator_and_checks_first(self):
        for text in (self.install, self.uninstall):
            self.assertTrue(text.startswith('#Requires -RunAsAdministrator'))
        self.assertIn('SHA256SUMS', self.install)
        self.assertIn('Confirm-SecureBootUEFI', self.install)
        self.assertIn('Get-PartitionSupportedSize', self.install)
        self.assertLess(self.install.index('already has a Debian boot menu'), self.install.index('Resize-Partition'),
                        'the EFI partition is checked before C: is shrunk')

    def test_bitlocker_is_suspended_for_one_restart_only(self):
        for text in (self.install, self.uninstall):
            self.assertIn("Suspend-BitLocker -MountPoint 'C:' -RebootCount 1", text)

    def test_the_signed_shim_is_the_boot_entry_and_it_comes_first(self):
        self.assertIn("path '\\EFI\\thinclient\\shimx64.efi'", self.install)
        self.assertIn("displayorder $guid /addfirst", self.install)
        self.assertIn('Register-ScheduledTask -TaskName $taskName', self.install, 'a Windows update reordering is undone')
        self.assertIn('-NoDefaultDriveLetter $true', self.install)

    def test_uninstall_undoes_everything(self):
        for step in ('bcdedit /delete', 'Unregister-ScheduledTask', 'EFI\\thinclient', 'Remove-Partition',
                     'SizeMax', 'Remove-Item -Force $state'):
            self.assertIn(step, self.uninstall)
        self.assertIn("-ne 'TC_DATA'", self.uninstall, 'only our own partition is removed')

    def test_a_failed_setup_is_undone(self):
        # acts-76's review, 7 December 2026: the record is written before C: shrinks, every step moves its stage, a
        # failure runs the uninstaller, and the uninstaller undoes only what the stage reached.
        rec = self.install.index("$rec = [ordered]@{ stage = 'started'")
        self.assertLess(rec, self.install.index('Resize-Partition -DriveLetter C'), 'the record comes before the shrink')
        for stage in ('shrunk', 'partition', 'efi', 'entry', 'done'):
            self.assertIn(f"$rec.stage = '{stage}'", self.install)
        self.assertIn("& (Join-Path $here 'uninstall-thinclient.ps1')", self.install)
        self.assertIn('throw $failure', self.install)
        self.assertIn("$stage = if ($s.stage) { $s.stage } else { 'done' }", self.uninstall, 'old records are finished setups')
        self.assertIn('if ($s.partition_offset)', self.uninstall)
        self.assertIn('if ($s.entry)', self.uninstall)
        self.assertIn('[int64]$s.c_size_before', self.uninstall, 'C: grows back only to its old size')
        self.assertIn('could not put the thin client first', self.install)

    def test_the_checksum_list_is_compared_with_the_published_one(self):
        self.assertIn('$SumsSha256', self.install)
        self.assertIn('the bundle was changed', self.install)
