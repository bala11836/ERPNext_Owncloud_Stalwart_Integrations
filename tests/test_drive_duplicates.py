"""How much space identical files take in Drive (P397): the monthly count, on a small store of our own making.

These checks fail if files that differ count as identical; if empty files, a file that goes away or a second name of the
same file make the total wrong; if a run that was stopped, cut off or could not read gives a total or hides the last
good one; if the alert opens below the limit or stays after it; if a missed run is not told; if anything in the store is
changed; or if a name, a path or a fingerprint leaves the job.
"""
import contextlib
import hashlib
import io
import json
import os
import shlex
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'integrations' / 'monitoring'
sys.path[:0] = [str(FOLDER), str(ROOT / 'tools')]
import drive_duplicates as dup  # noqa: E402
import send_alert  # noqa: E402

GB = 1000 ** 3


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='drive-duplicates-')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.store, self.state, self.config = self.path / 'data', self.path / 'state', self.path / 'config.json'
        (self.store / 'storage/users/spaces').mkdir(parents=True)
        self.state.mkdir()
        self.settings()
        self.number = 0

    def settings(self, **values):
        self.config.write_text(json.dumps({'store': str(self.store), **values}), encoding='utf-8')

    def blob(self, content, space='aa/bbbb'):
        self.number += 1
        path = self.store / 'storage/users/spaces' / space / 'blobs' / '12/34' / f'secret-name-{self.number}'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def run_it(self, command):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = dup.main([command, '--config', str(self.config), '--state', str(self.state)])
        return code, out.getvalue()

    def report(self, name='last-success'):
        return json.loads((self.state / f'{name}.json').read_text(encoding='utf-8'))

    def totals(self):
        found = self.report()
        return [found[key] for key in ('files', 'bytes', 'copies', 'copies_bytes')]


class Counting(Case):
    def test_identical_files_in_all_spaces_are_counted_once_each(self):
        for space in ('aa/bbbb', 'aa/bbbb', 'cc/dddd'):
            self.blob(b'x' * 1000, space)
        self.blob(b'y' * 1000)      # the same size, other content
        self.blob(b'z' * 700), self.blob(b'z' * 700)
        self.blob(b'alone')
        self.assertEqual(self.run_it('count')[0], 0)
        self.assertEqual(self.totals(), [7, 5405, 3, 2700])

    def test_a_difference_in_the_last_byte_counts(self):
        self.blob(b'a' * dup.PIECE + b'1'), self.blob(b'a' * dup.PIECE + b'2')
        self.run_it('count')
        self.assertEqual(self.totals()[2:], [0, 0])

    def test_empty_files_take_no_space(self):
        for _ in range(3):
            self.blob(b'')
        self.run_it('count')
        self.assertEqual(self.totals(), [3, 0, 0, 0])

    def test_only_the_bytes_of_files_are_looked_at(self):
        self.blob(b'same')
        for other in ('storage/users/spaces/aa/bbbb/nodes/blobs/x', 'storage/users/uploads/x', 'storage/system/spaces/aa/b/blobs/x'):
            (self.store / other).parent.mkdir(parents=True, exist_ok=True)
            (self.store / other).write_bytes(b'same')
        self.run_it('count')
        self.assertEqual(self.totals(), [1, 4, 0, 0])

    def test_two_names_of_one_file_and_links_are_no_copies(self):
        first = self.blob(b'once' * 100)
        os.link(first, first.with_name('second'))
        try:
            os.symlink(first, first.with_name('third'))
        except OSError:
            pass        # Windows without the right to make links
        self.run_it('count')
        self.assertEqual(self.totals(), [1, 400, 0, 0])

    def test_a_file_that_goes_away_while_reading_is_left_out(self):
        for _ in range(3):
            self.blob(b'x' * 1000)
        self.blob(b'y' * 1000)
        real, gone = dup.fingerprint, []

        def fingerprint(path, *rest):
            if not gone:
                gone.append(path)
                os.unlink(path)
            return real(path, *rest)
        with mock.patch.object(dup, 'fingerprint', fingerprint):
            self.assertEqual(self.run_it('count')[0], 0)
        files, size, copies, copied = self.totals()
        self.assertEqual((files, size, self.report()['skipped']), (3, 3000, 1))
        left = 3 if gone[0].endswith('-4') else 2       # of the three identical ones; the fourth is the other file
        self.assertEqual((copies, copied), (left - 1, (left - 1) * 1000))

    def test_a_file_that_grows_while_reading_is_left_out(self):
        self.blob(b'x' * 1000), self.blob(b'x' * 1000)
        real = dup.fingerprint

        def fingerprint(path, size, deadline):
            with open(path, 'ab') as more:
                more.write(b'!')
            return real(path, size, deadline)
        with mock.patch.object(dup, 'fingerprint', fingerprint):
            self.run_it('count')
        self.assertEqual((self.totals(), self.report()['skipped']), ([0, 0, 0, 0], 2))

    def test_nothing_in_the_store_changes_and_nothing_personal_leaves(self):
        content = b'private words' * 100
        paths = [self.blob(content), self.blob(content)]
        before = [(p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_nlink) for p in paths]
        _, said = self.run_it('count')
        said += self.run_it('check')[1] + self.run_it('fresh')[1]
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_nlink) for p in paths], before)
        said += ''.join(p.read_text(encoding='utf-8') for p in self.state.iterdir())
        for private in ('secret-name', 'bbbb', str(self.store), self.path.name, hashlib.sha256(content).hexdigest()[:12]):
            self.assertNotIn(private, said)


