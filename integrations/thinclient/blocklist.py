#!/usr/bin/env python3
"""The personal profile's block list (P236): fetched at the build from one pinned release of StevenBlack/hosts, each
file checked against its SHA-256 in blocklist-lock.json, and written into the image as one plain list per category
(adult, gambling, malware) with the sources' notices.

    blocklist.py build --dest DIR         fetch, check and write DIR/<category>.txt and DIR/NOTICE (the build)
    blocklist.py build --dest DIR --from FOLDER   the same from files already downloaded (FOLDER/<path>)
    blocklist.py pin --tag TAG            point the lock at another release: its commit and every file's SHA-256 (an
                                          operator's refresh, in a pull request)

Only the lock's sources are used: a source whose licence does not allow commercial use is never added. Written with AI
assistance (Claude).
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = HERE / 'blocklist-lock.json'
RAW = 'https://raw.githubusercontent.com/StevenBlack/hosts/{commit}/{path}'
CATEGORIES = ('adult', 'gambling', 'malware')
# The licences these files may carry: commercial use allowed, our branding allowed (docs/open-source.json's policy).
LICENCES = {'MIT', 'CC-BY-4.0', 'CC-BY-SA-4.0', 'CC0-1.0'}
MAX_BYTES = 32 * 1024 * 1024

sys.path.insert(0, str(HERE / 'rootfs/usr/local/lib/thinclient'))


def load_lock(path=LOCK):
    lock = json.loads(Path(path).read_text(encoding='utf-8'))
    problems = []
    if not isinstance(lock.get('commit'), str) or len(lock['commit']) != 40:
        problems.append('commit: the full 40-character commit')
    for f in lock.get('files') or []:
        if f.get('category') not in CATEGORIES:
            problems.append(f"{f.get('path')}: category {f.get('category')!r}")
        if f.get('licence') not in LICENCES:
            problems.append(f"{f.get('path')}: licence {f.get('licence')!r} is not one we accept")
        if not isinstance(f.get('sha256'), str) or len(f['sha256']) != 64:
            problems.append(f"{f.get('path')}: sha256")
    if not lock.get('files'):
        problems.append('files: none')
    if problems:
        raise SystemExit('blocklist-lock.json: ' + '; '.join(problems))
    return lock


def fetch(url):
    with urllib.request.urlopen(url, timeout=120) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SystemExit(f'{url}: larger than {MAX_BYTES} bytes')
    return data


def build(dest, lock, source=None):
    import tcpersonal
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    names = {c: set() for c in CATEGORIES}
    notice = [f"The personal profile's block list (P236), from {lock['repository']} at {lock['tag']} "
              f"({lock['commit']}), {lock['licence']}.", '']
    for f in lock['files']:
        data = (Path(source) / f['path']).read_bytes() if source else fetch(RAW.format(commit=lock['commit'],
                                                                                         path=f['path']))
        got = hashlib.sha256(data).hexdigest()
        if got != f['sha256']:
            raise SystemExit(f"{f['path']}: SHA-256 {got} is not the pinned {f['sha256']}")
        found = tcpersonal.parse_list(data.decode('utf-8', 'replace'))
        names[f['category']] |= found
        notice.append(f"{f['category']}: {f['path']} ({f['licence']}), {len(found)} names")
    for category, found in names.items():
        (dest / f'{category}.txt').write_text('\n'.join(sorted(found)) + '\n', encoding='utf-8', newline='\n')
        os.chmod(dest / f'{category}.txt', 0o644)
    (dest / 'NOTICE').write_text('\n'.join(notice) + '\n', encoding='utf-8', newline='\n')
    print('block list: ' + ', '.join(f'{c} {len(n)}' for c, n in names.items()) + ' names, every file checked')
    return {c: len(n) for c, n in names.items()}


def pin(tag, lock, path=LOCK):
    api = f"https://api.github.com/repos/StevenBlack/hosts/commits/{tag}"
    commit = json.loads(fetch(api).decode('utf-8'))['sha']
    for f in lock['files']:
        f['sha256'] = hashlib.sha256(fetch(RAW.format(commit=commit, path=f['path']))).hexdigest()
    lock.update(tag=tag, commit=commit)
    Path(path).write_text(json.dumps(lock, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f'pinned {tag} ({commit[:12]}); {len(lock["files"])} files hashed')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('--dest', required=True)
    b.add_argument('--from', dest='source')
    p = sub.add_parser('pin')
    p.add_argument('--tag', required=True)
    args = parser.parse_args(argv)
    lock = load_lock()
    if args.command == 'build':
        build(args.dest, lock, args.source)
    else:
        pin(args.tag, lock)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
