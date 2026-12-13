"""P237 (owner, 13 December 2026: "stop the download and do it now / should've done it long ago"): the release stick
image ships compressed. stick.img.xz is kept only when it unpacks to the image's checksum; a download is checked
against stick.img.xz.sha256 and, unpacked, against stick.img.sha256; writing it onto a stick streams the unpacking and
reads the stick back."""
import hashlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.dont_write_bytecode = True
import stick_xz  # noqa: E402

HAS_XZ = shutil.which('xz') is not None


def sha(data):
    return hashlib.sha256(data).hexdigest()


class StickXzTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        # like a stick: some data, a long run of zeros (the empty slot), data at the end (the backup GPT)
        self.raw = os.urandom(300_000) + bytes(5 * stick_xz.CHUNK + 123) + os.urandom(4096)
        (self.dir / 'stick.img').write_bytes(self.raw)

    def quiet(self, fn, *args, **kw):
        with redirect_stdout(io.StringIO()):
            return fn(*args, **kw)

    def make_xz(self):
        """stick.img.xz and both sums, made with Python's lzma (so the tests that only unpack need no xz)."""
        import lzma
        (self.dir / 'stick.img.xz').write_bytes(lzma.compress(self.raw, format=lzma.FORMAT_XZ))
        stick_xz.write_sum(str(self.dir / 'stick.img.sha256'), sha(self.raw), 'stick.img')
        stick_xz.write_sum(str(self.dir / 'stick.img.xz.sha256'), sha((self.dir / 'stick.img.xz').read_bytes()),
                           'stick.img.xz')

    # ---------- the release build ----------

    @unittest.skipUnless(HAS_XZ, 'xz is not installed')
    def test_compress_writes_the_xz_and_both_sums_and_it_unpacks_to_the_image(self):
        info = self.quiet(stick_xz.compress, str(self.dir))
        xz = (self.dir / 'stick.img.xz').read_bytes()
        self.assertLess(len(xz), len(self.raw) // 2, 'the zeros are compressed away')
        self.assertEqual((self.dir / 'stick.img.sha256').read_text(), f'{sha(self.raw)}  stick.img\n')
        self.assertEqual((self.dir / 'stick.img.xz.sha256').read_text(), f'{sha(xz)}  stick.img.xz\n')
        self.assertEqual((info['raw_sha256'], info['raw_bytes'], info['xz_sha256']), (sha(self.raw), len(self.raw), sha(xz)))
        import lzma
        self.assertEqual(lzma.decompress(xz), self.raw, 'byte for byte')
        self.assertFalse((self.dir / 'stick.img.xz.part').exists())

    @unittest.skipUnless(HAS_XZ, 'xz is not installed')
    def test_compress_refuses_an_image_that_does_not_match_its_sum_and_keeps_no_xz(self):
        stick_xz.write_sum(str(self.dir / 'stick.img.sha256'), '0' * 64, 'stick.img')
        with self.assertRaisesRegex(stick_xz.Refused, 'does not match stick.img.sha256'):
            self.quiet(stick_xz.compress, str(self.dir))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['stick.img', 'stick.img.sha256'])

    def test_it_needs_only_what_the_stick_builders_python3_minimal_has(self):
        # stick_in_container.sh installs python3-minimal (Debian trixie): no shutil there, and lzma only as the fallback
        import ast
        tree = ast.parse((MODULE / 'stick_xz.py').read_text(encoding='utf-8'))
        top = {a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
        self.assertLessEqual(top, {'argparse', 'hashlib', 'json', 'os', 're', 'stat', 'subprocess', 'sys', 'time'})
        self.assertEqual(stick_xz.which('surely-not-a-program-p237'), None)

    def test_xz_runs_multi_threaded_with_a_bounded_block_size_and_memory(self):
        self.assertIn('--threads=0', stick_xz.XZ_OPTIONS)
        self.assertIn('--block-size=64MiB', stick_xz.XZ_OPTIONS)
        self.assertIn('--memlimit-compress=25%', stick_xz.XZ_OPTIONS)

    def test_a_sum_file_must_name_its_file(self):
        p = self.dir / 's'
        p.write_text(f'{"a" * 64}  other.img\n')
        with self.assertRaisesRegex(stick_xz.Refused, 'not a sha256 line for stick.img'):
            stick_xz.read_sum(str(p), 'stick.img')
        p.write_text(f'{"a" * 64} *stick.img\n')   # sha256sum's binary mode, and certutil users' copies
        self.assertEqual(stick_xz.read_sum(str(p), 'stick.img'), 'a' * 64)

    # ---------- a download ----------

    def test_verify_checks_the_download_and_what_it_unpacks_to(self):
        self.make_xz()
        for which in ('xz', None):   # with xz, and with Python's lzma when xz is not installed
            if which == 'xz' and not HAS_XZ:
                continue
            with mock.patch.object(stick_xz, 'which', return_value=shutil.which('xz') if which else None):
                self.assertEqual(self.quiet(stick_xz.verify, str(self.dir / 'stick.img.xz')), len(self.raw))

    def test_a_damaged_download_is_refused_by_its_sum(self):
        self.make_xz()
        data = bytearray((self.dir / 'stick.img.xz').read_bytes())
        data[len(data) // 2] ^= 1
        (self.dir / 'stick.img.xz').write_bytes(bytes(data))
        with self.assertRaisesRegex(stick_xz.Refused, 'does not match stick.img.xz.sha256: download it again'):
            self.quiet(stick_xz.verify, str(self.dir / 'stick.img.xz'))

    def test_a_cut_short_download_without_its_sum_is_refused_when_unpacked(self):
        self.make_xz()
        os.unlink(self.dir / 'stick.img.xz.sha256')
        data = (self.dir / 'stick.img.xz').read_bytes()
        (self.dir / 'stick.img.xz').write_bytes(data[: len(data) - 200])
        with mock.patch.object(stick_xz, 'which', return_value=None):
            with self.assertRaisesRegex(stick_xz.Refused, 'cut short|damaged'):
                self.quiet(stick_xz.verify, str(self.dir / 'stick.img.xz'))
        if HAS_XZ:
            with self.assertRaisesRegex(stick_xz.Refused, 'could not unpack'):
                self.quiet(stick_xz.verify, str(self.dir / 'stick.img.xz'))

    def test_the_sums_may_be_in_another_folder(self):
        self.make_xz()
        other = self.dir / 'sums'
        other.mkdir()
        for f in ('stick.img.sha256', 'stick.img.xz.sha256'):
            os.replace(self.dir / f, other / f)
        with mock.patch.object(stick_xz, 'which', return_value=None):
            self.quiet(stick_xz.verify, str(self.dir / 'stick.img.xz'), str(other))
            with self.assertRaisesRegex(stick_xz.Refused, 'stick.img.sha256'):
                self.quiet(stick_xz.verify, str(self.dir / 'stick.img.xz'))

    # ---------- writing a stick ----------

    def test_write_to_a_file_makes_a_virtual_stick_equal_to_the_image_and_sparse(self):
        self.make_xz()
        target = self.dir / 'virtual.img'
        target.write_bytes(b'old contents' * 10_000_000)   # replaced, not kept
        with mock.patch.object(stick_xz, 'which', return_value=None):
            n = self.quiet(stick_xz.write, str(self.dir / 'stick.img.xz'), str(target))
        self.assertEqual(n, len(self.raw))
        self.assertEqual(target.read_bytes(), self.raw)

    def test_write_refuses_an_image_that_unpacks_to_the_wrong_checksum(self):
        self.make_xz()
        stick_xz.write_sum(str(self.dir / 'stick.img.sha256'), '1' * 64, 'stick.img')
        with mock.patch.object(stick_xz, 'which', return_value=None):
            with self.assertRaisesRegex(stick_xz.Refused, 'does not match stick.img.sha256: the stick is not usable'):
                self.quiet(stick_xz.write, str(self.dir / 'stick.img.xz'), str(self.dir / 'v.img'))

    def test_write_checks_the_download_before_touching_the_target(self):
        self.make_xz()
        stick_xz.write_sum(str(self.dir / 'stick.img.xz.sha256'), '2' * 64, 'stick.img.xz')
        with self.assertRaisesRegex(stick_xz.Refused, 'download it again'):
            self.quiet(stick_xz.write, str(self.dir / 'stick.img.xz'), str(self.dir / 'v.img'))
        self.assertFalse((self.dir / 'v.img').exists())

    def test_a_disk_must_be_a_whole_removable_unmounted_writable_disk_large_enough(self):
        ok = {'type': 'disk', 'rm': True, 'tran': 'usb', 'ro': False, 'size': 8_000_000_000, 'mountpoints': [None],
              'children': [{'mountpoints': [None]}]}
        need = 6_722_420_736
        self.assertEqual(stick_xz.disk_refusal(ok, need), '')
        self.assertEqual(stick_xz.disk_refusal(dict(ok, rm=False, tran='usb'), need), '', 'a USB disk that says fixed')
        cases = {'not a whole disk': dict(ok, type='part'),
                 'not a removable (USB) disk': dict(ok, rm=False, tran='nvme'),
                 'read-only': dict(ok, ro='1'),
                 'in use (mounted)': dict(ok, children=[{'mountpoints': ['/media/x']}]),
                 'too small': dict(ok, size=4_000_000_000)}
        for why, dev in cases.items():
            self.assertIn(why, stick_xz.disk_refusal(dev, need))

    def test_a_disk_is_written_only_when_its_path_is_typed(self):
        self.make_xz()
        target = self.dir / 'disk'
        target.write_bytes(b'keep me')
        dev = {'type': 'disk', 'rm': True, 'tran': 'usb', 'ro': False, 'size': 10 ** 9, 'model': 'Stick ',
               'mountpoints': [None]}
        with mock.patch.object(stick_xz.stat, 'S_ISBLK', return_value=True), \
                mock.patch.object(stick_xz, 'lsblk', return_value=dev), \
                mock.patch.object(stick_xz, 'unpacked_size', return_value=len(self.raw)):
            with self.assertRaisesRegex(stick_xz.Refused, 'not confirmed: nothing written'):
                self.quiet(stick_xz.write, str(self.dir / 'stick.img.xz'), str(target), ask=lambda prompt: 'yes')
            self.assertEqual(target.read_bytes(), b'keep me')
            with mock.patch.object(stick_xz, 'unpacked_size', return_value=2 * 10 ** 9), \
                    self.assertRaisesRegex(stick_xz.Refused, 'too small'):
                self.quiet(stick_xz.write, str(self.dir / 'stick.img.xz'), str(target), yes=True)
            self.assertEqual(target.read_bytes(), b'keep me')

    def test_the_command_line_reports_a_refusal_without_a_trace(self):
        err = io.StringIO()
        with mock.patch.object(sys, 'stderr', err):
            self.assertEqual(stick_xz.main(['verify', str(self.dir / 'missing.img.xz')]), 1)
        self.assertIn('stick_xz.py: ', err.getvalue())


class BuildWiringTest(unittest.TestCase):
    def test_a_release_stick_is_always_compressed_after_its_sum_is_written(self):
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        self.assertIn('[ -n "$signed_list" ] && xz=1', build)
        self.assertIn('--xz) xz=1; shift ;;', build)
        self.assertLess(build.index('sha256sum stick.img > stick.img.sha256'),
                        build.index('python3 "$here/stick_xz.py" compress "$src"'))
        self.assertIn('rm -f "$img" "$img.sha256" "$img.xz" "$img.xz.sha256" "$img.xz.part"', build,
                      'never an old .xz beside a new image')

    def test_the_container_has_xz_and_passes_the_switch(self):
        c = (MODULE / 'stick_in_container.sh').read_text(encoding='utf-8')
        self.assertIn(' xz-utils ', c)
        self.assertIn('--xz) rest+=(--xz); shift ;;', c)

    def test_the_virtual_pc_starts_a_stick_written_from_the_xz(self):
        q = (MODULE / 'qemu_stick_test.sh').read_text(encoding='utf-8')
        self.assertIn('*.xz) python3 /module/stick_xz.py write "$STICK" /run/stick.img --yes', q)
        self.assertIn('-v "$here:/module:ro"', q)


if __name__ == '__main__':
    unittest.main()
