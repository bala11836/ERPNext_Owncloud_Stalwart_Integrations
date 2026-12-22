"""Windows jobs (owner, 21 December 2026: "if you ever have to do install or something in booted os, can you automate
the process like booting into windows, doing what is necessary and rebooting back into TC?", then "yes"): the job note's
format, the refusal of kinds that are not on the fixed list, the rules that stop a loop (two tries, then given up and
reported), the kinds this PC needs from the firmware's entries, the safe moment, and the thin client's round with the
firmware, the profile service and the restart faked. The Windows side (boot-guard.ps1) is run with its fakes in
tests/test_thinclient_desktop.py. The image's own files are imported for real. Written with AI assistance (Claude)."""
import contextlib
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
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import thinclient as tc  # noqa: E402
import tcfwentry  # noqa: E402
import tcsettings  # noqa: E402
import tcwinjob  # noqa: E402

NOW = 1_800_000_000
DAY = 24 * 3600
ESP = '0f3c1a2b-0000-4000-8000-00000000000a'
OTHER_DISK = '0f3c1a2b-0000-4000-8000-00000000000c'
WINDOWS_LOADER = r'\EFI\Microsoft\Boot\bootmgfw.efi'
BCD = '57494e444f5753000100000088000000780000004200430044004f0042004a004500430054003d007b00'


def load(name, path, **env):
    with mock.patch.dict(os.environ, env):
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


def firmware(order=('0003', '0000'), name='Thin Client', ours_windows=True, entry_uuid=ESP):
    """`efibootmgr -v` of a PC set up from Windows: Windows Boot Manager (0000) and our entry (0003) on its EFI
    partition; ours carries Windows' BCD data when Windows made it."""
    entries = {'0000': ('Windows Boot Manager', ESP, r'\EFI\Microsoft\Boot\bootmgfw.efi', BCD),
               '0001': ('UEFI PXE', OTHER_DISK, r'\EFI\BOOT\BOOTX64.EFI', ''),
               '0003': (name, entry_uuid, r'\EFI\thinclient\shimx64.efi', BCD if ours_windows else '')}
    lines = ['BootCurrent: 0003', 'BootOrder: ' + ','.join(order)]
    for num, (label, uuid, path, data) in sorted(entries.items()):
        lines.append(f'Boot{num}* {label}\tHD(1,GPT,{uuid},0x800,0x82000)/File({path}){data}')
    return '\n'.join(lines) + '\n'


class NoteFormat(unittest.TestCase):
    def test_a_new_job_is_written_and_read_back_field_by_field(self):
        note = tcwinjob.new('boot-order', NOW, job_id='0123456789abcdef')
        text = tcwinjob.dump(note)
        self.assertTrue(text.isascii() and text.endswith('\n'))
        self.assertEqual(list(json.loads(text)), list(tcwinjob.FIELDS), 'the fields in their order')
        self.assertEqual(tcwinjob.parse(text), note)
        self.assertEqual(note, {'format': 1, 'id': '0123456789abcdef', 'kind': 'boot-order',
                                'created': '2027-01-15T08:00:00Z', 'tries': 1, 'state': 'waiting', 'result': '',
                                'finished': '', 'reported': False})
        self.assertEqual(tcwinjob.seconds(note['created']), NOW)
        self.assertRegex(tcwinjob.new('entry-name', NOW)['id'], r'^[0-9a-f]{16}$')

    def test_the_kinds_are_a_fixed_list_and_nothing_else_is_accepted(self):
        self.assertEqual(tcwinjob.KINDS, ('entry-name', 'boot-order'))
        for kind in ('', 'run', 'powershell', 'BOOT-ORDER', 'boot-order;shutdown', None):
            with self.assertRaises(tcwinjob.Refused, msg=kind):
                tcwinjob.new(kind, NOW)
        good = tcwinjob.new('entry-name', NOW, job_id='0123456789abcdef')
        bad = [dict(good, kind='command'), dict(good, kind='cmd /c del'), dict(good, tries=0), dict(good, tries=3),
               dict(good, tries=True), dict(good, tries='1'), dict(good, id='../../x'),
               dict(good, id='ABCDEF0123456789'),
               dict(good, state='running'), dict(good, format=2), dict(good, format=True), dict(good, created='today'),
               dict(good, result='x' * 301), dict(good, reported='no'), dict(good, command='bcdedit /deletevalue'),
               {k: v for k, v in good.items() if k != 'tries'}]
        for note in bad:
            with self.assertRaises(tcwinjob.Refused, msg=note):
                tcwinjob.parse(json.dumps(note))
            with self.assertRaises(tcwinjob.Refused, msg=note):
                tcwinjob.dump(note)
        for text in ('', 'not json', '[]', 'null'):
            with self.assertRaises(tcwinjob.Refused):
                tcwinjob.parse(text)

    def test_only_the_kinds_the_windows_side_names_and_the_thin_client_knows_count(self):
        self.assertEqual(tcwinjob.ready_kinds('{"format": 1, "kinds": ["entry-name", "boot-order"]}'),
                         ('entry-name', 'boot-order'))
        self.assertEqual(tcwinjob.ready_kinds('{"format": 1, "kinds": ["boot-order", "format-c"]}'), ('boot-order',))
        for text in ('', '{}', '{"format": 2, "kinds": ["boot-order"]}', '{"format": 1, "kinds": "boot-order"}', None):
            self.assertEqual(tcwinjob.ready_kinds(text), ())


