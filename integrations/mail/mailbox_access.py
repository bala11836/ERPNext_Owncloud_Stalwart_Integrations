#!/usr/bin/env python3
"""Give a person's own mail account access to a second mailbox, for as long as the business system says so, and take it away again.

Runs on the mail server's host every minute (deployment/mailbox-access.*.example). The business system never gets a right on the mail server;
this program asks it (`custom_hr.mailbox_access.openings`, with a token) and does only what it answers:

* a shared mailbox, a plain group: the person's account becomes a member (they read and send, as members do today);
* one person's own mailbox: each of its folders is shared with the reader's account, read only.

* the mailbox of somebody who has left takes no mail and sends none (mailbox_left.py).

Nothing else opens, whatever the answer says: not the archive, its reader, a program's account, an administrator's, or a group that gives rights.

Both show up beside the person's own mailbox in our webmail and our phone app. No password, no other sign-in.
**When the business system does not answer** the last answer counts, and an emergency still ends at its time. The file `state` names what
this program gave, before it gives it. If it is lost nothing stays open: the business system names what has ended until this program has looked
at the memberships and folders themselves and says it is gone.

    python3 mailbox_access.py run   --profile <private profile, JSON>
    python3 mailbox_access.py plan  --profile ...     # says what it would do; writes nothing
    python3 mailbox_access.py close --profile ...     # the way back: takes away everything it gave, and every address takes mail again

Profile: erp_url, token_file, admin_url, recovery_credential, state; optional `never`: more accounts that are nobody's mailbox. Not tried on a real mail server yet. Written with AI assistance (Claude).
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mailbox_left  # noqa: E402
from retention import ARCHIVE_PERMISSIONS, READ_ONLY, SHARING  # noqa: E402
from stalwart_bootstrap import Client  # noqa: E402

CALL = '/api/method/erpnext_drive_integrations.custom_hr.mailbox_access.openings'
# open: the last answer; given: what this program gave; gone: what it took away and has not told yet; reload: the running
# mail server has not taken over a changed script yet; left: {account: what mailbox_left.py puts back if the person returns}
EMPTY = {'open': [], 'given': [], 'gone': [], 'reload': False, 'left': {}}


def address(row):
    for key in ('emailAddress', 'name'):
        value = str(row.get(key) or '').strip().lower()
        if '@' in value:
            return value
    return str(row.get('name') or '').strip().lower()


def load(path):
    try:
        return dict(json.loads(json.dumps(EMPTY)), **json.loads(Path(path).read_text(encoding='utf-8')))
    except FileNotFoundError:
        return json.loads(json.dumps(EMPTY))


def store(path, state):
    tmp = Path(str(path) + '.tmp')
    descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as out:
        json.dump(state, out)
    os.replace(tmp, path)


def ask(profile, accounts, members, gone):
    if not profile['erp_url'].startswith('https://') and not profile['erp_url'].startswith('http://127.0.0.1'):
        raise ValueError('erp_url must be https')
    request = urllib.request.Request(profile['erp_url'].rstrip('/') + CALL, data=json.dumps({'accounts': accounts, 'members': members, 'gone': gone}).encode(), headers={
        'Content-Type': 'application/json', 'X-Mailbox-Access-Token': Path(profile['token_file']).read_text(encoding='utf-8').strip()})
    with urllib.request.urlopen(request, timeout=30) as response:
        answer = json.loads(response.read())['message']
    if not isinstance(answer.get('open'), list) or not isinstance(answer.get('remove'), list) or not isinstance(answer.get('left'), (list, type(None))):
        raise ValueError('not an answer')
    return answer


def own_password(row):
    """A person signs in through the sign-in service; app passwords for a mail program are theirs. A password on the account itself is a program's."""
    kept = row.get('credentials') or []
    return any((one or {}).get('@type') != 'AppPassword' for one in (kept.values() if isinstance(kept, dict) else kept))


def ordinary(row):
    """'shared': a group with the built-in Group role; 'person': an account with the built-in User role, which signs in only through the sign-in service.
    Neither has a permission of its own, except a person who has left and was switched off here. Everything else is 'other': the archive, a program's account, an administrator, a group that gives rights."""
    if (row.get('permissions') or {'@type': 'Inherit'}).get('@type') != 'Inherit' and not (row.get('@type') == 'User' and mailbox_left.is_off(row)):
        return 'other'
    role = (row.get('roles') or {}).get('@type')
    if row.get('@type') == 'Group':
        return 'shared' if role == 'Default' else 'other'
    return 'person' if row.get('@type') == 'User' and role == 'User' and not own_password(row) else 'other'


