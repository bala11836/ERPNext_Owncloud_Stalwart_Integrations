"""What a fault report of a PC may hold (P198; docs/guides/fault-logs.md). No Frappe here.

A report holds fixed codes, numbers and times, never a word of the client's own log. So no password, address, file name, title or
typed text can be in one: a code that is not in `events.json` is kept as `other`, and anything else that is not in its form is
refused. The only text is `tech`: sentences of drivers and of the browser engine, each through `tech.clean`, on the PC and again here.
Written with AI assistance (Claude).
"""
import datetime
import hashlib
import json
import re
from pathlib import Path

from erpnext_drive_integrations.fault_logs import tech

DOCUMENT = 'pc-fault-v1'
BODY_MOST = 80 * 1024        # the call's body: the report as text, escaped, with its signature
REPORT_MOST = 32 * 1024
DAYS_MOST = 7                # older than this it says nothing about today
EVENTS_MOST, BEFORE_SECONDS = 200, 600
# Each class has an allowance of its own, so a website that hangs all day never keeps a frozen screen away: reports an hour and a day of one PC (and of
# one person's tickets), and new problems a day of one PC (or person) and of all PCs of one kind of client. So nobody floods the administrators.
ALLOWED = {'serious': (6, 30, 5, 20), 'other': (6, 30, 5, 20), 'website': (2, 6, 2, 5)}
IDS_KEPT = 400               # days: longer than any log, so a report that was taken once is not taken again after its log is deleted
CLIENTS = ('thin', 'windows')
HANGS = ('screen_frozen', 'page_hung')         # all that a report from the private browser may be about
PRIVATE = ('personal_started', 'personal_ended')      # never kept: with all that came before the end they are dropped
LOGS_READ = 5                # so many of the last logs are compared for what came just before
KINDS = ('screen_frozen', 'page_hung', 'page_crashed', 'program_crashed', 'graphics_crashed', 'helper_crashed', 'out_of_memory',
         'start_failed', 'sign_in_failed', 'update_failed', 'network_drops', 'box_waits')
PARTS = ('screen', 'desk', 'editor', 'drive', 'mail', 'chat', 'documents', 'browser', 'rights', 'sign_in', 'start', 'update', 'network',
         'node', 'graphics', 'program', 'unknown')
MODES = ('work', 'personal', 'none')
NUMBERS = {'again': 9999, 'up_s': 366 * 86400}
MEMORY = ('total_mb', 'free_mb', 'app_mb')
MOST = 2 ** 31 - 1
FIELDS = {'v', 'id', 'client', 'name', 'version', 'at', 'now', 'kind', 'part', 'mode', 'again', 'up_s'}
MAY = {'machine_key', 'mem', 'log', 'tech'}
ID = re.compile(r'[0-9a-f]{32}')
NAME = re.compile(r'[a-z][a-z0-9-]{0,62}')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,39}')
MOMENT = '%Y-%m-%dT%H:%M:%SZ'
EVENTS = json.loads(Path(__file__).with_name('events.json').read_text(encoding='utf-8'))['events']
OTHER = 'other'
JUST_BEFORE = 120            # seconds: an event this close to the fault can be named as what happened before it
SAME = 3                     # so many reports must agree before it is named
# Kinds that are mailed at once when so many PCs (a setting) meet them in this time (hours).
SERIOUS = {'screen_frozen': 1, 'program_crashed': 1, 'start_failed': 1, 'sign_in_failed': 1, 'update_failed': 24}
SERIOUS_ONE_PC, ONE_PC_HOURS = 'screen_frozen', 24      # and when one PC meets this so often (a setting) in a day


class Refused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def signed_text(origin, report):
    return '\n'.join((DOCUMENT, origin, hashlib.sha256(report.encode('utf-8')).hexdigest())).encode('utf-8')


def read(report):
    """The report's object, not yet checked: enough to see which PC says it is speaking."""
    if not isinstance(report, str):
        raise Refused('bad_request')
    try:
        if len(report.encode('utf-8')) > REPORT_MOST:
            raise Refused('too_big')
        found = json.loads(report)
    except (ValueError, RecursionError):
        raise Refused('bad_request') from None
    if not isinstance(found, dict):
        raise Refused('bad_request')
    return found


def _whole(value, most, least=0):
    if type(value) is not int or not least <= value <= most:
        raise Refused('bad_request')
    return value