class NoLoop(unittest.TestCase):
    READY = tcwinjob.KINDS

    def windows_does_nothing(self, note):
        return note   # an older task, or one that did not run: the note comes back as it was written

    def test_windows_never_answers_two_tries_then_given_up_and_reported_never_a_third(self):
        plan = tcwinjob.step(None, ['boot-order'], self.READY, NOW)
        self.assertEqual((plan.start, plan.note['tries'], plan.note['state']), ('boot-order', 1, 'waiting'))
        first_id = plan.note['id']
        # the next start: no result
        plan = tcwinjob.step(self.windows_does_nothing(plan.note), ['boot-order'], self.READY, NOW + 600)
        self.assertEqual((plan.start, plan.note['tries'], plan.note['id']), ('boot-order', 2, first_id))
        self.assertIn('try 1 of 2: failed: no result from Windows', plan.lines[0])
        self.assertFalse(plan.alert)
        plan = tcwinjob.step(self.windows_does_nothing(plan.note), ['boot-order'], self.READY, NOW + 1200)
        self.assertEqual(plan.start, '', 'never a third restart')
        self.assertEqual(plan.note['state'], 'gave-up')
        self.assertTrue(plan.alert, 'the support report goes at once')
        self.assertIn('given up', plan.lines[-1])
        given_up = plan.note
        for later in (NOW + 1800, NOW + 8 * DAY, NOW + 365 * DAY):   # still needed: no job of any kind, no new alert
            plan = tcwinjob.step(given_up, ['boot-order', 'entry-name'], self.READY, later)
            self.assertEqual((plan.start, plan.alert, plan.note, plan.lines), ('', False, None, []))
        # no longer needed (someone started Windows, its task fixed it): cleared, a job may come again later
        plan = tcwinjob.step(given_up, [], self.READY, NOW + 2 * DAY)
        self.assertEqual(plan.note, tcwinjob.Plan.DELETE)
        self.assertIn('no longer needed', plan.lines[0])

    def test_done_but_still_needed_is_tried_once_more_then_given_up(self):
        note = tcwinjob.step(None, ['boot-order'], self.READY, NOW).note
        note.update(state='done', result='the thin client is first in the start order; restarting into the thin client',
                    finished='2027-01-15T08:01:00Z')
        plan = tcwinjob.step(note, ['boot-order'], self.READY, NOW + 300)   # the firmware put Windows first again
        self.assertEqual((plan.start, plan.note['tries']), ('boot-order', 2))
        self.assertIn('try 1 of 2: done: the thin client is first', plan.lines[0])
        note = dict(plan.note, state='done', result='the thin client is first in the start order')
        plan = tcwinjob.step(note, ['boot-order'], self.READY, NOW + 600)
        self.assertEqual((plan.start, plan.note['state'], plan.alert), ('', 'gave-up', True))

    def test_a_job_done_is_reported_once_and_nothing_starts(self):
        note = dict(tcwinjob.step(None, ['entry-name', 'boot-order'], self.READY, NOW).note)
        self.assertEqual(note['kind'], 'entry-name', 'the first on the list (its Windows run puts the order right too)')
        note.update(state='done', result='the boot entry is named Thin Client; restarting into the thin client')
        plan = tcwinjob.step(note, [], self.READY, NOW + 300)
        self.assertEqual((plan.start, plan.alert, plan.note['reported']), ('', False, True))
        self.assertEqual(len(plan.lines), 1)
        again = tcwinjob.step(plan.note, [], self.READY, NOW + 600)
        self.assertEqual((again.note, again.lines), (None, []), 'reported once')

    def test_one_job_at_a_time_and_at_most_one_new_job_a_week(self):
        note = dict(tcwinjob.step(None, ['entry-name'], self.READY, NOW).note, state='done', reported=True,
                    result='done')
        plan = tcwinjob.step(note, ['boot-order'], self.READY, NOW + 3 * DAY)
        self.assertEqual(plan.start, '', 'another kind waits until a week after the last job began')
        plan = tcwinjob.step(note, ['boot-order'], self.READY, NOW + 7 * DAY + 1)
        self.assertEqual((plan.start, plan.note['tries']), ('boot-order', 1))
        self.assertNotEqual(plan.note['id'], note['id'])

    def test_nothing_starts_without_the_windows_side_or_while_restarting(self):
        self.assertEqual(tcwinjob.step(None, ['boot-order'], (), NOW).start, '', 'an older Windows task: no job')
        self.assertEqual(tcwinjob.step(None, ['boot-order'], ('entry-name',), NOW).start, '')
        waiting = tcwinjob.new('boot-order', NOW)
        plan = tcwinjob.step(waiting, ['boot-order'], self.READY, NOW, restarting=True)
        self.assertEqual((plan.start, plan.note, plan.lines), ('', None, []), 'the restart for it is under way')

    def test_a_refused_or_failed_result_counts_as_a_try(self):
        note = tcwinjob.new('boot-order', NOW)
        note.update(state='failed', result="refused by Windows: kind 'x' is not on this PC's list; restarting", tries=2)
        plan = tcwinjob.step(note, ['boot-order'], self.READY, NOW + 60)
        self.assertEqual((plan.start, plan.note['state'], plan.alert), ('', 'gave-up', True))


