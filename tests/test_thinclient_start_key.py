"""A stick's start screen, "Starting the thin client… Press Space for the start menu" (P312; owner, 20 December 2026:
"go with B, add it to this build"): thinclient-start-key, its unit, and the stick's start lines that carry its wait.

Written with AI assistance (Claude Code).
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
UNIT = MODULE / 'rootfs/etc/systemd/system/thinclient-start-key.service'
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsdboot as SD  # noqa: E402


def load():
    loader = importlib.machinery.SourceFileLoader('thinclient_start_key', str(SBIN / 'thinclient-start-key'))
    spec = importlib.util.spec_from_loader('thinclient_start_key', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class WhenItShows(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_only_a_sticks_line_with_its_wait(self):
        wait = self.mod.wait_of
        self.assertEqual(wait('boot=live tc_slot=A tc_loader=sdboot tc_keywait=3')[0], 3)
        self.assertEqual(wait('boot=live tc_slot=A tc_keywait=0')[0], 0)
        self.assertEqual(wait('boot=live tc_slot=A tc_keywait=99')[0], 10, 'at most 10 seconds')
        for line, why in (('boot=live tc_slot=A', 'no tc_keywait'),
                          ('boot=live tc_keywait=3', 'not a thin-client start'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_mode=reset', 'tc_mode'),
                          ('boot=live live-media=x tc_mode=makestick tc_keywait=3', 'not a thin-client start'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_menu=1', 'tc_menu'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_desk=2', 'tc_desk'),
                          ('boot=live tc_slot=A tc_keywait=3 tc_route=desktop', "the PC's own disk"),
                          ('boot=live tc_slot=A tc_keywait=x', 'not a number')):
            seconds, reason = wait(line)
            self.assertIsNone(seconds, line)
            self.assertIn(why, reason, line)

    def test_the_agreed_text(self):
        self.assertEqual(self.mod.TEXT, 'Starting the thin client… Press Space for the start menu')
        self.assertIn('Starting the thin client… Press Space for the start menu', self.mod.centred(self.mod.TEXT))

    def run_main(self, line, tty=None, pressed=False):
        root = Path(tempfile.mkdtemp())
        (root / 'cmdline').write_text(line + '\n', encoding='utf-8')
        calls = []
        with mock.patch.object(self.mod, 'CMDLINE', str(root / 'cmdline')), \
                mock.patch.object(self.mod, 'MARK', str(root / 'thinclient-menu')), \
                mock.patch.object(self.mod, 'KMSG', str(root / 'kmsg')), \
                mock.patch.object(self.mod, 'TTY', tty or str(root / 'no-such-tty')), \
                mock.patch.object(self.mod, 'space_within', return_value=pressed), \
                mock.patch.object(self.mod.subprocess, 'run', side_effect=lambda c, **k: calls.append(c)):
            code = self.mod.main()
        mark = root / 'thinclient-menu'
        return code, (mark.read_text() if mark.exists() else ''), calls, (root / 'kmsg').read_text(encoding='utf-8')

    def test_no_console_never_waits(self):
        start = time.monotonic()
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3')
        self.assertEqual((code, mark, calls), (0, '', []))
        self.assertLess(time.monotonic() - start, 1)
        self.assertIn('cannot be opened', log)

    def test_a_tool_start_and_a_wait_of_0_show_nothing(self):
        for line in ('boot=live tc_mode=reset tc_keywait=3', 'boot=live tc_slot=A tc_keywait=0'):
            code, mark, calls, log = self.run_main(line)
            self.assertEqual((code, mark, calls), (0, '', []), line)
            self.assertIn('no start screen', log)

    def test_space_opens_the_menu_in_this_start(self):
        with tempfile.NamedTemporaryFile(delete=False) as tty:
            path = tty.name
        self.addCleanup(os.unlink, path)
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3', tty=path, pressed=True)
        self.assertEqual((code, mark), (0, 'how=key\n'))
        self.assertEqual(calls, [['systemctl', '--no-block', 'isolate', 'thinclient-install.target']])
        code, mark, calls, log = self.run_main('boot=live tc_slot=A tc_keywait=3', tty=path, pressed=False)
        self.assertEqual((code, mark, calls), (0, '', []))
        self.assertIn('no Space within 3 s', log)


@unittest.skipUnless(hasattr(os, 'openpty'), 'needs a pseudo-terminal')
class TheKeyboard(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.main, self.side = os.openpty()
        self.addCleanup(os.close, self.main)
        self.addCleanup(os.close, self.side)

    def test_a_space_held_from_before_counts(self):
        self.mod.raw(self.side)   # as main(): keys one by one (a terminal's line mode would wait for Enter)
        os.write(self.main, b'   ')
        self.assertTrue(self.mod.space_within(self.side, 3))

    def test_another_key_does_not_and_the_wait_ends(self):
        os.write(self.main, b'x\n')
        start = time.monotonic()
        self.assertFalse(self.mod.space_within(self.side, 0.5))
        self.assertLess(time.monotonic() - start, 2)

    def test_raw_mode_reads_one_key(self):
        old = self.mod.raw(self.side)
        self.assertIsNotNone(old)
        os.write(self.main, b' ')
        self.assertTrue(self.mod.space_within(self.side, 2), 'no Enter needed')


class TheUnitAndTheLines(unittest.TestCase):
    def test_before_anything_of_the_thin_client(self):
        unit = UNIT.read_text(encoding='utf-8')
        for line in ('DefaultDependencies=no', 'Before=basic.target thinclient-install.service',
                     'ConditionKernelCommandLine=tc_keywait', 'ConditionKernelCommandLine=!tc_mode',
                     'ConditionKernelCommandLine=!tc_menu', 'ConditionKernelCommandLine=!tc_desk',
                     'ConditionPathExists=!/run/thinclient-menu', 'IgnoreOnIsolate=yes', 'TimeoutStartSec=20',
                     'WantedBy=basic.target'):
            self.assertIn(line + '\n', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-start-key.service', customize)
        self.assertIn('"$root/usr/local/sbin/thinclient-start-key"', customize)

    def test_a_sticks_lines_carry_the_wait_and_its_loader_shows_no_screen(self):
        entries = SD.stick_entries({'slot': 'A', 'trial': 'B'}, {}, 'x', keywait=7)
        for name in ('tc-z1-good-A', 'tc-z2-trial-B'):
            self.assertIn(' tc_keywait=7\n', entries[name][1])
        self.assertIn(' tc_keywait=3\n', SD.stick_entries({'slot': 'A'}, {}, 'x')['tc-z1-good-A'][1])
        self.assertNotIn('tc_keywait', SD.stick_entries({'slot': 'A'}, {}, 'x', case='disk')['tc-z1-good-A'][1],
                         'the PC\'s own disk shows the loader\'s list instead')
        self.assertIn('tc_keywait', SD.OWN_KEYS)
        self.assertIn('\ntimeout menu-disabled\n', SD.loader_conf(0, menu=False))
        self.assertIn('\ntimeout 0\n', SD.loader_conf(0))


if __name__ == '__main__':
    unittest.main()
