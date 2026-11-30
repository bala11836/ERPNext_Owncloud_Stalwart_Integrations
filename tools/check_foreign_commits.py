#!/usr/bin/env python3
"""No pull request carries another author's work into main without its own acceptance (P123).

Lists the commits a branch brings on top of its base whose author is not one of this repository's own authors
(`.github/our-authors.txt`, one mail address per line). Such a commit is "outside work": a contributor's, a
colleague's, or a branch built on someone else's pull request. Each one must be named in the pull request text on
a line

    Accepted outside work: <short or full commit ids, or "all"> (<who accepted it and when>)

which the maintainers write after reviewing that work. Only a maintainer's line counts (`.github/maintainers.txt`,
GitHub logins): one in their review or comment on the pull request, or in the pull request's own text when a
maintainer opened it. A contributor can edit the text of their own pull request, so a line there never counts.

The pull request check reads those lines from GitHub and checks the pull request's own head commit, not the
temporary merge commit GitHub builds for each run (its id changes on every run, so no line could ever name it):

    python tools/check_foreign_commits.py --base origin/main --head <head commit> --github <owner/repo> --pr <number>

Before a merge, the same list with a text given by hand:

    python tools/check_foreign_commits.py --base origin/main [--text "<pull request text>"]

After a maintainer adds the line, run the check again (re-run the failed job): it reads the reviews and comments as
they are then.

Exit 0 when nothing outside is unaccepted, 1 otherwise. Prints only commit ids, author names and subjects.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OURS = ROOT / '.github' / 'our-authors.txt'
MAINTAINERS = ROOT / '.github' / 'maintainers.txt'
LINE = re.compile(r'^\s*Accepted outside work:\s*(?P<what>[^()\n]+?)\s*\((?P<who>[^)\n]+)\)\s*$', re.I | re.M)


def _listed(path):
    names = set()
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.split('#', 1)[0].strip().lower()
        if line:
            names.add(line)
    return names


def our_authors(path=OURS):
    return _listed(path)


def maintainers(path=MAINTAINERS):
    return _listed(path)


def _get(url, token):
    """All pages of one GitHub API list (or the one object)."""
    out, page = [], url
    while page:
        request = urllib.request.Request(page, headers={'Accept': 'application/vnd.github+json',
                                                        'X-GitHub-Api-Version': '2022-11-28'})
        if token:
            request.add_header('Authorization', f'Bearer {token}')
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
            links = response.headers.get('Link') or ''
        if not isinstance(data, list):
            return data
        out.extend(data)
        page = next((part.split(';')[0].strip(' <>') for part in links.split(',') if 'rel="next"' in part), None)
    return out


def github_texts(repo, number, get=None, token=None, trusted=None):
    """The texts whose "Accepted outside work" lines count: a maintainer's reviews and comments, and the pull
    request's own text when a maintainer opened it."""
    get = get or (lambda url: _get(url, token if token is not None else os.environ.get('GITHUB_TOKEN', '')))
    trusted = maintainers() if trusted is None else {t.lower() for t in trusted}
    api = f'https://api.github.com/repos/{repo}'
    pr = get(f'{api}/pulls/{number}')
    texts = []
    if (pr.get('user') or {}).get('login', '').lower() in trusted:
        texts.append(pr.get('body') or '')
    for item in get(f'{api}/issues/{number}/comments?per_page=100') + get(f'{api}/pulls/{number}/reviews?per_page=100'):
        if (item.get('user') or {}).get('login', '').lower() in trusted:
            texts.append(item.get('body') or '')
    return texts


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
    parser.add_argument('--text', action='append', default=[], help='a text to read acceptance from (may repeat)')
    parser.add_argument('--github', metavar='OWNER/REPO', help='read acceptance from this pull request on GitHub')
    parser.add_argument('--pr', type=int, help='the pull request number, with --github')
    args = parser.parse_args(argv)
    if bool(args.github) != bool(args.pr):
        parser.error('--github and --pr go together')
    texts = list(args.text)
    if args.github:
        texts += github_texts(args.github, args.pr)
    bad, good = outside(commits(args.base, args.head), our_authors(), *accepted(texts))
    for row in good:
        print(f"accepted outside work: {row['sha'][:9]} {row['name']}: {row['subject'][:90]}")
    for row in bad:
        print(f"OUTSIDE WORK, NOT ACCEPTED: {row['sha'][:9]} {row['name']}: {row['subject'][:90]}")
    if bad:
        print('Each commit above is another author\'s work. Review it, then name it on a line '
              '"Accepted outside work: <ids> (<who, when>)" in a maintainer\'s review or comment, then run the check '
              'again; or take only the reviewed part as our own commit.')
        return 1
    print(f'outside work check: clean ({len(good)} accepted)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
