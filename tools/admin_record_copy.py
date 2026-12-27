#!/usr/bin/env python3
"""Keep a copy of the record of what administrators do on another server, and tell the owner when it does not fit (P398).

  admin_record_copy.py CONFIG

Run every hour by `deployment/admin-record-copy.timer.example`; the config is `deployment/admin-record-copy.example.json`. Each
run fetches the lines that are new and adds them to one file a month. The lines are sealed: this server cannot read them, and an
administrator of the ERP cannot reach them here. It looks for three things and mails the owner, once for each:
- a day without its closing line, also when the ERP has not answered or its scheduler stands still ("missing");
- numbers with a hole, or fewer lines there than we hold ("changed");
- lines that read differently today from what they were when they were copied: a part of the old lines is fetched again at every
  run, so that all of them are compared again and again ("changed").
Prints one word (`ok`, `told`) or one fixed ERROR line. Standard library only, Python 3.9 or newer.
"""
import datetime
import http.client
import json
import os
import re
import socket
import ssl
import sys
import urllib.parse

HEADER = 'X-Admin-Record-Token'
LEAST_DAYS = 180
LATE = 2          # hours after midnight UTC by which yesterday must be closed
MISSING = 'The record of {day} is missing. Call the person who runs the server.'
CHANGED = 'The records about administrators were changed. Call the person who runs the server.'


def fetch(config, after):
    """One page of lines from the ERP, over a verified connection."""
    url = urllib.parse.urlsplit(config['url'])
    with open(config['token_file'], encoding='ascii') as handle:
        token = handle.read().strip()
    connection = http.client.HTTPSConnection(url.hostname, url.port or 443, timeout=60, context=ssl.create_default_context())
    if config.get('address'):   # the private address, with the certificate still checked for the name
        connect = socket.create_connection
        connection._create_connection = lambda where, *more, **kw: connect((config['address'], where[1]), *more, **kw)
    try:
        connection.request('GET', f'{url.path}?after={int(after)}', headers={HEADER: token, 'Accept': 'application/json'})
        answer = connection.getresponse()
        body = answer.read()
        if answer.status != 200:
            raise OSError(f'HTTP {answer.status}')
        return json.loads(body)['message']
    finally:
        connection.close()


def day_text(day):
    day = datetime.date.fromisoformat(day)
    return f'{day.day} {day:%B}'


class Copy:
    def __init__(self, folder):
        self.folder, self.path = folder, os.path.join(folder, 'state.json')
        self.state = {'seq': 0, 'began': None, 'closed': None, 'again': 0, 'told': []}
        if os.path.exists(self.path):
            with open(self.path, encoding='utf-8') as handle:
                self.state.update(json.load(handle))

    def save(self):
        with open(self.path + '.new', 'w', encoding='utf-8') as handle:
            json.dump(self.state, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(self.path + '.new', self.path)

    def months(self):
        return sorted(n for n in os.listdir(self.folder) if re.fullmatch(r'\d{4}-\d\d\.jsonl', n))

    def held(self, after, count):
        """Up to `count` of our own lines after a number, {number: line}."""
        found = {}
        for name in self.months():
            with open(os.path.join(self.folder, name), encoding='utf-8') as handle:
                for text in handle:
                    try:
                        line = json.loads(text)
                    except ValueError:   # a run that was cut off while writing; the line was fetched again after it
                        continue
                    if line['seq'] > after and line['seq'] not in found:
                        found[line['seq']] = line
                        if len(found) >= count:
                            return found
        return found

    def add(self, lines):
        by_month = {}
        for line in lines:
            by_month.setdefault(line['at'][:7], []).append(line)
        for month, group in by_month.items():
            with open(os.path.join(self.folder, f'{month}.jsonl'), 'a', encoding='utf-8') as handle:
                handle.write('\n' + '\n'.join(json.dumps(each, separators=(',', ':')) for each in group))
                handle.flush()
                os.fsync(handle.fileno())
        self.state['seq'] = lines[-1]['seq']


def run(config, get=fetch, now=None):
    """The problems found, as [(key, sentence)]; the copy and its state are written."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    copy, problems = Copy(config['folder']), []
    state = copy.state
    state['began'] = state['began'] or now.date().isoformat()
    page = None
    try:
        while True:
            page = get(config, state['seq'])
            if page['last'] < state['seq']:
                problems.append((f'changed:last:{state["seq"]}', CHANGED))
            lines = [line for line in page['lines'] if line['seq'] > state['seq']]
            if not lines:
                break
            expected = state['seq'] + 1 if state['seq'] else lines[0]['seq']
            for line in lines:
                if line['seq'] != expected:
                    problems.append((f'changed:{expected}', CHANGED))
                expected = line['seq'] + 1
                if line.get('day'):
                    state['closed'] = max(state['closed'] or '', line['day'])
            copy.add(lines)
            copy.save()
        # A part of the old lines again, going round.
        start = max(state['again'], page['first'] - 1)
        ours, theirs = copy.held(start, 1000), {line['seq']: line for line in get(config, start)['lines']}
        highest = max(theirs, default=0)
        for number, line in ours.items():
            if number >= page['first'] and (theirs.get(number, line) != line or (number not in theirs and number < highest)):
                problems.append((f'changed:{number}', CHANGED))
                break
        state['again'] = max(ours) if len(ours) >= 1000 else 0
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        pass   # not reached: the days below say so when it lasts
    due = (now - datetime.timedelta(hours=LATE)).date() - datetime.timedelta(days=1)
    day = datetime.date.fromisoformat(state['closed']) + datetime.timedelta(days=1) if state['closed'] else \
        datetime.date.fromisoformat(state['began'])
    if day <= due:   # the first missing one; the next is told on its own day
        problems.append((f'missing:{due}', MISSING.format(day=day_text(str(due)))))
    if page:
        keep = datetime.timedelta(days=max(LEAST_DAYS, int(page.get('keep_days') or 0)) + 31)
        for name in copy.months():
            if name[:7] < (now.date() - keep).isoformat()[:7]:
                os.remove(os.path.join(copy.folder, name))
    copy.save()
    return copy, problems


def main(argv, get=fetch, send=None, now=None):
    try:
        with open(argv[0], encoding='utf-8') as handle:
            config = json.load(handle)
        copy, problems = run(config, get, now)
        new = {key: text for key, text in problems if key not in copy.state['told']}
        if new:
            if send is None:
                from host_check import Environment
                send = Environment().send_mail
            said = list(dict.fromkeys(new.values()))
            send(config['alert'], said[0], '\n\n'.join(said))
            copy.state['told'] = (copy.state['told'] + list(new))[-400:]   # only when the mail went out
            copy.save()
        print('told' if new else 'ok')
        return 0
    except Exception as error:  # noqa: BLE001 - one fixed line: an answer or a path could name the site
        print('ERROR the copy could not be checked: ' + type(error).__name__)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
