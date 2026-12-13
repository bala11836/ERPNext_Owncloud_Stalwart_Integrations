#!/usr/bin/env python3
"""The stick image, compressed (P239; owner, 13 December 2026: "stop the download and do it now / should've done it
long ago").

stick.img is a raw 6.7 GB disk image, but only about 1.5 GB of it is data: the rest is zeros (the empty second slot and
the partitions' free space). The full layout stays on purpose, because a stick never repartitions itself (#347). So the
release ships stick.img.xz, about 1.5 GB, and two checksums: one for the download (stick.img.xz.sha256) and one for
the image it unpacks to (stick.img.sha256, the same file as before). Rufus and balenaEtcher write the .xz directly.

  stick_xz.py compress DIR                 DIR/stick.img -> DIR/stick.img.xz and stick.img.xz.sha256; stick.img.sha256
                                           is checked (written when missing); the .xz is unpacked again and checked
                                           against it before it is put in place
  stick_xz.py verify FILE.xz [--sums DIR]  the .xz against stick.img.xz.sha256 and, unpacked, against stick.img.sha256
  stick_xz.py write FILE.xz TARGET [--sums DIR] [--yes]
                                           unpack onto TARGET as it streams (a whole USB disk such as /dev/sdb, or a
                                           file: a virtual stick), then read it back and check it against
                                           stick.img.sha256. A disk that is not removable (USB), is read-only, mounted
                                           or too small is refused; without --yes the disk's path must be typed.

--sums DIR: where stick.img.sha256 and stick.img.xz.sha256 are (default: beside the .xz). xz runs multi-threaded with
64 MiB blocks and at most a quarter of the memory (it uses fewer threads on a small host), so a build host is not
pushed into swap. Unpacking uses xz (one thread) when it is installed, else Python's lzma. Prints sizes and times, never a secret.
"""
import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time

CHUNK = 1 << 20
BINARY = getattr(os, 'O_BINARY', 0)   # Windows: no newline translation
XZ_OPTIONS = ['-6', '--threads=0', '--block-size=64MiB', '--memlimit-compress=25%', '--check=crc64']
RAW, XZ = 'stick.img', 'stick.img.xz'
SUM_LINE = re.compile(r'^([0-9a-f]{64}) [ *](\S+)\s*$')


class Refused(Exception):
    pass


def which(name):
    """The program's path, or None. Not shutil: the stick builder's python3-minimal has no shutil."""
    for folder in os.environ.get('PATH', os.defpath).split(os.pathsep):
        for path in (os.path.join(folder, name), os.path.join(folder, name + '.exe')):
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def log(msg):
    print(msg, flush=True)


def read_sum(path, name):
    """The sha256 in a one-line sum file (`<sha256>  <name>`), checked to name `name`."""
    try:
        with open(path, encoding='ascii') as f:
            line = f.read().strip()
    except OSError as exc:
        raise Refused(f'{path}: {exc.strerror}') from None
    m = SUM_LINE.match(line)
    if not m or os.path.basename(m.group(2)) != name:
        raise Refused(f'{path}: not a sha256 line for {name}')
    return m.group(1)


def write_sum(path, digest, name):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='ascii', newline='\n') as f:
        f.write(f'{digest}  {name}\n')
    os.replace(tmp, path)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(CHUNK), b''):
            h.update(c)
    return h.hexdigest()


def unpacked(path):
    """The .xz's unpacked bytes, in chunks."""
    if which('xz'):
        proc = subprocess.Popen(['xz', '--decompress', '--stdout', '--threads=1', path], stdout=subprocess.PIPE)
        try:
            for c in iter(lambda: proc.stdout.read(CHUNK), b''):
                yield c
        finally:
            proc.stdout.close()
            if proc.wait() != 0:
                raise Refused(f'{path}: xz could not unpack it (damaged or cut short)')
        return
    import lzma
    d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    try:
        with open(path, 'rb') as f:
            for c in iter(lambda: f.read(CHUNK), b''):
                out = d.decompress(c, max_length=4 * CHUNK)
                while out:
                    yield out
                    out = b'' if d.needs_input or d.eof else d.decompress(b'', max_length=4 * CHUNK)
    except lzma.LZMAError as exc:
        raise Refused(f'{path}: damaged ({exc})') from None
    if not d.eof:
        raise Refused(f'{path}: cut short (the download did not finish)')


