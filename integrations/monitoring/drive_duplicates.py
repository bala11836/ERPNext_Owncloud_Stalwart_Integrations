#!/usr/bin/env python3
"""How much space identical files take in Drive (P397). It only reads: nothing is linked, moved or changed.

  drive_duplicates.py count    once a month: count, and write the totals (cloud-drive-duplicates.service)
  drive_duplicates.py fresh    every day: did the last count finish, and is it recent? (alert `drive-duplicates-run`)
  drive_duplicates.py check    every day: do identical copies take too much space? (alert `drive-duplicates`)

`count` looks at Drive's own store (oCIS decomposedfs, `storage/users/spaces/*/*/blobs/`): the bytes of every file, its
earlier versions and what lies in the trash. Files of one size are compared by SHA-256. It writes four totals: files,
their size, identical extra copies, the space those take. **No name, path, person or fingerprint leaves the job.** A file
that goes away or changes while it is read is left out. A count that is stopped by its time limit, cut off or cannot
read something gives no total; the last finished one stays.

Config (`/etc/cloud-monitoring/drive-duplicates.json`): `store` (the folder on this server that Drive has as
`/var/lib/ocis`), and optionally `limit_gb` and `hours`; guide docs/guides/drive-identical-files.md.

Exit: 0 fine, 1 a finding (DOWN lines). Standard library only, Python 3.9 or newer.
"""
import argparse
import hashlib
import json
import os
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_probe  # noqa: E402  (how old a job's last success may be, as for the backup and the restore drill)

DEFAULTS = {'limit_gb': 10, 'hours': 4}
LIMITS = {'limit_gb': (1, 1000), 'hours': (1, 12)}
GB = 1000 ** 3
FRESH_HOURS = 35 * 24       # the longest month and four days
PIECE = 1024 * 1024
now = time.monotonic


class Wrong(Exception):
    """Why there is no total: a code that names nothing private."""


def settings(path):
    """(store, limit_gb, hours); Wrong names the setting that is wrong."""
    try:
        with open(path, encoding='utf-8') as source:
            found = json.load(source)
    except (OSError, ValueError):
        found = None
    if not isinstance(found, dict):
        raise Wrong('config_missing')
    for name in found:
        if name != 'store' and name not in DEFAULTS:
            raise Wrong(f'setting_{name}'[:40])
    for name, (low, high) in LIMITS.items():
        value = found.get(name, DEFAULTS[name])
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise Wrong(f'setting_{name}')
    store = found.get('store')
    if not isinstance(store, str) or not os.path.isabs(store):
        raise Wrong('setting_store')
    return store, found.get('limit_gb', DEFAULTS['limit_gb']), found.get('hours', DEFAULTS['hours'])


def in_time(deadline):
    if now() > deadline:
        raise Wrong('time_limit')


def entries(folder):
    """What lies in a folder; nothing when it has just gone away."""
    try:
        with os.scandir(folder) as found:
            return list(found)
    except FileNotFoundError:
        return []


def folders(folder):
    return [entry.path for entry in entries(folder) if entry.is_dir(follow_symlinks=False)]