class Run:
    address = staticmethod(address)

    def __init__(self, profile, client, state, now=None, dry=False):
        self.profile, self.client, self.state, self.dry = profile, client, state, dry
        self.now, self.done, self.failed = now or time.time(), [], []
        self.rows = client.call('x:Account/get', {})['list']
        self.by_id = {row['id']: row for row in self.rows}
        self.kinds = {row['id']: ordinary(row) for row in self.rows}
        for name in profile.get('never') or []:
            for row in self.rows:
                if name.strip().lower() in (address(row), str(row.get('name') or '').strip().lower()):
                    self.kinds[row['id']] = 'other'
        self.unsure = None
        for row in self.rows:       # whoever reads the archive is no ordinary person either
            if row.get('@type') == 'User' and row.get('permissions') == ARCHIVE_PERMISSIONS:
                try:
                    for folder in self.folders(row):
                        self.kinds.update(dict.fromkeys(folder.get('shareWith') or {}, 'other'))
                except Exception as error:  # noqa: BLE001 - nothing is given then, and what is over still ends
                    self.unsure = error
        names = [address(row) for row in self.rows]
        for row in self.rows:       # two of one name: neither can be meant
            if names.count(address(row)) > 1:
                self.kinds[row['id']] = 'other'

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
            self.done.append(f'shares: {len(update)} folders')

    def take(self, one):
        """Away, whichever way it was given and whatever `state` says: the membership and the folders themselves are looked at. Then it is looked at
        again, and only what is really gone is told to the business system."""
        pair, what = [one['login_id'], one['mailbox_id']], f'{one["login"]} {one["mailbox"]}'
        reader, box = (self.by_id.get(i) for i in pair)
        good = True
        if reader and box:
            if (reader.get('memberGroupIds') or {}).get(box['id']):
                good = self.step(f'member off: {what}', lambda: self.member(reader, box, False))
            good = self.step(f'share off: {what}', lambda: self.share(reader, box, False)) and good
            if good and not self.dry:
                good = self.step(f'looked again: {what}', lambda: self.nothing_left(reader, box))
        if good and not self.dry:
            self.state['given'] = [g for g in self.state['given'] if [g['login_id'], g['mailbox_id']] != pair]
            if reader and box and pair not in self.state['gone']:
                self.state['gone'].append(pair)
            self.keep()

    def nothing_left(self, reader, box):
        row = next(r for r in self.client.call('x:Account/get', {})['list'] if r['id'] == reader['id'])
        if (row.get('memberGroupIds') or {}).get(box['id']) or any(reader['id'] in (f.get('shareWith') or {}) for f in self.folders(box)):
            raise RuntimeError('still there')

    def give(self, one):
        """Refused here too, whatever the business system says: only a person's own mailbox and a plain shared one open, and only for a person."""
        what, pair = f'{one["login"]} {one["mailbox"]}', [one['login_id'], one['mailbox_id']]
        reader, box = (self.by_id.get(i) for i in pair)
        read_only = one.get('read_only') is not False
        if not reader or not box or reader is box or address(reader) != one['login'] or address(box) != one['mailbox']:
            self.failed.append(f'not there: {what}')
        elif self.kinds[reader['id']] != 'person' or self.kinds[box['id']] != ('person' if read_only else 'shared'):
            self.failed.append(f'refused, no ordinary mailbox: {what}')
            self.take(one)
        else:
            self.state['gone'] = [g for g in self.state['gone'] if g != pair]
            if not any([g['login_id'], g['mailbox_id']] == pair for g in self.state['given']):
                self.state['given'].append({k: one[k] for k in ('login', 'mailbox', 'login_id', 'mailbox_id')})
                self.keep()       # written first: what is given and forgotten would never be taken away
            if read_only:
                self.step(f'share: {what}', lambda: self.share(reader, box, True))
            elif not (reader.get('memberGroupIds') or {}).get(box['id']):
                self.step(f'member: {what}', lambda: self.member(reader, box, True))

    def everything(self):
        answered = True
        try:
            if self.unsure:
                raise self.unsure
            answer = ask(self.profile, {address(row): {'id': row['id'], 'kind': self.kinds[row['id']]} for row in self.rows}, self.members(), self.state['gone'])
        except Exception as error:  # noqa: BLE001 - the last answer counts
            self.failed.append(f'no new answer: {type(error).__name__}')
            answered, answer = False, {'open': self.state['open'], 'remove': []}
        if answer.get('refused'):
            self.failed.append(f'the business system did not believe the list of accounts: {answer["refused"]}')
        over = [one for one in answer['open'] if one.get('until') and self.now >= one['until']]
        wanted = [one for one in answer['open'] if one not in over]
        pair = lambda one: (one['login_id'], one['mailbox_id'])
        pairs = {pair(one) for one in wanted}
        away = {pair(one): one for one in [*self.state['given'], *over, *answer['remove']] if pair(one) not in pairs}
        if answered:
            asked = {pair(one) for one in answer['remove']}
            self.state['gone'] = [g for g in self.state['gone'] if tuple(g) in asked]      # the rest was understood
            self.state['open'] = wanted
            self.keep()
        for one in away.values():
            self.take(one)
        if not self.unsure:
            try:
                mailbox_left.apply(self, answer.get('left'))
            except Exception as error:  # noqa: BLE001 - what is open and what is over goes on
                self.failed.append(f'who has left: {type(error).__name__}')
        for one in wanted:
            if not one.get('found') and not self.unsure:       # was there before us: it stays as it is
                self.give(one)

    def close(self):
        for one in list(self.state['given']):
            self.take(one)
        self.state['open'] = []
        self.keep()
        mailbox_left.close(self)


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