class Unfinished(Case):
    def good(self):
        self.blob(b'x' * 1000), self.blob(b'x' * 1000)
        self.run_it('count')
        return self.report()

    def told(self, word):
        """The last run is told as failed, with why, and the last good totals stay."""
        code, said = self.run_it('fresh')
        self.assertEqual(code, 1)
        self.assertRegex(said, rf'(?m)^DOWN .*{word}')

    def test_the_time_limit_gives_no_total(self):
        before = self.good()
        clock = iter(range(0, 10 ** 9, 3600))
        with mock.patch.object(dup, 'now', lambda: next(clock)):
            code, said = self.run_it('count')
        self.assertEqual(code, 1)
        self.assertIn('not finished', said)
        last = self.report('last-run')
        self.assertEqual((last['result'], last['why']), ('failed', 'time_limit'))
        self.assertFalse({'files', 'bytes', 'copies', 'copies_bytes'} & set(last))
        self.assertEqual(self.report(), before)
        self.told('time_limit')
        self.run_it('count')        # the next one finishes
        self.assertEqual(self.run_it('fresh')[0], 0)

    def test_a_run_that_was_cut_off_is_told(self):
        self.good()

        def cut(*_):
            raise KeyboardInterrupt
        with mock.patch.object(dup, 'count', cut), self.assertRaises(KeyboardInterrupt):
            self.run_it('count')
        self.told('cut_off')

    def test_a_store_that_is_not_there_or_cannot_be_read_is_no_empty_store(self):
        before = self.good()
        self.settings(store=str(self.path / 'elsewhere'))
        self.assertEqual(self.run_it('count')[0], 1)
        self.told('store_missing')
        self.settings()

        def refused(*_):
            raise PermissionError(13, 'no', 'a/private/path')
        with mock.patch.object(dup, 'fingerprint', refused):
            code, said = self.run_it('count')
        self.assertEqual(code, 1)
        self.assertNotIn('private', said)
        self.told('failed_PermissionError')
        self.assertEqual(self.report(), before)

    def test_a_missed_run_is_told(self):
        self.assertEqual(self.run_it('fresh')[0], 1)        # never ran
        self.good()
        self.assertEqual(self.run_it('fresh')[0], 0)
        for days, code in ((34, 0), (36, 1)):
            for name in ('last-run', 'last-success'):
                old = dict(self.report(name), finished_at=(datetime.now(timezone.utc) - timedelta(days=days)).isoformat())
                (self.state / f'{name}.json').write_text(json.dumps(old), encoding='utf-8')
            self.assertEqual(self.run_it('fresh')[0], code, days)


