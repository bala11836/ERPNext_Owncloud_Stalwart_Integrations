#!/usr/bin/env python3
"""Keep a copy of the record of what administrators do on another server, and tell the owner when it does not fit (P398).

  admin_record_copy.py CONFIG

Run every hour by `deployment/admin-record-copy.timer.example`; the config is `deployment/admin-record-copy.example.json`. Each
run fetches the lines that are new and adds them to one file a month. The lines are sealed: this server cannot read them, and an
administrator of the ERP cannot reach them here. It looks for four things and mails the owner, once for each:
- a day without its closing line, also when the ERP has not answered or its scheduler stands still ("missing");
- numbers with a hole, or fewer lines there than we hold ("changed");
- lines that read differently today from what they were when they were copied: 50,000 old lines are fetched again at every run, so
  that a year of them is compared within a day, again and again ("changed"; every break counts, one told before does not);
- a record that no longer goes on from our last line: the ERP was put back to an earlier day or began anew ("changed"). What we
  hold then moves into a folder of its own, `before-<time>`, and the copy starts again from the first line there is.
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
COMPARED = 50_000   # old lines a run, 1,000 a call; the ERP allows 600 calls an hour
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
        self.state = {'seq': 0, 'began': None, 'closed': None, 'again': 0, 'series': None, 'told': []}
        if os.path.exists(self.path):
            with open(self.path, encoding='utf-8') as handle:
                self.state.update(json.load(handle))

    def save(self):
        with open(self.path + '.new', 'w', encoding='utf-8') as handle:
            json.dump(self.state, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(self.path + '.new', self.path)

    def months(self, folder=''):
        return sorted(n for n in os.listdir(os.path.join(self.folder, folder)) if re.fullmatch(r'\d{4}-\d\d\.jsonl', n))

    def start_again(self, now):
        kept = os.path.join(self.folder, f'before-{now:%Y%m%dT%H%M%SZ}')
        os.makedirs(kept, exist_ok=True)
        for name in self.months():
            os.replace(os.path.join(self.folder, name), os.path.join(kept, name))
        self.state.update(seq=0, began=now.date().isoformat(), closed=None, again=0, series=None)
        self.save()

    def forget(self, before):
        for folder in ['', *(n for n in os.listdir(self.folder) if n.startswith('before-'))]:
            for name in self.months(folder):
                if name[:7] < before:
                    os.remove(os.path.join(self.folder, folder, name))
            if folder and not os.listdir(os.path.join(self.folder, folder)):
                os.rmdir(os.path.join(self.folder, folder))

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


def runs(numbers):
    """Numbers that follow each other as one break, as in admin_record/rules.py."""
    found = []
    for number in sorted(set(numbers)):
        if found and found[-1][1] == number - 1:
            found[-1][1] = number
        else:
            found.append([number, number])
    return [f'changed:{first}:{last}' for first, last in found]


def not_told(problems, told):
    """{key: sentence} of what the owner has not heard of, a part of a break told before not either."""
    known = sorted([int(n) for n in key.split(':')[1:]] for key in told if re.fullmatch(r'changed:\d+:\d+', key))
    new = {}
    for key, text in problems:
        if re.fullmatch(r'changed:\d+:\d+', key):
            first, last = map(int, key.split(':')[1:])
            for a, b in known:
                first = b + 1 if a <= first <= b else first
            if first <= last:
                new[key] = text
        elif key not in told:
            new[key] = text
    return new


def goes_on(copy, page):
    """Whether the record there still has our last line. `page`: what comes after the line before it."""
    seq = copy.state['seq']
    if page['last'] < seq or None not in (page.get('series'), copy.state['series']) and page['series'] != copy.state['series']:
        return False
    there = {line['seq']: line for line in page['lines']}.get(seq)
    return seq < page['first'] or there == copy.held(seq - 1, 1).get(seq)


def run(config, get=fetch, now=None):
    """The problems found, as [(key, sentence)]; the copy and its state are written."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    copy, problems = Copy(config['folder']), []
    state = copy.state
    state['began'] = state['began'] or now.date().isoformat()
    page, broken = None, []
    try:
        if state['seq'] and not goes_on(copy, get(config, state['seq'] - 1)):
            problems.append((f'changed:series:{state["seq"]}:{now:%Y%m%d%H%M%S}', CHANGED))
            copy.start_again(now)
        while True:
            page = get(config, state['seq'])
            state['series'] = page.get('series') or state['series']
            lines = [line for line in page['lines'] if line['seq'] > state['seq']]
            if not lines:
                break
            expected = state['seq'] + 1 if state['seq'] else lines[0]['seq']
            for line in lines:
                if line['seq'] != expected:
                    broken += [expected, line['seq'] - 1]
                expected = line['seq'] + 1
                if line.get('day'):
                    state['closed'] = max(state['closed'] or '', line['day'])
            copy.add(lines)
            copy.save()
        # A part of the old lines again, going round.
        start = max(state['again'], page['first'] - 1)
        ours, reached = copy.held(start, COMPARED), start
        while ours and reached < max(ours):
            theirs = {line['seq']: line for line in get(config, reached)['lines']}
            until = max(theirs, default=max(ours))
            broken += [n for n, line in ours.items() if n >= page['first'] and reached < n <= until and theirs.get(n) != line]
            reached = until
        state['again'] = max(ours) if len(ours) >= COMPARED else 0
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        pass   # not reached: the days below say so when it lasts
    problems += [(key, CHANGED) for key in runs(broken)]
    due = (now - datetime.timedelta(hours=LATE)).date() - datetime.timedelta(days=1)
    day = datetime.date.fromisoformat(state['closed']) + datetime.timedelta(days=1) if state['closed'] else \
        datetime.date.fromisoformat(state['began'])
    if day <= due:   # the first missing one; the next is told on its own day
        problems.append((f'missing:{due}', MISSING.format(day=day_text(str(due)))))
    if page:
        keep = datetime.timedelta(days=max(LEAST_DAYS, int(page.get('keep_days') or 0)) + 31)
        copy.forget((now.date() - keep).isoformat()[:7])
    copy.save()
    return copy, problems


def main(argv, get=fetch, send=None, now=None):
    try:
        with open(argv[0], encoding='utf-8') as handle:
            config = json.load(handle)
        copy, problems = run(config, get, now)
        new = not_told(problems, copy.state['told'])
        if new:
            if send is None:
                from host_check import Environment
                send = Environment().send_mail
            said = list(dict.fromkeys(new.values()))
            send(config['alert'], said[0], '\n\n'.join(said))
            copy.state['told'] = (copy.state['told'] + list(new))[-5000:]   # only when the mail went out
            copy.save()
        print('told' if new else 'ok')
        return 0
    except Exception as error:  # noqa: BLE001 - one fixed line: an answer or a path could name the site
        print('ERROR the copy could not be checked: ' + type(error).__name__)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
