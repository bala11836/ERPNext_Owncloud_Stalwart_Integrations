#!/usr/bin/env python3
"""No pull request carries another author's work into main without its own acceptance (P123).

Lists the commits a branch brings on top of its base whose author is not one of this repository's own authors
(`.github/our-authors.txt`, one mail address per line). Such a commit is "outside work": a contributor's, a
colleague's, or a branch built on someone else's pull request. Each one must be named in the pull request text on
a line

    Accepted outside work: <short or full commit ids, or "all"> (<who accepted it and when>)

which the maintainers write after reviewing that work. Run it before every merge, as the pull request check does:

    python tools/check_foreign_commits.py --base origin/main [--text "<pull request text>"]

Exit 0 when nothing outside is unaccepted, 1 otherwise. Prints only commit ids, author names and subjects.
"""
import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OURS = ROOT / '.github' / 'our-authors.txt'
LINE = re.compile(r'^\s*Accepted outside work:\s*(?P<what>[^()\n]+?)\s*\((?P<who>[^)\n]+)\)\s*$', re.I | re.M)


def our_authors(path=OURS):
    addresses = set()
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.split('#', 1)[0].strip().lower()
        if line:
            addresses.add(line)
    return addresses


def commits(base, head='HEAD', cwd=ROOT):
    out = subprocess.run(['git', 'log', '--format=%H%x1f%ae%x1f%an%x1f%s', f'{base}..{head}'], cwd=cwd,
                         capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        sha, mail, name, subject = (line.split('\x1f') + ['', '', '', ''])[:4]
        rows.append({'sha': sha, 'mail': mail.strip().lower(), 'name': name, 'subject': subject})
    return rows


def accepted(texts):
    """The commit ids named on "Accepted outside work" lines; 'all' accepts every outside commit."""
    ids, everything = set(), False
    for text in texts:
        for match in LINE.finditer(text or ''):
            for word in re.split(r'[\s,;]+', match.group('what').strip()):
                if word.lower() == 'all':
                    everything = True
                elif re.fullmatch(r'[0-9a-fA-F]{7,40}', word):
                    ids.add(word.lower())
    return ids, everything


def outside(rows, ours, ids=frozenset(), everything=False):
    """(unaccepted, accepted) outside commits."""
    bad, good = [], []
    for row in rows:
        if row['mail'] in ours:
            continue
        if everything or any(row['sha'].startswith(i) for i in ids):
            good.append(row)
        else:
            bad.append(row)
    return bad, good


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--base', required=True, help='the branch the pull request goes into, e.g. origin/main')
    parser.add_argument('--head', default='HEAD')
    parser.add_argument('--text', action='append', default=[], help='the pull request text (may repeat)')
    args = parser.parse_args(argv)
    bad, good = outside(commits(args.base, args.head), our_authors(), *accepted(args.text))
    for row in good:
        print(f"accepted outside work: {row['sha'][:9]} {row['name']}: {row['subject'][:90]}")
    for row in bad:
        print(f"OUTSIDE WORK, NOT ACCEPTED: {row['sha'][:9]} {row['name']}: {row['subject'][:90]}")
    if bad:
        print('Each commit above is another author\'s work. Review it, then name it in the pull request on a line '
              '"Accepted outside work: <ids> (<who, when>)", or take only the reviewed part as our own commit.')
        return 1
    print(f'outside work check: clean ({len(good)} accepted)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
