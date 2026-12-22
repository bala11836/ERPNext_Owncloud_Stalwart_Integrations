"""Desk room made by the stick from TC_DATA (owner, 21 December 2026, option A; texts agreed 22 December 2026, Table 7
and Decision 4): tcdeskroom on real FAT32 images (mkfs.vfat, fsck.fat) and real partition tables (sgdisk), as files.

Written with AI assistance (Claude Code).
"""
import errno
import hashlib
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
import tcdeskroom as R  # noqa: E402
import tchost  # noqa: E402
import tcsettings  # noqa: E402

TOOLS = os.pathsep.join([os.environ.get('PATH', ''), '/usr/sbin', '/sbin'])
MKFS = shutil.which('mkfs.vfat', path=TOOLS)
FSCK = shutil.which('fsck.fat', path=TOOLS)
SGDISK = shutil.which('sgdisk', path=TOOLS)
MIB = 1024 * 1024
END = 0x0FFFFFFF


def name83(text):
    base, _, ext = text.upper().partition('.')
    return base.ljust(8).encode('ascii')[:8] + ext.ljust(3).encode('ascii')[:3]


class Writer:
    """Puts files and folders into a FAT32 image at chosen clusters (the test's own writer, not tcdeskroom's)."""

    def __init__(self, path, offset=0):
        self.path, self.offset = path, offset
        self.fd = os.open(path, os.O_RDWR | getattr(os, 'O_BINARY', 0))
        self.fat = R.Fat32(self.fd, offset)

    def close(self):
        os.close(self.fd)

    def set(self, cluster, value):
        f = self.fat
        for copy in range(f.nfats):
            os.pwrite(self.fd, struct.pack('<I', value),
                      self.offset + (f.reserved + copy * f.fat_sectors) * f.bps + cluster * 4)
        f.fat[cluster] = value

    def put(self, cluster, data):
        os.pwrite(self.fd, data.ljust(self.fat.cluster_bytes, b'\0'), self.fat.at(cluster))

    def chain(self, clusters):
        for here, following in zip(clusters, clusters[1:] + [END]):
            self.set(here, following)

    def entry(self, folder, name, attr, first, size):
        for cluster in self.fat.chain(folder):
            blob = bytearray(self.fat.read_cluster(cluster))
            for off in range(0, len(blob), 32):
                if blob[off] == 0:
                    blob[off:off + 32] = name83(name) + bytes([attr]) + b'\0' * 8 + \
                        struct.pack('<H', first >> 16) + b'\0' * 4 + struct.pack('<HI', first & 0xFFFF, size)
                    os.pwrite(self.fd, bytes(blob), self.fat.at(cluster))
                    return
        raise AssertionError('folder full')

    def file(self, folder, name, data, clusters, long_name=None):
        size = self.fat.cluster_bytes
        for i, cluster in enumerate(clusters):
            self.put(cluster, data[i * size:(i + 1) * size])
        self.chain(clusters)
        if long_name:
            for blob in lfn_entries(long_name, name83(name)):
                self.raw(folder, blob)
        self.entry(folder, name, 0x20, clusters[0], len(data))

    def raw(self, folder, blob):
        for cluster in self.fat.chain(folder):
            data = bytearray(self.fat.read_cluster(cluster))
            for off in range(0, len(data), 32):
                if data[off] == 0:
                    data[off:off + 32] = blob
                    os.pwrite(self.fd, bytes(data), self.fat.at(cluster))
                    return
        raise AssertionError('folder full')

    def folder(self, parent, name, cluster, parent_ref):
        self.put(cluster, b'')
        self.set(cluster, END)
        blob = bytearray(self.fat.cluster_bytes)
        for off, dots, first in ((0, '.', cluster), (32, '..', parent_ref)):
            blob[off:off + 32] = dots.encode().ljust(11) + b'\x10' + b'\0' * 8 + struct.pack('<H', first >> 16) + \
                b'\0' * 4 + struct.pack('<HI', first & 0xFFFF, 0)
        os.pwrite(self.fd, bytes(blob), self.fat.at(cluster))
        self.entry(parent, name, 0x10, cluster, 0)

    def grow_root(self, cluster):
        """The first folder takes one more cluster: its first one filled with deleted entries, so the next is read."""
        f = self.fat
        last = f.chain(f.root)[-1]
        blob = bytearray(f.read_cluster(last))
        for off in range(0, len(blob), 32):
            if blob[off] == 0:
                blob[off] = 0xE5
                blob[off + 11] = 0x20
        os.pwrite(self.fd, bytes(blob), f.at(last))
        self.put(cluster, b'')
        self.set(last, cluster)
        self.set(cluster, END)

    def move_root(self, cluster):
        """The first folder itself beyond the new end (its first cluster copied there)."""
        f = self.fat
        old = f.root
        self.put(cluster, f.read_cluster(old))
        self.set(cluster, f.entry(old))
        self.set(old, 0)
        for sector in (0, f.backup):
            os.pwrite(self.fd, struct.pack('<I', cluster), self.offset + sector * f.bps + 44)
        f.root = cluster

    def unknown_free(self):
        self.fat._fsinfo_unknown()


