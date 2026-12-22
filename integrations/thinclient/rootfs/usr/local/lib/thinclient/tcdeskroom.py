"""Desk room on a PC installed next to Windows before v1.13, made from the stick (owner, 21 December 2026: "no. add this
functionality to stick updates instead", then "A it is"; the screens agreed 22 December 2026, Table 7 and Decision 4:
"agree all eight screens and option a").

The desks' own disks need a partition of their own, TC_DESKS (tchost.DESKS_PART_MB, 1 GB). A PC that can run desks
makes it itself at its start, in the disk's largest free space (thinclient-host). A PC installed next to Windows before
v1.13 has no free space: Windows' C:, then the thin client's TC_DATA (4 GB, FAT32, both versions and the journal), then
Windows' recovery partition. The stick's "Update the installed thin client from this stick", and its line "Set up desks
on this PC" at the same version, make the room from TC_DATA, never from Windows:

  1. Looked at first, nothing changed (Refused): the partition table is whole and the same in both copies; TC_DATA is
     the partition it names (by its name and where it starts; a start that cannot be read is refused), held open by
     this program alone (O_EXCL, from the first look to the partition table's last write: nothing can mount it
     meanwhile), of the type our installer gives it (systemd-boot's XBOOTLDR, P305, or a basic data partition with
     P296's hidden and no-letter attributes: Windows never mounts either, so Fast Startup cannot write it back after
     the change), FAT32 (read from its own boot sector, not only its name) and passes a disk check (fsck.fat -n); there
     is no TC_DESKS yet and no 1 GB free; the files in use plus a margin (host.desk_room_margin_mb) fit in TC_DATA less
     1 GB. Every file's SHA-256 is taken.
  2. The file system is made smaller in place (relocate, shrink): the clusters in use beyond its new end are copied to
     free clusters before it, the copies are read back from the disk (the kernel's copy dropped first, so a disk that
     does not keep what it is given is caught), and only then are the files pointed at them; the old clusters are freed
     last. At every moment each file reads the same, from the old clusters or the new. A stop part-way leaves clusters
     in use by no file: after the copies' chain is written (2 below) the copies, after the files are pointed at them (3)
     the old clusters; such a lost chain may end in a cluster of a live file (a copy's next cluster is one that stays),
     so it is not a chain a file could own as it is. A disk check frees each of them one by one (fsck.fat frees every
     cluster no file owns and leaves the files' chains alone), and so does the next run here: when the disk check's
     only finding is such clusters and this program's own walk finds them too, they are freed (logged) before the step
     is taken again. Then every file's SHA-256 is compared, read again from the disk, and the disk check is run again,
     and only then is the file system's size lowered. Its ID, label and every file stay. (A stop between the two FATs'
     writes of one sector, or between the boot sector and its backup, leaves them different: the next run refuses,
     nothing changed, and a disk check repairs it.)
  3. The partition table (both copies, backup first): TC_DATA ends 1 GB earlier (its type, ID, name and attributes
     unchanged) and TC_DESKS (a Linux data partition, as thinclient-host makes it) takes the room. The kernel is told
     (partx) and TC_DESKS gets its ext4; when that last step does not work, thinclient-host makes the file system at the
     PC's next start (it does so for a TC_DESKS without one).

A failure in step 2 or 3, or any refusal after something was changed, is Failed (the files are kept, checked; the
room may not be made). Windows' partitions are
never read or written. TC_DATA's ID (tc_data= on the PC's start lines) and its partition ID do not change.

Written with AI assistance (Claude Code).
"""
import array
import errno
import hashlib
import os
import re
import stat
import struct
import subprocess
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tchost  # noqa: E402  (DESKS_PART_MB, DESKS_LABEL, desks_free)
import tcown  # noqa: E402  (the GPT's header and checksums)