def blobs(store, deadline):
    """(path, stat) of the bytes of every file, each file once."""
    top = os.path.join(store, 'storage', 'users', 'spaces')
    if not os.path.isdir(top):
        raise Wrong('store_missing')
    left = [path for half in folders(top) for space in folders(half) for path in folders(space)
            if os.path.basename(path) == 'blobs']
    seen = set()
    while left:
        for entry in entries(left.pop()):
            in_time(deadline)
            if entry.is_dir(follow_symlinks=False):
                left.append(entry.path)
                continue
            try:
                found = os.stat(entry.path, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(found.st_mode):
                continue
            if found.st_nlink > 1:      # one file under two names is there once
                if (found.st_dev, found.st_ino) in seen:
                    continue
                seen.add((found.st_dev, found.st_ino))
            yield entry.path, found


def open_quietly(path):
    """Read only; without a new "last read" time where the system allows it."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
    try:
        return os.open(path, flags | getattr(os, 'O_NOATIME', 0))
    except PermissionError:
        return os.open(path, flags)


def fingerprint(path, size, deadline):
    """The SHA-256, or None when the file went away or is not `size` long any more."""
    digest, done = hashlib.sha256(), 0
    try:
        source = open_quietly(path)
    except FileNotFoundError:
        return None
    try:
        while block := os.read(source, PIECE):
            in_time(deadline)
            digest.update(block)
            done += len(block)
        if hasattr(os, 'posix_fadvise'):        # do not push other things out of the server's memory
            os.posix_fadvise(source, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(source)
    return digest.digest() if done == size else None


def count(store, hours):
    deadline = now() + hours * 3600
    sizes, files, total, skipped, copies, copied = {}, 0, 0, 0, 0, 0
    for path, found in blobs(store, deadline):
        files += 1
        total += found.st_size
        if found.st_size:       # empty files take no space
            sizes.setdefault(found.st_size, []).append(path)
    for size, paths in sizes.items():
        if len(paths) < 2:
            continue
        kinds = set()
        for path in paths:
            in_time(deadline)
            digest = fingerprint(path, size, deadline)
            if digest is None:
                files, total, skipped = files - 1, total - size, skipped + 1
            elif digest in kinds:
                copies, copied = copies + 1, copied + size
            else:
                kinds.add(digest)
    return {'files': files, 'bytes': total, 'copies': copies, 'copies_bytes': copied, 'skipped': skipped}


def write(state, name, values):
    path = Path(state) / f'{name}.json'
    half = path.with_suffix('.part')
    half.write_text(json.dumps(values, indent=1) + '\n', encoding='utf-8')
    os.replace(half, path)


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def gigabytes(size):
    return f'{size / GB:.1f} GB'


def run_count(args):
    # Until it has ended the last run is one that was cut off: a power cut or a kill leaves this behind.
    write(args.state, 'last-run', {'result': 'failed', 'why': 'cut_off', 'started_at': stamp()})
    try:
        store, _, hours = settings(args.config)
        totals = count(store, hours)
    except Exception as error:  # noqa: BLE001 - the daily check tells it; an error's own text could hold a path
        why = str(error) if isinstance(error, Wrong) else f'failed_{type(error).__name__}'
        write(args.state, 'last-run', {'result': 'failed', 'why': why, 'finished_at': stamp()})
        print(f'DOWN count of identical files not finished ({why}); no total')
        return 1
    done = {'result': 'succeeded', 'finished_at': stamp(), **totals}
    write(args.state, 'last-success', done)
    write(args.state, 'last-run', done)
    print(f"OK {done['files']} files, {gigabytes(done['bytes'])}; {done['copies']} identical extra copies take "
          f"{gigabytes(done['copies_bytes'])} ({done['copies_bytes']} bytes); {done['skipped']} files left out")
    return 0


def run_fresh(args):
    errors = []
    try:
        settings(args.config)
    except Wrong as error:
        errors.append(str(error))
    try:
        latest = job_probe.report(Path(args.state) / 'last-run.json')
        if latest.get('result') != 'succeeded':
            errors.append(f"last count not finished: {latest.get('why')}")
        else:
            errors += job_probe.evaluate(latest, job_probe.report(Path(args.state) / 'last-success.json'), 'succeeded',
                                         FRESH_HOURS, datetime.now(timezone.utc))
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        errors.append('no count yet, or its report cannot be read')
    for error in errors:
        print(f'DOWN count of identical files ({error})')
    if not errors:
        print('OK count of identical files (finished and recent)')
    return 1 if errors else 0


def run_check(args):
    try:
        limit = settings(args.config)[1]
    except Wrong:       # told by `fresh`; this alert never opens because of a wrong setting
        limit = DEFAULTS['limit_gb']
    try:
        found = job_probe.report(Path(args.state) / 'last-success.json')
        size, copies, total = int(found['copies_bytes']), int(found['copies']), int(found['bytes'])
    except (OSError, KeyError, TypeError, ValueError):
        print('no finished count to judge')      # told by `fresh`
        return 0
    over = size >= limit * GB
    print(f"{'DOWN' if over else 'OK'} {copies} identical extra copies take {gigabytes(size)} of {gigabytes(total)} "
          f'(limit {limit:g} GB)')
    return 1 if over else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='How much space identical files take in Drive (P397).')
    parser.add_argument('command', choices=['count', 'fresh', 'check'])
    parser.add_argument('--config', default='/etc/cloud-monitoring/drive-duplicates.json')
    parser.add_argument('--state', default='/var/lib/cloud-drive-duplicates')
    args = parser.parse_args(argv)
    return {'count': run_count, 'fresh': run_fresh, 'check': run_check}[args.command](args)


if __name__ == '__main__':
    sys.exit(main())