def lfn_entries(long_name, short11):
    """The long-name entries (VFAT) for long_name, in the order they are on the disk (the last part first)."""
    total = 0
    for byte in short11:
        total = (((total & 1) << 7) + (total >> 1) + byte) & 0xFF
    units = [ord(ch) for ch in long_name] + [0]
    units += [0xFFFF] * (-len(units) % 13)
    parts = [units[i:i + 13] for i in range(0, len(units), 13)]
    out = []
    for number, part in enumerate(parts, 1):
        blob = bytearray(32)
        blob[0] = number | (0x40 if number == len(parts) else 0)
        chars = b''.join(struct.pack('<H', u) for u in part)
        blob[1:11], blob[14:26], blob[28:32] = chars[:10], chars[10:22], chars[22:26]
        blob[11], blob[12], blob[13] = 0x0F, 0, total
        out.append(bytes(blob))
    return list(reversed(out))


def fsck_ok(path, offset=0, size=None):
    if offset or size:
        with tempfile.NamedTemporaryFile(delete=False) as out, open(path, 'rb') as src:
            src.seek(offset)
            left = size
            while left:
                block = src.read(min(left, 4 * MIB))
                out.write(block)
                left -= len(block)
            name = out.name
        try:
            return fsck_ok(name)
        finally:
            os.unlink(name)
    done = subprocess.run([FSCK, '-n', path], capture_output=True, text=True)
    return R.fsck_fine(done.returncode, done.stdout + done.stderr), done.stdout + done.stderr


def fsck_state(path, offset=0, size=None):
    """fsck.fat -n's answer as tcdeskroom reads it ('fine', 'lost' or 'bad'), for a file system inside a file."""
    if offset or size:
        with tempfile.NamedTemporaryFile(delete=False) as out, open(path, 'rb') as src:
            src.seek(offset)
            left = size
            while left:
                block = src.read(min(left, 4 * MIB))
                out.write(block)
                left -= len(block)
            name = out.name
        try:
            return fsck_state(name)
        finally:
            os.unlink(name)
    done = subprocess.run([FSCK, '-n', path], capture_output=True, text=True)
    return R.fsck_state(done.returncode, done.stdout + done.stderr)


def make_fat(path, mib, spc=1, bps=512):
    with open(path, 'wb') as handle:
        handle.truncate(mib * MIB)
    subprocess.run([MKFS, '-F', '32', '-s', str(spc), '-S', str(bps), '-n', 'TC_DATA', '-i', '1A2B3C4D', path],
                   check=True, capture_output=True)


def fill(writer, keep):
    """Files and folders across the new end (keep: the clusters that stay). Returns {path: SHA-256 of the data}."""
    rng = random.Random(7)
    size = writer.fat.cluster_bytes
    high = writer.fat.clusters + 1   # the last cluster
    want = {}

    def data(n):
        return bytes(rng.getrandbits(8) for _ in range(n))
    a = data(3 * size - 17)
    writer.file(writer.fat.root, 'A.BIN', a, [10, 11, 12])
    want['/A.BIN'] = a
    b = data(4 * size)
    writer.file(writer.fat.root, 'B.BIN', b, [20, high - 1, 21, high - 2])   # runs in and out of the end
    want['/B.BIN'] = b
    writer.folder(writer.fat.root, 'LIVE', high - 3, 0)                        # a folder beyond the end
    c = data(2 * size - 5)
    writer.file(high - 3, 'C.BIN', c, [high - 4, high - 5])
    want['/LIVE/C.BIN'] = c
    writer.folder(high - 3, 'SUB', 30, high - 3)                              # its child stays; its ".." moves
    d = data(100)
    writer.file(30, 'D.TXT', d, [31])
    want['/LIVE/SUB/D.TXT'] = d
    f = data(size * 2 + 3)
    writer.file(high - 3, 'LONGER~1.BIN', f, [high - 8, 50, 51], long_name='A longer name, 2 parts.bin')
    want['/LIVE/LONGER~1.BIN'] = f                                            # long-name entries in a folder that moves
    writer.grow_root(high - 6)                                                # the first folder runs beyond it
    e = data(size + 1)
    writer.file(writer.fat.root, 'E.BIN', e, [high - 7, 40], long_name='E with a long name.bin')
    want['/E.BIN'] = e
    writer.unknown_free()
    assert any(c >= keep + 2 for c in (high - 1, high - 3, high - 6))
    return {path: hashlib.sha256(blob).hexdigest() for path, blob in want.items()}