def unpacked_sha256(path):
    h, n = hashlib.sha256(), 0
    for c in unpacked(path):
        h.update(c)
        n += len(c)
    return h.hexdigest(), n


def gb(n):
    return f'{n / 1e9:.2f} GB'


# ---------- compress (the release build) ----------

def compress(folder):
    raw = os.path.join(folder, RAW)
    if not os.path.isfile(raw):
        raise Refused(f'no {raw}')
    if not which('xz'):
        raise Refused('xz is missing (apt install xz-utils)')
    raw_sum, xz_path, xz_sum = raw + '.sha256', os.path.join(folder, XZ), os.path.join(folder, XZ + '.sha256')
    part = xz_path + '.part'
    t0 = time.monotonic()
    h, n = hashlib.sha256(), 0
    with open(part, 'wb') as out:
        proc = subprocess.Popen(['xz', '--compress', '--stdout', *XZ_OPTIONS], stdin=subprocess.PIPE, stdout=out)
        try:
            with open(raw, 'rb') as f:
                for c in iter(lambda: f.read(CHUNK), b''):
                    h.update(c)
                    n += len(c)
                    proc.stdin.write(c)
        finally:
            proc.stdin.close()
            rc = proc.wait()
    if rc != 0:
        os.unlink(part)
        raise Refused(f'xz failed ({rc})')
    raw_digest, t1 = h.hexdigest(), time.monotonic()
    if os.path.exists(raw_sum):
        if read_sum(raw_sum, RAW) != raw_digest:
            os.unlink(part)
            raise Refused(f'{RAW} does not match {RAW}.sha256: build it again')
    else:
        write_sum(raw_sum, raw_digest, RAW)
    got, size = unpacked_sha256(part)
    if (got, size) != (raw_digest, n):
        os.unlink(part)
        raise Refused(f'{XZ} does not unpack to {RAW}: not kept')
    xz_digest, t2 = sha256_file(part), time.monotonic()
    os.replace(part, xz_path)
    write_sum(xz_sum, xz_digest, XZ)
    packed = os.path.getsize(xz_path)
    log(f'{XZ}: {gb(packed)} from {gb(n)} ({100 * packed / n:.0f} percent), compressed in {t1 - t0:.0f} s, '
        f'unpacked and checked in {t2 - t1:.0f} s')
    log(f'  {RAW}     {raw_digest}')
    log(f'  {XZ}  {xz_digest}')
    return {'raw_sha256': raw_digest, 'raw_bytes': n, 'xz_sha256': xz_digest, 'xz_bytes': packed,
            'compress_seconds': round(t1 - t0), 'check_seconds': round(t2 - t1)}


# ---------- verify (a download) ----------

def sums_for(xz_path, sums):
    folder = sums or os.path.dirname(os.path.abspath(xz_path))
    raw_digest = read_sum(os.path.join(folder, RAW + '.sha256'), RAW)
    xz_sum = os.path.join(folder, XZ + '.sha256')
    return raw_digest, (read_sum(xz_sum, XZ) if os.path.exists(xz_sum) else None)


def check_download(xz_path, xz_digest):
    if xz_digest is None:
        log(f'(no {XZ}.sha256: the download is checked only by what it unpacks to)')
        return
    if sha256_file(xz_path) != xz_digest:
        raise Refused(f'{xz_path} does not match {XZ}.sha256: download it again (delete it first)')
    log(f'{XZ}: matches {XZ}.sha256')


def verify(xz_path, sums=None):
    raw_digest, xz_digest = sums_for(xz_path, sums)
    check_download(xz_path, xz_digest)
    t0 = time.monotonic()
    got, n = unpacked_sha256(xz_path)
    if got != raw_digest:
        raise Refused(f'{xz_path} unpacks to an image that does not match {RAW}.sha256')
    log(f'unpacked: {gb(n)}, matches {RAW}.sha256 ({time.monotonic() - t0:.0f} s)')
    return n


# ---------- write (a stick, or a virtual stick) ----------

def lsblk(path):
    out = subprocess.run(['lsblk', '-J', '-b', '-p', '-o', 'PATH,TYPE,SIZE,MODEL,TRAN,RM,RO,MOUNTPOINTS', path],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)['blockdevices'][0]


def mounted(dev):
    return [m for m in dev.get('mountpoints') or [] if m] + [m for c in dev.get('children') or [] for m in mounted(c)]