MIB = 1024 * 1024
FAT32_MIN_CLUSTERS = 65525      # fewer is FAT16 by the specification
MASK = 0x0FFFFFFF               # a FAT32 entry's 28 bits; the top 4 are kept as they are
BAD = 0x0FFFFFF7
END = 0x0FFFFFF8                # from here up: the end of a chain
DATA_LABEL = 'TC_DATA'
LINUX_DATA = uuid.UUID('0fc63daf-8483-4772-8e79-3d69d8477de4')   # sgdisk's 8300, as tchost.desks_partition_command
XBOOTLDR = uuid.UUID('bc13c2ff-59e6-4262-a352-b275fd6f7172')     # sgdisk's ea00: TC_DATA since P305 (installer)
BASIC_DATA = uuid.UUID('ebd0a0a2-b9e5-4433-87c0-68b6b72699c7')   # sgdisk's 0700: TC_DATA before P305
HIDDEN = 1 << 62                # GPT basic data attributes: the mount manager never mounts it (P296)
NO_LETTER = 1 << 63             # no drive letter (P296)
BLKFLSBUF = 0x1261              # linux/fs.h: write out and drop a block device's cached pages
DOT = (b'.          ', b'..         ')


class Refused(Exception):
    """Looked at and refused: nothing was changed."""


class Failed(Exception):
    """Stopped after a change had begun: the files are kept (checked), the room may not be made."""


def _u16(blob, at):
    return struct.unpack_from('<H', blob, at)[0]


def _u32(blob, at):
    return struct.unpack_from('<I', blob, at)[0]


def _pread(fd, size, at):
    out = b''
    while len(out) < size:
        part = os.pread(fd, size - len(out), at + len(out))
        if not part:
            raise Refused('the partition ended before its file system did')
        out += part
    return out


def _pwrite(fd, blob, at):
    done = 0
    while done < len(blob):
        done += os.pwrite(fd, blob[done:], at + done)