class Limit(Case):
    def found(self, size):
        (self.state / 'last-success.json').write_text(json.dumps({
            'result': 'succeeded', 'finished_at': datetime.now(timezone.utc).isoformat(), 'files': 9, 'bytes': 90 * GB,
            'copies': 5, 'copies_bytes': size, 'skipped': 0}), encoding='utf-8')
        return self.run_it('check')

    def test_opens_at_the_limit_and_closes_below(self):
        self.assertEqual(self.found(10 * GB - 1)[0], 0)
        code, said = self.found(10 * GB)
        self.assertEqual(code, 1)
        self.assertRegex(said, r'(?m)^DOWN 5 identical extra copies take 10\.0 GB of 90\.0 GB \(limit 10 GB\)$')
        self.assertEqual(self.found(10 * GB - 1)[0], 0)
        self.settings(limit_gb=2)
        self.assertEqual((self.found(2 * GB)[0], self.found(2 * GB - 1)[0]), (1, 0))

    def test_no_finished_count_is_told_by_the_other_check_only(self):
        self.assertEqual(self.run_it('check')[0], 0)
        self.assertEqual(self.run_it('fresh')[0], 1)

    def test_settings_outside_their_range_are_told_and_not_used(self):
        self.blob(b'x')
        self.run_it('count')
        for bad in ({'limit_gb': 0}, {'limit_gb': 1001}, {'limit_gb': '10'}, {'limit_gb': True}, {'limit_gb': float('nan')},
                    {'hours': 0}, {'hours': 13}, {'store': 'relative'}, {'store': 7}, {'limt_gb': 5}):
            with self.subTest(bad):
                self.settings(**bad)
                code, said = self.run_it('fresh')
                self.assertEqual(code, 1)
                self.assertIn(next(iter(bad)), said)
                self.assertEqual(self.run_it('count')[0], 1)
                # "Identical files take much space" is never said because of a wrong setting: the default holds.
                self.assertEqual((self.found(10 * GB)[0], self.found(10 * GB - 1)[0]), (1, 0))
                self.settings()
                self.run_it('count')


class Units(unittest.TestCase):
    def text(self, name):
        return (FOLDER / name).read_text(encoding='utf-8')

    def test_the_count_is_quiet_and_can_only_read(self):
        unit = self.text('cloud-drive-duplicates.service').splitlines()
        for line in ('Nice=19', 'IOSchedulingClass=idle', 'ProtectSystem=strict', 'PrivateNetwork=yes',
                     'StateDirectory=cloud-drive-duplicates', 'CapabilityBoundingSet=CAP_DAC_READ_SEARCH CAP_FOWNER'):
            self.assertIn(line, unit)
        longest = next(int(line.split('=')[1][:-1]) for line in unit if line.startswith('TimeoutStartSec='))
        self.assertGreater(longest, dup.LIMITS['hours'][1])
        self.assertIn('OnCalendar=*-*-01 04:00', self.text('cloud-drive-duplicates.timer'))
        self.assertIn('Persistent=true', self.text('cloud-drive-duplicates.timer'))

    def test_both_findings_report_on_their_own_key(self):
        text = self.text('cloud-drive-duplicates-monitor.service')
        lines = [line for line in text.splitlines() if line.startswith('ExecStart=')]
        self.assertTrue(lines[0].startswith('ExecStart=-'))     # a failed run must not keep the second from reporting
        for line, key, command in zip(lines, ('drive-duplicates-run', 'drive-duplicates'), ('fresh', 'check'), strict=True):
            words = shlex.split(line.partition('=')[2].lstrip('-'))
            args = send_alert.parser().parse_args(words[2:])
            self.assertEqual((args.command, args.if_configured, args.key, args.severity), ('run', True, key, 'warning'))
            self.assertEqual(words[words.index('--') + 1:], ['/usr/bin/python3', '/opt/cloud-monitoring/drive_duplicates.py', command])
        self.assertIn('After=cloud-drive-duplicates.service', text)     # a count that is running is not judged
        self.assertNotIn('PrivateNetwork=yes', text)

    def test_the_guide_names_every_setting_and_reason(self):
        guide = (ROOT / 'docs/guides/drive-identical-files.md').read_text(encoding='utf-8')
        for name, default in dup.DEFAULTS.items():
            low, high = dup.LIMITS[name]
            self.assertIn(f'| `{name}` | {default} | {low} to {high} |', guide)
        for word in ('store_missing', 'time_limit', 'cut_off', 'failed_', 'drive-duplicates-run', '`drive-duplicates`'):
            self.assertIn(word, guide)


if __name__ == '__main__':
    unittest.main()