class Needed(unittest.TestCase):
    PARTS = {ESP}

    def test_what_the_pc_needs_from_its_firmware_entries(self):
        self.assertEqual(tcwinjob.needed(firmware(), self.PARTS, tcfwentry), [])
        self.assertEqual(tcwinjob.needed(firmware(order=('0000', '0003')), self.PARTS, tcfwentry), ['boot-order'])
        self.assertEqual(tcwinjob.needed(firmware(name='Universal Client'), self.PARTS, tcfwentry), ['entry-name'])
        self.assertEqual(tcwinjob.needed(firmware(order=('0001', '0003'), name='Old'), self.PARTS, tcfwentry),
                         ['entry-name', 'boot-order'])

    def test_nothing_for_an_entry_windows_does_not_manage_or_on_another_disk(self):
        # set up from Linux (install-thinclient.sh): Linux renames and orders its own entries; no Windows task
        linux_made = firmware(order=('0000', '0003'), ours_windows=False)
        self.assertEqual(tcwinjob.needed(linux_made, self.PARTS, tcfwentry), [])
        self.assertEqual(tcwinjob.needed(firmware(order=('0000', '0003')), {OTHER_DISK}, tcfwentry), [])

    def test_windows_boot_manager_on_this_disk_is_the_one_time_start(self):
        self.assertEqual(tcwinjob.windows_entry(firmware(), self.PARTS, tcfwentry, WINDOWS_LOADER), '0000')
        self.assertEqual(tcwinjob.windows_entry(firmware(), {OTHER_DISK}, tcfwentry, WINDOWS_LOADER), '')