def disk_refusal(dev, need):
    """'' when the disk may be written; else why not."""
    flag = lambda k: dev.get(k) in (True, 1, '1')  # noqa: E731
    if dev.get('type') != 'disk':
        return 'not a whole disk (give /dev/sdX, not a partition)'
    if not (flag('rm') or (dev.get('tran') or '') == 'usb'):
        return 'not a removable (USB) disk: never written'
    if flag('ro'):
        return 'read-only'
    if mounted(dev):
        return 'in use (mounted): unmount its partitions first'
    if int(dev.get('size') or 0) < need:
        return f'too small: the image needs {gb(need)}'
    return ''


def unpacked_size(xz_path):
    """The unpacked size from the .xz's index (xz --robot --list), or None when xz is not installed."""
    if not which('xz'):
        return None
    out = subprocess.run(['xz', '--robot', '--list', xz_path], capture_output=True, text=True).stdout
    for line in out.splitlines():
        f = line.split('\t')
        if f[0] == 'totals' and len(f) > 4:
            return int(f[4])
    return None


def write(xz_path, target, sums=None, yes=False, ask=input):
    raw_digest, xz_digest = sums_for(xz_path, sums)
    is_disk = os.path.exists(target) and stat.S_ISBLK(os.stat(target).st_mode)
    if is_disk:
        dev = lsblk(target)
        need = unpacked_size(xz_path) or 0
        why = disk_refusal(dev, need)
        if why:
            raise Refused(f'{target}: {why}')
        what = f"{target}  {(dev.get('model') or 'disk').strip()}  {gb(int(dev.get('size') or 0))}"
        if not yes and ask(f'Everything on {what} is replaced. Type {target} to go on: ').strip() != target:
            raise Refused('not confirmed: nothing written')
    elif os.path.exists(target) and not os.path.isfile(target):
        raise Refused(f'{target}: neither a disk nor a file')
    check_download(xz_path, xz_digest)
    t0 = time.monotonic()
    h, n = hashlib.sha256(), 0
    fd = os.open(target, os.O_WRONLY | BINARY | (0 if is_disk else os.O_CREAT | os.O_TRUNC), 0o644)
    try:
        zero = bytes(CHUNK)
        for c in unpacked(xz_path):
            h.update(c)
            if not is_disk and c == zero[:len(c)]:
                os.lseek(fd, len(c), os.SEEK_CUR)   # a virtual stick stays sparse; a real disk gets every byte
            else:
                view = memoryview(c)
                while view:
                    view = view[os.write(fd, view):]
            n += len(c)
        if not is_disk:
            os.ftruncate(fd, n)
        os.fsync(fd)
    finally:
        os.close(fd)
    if h.hexdigest() != raw_digest:
        raise Refused(f'{xz_path} unpacked to an image that does not match {RAW}.sha256: the stick is not usable, '
                      'download the image again and write it again')
    t1 = time.monotonic()
    log(f'written: {gb(n)} in {t1 - t0:.0f} s; reading it back')
    back = hashlib.sha256()
    fd = os.open(target, os.O_RDONLY | BINARY)
    try:
        if hasattr(os, 'posix_fadvise'):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)   # read from the stick, not from memory
        left = n
        while left:
            c = os.read(fd, min(CHUNK, left))
            if not c:
                break
            back.update(c)
            left -= len(c)
    finally:
        os.close(fd)
    if back.hexdigest() != raw_digest:
        raise Refused(f'{target}: what was read back does not match {RAW}.sha256: the stick may be faulty, '
                      'write it again or use another stick')
    log(f'{target}: read back, matches {RAW}.sha256 ({time.monotonic() - t1:.0f} s)')
    return n


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('compress')
    c.add_argument('folder')
    v = sub.add_parser('verify')
    v.add_argument('xz')
    v.add_argument('--sums')
    w = sub.add_parser('write')
    w.add_argument('xz')
    w.add_argument('target')
    w.add_argument('--sums')
    w.add_argument('--yes', action='store_true')
    a = p.parse_args(argv)
    try:
        if a.cmd == 'compress':
            compress(a.folder)
        elif a.cmd == 'verify':
            verify(a.xz, a.sums)
        else:
            write(a.xz, a.target, a.sums, a.yes)
    except Refused as exc:
        print(f'stick_xz.py: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