def _moment(text):
    try:
        if not isinstance(text, str):
            raise ValueError
        return datetime.datetime.strptime(text, MOMENT)
    except ValueError:
        raise Refused('bad_request') from None


def _form(pattern, value):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused('bad_request')
    return value


def _one(value, allowed):
    if not isinstance(value, str) or value not in allowed:
        raise Refused('bad_request')
    return value


def kind_class(kind, part):
    return 'serious' if kind in SERIOUS else 'website' if part == 'browser' else 'other'


def _private(rows):
    """The seconds before the fault at which the private session ended, 0 when it had not: what is as old as that, or older, is dropped. None when
    none was there."""
    ended, began = ([r['s'] for r in rows if r['e'] == code] for code in reversed(PRIVATE))
    if began and (not ended or min(began) <= min(ended)):
        return 0
    return min(ended) if ended else None


def _log(rows):
    if not isinstance(rows, list) or len(rows) > EVENTS_MOST:
        raise Refused('bad_request')
    out = []
    for row in rows:
        if not isinstance(row, dict) or not {'s', 'e'} <= set(row) <= {'s', 'e', 'n'} or not isinstance(row['e'], str):
            raise Refused('bad_request')
        entry = {'s': _whole(row['s'], BEFORE_SECONDS), 'e': row['e'] if row['e'] in EVENTS or row['e'] in PRIVATE else OTHER}
        if 'n' in row and entry['e'] != OTHER:
            entry['n'] = _whole(row['n'], MOST)
        out.append(entry)
    return sorted(out, key=lambda e: -e['s'])


def _tech(rows):
    """A line that does not pass is left out without a word of it; the report itself still counts."""
    if not isinstance(rows, list) or len(rows) > tech.LINES_MOST:
        raise Refused('bad_request')
    out = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'s', 'f', 't'} or not isinstance(row['f'], str):
            raise Refused('bad_request')
        seconds, line = _whole(row['s'], BEFORE_SECONDS), tech.clean(row['f'], row['t'])
        if line:
            out.append({'s': seconds, 'f': row['f'], 't': line})
    return sorted(out, key=lambda e: -e['s'])


def check(found):
    """What is kept of a report, `ago` seconds after the fault. Personal: only that it happened."""
    if not FIELDS <= set(found) <= FIELDS | MAY or type(found['v']) is not int or found['v'] != 1:
        raise Refused('bad_request')
    ago = (_moment(found['now']) - _moment(found['at'])).total_seconds()
    if ago > DAYS_MOST * 86400:
        raise Refused('too_old')
    kept = {'report_id': _form(ID, found['id']), 'client': _one(found['client'], CLIENTS), 'version': _form(VERSION, found['version']),
            'kind': _one(found['kind'], KINDS), 'part': _one(found['part'], PARTS), 'mode': _one(found['mode'], MODES),
            'ago': max(0, int(ago)), **{key: _whole(found[key], most) for key, most in NUMBERS.items()}}
    if kept['mode'] == 'personal':
        if kept['kind'] not in HANGS:
            raise Refused('bad_request')
        return {**kept, 'part': 'browser', 'up_s': 0, 'memory': None, 'log': [], 'tech': []}
    memory = found.get('mem')
    if memory is not None:
        if not isinstance(memory, dict) or not set(memory) <= set(MEMORY):
            raise Refused('bad_request')
        memory = {key: _whole(value, MOST) for key, value in memory.items()}
    log, lines = _log(found.get('log', [])), _tech(found.get('tech', []))
    since = _private(log)
    if since is not None:
        log, lines = ([e for e in rows if e['s'] < since] for rows in (log, lines))
    return {**kept, 'memory': memory or None, 'log': log, 'tech': lines}


def just_before(logs):
    """The events that stand just before the fault in every one of these logs, the closest first; none for fewer than three."""
    if len(logs) < SAME:
        return []
    close = [{e['e']: e['s'] for e in log if e['s'] <= JUST_BEFORE and EVENTS[e['e']][1]} for log in logs]     # the last of each code is the closest
    shared = set.intersection(*(set(one) for one in close))
    if 'second_document' in shared:
        shared.discard('document_opened')
    return sorted(shared, key=lambda code: (max(one[code] for one in close), code))[:2]