class SafeMoment(unittest.TestCase):
    def test_only_with_nobody_signed_in_idle_not_busy_not_on_trial_one_desk(self):
        idle = {'signed_in': False, 'idle_seconds': 600}
        self.assertTrue(tcwinjob.safe(idle, False, 10, False, 'native'))
        for args in ((idle, False, 0, False, 'native'),              # the setting at 0: never
                     ({'signed_in': True, 'idle_seconds': 9999}, False, 10, False, 'native'),
                     ({'signed_in': False, 'idle_seconds': 599}, False, 10, False, 'native'),
                     ({'idle_seconds': 600}, False, 10, False, 'native'),   # presence in doubt
                     (None, False, 10, False, 'native'),
                     (idle, True, 10, False, 'native'),              # an update or an install being written, build VM
                     (idle, False, 10, True, 'native'),              # a version on trial
                     (idle, False, 10, None, 'native'),              # trial cannot be told
                     (idle, False, 10, False, 'host'),               # a host for desk VMs
                     (idle, False, 10, False, '')):
            self.assertFalse(tcwinjob.safe(*args), args)


class Setting(unittest.TestCase):
    def test_the_idle_time_is_a_setting_with_a_default_and_a_range(self):
        self.assertEqual(tcsettings.DEFAULTS['update']['windows_job_idle_minutes'], 0, 'shipped off (owner, 22 December 2026)')
        self.assertEqual(tcsettings.LIMITS['update.windows_job_idle_minutes'], (0, 240))
        self.assertEqual(tcsettings.check({'update': {'windows_job_idle_minutes': 0}})['update']
                         ['windows_job_idle_minutes'], 0)
        for bad in (-1, 241, True, '10', 1.5):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'update': {'windows_job_idle_minutes': bad}})
            with self.assertRaises(tc.ProfileError, msg=bad):
                tc.check_profile({'update': {'windows_job_idle_minutes': bad}})
        self.assertNotIn('update', tc.settings_file(tc.check_profile({'update': {'windows_job_idle_minutes': 0}}), 3),
                         'left out at its default, so older images still take the file')


class FakeSystem:
    def __init__(self, data, efi_text, presence=None, busy=False, trial=False, mode='native', idle=10,
                 line='BOOT_IMAGE=/live/vmlinuz tc_route=desktop tc_data=ABCD-1234 tc_slot=A'):
        self.folder, self.efi_text, self.line = data, efi_text, line
        self.presence_ = presence if presence is not None else {'signed_in': False, 'idle_seconds': 3600}
        self.busy_, self.trial_, self.mode_, self.idle = busy, trial, mode, idle
        self.calls, self.reboots, self.reports, self.marks = [], 0, 0, set()
        self.clock = NOW

    def now(self):
        return self.clock

    def cmdline(self):
        return self.line

    def efibootmgr(self, args):
        self.calls.append(list(args))
        return self.efi_text if args == ['-v'] else ''

    def partuuids(self, uuid):
        assert uuid == 'ABCD-1234'
        return {ESP}

    def presence(self):
        return self.presence_

    def busy(self):
        return self.busy_

    def trial(self):
        return self.trial_

    def mode(self):
        return self.mode_

    def idle_minutes(self):
        return self.idle

    @contextlib.contextmanager
    def data(self, uuid):
        yield str(self.folder)

    def restarting(self):
        return 'restarting' in self.marks

    def marked(self, path):
        return path in self.marks

    def mark(self, path):
        self.marks.add('restarting' if path.endswith('winjob-restarting') else path)

    def reboot(self):
        self.reboots += 1

    def report_now(self):
        self.reports += 1


