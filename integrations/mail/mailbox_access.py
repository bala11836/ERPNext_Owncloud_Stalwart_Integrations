#!/usr/bin/env python3
"""Give a person's own mail account access to a second mailbox, for as long as the business system says so, and take it away again.

Runs on the mail server's host every minute (deployment/mailbox-access.*.example). The business system never gets a right on the mail server;
this program asks it (`custom_hr.mailbox_access.openings`, with a token) and does only what it answers:

* a shared mailbox of type Group: the person's account becomes a member (they read and send, as members do today);
* somebody's own mailbox, and every mailbox of type User: each of its folders is shared with the person's account, read only.

Both show up beside the person's own mailbox in our webmail and our phone app. No password, no other sign-in.
**When the business system does not answer** the last answer counts, and an emergency still ends at its time. The file `state` names what
this program gave, before it gives it; it removes only that, and what the business system names.

    python3 mailbox_access.py run   --profile <private profile, JSON>
    python3 mailbox_access.py plan  --profile ...     # says what it would do
    python3 mailbox_access.py close --profile ...     # the way back: takes away everything it gave

Profile: erp_url, token_file, admin_url, recovery_credential, state. Not tried on a real mail server yet. Written with AI assistance (Claude).
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retention import READ_ONLY, SHARING  # noqa: E402
from stalwart_bootstrap import Client  # noqa: E402

CALL = '/api/method/erpnext_drive_integrations.custom_hr.mailbox_access.openings'
EMPTY = {'open': [], 'members': [], 'shares': [], 'ids': {}}      # members and shares: [login, address] given; ids: by "login address"


def address(row):
    for key in ('emailAddress', 'name'):
        value = str(row.get(key) or '').strip().lower()
        if '@' in value:
            return value
    return str(row.get('name') or '').strip().lower()


def load(path):
    try:
        return dict(EMPTY, **json.loads(Path(path).read_text(encoding='utf-8')))
    except FileNotFoundError:
        return json.loads(json.dumps(EMPTY))


def store(path, state):
    tmp = Path(str(path) + '.tmp')
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as out:
        json.dump(state, out)
    os.replace(tmp, path)


def ask(profile, accounts, members):
    if not profile['erp_url'].startswith('https://') and not profile['erp_url'].startswith('http://127.0.0.1'):
        raise ValueError('erp_url must be https')
    request = urllib.request.Request(profile['erp_url'].rstrip('/') + CALL, data=json.dumps({'accounts': accounts, 'members': members}).encode(), headers={
        'Content-Type': 'application/json', 'X-Mailbox-Access-Token': Path(profile['token_file']).read_text(encoding='utf-8').strip()})
    with urllib.request.urlopen(request, timeout=30) as response:
        answer = json.loads(response.read())['message']
    if not isinstance(answer.get('open'), list) or not isinstance(answer.get('remove'), list):
        raise ValueError('not an answer')
    return answer


class Run:
    def __init__(self, profile, client, state, now=None, dry=False):
        self.profile, self.client, self.state, self.dry = profile, client, state, dry
        self.now, self.done, self.failed = now or time.time(), [], []
        self.rows = client.call('x:Account/get', {})['list']
        self.by_id = {row['id']: row for row in self.rows}
        self.by_name = {}
        for row in self.rows:
            for name in {address(row), str(row.get('name') or '').strip().lower()}:
                self.by_name.setdefault(name, []).append(row)

    def account(self, name):
        """Exactly one, or none: two of one name are left alone."""
        found = {row['id']: row for row in self.by_name.get(name, [])}
        return next(iter(found.values())) if len(found) == 1 else None

    def members(self):
        return sorted([address(row), address(self.by_id[group])] for row in self.rows if row.get('@type') == 'User'
                      for group, there in (row.get('memberGroupIds') or {}).items() if there and group in self.by_id)

    def keep(self):
        if not self.dry:
            store(self.profile['state'], self.state)

    def step(self, what, act):
        if self.dry:
            self.done.append(what)
            return True
        try:
            act()
            self.done.append(what)
            return True
        except Exception as error:  # noqa: BLE001 - one mailbox that fails does not keep another one open
            self.failed.append(f'{what}: {type(error).__name__}')
            return False

    def member(self, reader, group, give):
        groups = {k: True for k, v in (reader.get('memberGroupIds') or {}).items() if v}
        groups.pop(group['id'], None)
        if give:
            groups[group['id']] = True
        self.client.call('x:Account/set', {'update': {reader['id']: {'memberGroupIds': groups}}})
        reader['memberGroupIds'] = groups

    def folders(self, box):
        return self.client.call('Mailbox/get', {'accountId': box['id'], 'properties': ['id', 'shareWith']}, SHARING)['list']

    def missing(self, reader, box):
        try:
            return any(reader['id'] not in (folder.get('shareWith') or {}) for folder in self.folders(box))
        except Exception:  # noqa: BLE001 - the step says what is wrong
            return True

    def share(self, reader, box, give):
        """Every folder, also one that was made since the last run."""
        update = {}
        for folder in self.folders(box):
            shares = folder.get('shareWith') or {}
            if give and reader['id'] not in shares:
                update[folder['id']] = {'shareWith': {**shares, reader['id']: READ_ONLY}}
            elif not give and reader['id'] in shares:
                update[folder['id']] = {'shareWith': {k: v for k, v in shares.items() if k != reader['id']}}
        if update:
            self.client.call('Mailbox/set', {'accountId': box['id'], 'update': update}, SHARING)
        return bool(update)

    def take(self, login, name):
        """Away, whichever way it was given. A mailbox or a reader that is gone needs nothing."""
        pair, kept = [login, name], self.state['ids'].get(f'{login} {name}')
        # By the number it was given to: an account may have another name now, and one name may stand for two accounts.
        reader, box = (self.by_id.get(i) for i in kept) if kept else (self.account(login), self.account(name))
        good = True
        if not kept and (not reader or not box):
            self.failed.append(f'not taken away, no single account: {login} {name}')
            return
        if reader and box and (reader.get('memberGroupIds') or {}).get(box['id']):
            good = self.step(f'member off: {login} {name}', lambda: self.member(reader, box, False))
        if reader and box and pair in self.state['shares']:
            good = self.step(f'share off: {login} {name}', lambda: self.share(reader, box, False)) and good
        if good and not self.dry:
            for kind in ('members', 'shares'):
                self.state[kind] = [p for p in self.state[kind] if p != pair]
            self.state['ids'].pop(f'{login} {name}', None)
            self.keep()

    def give(self, login, name, read_only):
        reader, box, pair = self.account(login), self.account(name), [login, name]
        if not reader or not box or reader.get('@type') != 'User' or reader['id'] == box['id']:
            self.failed.append(f'not there: {login} {name}')
            return
        if box.get('@type') == 'Group' and not read_only:
            if (reader.get('memberGroupIds') or {}).get(box['id']):
                return
            kind, act = 'members', lambda: self.member(reader, box, True)
        else:
            kind, act = 'shares', lambda: self.share(reader, box, True)
        if pair not in self.state[kind] and not self.dry:
            self.state[kind].append(pair)
            self.state['ids'][f'{login} {name}'] = [reader['id'], box['id']]
            self.keep()       # written first: what is given and forgotten would never be taken away
        if kind == 'members' or self.dry or self.missing(reader, box):
            self.step(f'{kind}: {login} {name}', act)

    def everything(self):
        answered = True
        try:
            answer = ask(self.profile, {address(row): row.get('@type') for row in self.rows}, self.members())
        except Exception as error:  # noqa: BLE001 - the last answer counts
            self.failed.append(f'the business system did not answer: {type(error).__name__}')
            answered, answer = False, {'open': self.state['open'], 'remove': []}
        wanted = [o for o in answer['open'] if not o.get('until') or self.now < o['until']]
        pairs = [[o['login'], o['mailbox']] for o in wanted]
        for login, name in [p for p in self.state['members'] + self.state['shares'] if p not in pairs] + [p for p in answer['remove'] if p not in pairs]:
            self.take(login, name)
        if answered:
            self.state['open'] = wanted
            self.keep()
        for one in wanted:
            self.give(one['login'], one['mailbox'], one.get('read_only') is not False)

    def close(self):
        for login, name in self.state['members'] + self.state['shares']:
            self.take(login, name)
        self.state['open'] = []
        self.keep()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('act', choices=('run', 'plan', 'close'))
    parser.add_argument('--profile', required=True)
    given = parser.parse_args(argv)
    profile = json.loads(Path(given.profile).read_text(encoding='utf-8'))
    run = Run(profile, Client(profile['admin_url'], profile['recovery_credential']), load(profile['state']), dry=given.act == 'plan')
    run.close() if given.act == 'close' else run.everything()
    for line in run.done:
        print(line)
    for line in run.failed:
        print('FAILED ' + line, file=sys.stderr)
    return 1 if run.failed else 0


if __name__ == '__main__':
    sys.exit(main())