class Fat32:
    """A FAT32 file system on fd, starting offset bytes into it: read whole, changed only through the steps below."""

    def __init__(self, fd, offset=0):
        self.fd, self.offset = fd, offset
        boot = _pread(fd, 512, offset)
        if boot[510:512] != b'\x55\xaa' or boot[82:90] != b'FAT32   ':
            raise Refused('TC_DATA is not FAT32')
        self.bps, self.spc, self.reserved, self.nfats = _u16(boot, 11), boot[13], _u16(boot, 14), boot[16]
        root_entries, total16, fat16 = _u16(boot, 17), _u16(boot, 19), _u16(boot, 22)
        self.total, self.fat_sectors, self.root = _u32(boot, 32), _u32(boot, 36), _u32(boot, 44)
        self.fsinfo, self.backup = _u16(boot, 48), _u16(boot, 50)
        if root_entries or total16 or fat16 or not self.fat_sectors or self.bps not in (512, 1024, 2048, 4096) or \
                self.spc not in (1, 2, 4, 8, 16, 32, 64, 128) or self.nfats not in (1, 2) or not self.reserved:
            raise Refused('TC_DATA\'s boot sector is not a FAT32 one this program changes')
        if self.backup >= self.reserved and self.backup not in (0, 0xFFFF):
            raise Refused('TC_DATA\'s backup boot sector is not in its reserved sectors')
        if self.backup == 0xFFFF:
            self.backup = 0     # "no backup" (the specification's other spelling of 0)
        self.data_start = self.reserved + self.nfats * self.fat_sectors
        self.clusters = (self.total - self.data_start) // self.spc
        self.cluster_bytes = self.bps * self.spc
        if self.clusters < FAT32_MIN_CLUSTERS or self.fat_sectors * self.bps // 4 < self.clusters + 2:
            raise Refused('TC_DATA\'s file system sizes do not add up')
        if not 2 <= self.root < self.clusters + 2:
            raise Refused('TC_DATA\'s first folder is not in it')
        raw = _pread(fd, (self.clusters + 2) * 4, offset + self.reserved * self.bps)
        self.fat = array.array('I')
        if self.fat.itemsize != 4:
            self.fat = array.array('L')
        self.fat.frombytes(raw)
        if sys.byteorder != 'little':
            self.fat.byteswap()
        for copy in range(1, self.nfats):
            other = _pread(fd, len(raw), offset + (self.reserved + copy * self.fat_sectors) * self.bps)
            if other != raw:
                raise Refused('TC_DATA\'s two FATs differ (a disk check is needed first)')

    # ---------- reading ----------

    def at(self, cluster):
        return self.offset + (self.data_start + (cluster - 2) * self.spc) * self.bps

    def read_cluster(self, cluster):
        return _pread(self.fd, self.cluster_bytes, self.at(cluster))

    def entry(self, cluster):
        return self.fat[cluster] & MASK

    def chain(self, start):
        out, seen, cluster = [], set(), start
        while True:
            if not 2 <= cluster < self.clusters + 2 or cluster in seen:
                raise Refused(f'a chain of clusters in TC_DATA is broken (at {cluster})')
            seen.add(cluster)
            out.append(cluster)
            following = self.entry(cluster)
            if following >= END:
                return out
            if following in (0, BAD):
                raise Refused(f'a chain of clusters in TC_DATA is broken (after {cluster})')
            cluster = following

    def walk(self):
        """(files {path: (first cluster, size)}, refs [[cluster, offset, first]] of every folder entry naming a cluster
        (".", ".." too), clusters reachable from the first folder)."""
        files, refs, reached, folders, seen = {}, [], set(), [('', self.root)], set()
        while folders:
            path, start = folders.pop()
            if start in seen:
                raise Refused('a folder of TC_DATA is listed twice')
            seen.add(start)
            chain = self.chain(start)
            reached.update(chain)
            ended = False
            for cluster in chain:
                blob = self.read_cluster(cluster)
                for off in range(0, len(blob), 32):
                    head = blob[off]
                    if head == 0:
                        ended = True
                        break
                    attr = blob[off + 11]
                    if head == 0xE5 or attr & 0x0F == 0x0F or attr & 0x08:
                        continue
                    first = (_u16(blob, off + 20) << 16) | _u16(blob, off + 26)
                    if first:
                        refs.append([cluster, off, first])
                    name = bytes(blob[off:off + 11])
                    if name in DOT:
                        continue
                    base, ext = name[:8].decode('latin-1').rstrip(), name[8:].decode('latin-1').rstrip()
                    child = path + '/' + base + ('.' + ext if ext else '')
                    if attr & 0x10:
                        if not first:
                            raise Refused(f'the folder {child} of TC_DATA has no cluster')
                        folders.append((child, first))
                    else:
                        size = _u32(blob, off + 28)
                        files[child] = (first, size)
                        if first:
                            chain_of = self.chain(first)
                            if len(chain_of) * self.cluster_bytes < size:
                                raise Refused(f'{child} on TC_DATA is shorter than its size')
                            reached.update(chain_of)
                if ended:
                    break
        return files, refs, reached

    def hashes(self, files):
        out = {}
        for path, (first, size) in sorted(files.items()):
            digest = hashlib.sha256()
            left = size
            for cluster in (self.chain(first) if first else []):
                if left <= 0:
                    break
                blob = self.read_cluster(cluster)
                digest.update(blob[:left])
                left -= len(blob)
            out[path] = digest.hexdigest()
        return out

    def in_use(self):
        return sum(1 for c in range(2, self.clusters + 2) if self.entry(c))

    # ---------- changing ----------

    def _write_fat(self, clusters):
        """The FAT sectors that hold these entries, written into every copy."""
        per = self.bps // 4
        for sector in sorted({c // per for c in clusters}):
            first = sector * per
            part = self.fat[first:min(first + per, len(self.fat))]
            if sys.byteorder != 'little':
                part = array.array(part.typecode, part)
                part.byteswap()
            blob = part.tobytes()
            if len(blob) < self.bps:   # the last sector: the bytes beyond the FAT's entries in use stay as they are
                at = self.offset + (self.reserved + sector) * self.bps
                blob += _pread(self.fd, self.bps - len(blob), at + len(blob))
            for copy in range(self.nfats):
                _pwrite(self.fd, blob, self.offset + (self.reserved + copy * self.fat_sectors + sector) * self.bps)

    def _set(self, cluster, value):
        self.fat[cluster] = (self.fat[cluster] & ~MASK & 0xFFFFFFFF) | value

    def _boot_field(self, at, value):
        """A field of the boot sector and of its backup (which is checked to lie in the reserved sectors, never in a
        FAT or the data)."""
        if self.backup >= self.reserved:
            raise Refused('TC_DATA\'s backup boot sector is not in its reserved sectors')
        for sector in (0, self.backup) if self.backup else (0,):
            _pwrite(self.fd, struct.pack('<I', value), self.offset + sector * self.bps + at)

    def _fsinfo_unknown(self):
        """FSInfo's free count and next free cluster: "not known" (both drivers count again at their next mount)."""
        for sector in (self.fsinfo, self.backup + self.fsinfo if self.backup else 0):
            if not sector or sector >= self.reserved:
                continue
            at = self.offset + sector * self.bps
            blob = _pread(self.fd, 512, at)
            if _u32(blob, 0) == 0x41615252 and _u32(blob, 484) == 0x61417272:
                _pwrite(self.fd, b'\xff' * 8, at + 488)

    def sync(self):
        os.fsync(self.fd)

    def drop_cache(self):
        """Everything written goes to the disk, and the kernel's copy of the device is dropped, so the next read comes
        from the disk itself (a failing or fake-capacity disk then shows). A block device: BLKFLSBUF; a file (the
        tests' images): posix_fadvise DONTNEED once it is written out."""
        os.fsync(self.fd)
        if stat.S_ISBLK(os.fstat(self.fd).st_mode):
            import fcntl        # Linux only; the module is read on Windows by the tests too
            fcntl.ioctl(self.fd, BLKFLSBUF, 0)
        elif hasattr(os, 'posix_fadvise'):
            os.posix_fadvise(self.fd, 0, 0, os.POSIX_FADV_DONTNEED)

    def lost(self):
        """The clusters in use by no file or folder (not free, not marked damaged, not reached from the first folder):
        what a stop part-way leaves (see the module's text)."""
        _, _, reached = self.walk()
        return [c for c in range(2, self.clusters + 2) if self.entry(c) not in (0, BAD) and c not in reached]

    def free(self, clusters):
        """These clusters free, in every FAT copy (lost(): nothing reads them)."""
        for cluster in clusters:
            self._set(cluster, 0)
        self._write_fat(clusters)
        self._fsinfo_unknown()
        self.drop_cache()

    def relocate(self, keep_clusters):
        """Every cluster in use from keep_clusters + 2 on, moved before it. Returns how many were moved."""
        limit = keep_clusters + 2
        files, refs, reached = self.walk()
        high = [c for c in range(limit, self.clusters + 2) if self.entry(c)]
        if not high:
            return 0
        if any(self.entry(c) == BAD for c in high):
            raise Refused('TC_DATA has a damaged cluster beyond its new end')
        if any(c not in reached for c in high):
            raise Refused('TC_DATA has clusters in use by no file beyond its new end (a disk check is needed first)')
        free = [c for c in range(2, limit) if not self.entry(c)]
        if len(free) < len(high):
            raise Refused('TC_DATA has no room before its new end for what is beyond it')
        new = dict(zip(high, free))
        located = {}
        for ref in refs:
            located.setdefault(ref[0], []).append(ref)

        def remap(value):
            return new.get(value, value)

        def patched(cluster):
            blob = bytearray(self.read_cluster(cluster))
            for _, off, first in located.get(cluster, ()):
                if first in new:
                    struct.pack_into('<H', blob, off + 20, new[first] >> 16)
                    struct.pack_into('<H', blob, off + 26, new[first] & 0xFFFF)
            return bytes(blob)

        try:
            self._move(new, high, limit, refs, patched, remap)
        except Refused as exc:      # after the first write nothing is "unchanged" any more
            raise Failed(f'moving clusters stopped: {exc}') from exc
        return len(high)

    def _move(self, new, high, limit, refs, patched, remap):
        # 1. the copies, with the folder entries in them pointing at the copies; read back from the disk
        for old, copy in new.items():
            _pwrite(self.fd, patched(old), self.at(copy))
        self.drop_cache()
        for old, copy in new.items():
            if self.read_cluster(copy) != patched(old):
                raise Failed('a copied cluster of TC_DATA did not read back as written')
        # 2. the copies' own chain (no file points at them yet), every FAT copy
        for old, copy in new.items():
            self._set(copy, remap(self.entry(old)))
        self._write_fat(new.values())
        self.sync()
        # 3. the files pointed at the copies: chains that run on from a cluster before the end, folder entries in a
        # cluster that stays, the first folder (the boot sector and its backup)
        copies = set(new.values())
        switched = [c for c in range(2, limit) if c not in copies and self.entry(c) in new]
        for cluster in switched:
            self._set(cluster, new[self.entry(cluster)])
        self._write_fat(switched)
        for cluster in {r[0] for r in refs if r[0] not in new and r[2] in new}:
            _pwrite(self.fd, patched(cluster), self.at(cluster))
        if self.root in new:
            self._boot_field(44, new[self.root])
            self.root = new[self.root]
        self.sync()
        # 4. the old clusters freed
        for old in high:
            self._set(old, 0)
        self._write_fat(high)
        self._fsinfo_unknown()
        self.sync()

    def shrink(self, total_sectors):
        """The file system's size lowered to total_sectors (nothing in use beyond it: relocate first)."""
        keep = (total_sectors - self.data_start) // self.spc
        if keep < FAT32_MIN_CLUSTERS:
            raise Refused('TC_DATA would be too small to stay FAT32')
        if any(self.entry(c) for c in range(keep + 2, self.clusters + 2)):
            raise Failed('TC_DATA still has clusters in use beyond its new end')
        self._boot_field(32, total_sectors)
        self._fsinfo_unknown()
        self.sync()
        self.total, self.clusters = total_sectors, keep


# ---------- the partition table ----------

def read_table(path, sector):
    """(primary header, its blob, backup header, its blob, the entries) of a whole GPT whose two copies agree."""
    with open(path, 'rb') as disk:
        disk.seek(sector)
        primary_blob = disk.read(sector)
        primary = tcown._header(primary_blob)
        if not primary:
            raise Refused('the PC\'s disk has no whole partition table')
        disk.seek(primary['backup'] * sector)
        backup_blob = disk.read(sector)
        backup = tcown._header(backup_blob)
        if not backup or backup['current'] != primary['backup'] or backup['count'] != primary['count'] or \
                backup['entry_size'] != primary['entry_size']:
            raise Refused('the backup partition table is not whole')
        length = primary['count'] * primary['entry_size']
        disk.seek(primary['entries'] * sector)
        table = disk.read(length)
        disk.seek(backup['entries'] * sector)
        if tcown._crc(table) != primary['entries_crc'] or disk.read(length) != table:
            raise Refused('the two partition tables differ')
    return primary, primary_blob, backup, backup_blob, table


def entries(table, size):
    """[(index, name, first, last)] of the entries in use."""
    out = []
    for i in range(len(table) // size):
        entry = table[i * size:(i + 1) * size]
        if entry[:16] != b'\0' * 16:
            first, last = struct.unpack_from('<QQ', entry, 32)
            out.append((i, entry[56:128].decode('utf-16-le', 'replace').split('\0')[0], first, last))
    return out


def write_table(path, sector, index, data_last, desks_first, desks_last, make=uuid.uuid4):
    """TC_DATA (entry index) ends at data_last; TC_DESKS from desks_first to desks_last in the first free entry. Both
    copies, the backup first, each with its checksums; nothing else in the table changes."""
    primary, primary_blob, backup, backup_blob, table = read_table(path, sector)
    size = primary['entry_size']
    new = bytearray(table)
    at = index * size
    first, last = struct.unpack_from('<QQ', new, at + 32)
    if not first < data_last < desks_first <= desks_last <= last:
        raise Refused('the new places do not fall inside TC_DATA')
    free = next((i for i in range(primary['count']) if new[i * size:i * size + 16] == b'\0' * 16), None)
    if free is None:
        raise Refused('the partition table has no free entry for TC_DESKS')
    struct.pack_into('<Q', new, at + 40, data_last)
    put = free * size
    new[put:put + size] = b'\0' * size
    new[put:put + 16] = LINUX_DATA.bytes_le
    new[put + 16:put + 32] = make().bytes_le
    struct.pack_into('<QQQ', new, put + 32, desks_first, desks_last, 0)
    name = tchost.DESKS_LABEL.encode('utf-16-le')
    new[put + 56:put + 56 + len(name)] = name
    new = bytes(new)
    crc = tcown._crc(new)
    with open(path, 'r+b', buffering=0) as disk:
        for header, blob in ((backup, backup_blob), (primary, primary_blob)):
            disk.seek(header['entries'] * sector)
            disk.write(new)
            disk.seek(header['current'] * sector)
            disk.write(tcown._new_header(blob, header['size'], blob[56:72], crc))
            os.fsync(disk.fileno())
    return free


# ---------- the whole step ----------

def plan(first, last, sector, desks_mb=None):
    """(TC_DATA's new last sector, TC_DESKS's first and last sector): TC_DESKS is desks_mb, whole MiB, at the end of
    what TC_DATA held."""
    desks_mb = desks_mb or tchost.DESKS_PART_MB
    end = (last + 1) * sector
    start = (end - desks_mb * MIB) // MIB * MIB
    desks_first = start // sector
    return desks_first - 1, desks_first, desks_first + desks_mb * MIB // sector - 1


def _run(command):
    return subprocess.run(command, capture_output=True, text=True, check=False)


# What fsck.fat -n may report on a TC_DATA that is whole: its version, a PC switched off while TC_DATA was in use (the
# dirty bit, byte 65 of the boot sector, which then differs from its backup), the free-cluster count (not kept by every
# driver, and "not known" after the steps here) and its summary.
FSCK_FINE = re.compile(r'^(fsck\.fat \d.*|.*Dirty bit is set\..*|\s*Automatically removing dirty bit\.?|'
                       r'There are differences between boot sector and its backup\.?|'
                       r'This is mostly harmless\.( Differences: \(offset:original/backup\))?|'
                       r'\s*Differences: \(offset:original/backup\)|\s*65:[0-9a-fA-F]{2}/[0-9a-fA-F]{2}\s*|'
                       r'\s*Not automatically fixing this\.?|'
                       r'Free cluster summary (wrong|uninitialized).*|\s*Auto-correcting\.?|'
                       r'Leaving filesystem unchanged\.?|.*\d+ files?, \d+/\d+ clusters|\s*)$')
# What it says about clusters in use by no file (a stop part-way here leaves them; see the module's text).
FSCK_LOST = re.compile(r'^Reclaimed \d+ unused clusters? \(\d+ bytes\)( in \d+ chains?)?\.?$')


def fsck_fine(code, text):
    """True when fsck.fat -n found TC_DATA whole: no finding, or only those in FSCK_FINE."""
    return fsck_state(code, text) == 'fine'


def fsck_state(code, text):
    """'fine' (fsck_fine), 'lost' (its only other finding is clusters in use by no file) or 'bad'."""
    if code == 0:
        return 'fine'
    if code != 1:
        return 'bad'
    lines = [line for line in text.splitlines() if not FSCK_FINE.match(line)]
    if not lines:
        return 'fine'
    return 'lost' if all(FSCK_LOST.match(line.strip()) for line in lines) else 'bad'


def _fsck(device, run=_run):
    done = run(['fsck.fat', '-n', device])
    if done is None:
        return 'bad'
    return fsck_state(done.returncode, (done.stdout or '') + '\n' + (done.stderr or ''))


def needed(disk, sector=None):
    """True when the disk has no TC_DESKS and no 1 GB free (the PC then cannot make the room itself)."""
    sector = sector or tcown.sector_size(disk)
    primary, _, _, _, table = read_table(disk, sector)
    names = [name for _, name, _, _ in entries(table, primary['entry_size'])]
    if tchost.DESKS_LABEL in names:
        return False
    free, _ = tchost.desks_free(disk, sector)
    return free is not None and free < tchost.DESKS_PART_MB * MIB


def type_and_attributes(table, size, index):
    """(type, attributes) of the partition table's entry index."""
    entry = table[index * size:(index + 1) * size]
    return uuid.UUID(bytes_le=bytes(entry[:16])), struct.unpack_from('<Q', entry, 48)[0]


def windows_leaves_alone(kind, attributes):
    """True for a TC_DATA of the type our installer gives it: systemd-boot's XBOOTLDR (P305), or a basic data partition
    with P296's hidden and no-letter attributes (made before P305). Windows mounts neither, so neither is in a Fast
    Startup (hibernated) Windows' memory to be written back over the smaller file system at its next start."""
    if kind == XBOOTLDR:
        return True
    return kind == BASIC_DATA and bool(attributes & HIDDEN) and bool(attributes & NO_LETTER)


def make_room(disk, part, margin_mb, log, part_offset=0, sector=None, run=_run, fsck=None, mounts=None):
    """Make TC_DESKS from TC_DATA's last 1 GB (see the module's text). disk: the PC's disk; part: TC_DATA's partition
    device (part_offset: where TC_DATA starts in it, for a disk image). fsck: returns fsck_state's answer for TC_DATA.
    Returns 'made', or 'not needed' (a TC_DESKS or 1 GB free already); raises Refused (nothing changed) or Failed."""
    sector = sector or tcown.sector_size(disk)
    fsck = fsck or (lambda: _fsck(part, run))
    if os.path.realpath(part) in _mounted_devices(mounts):
        raise Refused('TC_DATA is in use (mounted)')
    try:
        # O_EXCL on a block device: refused while it is mounted or held by another program, and nothing can mount it
        # while this program holds it (a file, as in the tests, ignores it).
        fd = os.open(part, os.O_RDWR | os.O_EXCL | getattr(os, 'O_BINARY', 0))
    except OSError as exc:
        if exc.errno == errno.EBUSY:
            raise Refused('TC_DATA is in use (held by another program)') from exc
        raise
    changed = []
    try:
        result, desks_first = _make_room(fd, disk, part, margin_mb, log, part_offset, sector, fsck, changed)
    except Refused as exc:
        if changed:
            raise Failed(f'stopped after TC_DATA was changed ({changed[0]}): {exc}') from exc
        raise
    finally:
        os.close(fd)
    if result != 'made':
        return result
    for command in (['partx', '--update', disk], ['partx', '--add', disk], ['udevadm', 'settle', '--timeout=10']):
        run(command)
    desks = _find_desks(disk, desks_first * sector // 512)
    if desks:
        done = run(['mke2fs', '-q', '-F', '-t', 'ext4', '-L', tchost.DESKS_LABEL, desks])
        if done is None or done.returncode != 0:
            log(f'{tchost.DESKS_LABEL}: no file system yet (the PC makes it at its next start)')
    else:
        log(f'{tchost.DESKS_LABEL}: not shown by the kernel yet (the PC makes its file system at its next start)')
    return 'made'


def _make_room(fd, disk, part, margin_mb, log, part_offset, sector, fsck, changed):
    """make_room's steps with TC_DATA held open (fd): (result, TC_DESKS's first sector). changed: what was changed so
    far (empty: nothing)."""
    primary, _, _, _, table = read_table(disk, sector)
    found = entries(table, primary['entry_size'])
    if any(name == tchost.DESKS_LABEL for _, name, _, _ in found):
        return 'not needed', None
    free, _ = tchost.desks_free(disk, sector)
    if free is not None and free >= tchost.DESKS_PART_MB * MIB:
        return 'not needed', None
    start = part_offset or _start_bytes(part)
    if start is None:
        raise Refused('where TC_DATA starts on the disk could not be read')
    data = [e for e in found if e[1] == DATA_LABEL and e[2] * sector == start]
    if len(data) != 1:
        raise Refused(f'{len(data)} partitions named TC_DATA start where TC_DATA starts')
    index, _, first, last = data[0]
    kind, attributes = type_and_attributes(table, primary['entry_size'], index)
    if not windows_leaves_alone(kind, attributes):
        raise Refused(f'TC_DATA is of type {kind} with attributes {attributes:#018x}, not one Windows leaves alone '
                      f'(XBOOTLDR, or basic data hidden with no letter)')
    data_last, desks_first, desks_last = plan(first, last, sector)
    if data_last <= first:
        raise Refused('TC_DATA is too small to give 1 GB')
    new_bytes = (data_last + 1 - first) * sector
    state = fsck()
    if state == 'lost':
        fat = Fat32(fd, part_offset)
        lost = fat.lost()
        if not lost:
            raise Refused('TC_DATA did not pass the disk check before anything was changed')
        changed.append('clusters in use by no file freed')
        fat.free(lost)
        log(f'TC_DATA: {len(lost)} clusters in use by no file freed (left by a stop part-way, or never checked)')
        state = fsck()
        if state != 'fine':
            raise Failed('TC_DATA did not pass the disk check after the clusters in use by no file were freed')
    elif state != 'fine':
        raise Refused('TC_DATA did not pass the disk check before anything was changed')
    fat = Fat32(fd, part_offset)
    total = min(fat.total, new_bytes // fat.bps)
    keep = (total - fat.data_start) // fat.spc
    if keep < FAT32_MIN_CLUSTERS:
        raise Refused('TC_DATA would be too small to stay FAT32')
    used = fat.in_use() * fat.cluster_bytes
    room = keep * fat.cluster_bytes
    if used + margin_mb * MIB > room:
        raise Refused(f'TC_DATA holds {used // MIB} MiB: with the margin of {margin_mb} MiB it does not fit in '
                      f'{room // MIB} MiB')
    files, _, _ = fat.walk()
    before = fat.hashes(files)
    log(f'TC_DATA: {fat.total * fat.bps // MIB} MiB, {used // MIB} MiB in use, {len(files)} files; '
        f'making it {total * fat.bps // MIB} MiB')
    if fat.total > total:
        try:
            moved = fat.relocate(keep)
        except OSError as exc:
            raise Failed(f'moving clusters stopped: {exc}') from exc
        if moved:
            changed.append('clusters moved')
        log(f'TC_DATA: {moved} clusters moved before its new end')
        try:
            fat.drop_cache()
            fat = Fat32(fd, part_offset)          # read again from the disk: its FAT, folders and files
            files, _, _ = fat.walk()
            if fat.hashes(files) != before:
                raise Failed('a file of TC_DATA did not read the same after the move')
        except OSError as exc:
            raise Failed(f'TC_DATA could not be read back after the move: {exc}') from exc
        if fsck() != 'fine':
            raise Failed('TC_DATA did not pass the disk check after the move')
        try:
            fat.shrink(total)
            changed.append('its size lowered')
            fat.drop_cache()
        except OSError as exc:
            raise Failed(f'TC_DATA\'s size was not lowered: {exc}') from exc
        if fsck() != 'fine':
            raise Failed('TC_DATA did not pass the disk check after its size was lowered')
    try:
        slot = write_table(disk, sector, index, data_last, desks_first, desks_last)
    except (OSError, Refused) as exc:
        raise Failed(f'the partition table was not written: {exc}') from exc
    log(f'partition table: TC_DATA ends at sector {data_last}; {tchost.DESKS_LABEL} is entry {slot + 1}, sectors '
        f'{desks_first} to {desks_last}')
    return 'made', desks_first


def _start_bytes(part, sys_block=None):
    """Where the partition device starts on its disk (bytes), from the kernel's list; None when not told."""
    name = os.path.basename(os.path.realpath(part))
    try:
        with open(os.path.join(sys_block or tcown.SYS_BLOCK, name, 'start'), encoding='ascii') as handle:
            return int(handle.read().strip()) * 512
    except (OSError, ValueError):
        return None


def _mounted_devices(mounts=None):
    out = []
    try:
        with open(mounts or tcown.MOUNTS, encoding='utf-8', errors='replace') as handle:
            for line in handle:
                fields = line.split()
                if fields and fields[0].startswith('/'):   # a device (or a file mounted through a loop)
                    out.append(os.path.realpath(fields[0]))
    except OSError:
        pass
    return out


def _find_desks(disk, start_512, sys_block=None):
    """TC_DESKS's device: by its name in the kernel's list, else the partition that starts where it starts."""
    sys_block = sys_block or tcown.SYS_BLOCK
    name = os.path.basename(disk)
    found = tcown.partitions(name, sys_block).get(tchost.DESKS_LABEL, '')
    if found:
        return found
    base = os.path.realpath(os.path.join(sys_block, name))
    try:
        children = sorted(os.listdir(base))
    except OSError:
        return ''
    for child in children:
        if child.startswith(name) and child != name:
            try:
                with open(os.path.join(base, child, 'start'), encoding='ascii') as handle:
                    if handle.read().strip() == str(start_512):
                        return os.path.join(tcown.DEV, child)
            except OSError:
                continue
    return ''