class Round(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir = self.tmp / 'run'
        self.mod = load('thinclient_winjob', RFS / 'usr/local/sbin/thinclient-winjob', THINCLIENT_RUN=str(self.run_dir))
        self.data = self.tmp / 'data'
        self.data.mkdir()
        self.ready()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, True)

    def ready(self, kinds=('entry-name', 'boot-order')):
        (self.data / tcwinjob.WINDOWS_READY).write_text(json.dumps({'format': 1, 'kinds': list(kinds)}), 'ascii')

    def note(self):
        path = self.data / tcwinjob.NOTE
        return tcwinjob.parse(path.read_text(encoding='ascii')) if path.exists() else None

    def log(self):
        path = self.data / tcwinjob.WINDOWS_LOG
        return path.read_text(encoding='utf-8') if path.exists() else ''

    def test_a_job_restarts_into_windows_once_with_its_note_and_the_one_time_start(self):
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))
        self.assertEqual(self.mod.round_(system), 'restarting')
        note = self.note()
        self.assertEqual((note['kind'], note['tries'], note['state']), ('boot-order', 1, 'waiting'))
        self.assertIn(['-q', '-n', '0000'], system.calls, "BootNext to Windows Boot Manager's own entry")
        self.assertEqual(system.reboots, 1)
        self.assertIn('restarting into Windows (firmware entry 0000)', self.log())
        # the same start again (the restart is under way): nothing more
        self.assertEqual(self.mod.round_(system), 'nothing')
        self.assertEqual(system.reboots, 1)

    def test_back_from_windows_the_result_is_logged_and_nothing_restarts(self):
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))
        self.mod.round_(system)
        done = dict(self.note(), state='done', result='the thin client is first in the start order; restarting into '
                                                      'the thin client', finished='2027-01-15T08:03:00Z')
        (self.data / tcwinjob.NOTE).write_text(json.dumps(done), encoding='ascii')
        after = FakeSystem(self.data, firmware())   # the next start: the order is right
        self.assertEqual(self.mod.round_(after), 'changed')
        self.assertEqual(after.reboots, 0)
        self.assertIn('try 1 of 2: done: the thin client is first in the start order', self.log())
        self.assertTrue(self.note()['reported'])

    def test_no_restart_at_an_unsafe_moment_or_without_the_windows_side(self):
        for flags in ({'presence': {'signed_in': True, 'idle_seconds': 9999}},
                      {'presence': {'signed_in': False, 'idle_seconds': 30}},
                      {'busy': True}, {'trial': True}, {'mode': 'host'}, {'idle': 0}):
            system = FakeSystem(self.data, firmware(order=('0000', '0003')), **flags)
            self.assertEqual(self.mod.round_(system), 'nothing', flags)
            self.assertEqual((system.reboots, self.note()), (0, None), flags)
            self.assertNotIn(['-q', '-n', '0000'], system.calls)
        (self.data / tcwinjob.WINDOWS_READY).unlink()   # a Windows task older than this: it would not do the job
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))
        self.assertEqual(self.mod.round_(system), 'nothing')
        self.assertEqual(system.reboots, 0)

    def test_someone_who_comes_just_before_the_restart_stops_it(self):
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))
        answers = [{'signed_in': False, 'idle_seconds': 3600}, {'signed_in': False, 'idle_seconds': 0}]
        system.presence = lambda: answers.pop(0) if answers else {'signed_in': False, 'idle_seconds': 0}
        self.assertEqual(self.mod.round_(system), 'nothing')
        self.assertEqual((system.reboots, self.note(), self.log()), (0, None, ''))

    def test_never_on_a_stick_a_desk_vm_or_a_pc_set_up_from_linux(self):
        for line in ('tc_slot=A', 'tc_route=desktop tc_data=ABCD-1234 tc_desk=2', 'tc_route=desktop'):
            system = FakeSystem(self.data, firmware(order=('0000', '0003')), line=line)
            self.assertTrue(self.mod.round_(system).startswith('skipped'), line)
            self.assertEqual(system.calls, [])
        system = FakeSystem(self.data, firmware(order=('0000', '0003'), ours_windows=False))
        self.assertEqual(self.mod.round_(system), 'nothing')

    def test_two_starts_without_a_result_give_up_and_send_the_report(self):
        for _ in range(2):
            system = FakeSystem(self.data, firmware(order=('0000', '0003')))
            self.assertEqual(self.mod.round_(system), 'restarting')
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))
        self.assertEqual(self.mod.round_(system), 'alert')
        self.assertEqual((system.reboots, system.reports), (0, 1))
        self.assertEqual(self.note()['state'], 'gave-up')
        self.assertIn('given up', self.log())
        for _ in range(3):
            system = FakeSystem(self.data, firmware(order=('0000', '0003')))
            self.assertEqual(self.mod.round_(system), 'nothing')
            self.assertEqual((system.reboots, system.reports), (0, 0))

    def test_a_note_that_cannot_be_read_stops_every_job_and_is_reported_once_a_start(self):
        (self.data / tcwinjob.NOTE).write_text('{"kind": "format-c"}', encoding='ascii')
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))
        self.assertEqual(self.mod.round_(system), 'damaged')
        self.assertEqual(self.mod.round_(system), 'damaged')
        self.assertEqual((system.reboots, system.reports), (0, 1))
        self.assertIn('cannot be read', self.log())

    def test_the_one_time_start_failing_means_no_restart(self):
        system = FakeSystem(self.data, firmware(order=('0000', '0003')))

        def refuse(args):
            if '-n' in args:
                raise OSError('efivars read-only')
            return system.efi_text
        system.efibootmgr = refuse
        self.assertEqual(self.mod.round_(system), 'changed')
        self.assertEqual(system.reboots, 0)
        self.assertEqual(self.note()['state'], 'failed')
        self.assertIn('could not be set', self.note()['result'])

    def test_the_setting_is_read_within_its_range(self):
        path = self.tmp / 'update-notice.json'
        self.assertEqual(self.mod.idle_minutes(str(path)), 0, 'off by default')
        for raw, want in (({'windows_job_idle_minutes': 0}, 0), ({'windows_job_idle_minutes': 999}, 240),
                          ({'windows_job_idle_minutes': True}, 0), ({'remind_hours': 4}, 0),
                          ({'windows_job_idle_minutes': 10}, 10)):
            path.write_text(json.dumps(raw), encoding='utf-8')
            self.assertEqual(self.mod.idle_minutes(str(path)), want, raw)