def short(paths):
    """The test's names are 8.3 names already, as the walk gives them."""
    return dict(paths)


@unittest.skipUnless(MKFS and FSCK and os.name != 'nt', 'needs mkfs.vfat and fsck.fat (dosfstools)')
class SmallerInPlace(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.image = str(self.dir / 'data.img')
        make_fat(self.image, 48)

    def walk_hashes(self):
        fd = os.open(self.image, os.O_RDONLY)
        try:
            fat = R.Fat32(fd)
            files, _, _ = fat.walk()
            return fat, fat.hashes(files)
        finally:
            os.close(fd)

    def test_every_file_folder_and_the_first_folder_kept_and_nothing_beyond_the_new_end(self):
        self.smaller_in_place(40)

    def test_more_than_one_sector_per_cluster(self):
        make_fat(self.image, 300, spc=8)
        self.smaller_in_place(290)

    def test_4k_sectors(self):
        make_fat(self.image, 300, bps=4096)
        self.smaller_in_place(290)

    def smaller_in_place(self, new_mib):
        writer = Writer(self.image)
        bps = writer.fat.bps
        new_total = new_mib * MIB // bps
        keep = (new_total - writer.fat.data_start) // writer.fat.spc
        want = fill(writer, keep)
        writer.move_root(writer.fat.clusters - 20)                            # the first folder itself, too
        writer.close()
        ok, text = fsck_ok(self.image)
        self.assertTrue(ok, text)
        _, before = self.walk_hashes()
        self.assertEqual(before, short(want))
        with open(self.image, 'rb') as handle:
            names = handle.read()
        self.assertIn('A longer name, 2'.encode('utf-16-le')[:10], names)
        fd = os.open(self.image, os.O_RDWR)
        try:
            fat = R.Fat32(fd)
            moved = fat.relocate(keep)
            self.assertGreaterEqual(moved, 8)
            fat.shrink(new_total)
        finally:
            os.close(fd)
        fat, after = self.walk_hashes()
        self.assertEqual(after, before)
        self.assertEqual(fat.total, new_total)
        self.assertLess(fat.root, keep + 2)
        self.assertFalse([c for c in range(keep + 2, len(fat.fat)) if fat.fat[c] & R.MASK])
        with open(self.image, 'rb') as handle:
            boot = handle.read(512)
            handle.seek(fat.backup * bps)
            self.assertEqual(handle.read(512)[:90], boot[:90], 'the backup boot sector follows')
        os.truncate(self.image, new_mib * MIB)                                # nothing is read beyond the new end
        ok, text = fsck_ok(self.image)
        self.assertTrue(ok, text)                                             # long names whole (their checksums too)
        self.assertNotIn('long', text.lower())
        self.assertEqual(self.walk_hashes()[1], before)

    def test_the_copies_are_read_back_from_the_disk_not_the_kernels_copy(self):
        """A disk that does not keep what it is given (failing, or fake capacity): the copies read back wrong after
        the kernel's copy is dropped, and nothing points at them yet."""
        writer = Writer(self.image)
        keep = (40 * MIB // 512 - writer.fat.data_start) // writer.fat.spc
        fill(writer, keep)
        writer.close()
        _, before = self.walk_hashes()
        fd = os.open(self.image, os.O_RDWR)
        dropped = []

        def lost_on_the_disk(fat):
            dropped.append(1)
            if len(dropped) == 1:   # the first drop: right after the copies were written
                free = [c for c in range(2, keep + 2) if not fat.entry(c)]
                for cluster in free[:64]:
                    os.pwrite(fd, b'\0' * fat.cluster_bytes, fat.at(cluster))
        try:
            with mock.patch.object(R.Fat32, 'drop_cache', lost_on_the_disk):
                with self.assertRaises(R.Failed):
                    R.Fat32(fd).relocate(keep)
        finally:
            os.close(fd)
        self.assertEqual(dropped, [1])
        self.assertEqual(self.walk_hashes()[1], before, 'no file was pointed at the copies')
        self.assertTrue(fsck_ok(self.image)[0])

    def test_the_kernels_copy_is_dropped_on_a_device_and_on_a_file(self):
        fd = os.open(self.image, os.O_RDWR)
        try:
            fat = R.Fat32(fd)
            with mock.patch.object(R.os, 'posix_fadvise', create=True) as fadvise:
                fat.drop_cache()
            fadvise.assert_called_once_with(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            import fcntl
            block = mock.Mock(st_mode=0o60660)
            with mock.patch.object(R.os, 'fstat', return_value=block), \
                    mock.patch.object(fcntl, 'ioctl') as ioctl:
                fat.drop_cache()
            ioctl.assert_called_once_with(fd, R.BLKFLSBUF, 0)
            self.assertEqual(R.BLKFLSBUF, 0x1261)
        finally:
            os.close(fd)

    def test_a_backup_boot_sector_outside_the_reserved_sectors_is_refused(self):
        with open(self.image, 'r+b') as handle:
            handle.seek(50)
            handle.write(struct.pack('<H', 32))     # reserved is 32: sector 32 is the first FAT's
        with open(self.image, 'rb') as handle:
            first = hashlib.sha256(handle.read()).hexdigest()
        fd = os.open(self.image, os.O_RDWR)
        try:
            with self.assertRaises(R.Refused):
                R.Fat32(fd)
        finally:
            os.close(fd)
        with open(self.image, 'rb') as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), first)

    def test_nothing_beyond_moves_nothing(self):
        writer = Writer(self.image)
        writer.file(writer.fat.root, 'A.BIN', b'x' * 1000, [10, 11])
        writer.unknown_free()
        writer.close()
        with open(self.image, 'rb') as handle:
            first = hashlib.sha256(handle.read()).hexdigest()
        fd = os.open(self.image, os.O_RDWR)
        try:
            self.assertEqual(R.Fat32(fd).relocate(70000), 0)
        finally:
            os.close(fd)
        with open(self.image, 'rb') as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), first)

    def test_clusters_in_use_by_no_file_beyond_the_end_are_refused_untouched(self):
        writer = Writer(self.image)
        writer.set(writer.fat.clusters, END)   # a lost cluster
        writer.close()
        with open(self.image, 'rb') as handle:
            first = hashlib.sha256(handle.read()).hexdigest()
        fd = os.open(self.image, os.O_RDWR)
        try:
            with self.assertRaises(R.Refused):
                R.Fat32(fd).relocate(70000)
        finally:
            os.close(fd)
        with open(self.image, 'rb') as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), first)

    def test_not_fat32_is_refused(self):
        with open(self.image, 'r+b') as handle:
            handle.seek(82)
            handle.write(b'FAT16   ')
        fd = os.open(self.image, os.O_RDONLY)
        try:
            with self.assertRaises(R.Refused):
                R.Fat32(fd)
        finally:
            os.close(fd)