class Image(unittest.TestCase):
    def test_the_units_run_only_on_a_pc_next_to_windows_and_the_image_enables_the_timer(self):
        unit = (RFS / 'etc/systemd/system/thinclient-winjob.service').read_text(encoding='utf-8')
        timer = (RFS / 'etc/systemd/system/thinclient-winjob.timer').read_text(encoding='utf-8')
        for text in (unit, timer):
            self.assertIn('ConditionKernelCommandLine=tc_route=desktop', text)
            self.assertIn('ConditionKernelCommandLine=tc_slot', text)
            self.assertIn('ConditionKernelCommandLine=!tc_desk', text)
            self.assertIn('ConditionKernelCommandLine=!tc_mode', text)
        self.assertIn('ExecCondition=/usr/local/sbin/thinclient-host is-native', unit)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-winjob round', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-winjob"', customize)
        self.assertIn('systemctl enable thinclient-winjob.timer', customize)

    def test_the_support_report_carries_the_windows_job_log(self):
        data = self.data_folder()
        (data / 'windows-job.log').write_text('2027-01-15T08:00:00Z job 0123456789abcdef (boot-order), try 2 of 2: '
                                              'given up: no more restarts into Windows for it\n', encoding='utf-8')
        report = load('thinclient_support_report_winjob', RFS / 'usr/local/sbin/thinclient-support-report',
                      THINCLIENT_DATA=str(data))
        report.run = lambda command: ''
        text = report.report('x').decode('utf-8')
        self.assertIn('== Windows jobs (windows-job.log and the job note) ==', text)
        self.assertIn('try 2 of 2: given up', text)
        self.assertIn('thinclient-winjob', report.UNITS)

    def data_folder(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(folder, True))
        return folder


if __name__ == '__main__':
    unittest.main()