@unittest.skipUnless(MKFS and FSCK and SGDISK and os.name != 'nt', 'needs dosfstools and sgdisk')
class TheWholeStep(unittest.TestCase):
    """A PC's disk as a file: Windows' C:, TC_DATA (FAT32, XBOOTLDR, hidden, no letter), Windows' recovery."""

    DESKS_MB = 8

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.disk = str(self.dir / 'disk.img')
        with open(self.disk, 'wb') as handle:
            handle.truncate(80 * MIB)
        subprocess.run([SGDISK, '-n', '1:1M:+12M', '-t', '1:0700', '-c', '1:Basic data partition',
                        '-n', '2:0:+56M', '-t', '2:ea00', '-c', '2:TC_DATA', '-A', '2:set:62', '-A', '2:set:63',
                        '-n', '3:0:+8M', '-t', '3:2700', '-c', '3:Recovery', self.disk], check=True,
                       capture_output=True)
        self.info = self.sg_info(2)
        self.first, self.last = self.sector(self.info, 'First sector'), self.sector(self.info, 'Last sector')
        data = str(self.dir / 'data.img')
        make_fat(data, 56)
        self.want = None
        writer = Writer(data)
        keep = ((56 - self.DESKS_MB) * MIB // 512 - writer.fat.data_start) // writer.fat.spc
        self.want = fill(writer, keep)
        writer.close()
        with open(data, 'rb') as src, open(self.disk, 'r+b') as dst:
            dst.seek(self.first * 512)
            shutil.copyfileobj(src, dst)
        self.mounts = self.dir / 'mounts'
        self.mounts.write_text('', encoding='utf-8')
        patch = mock.patch.object(tchost, 'DESKS_PART_MB', self.DESKS_MB)
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def sector(info, key):
        return int(info[key].split()[0])   # "26624 (at 13.0 MiB)"

    def sg_info(self, number):
        out = subprocess.run([SGDISK, '-i', str(number), self.disk], capture_output=True, text=True, check=True).stdout
        return {k.strip(): v.strip() for k, _, v in (line.partition(':') for line in out.splitlines()) if v}

    def make(self, margin=1, calls=None):
        calls = [] if calls is None else calls
        logged = []
        size = (self.last + 1 - self.first) * 512
        result = R.make_room(self.disk, self.disk, margin, logged.append, part_offset=self.first * 512, sector=512,
                             run=lambda c: calls.append(c), mounts=str(self.mounts),
                             fsck=lambda: fsck_state(self.disk, self.first * 512, size))
        return result, logged

    def digest(self):
        with open(self.disk, 'rb') as handle:
            return hashlib.sha256(handle.read()).hexdigest()

    def test_tc_desks_from_tc_datas_last_part_and_tc_data_keeps_everything(self):
        self.assertTrue(R.needed(self.disk, 512))
        calls = []
        result, logged = self.make(calls=calls)
        self.assertEqual(result, 'made', logged)
        self.assertFalse([line for line in logged if 'in use by no file' in line])
        self.made_and_whole(calls)

    def made_and_whole(self, calls):
        data = self.sg_info(2)
        for key in ('Partition GUID code', 'Partition unique GUID', 'First sector', 'Attribute flags', 'Partition name'):
            self.assertEqual(data[key], self.info[key], key)
        new_last, desks_first, desks_last = R.plan(self.first, self.last, 512)
        self.assertEqual(self.sector(data, 'Last sector'), new_last)
        desks = self.sg_info(4)
        self.assertEqual(desks['Partition name'], "'TC_DESKS'")
        self.assertTrue(desks['Partition GUID code'].startswith('0FC63DAF-8483-4772-8E79-3D69D8477DE4'))
        self.assertEqual((self.sector(desks, 'First sector'), self.sector(desks, 'Last sector')), (desks_first, desks_last))
        self.assertEqual((desks_last + 1 - desks_first) * 512, self.DESKS_MB * MIB)
        self.assertLessEqual(desks_last, self.last)
        self.assertEqual(desks_first * 512 % MIB, 0)
        self.assertEqual(self.sg_info(3)['Partition name'], "'Recovery'", 'Windows\' partitions untouched')
        check = subprocess.run([SGDISK, '-v', self.disk], capture_output=True, text=True)
        self.assertIn('No problems found', check.stdout)
        size = (new_last + 1 - self.first) * 512
        ok, text = fsck_ok(self.disk, self.first * 512, size)
        self.assertTrue(ok, text)
        fd = os.open(self.disk, os.O_RDONLY)
        try:
            fat = R.Fat32(fd, self.first * 512)
            self.assertLessEqual(fat.total * 512, size)
            self.assertEqual(fat.hashes(fat.walk()[0]), short(self.want))
        finally:
            os.close(fd)
        self.assertIn(['partx', '--update', self.disk], calls)
        self.assertFalse(R.needed(self.disk, 512))
        self.assertEqual(self.make()[0], 'not needed')

    def test_too_full_or_in_use_is_refused_and_nothing_changes(self):
        first = self.digest()
        with self.assertRaises(R.Refused):
            self.make(margin=60)
        self.assertEqual(self.digest(), first)
        self.mounts.write_text(f'{os.path.realpath(self.disk)} /mnt vfat rw 0 0\n', encoding='utf-8')
        with self.assertRaises(R.Refused):
            self.make()
        self.assertEqual(self.digest(), first)

    def test_a_tc_data_that_fails_its_disk_check_is_refused_untouched(self):
        first = self.digest()
        with self.assertRaises(R.Refused):
            R.make_room(self.disk, self.disk, 1, lambda t: None, part_offset=self.first * 512, sector=512,
                        run=lambda c: None, mounts=str(self.mounts), fsck=lambda: 'bad')
        self.assertEqual(self.digest(), first)

    def test_tc_data_is_held_open_by_this_program_alone(self):
        flags = []
        real = os.open

        def record(path, flag, *args):
            flags.append(flag)
            return real(path, flag, *args)
        with mock.patch.object(R.os, 'open', record):
            self.assertEqual(self.make()[0], 'made')
        self.assertTrue(flags and flags[0] & os.O_EXCL, 'TC_DATA opened with O_EXCL')

    def test_tc_data_held_by_another_program_is_refused_untouched(self):
        first = self.digest()

        def busy(path, flag, *args):
            raise OSError(errno.EBUSY, 'Device or resource busy')
        with mock.patch.object(R.os, 'open', busy):
            with self.assertRaises(R.Refused):
                self.make()
        self.assertEqual(self.digest(), first)

    def test_where_tc_data_starts_unread_is_refused_untouched(self):
        first = self.digest()
        empty = self.dir / 'sys-block'
        empty.mkdir()
        with mock.patch.object(R.tcown, 'SYS_BLOCK', str(empty)):
            with self.assertRaises(R.Refused) as caught:
                R.make_room(self.disk, self.disk, 1, lambda t: None, sector=512, run=lambda c: None,
                            mounts=str(self.mounts), fsck=lambda: 'fine')
        self.assertIn('starts', str(caught.exception))
        self.assertEqual(self.digest(), first)

    def test_only_a_tc_data_windows_leaves_alone(self):
        """XBOOTLDR (P305), or basic data with hidden and no letter (P296); a basic data TC_DATA Windows mounts (Fast
        Startup could write it back), or any other type, is refused untouched (the agreed failure text)."""
        for args in (['-t', '2:0700', '-A', '2:clear:62', '-A', '2:clear:63'],
                     ['-t', '2:0700', '-A', '2:clear:62'], ['-t', '2:8300']):
            with self.subTest(args=args):
                subprocess.run([SGDISK, *args, self.disk], check=True, capture_output=True)
                first = self.digest()
                with self.assertRaises(R.Refused) as caught:
                    self.make()
                self.assertIn('Windows leaves alone', str(caught.exception))
                self.assertEqual(self.digest(), first)
        subprocess.run([SGDISK, '-t', '2:0700', '-A', '2:set:62', '-A', '2:set:63', self.disk], check=True,
                       capture_output=True)
        self.assertEqual(self.make()[0], 'made')
        self.assertTrue(R.windows_leaves_alone(R.XBOOTLDR, 0))
        self.assertFalse(R.windows_leaves_alone(R.BASIC_DATA, R.HIDDEN))
        self.assertFalse(R.windows_leaves_alone(R.LINUX_DATA, R.HIDDEN | R.NO_LETTER))

    def test_a_refusal_after_the_move_began_is_failed(self):
        real, seen = R.Fat32.walk, []

        def walk(fat):
            seen.append(1)
            if len(seen) == 3:      # make_room's, relocate's, then the check after the move
                raise R.Refused('a chain of clusters in TC_DATA is broken (at 9)')
            return real(fat)
        with mock.patch.object(R.Fat32, 'walk', walk):
            with self.assertRaises(R.Failed) as caught:
                self.make()
        self.assertIn('changed', str(caught.exception))
        self.assertIsNone(self.sg_info(4).get('Partition name'), 'no TC_DESKS')

    def stop_at(self, call):
        """make_room stopped (the PC switched off) at relocate's FAT write number call: 2, once the copies' own chain
        is written; 3, once the files point at the copies (the old clusters not freed yet)."""
        real, seen = R.Fat32._write_fat, []

        def write_fat(fat, clusters):
            seen.append(1)
            if len(seen) == call:
                raise OSError(errno.EIO, 'switched off')
            return real(fat, clusters)
        with mock.patch.object(R.Fat32, '_write_fat', write_fat):
            with self.assertRaises(R.Failed):
                self.make()
        size = (self.last + 1 - self.first) * 512
        self.assertEqual(fsck_state(self.disk, self.first * 512, size), 'lost')
        fd = os.open(self.disk, os.O_RDONLY)
        try:
            fat = R.Fat32(fd, self.first * 512)
            self.assertTrue(fat.lost())
            self.assertEqual(fat.hashes(fat.walk()[0]), short(self.want), 'every file reads the same meanwhile')
        finally:
            os.close(fd)

    def test_stopped_after_the_copies_chain_then_run_again(self):
        self.stop_at(2)
        calls = []
        result, logged = self.make(calls=calls)
        self.assertEqual(result, 'made', logged)
        self.assertTrue([line for line in logged if 'in use by no file freed' in line], logged)
        self.made_and_whole(calls)

    def test_stopped_after_the_files_were_pointed_at_the_copies_then_run_again(self):
        self.stop_at(3)
        calls = []
        result, logged = self.make(calls=calls)
        self.assertEqual(result, 'made', logged)
        self.assertTrue([line for line in logged if 'in use by no file freed' in line], logged)
        self.made_and_whole(calls)


class ThePlanAndTheChecks(unittest.TestCase):
    def test_the_lenovo_of_21_december(self):
        # TC_DATA 4083 MiB (facts, 21 December 2026): TC_DESKS 1 GiB on a MiB boundary inside it, TC_DATA the rest
        first = 300 * MIB // 512
        last = first + 4083 * MIB // 512 - 1
        data_last, desks_first, desks_last = R.plan(first, last, 512, 1024)
        self.assertEqual((data_last + 1 - first) * 512 // MIB, 4083 - 1024)
        self.assertEqual((desks_last + 1 - desks_first) * 512, 1024 * MIB)
        self.assertEqual(desks_last, last)
        self.assertEqual(R.plan(first, last + 7, 512, 1024)[2], last, 'a part-MiB end stays unused')
        self.assertEqual(tchost.DESKS_PART_MB, 1024)

    def test_what_the_disk_check_may_say(self):
        dirty = ('fsck.fat 4.2 (2021-01-31)\nThere are differences between boot sector and its backup.\n'
                 'This is mostly harmless. Differences: (offset:original/backup)\n  65:01/00\n'
                 '  Not automatically fixing this.\n0x41: Dirty bit is set. Fs was not properly unmounted and some '
                 'data may be corrupt.\n Automatically removing dirty bit.\nFree cluster summary wrong (1 vs. really '
                 '2)\n  Auto-correcting.\nLeaving filesystem unchanged.\n/dev/x: 5 files, 10/2000 clusters\n')
        self.assertTrue(R.fsck_fine(1, dirty))
        self.assertTrue(R.fsck_fine(0, 'anything'))
        for bad in ('/LIVE/A.BIN\n  File size is 10 bytes, cluster chain length is 0.\n',
                    '  66:01/00\n', 'Reclaimed 3 unused clusters (1536 bytes).\n'):
            self.assertFalse(R.fsck_fine(1, 'fsck.fat 4.2\n' + bad), bad)
        self.assertFalse(R.fsck_fine(2, ''))
        self.assertEqual(R.fsck_state(1, 'fsck.fat 4.2\nReclaimed 3 unused clusters (1536 bytes) in 2 chains.\n'
                                         'Leaving filesystem unchanged.\n/dev/x: 5 files, 10/2000 clusters\n'), 'lost')
        self.assertEqual(R.fsck_state(1, 'fsck.fat 4.2\nReclaimed 1 unused cluster (512 bytes).\n'
                                         '/LIVE/A.BIN\n  File size is 10 bytes, cluster chain length is 0.\n'), 'bad')
        self.assertEqual(R.fsck_state(2, 'Reclaimed 1 unused cluster (512 bytes).\n'), 'bad')
        self.assertEqual(R.fsck_state(0, 'anything'), 'fine')

    def test_the_margin_is_a_setting_with_its_range(self):
        self.assertEqual(tcsettings.DEFAULTS['host']['desk_room_margin_mb'], 512)
        self.assertEqual(tcsettings.LIMITS['host.desk_room_margin_mb'], (256, 2048))
        host = dict(tcsettings.DEFAULTS['host'])
        self.assertEqual(tcsettings.host_errors(host), [])
        for value in (255, 2049, '512', True):
            host['desk_room_margin_mb'] = value
            self.assertTrue(tcsettings.host_errors(host), value)


if __name__ == '__main__':
    unittest.main()
