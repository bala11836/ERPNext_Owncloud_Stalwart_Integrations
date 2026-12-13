"""Who may open the Personal profile on a thin client, when, and the session log's plain rules (P236; owner,
13 December 2026). No Frappe here: the settings arrive as plain values and every answer is computed from them, so the
rules are unit-tested as they run.

The thin client offers two profiles at its start screen: **Work** (the Desk, as always) and **Personal** (a sealed,
wiped-after-use browser). Personal is off by default and opened only after a company sign-in, which records who used
the company's connection and when. The admin decides, in one settings screen (Thin Client Profile Settings):

- whether Personal is offered at all: the general switch, then a rule per company, then per site (the most specific
  wins);
- for whom: everyone (the default), unless a rule for one of the person's roles says "Not allowed"; a rule for the
  person wins over the roles' (owner: "allow personal profiles for certain users (default to allow)");
- when: no restriction by default; a time window (days, from, to; overnight allowed) per company, site, role or person,
  the most specific wins (owner: "in certain time only (default - not restricted)"). Times are the thin client's own
  local time.

The session log keeps one row per session of either profile: who, which thin client, which site, which profile, the
start, the end, the duration and how it ended. Never the sites visited, page titles or anything typed.

Written with AI assistance (Claude).
"""
import base64
import datetime
import hashlib
import hmac
import json
import re

# key: (default, lowest, highest, what it is). The defaults live here and nowhere else.
SETTINGS = {
    'idle_minutes': (10, 2, 60, 'No key or mouse input in Personal for this long ends it and wipes it.'),
    'retention_days': (90, 30, 365, 'Session log rows older than this are deleted by a daily job.'),
}
PERSONAL_ENABLED_DEFAULT = False         # the company switch: off until the admin turns it on
EXTENSIONS_MAX = 200
SITE_MAX = 80
STALE_MINUTES = 30        # an open session not heard from for this long is closed as "unknown" (hourly job)
LIVE_MINUTES = 15         # "On Personal now" lists open Personal sessions heard from within this time
CLOCK_AHEAD_SECONDS = 120
CLOCK_BEHIND_SECONDS = 86400

PROFILES = ('work', 'personal')
PROFILE_NAMES = {'work': 'Work', 'personal': 'Personal'}
END_REASONS = ('sign-out', 'idle', 'restart', 'time-window', 'unknown')
KINDS = ('start', 'beat', 'end')
LEVELS = ('Company', 'Site', 'Role', 'Person')
DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
SESSION_ID = re.compile(r'^[0-9a-f]{32}$')
DEVICE = re.compile(r'^[a-z][a-z0-9-]{0,62}$')
EXTENSION_ID = re.compile(r'^[a-p]{32}$')
TZ_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_+\-]{0,30}(/[A-Za-z0-9_+\-]{1,30}){0,2}$')
TICKET_DOMAIN = b'thinclient-session-ticket-v1'


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide and the README."""

    def __init__(self, message, code='tc_setting_out_of_range'):
        super().__init__(message)
        self.code = code


class Refused(Exception):
    """A call refused for a reason the Desk shows the person (`code`, `message`)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


# ---------- values ----------

def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip('-').isdigit():
        return int(value.strip())
    return None


def _lines(text):
    if isinstance(text, (list, tuple)):
        items = text
    else:
        items = re.split(r'[\n,]', str(text or ''))
    return [str(i).strip() for i in items if str(i).strip()]


def minutes(value):
    """A time of day as minutes after midnight: "HH:MM", "HH:MM:SS", a timedelta or a time. None when empty;
    ValueError when it is not a time."""
    if value in (None, ''):
        return None
    if isinstance(value, datetime.timedelta):
        total = int(value.total_seconds())
        if not 0 <= total < 86400:
            raise ValueError('not a time of day')
        return total // 60
    if isinstance(value, datetime.time):
        return value.hour * 60 + value.minute
    match = re.fullmatch(r'(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?', str(value).strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59 or int(match.group(3) or 0) > 59:
        raise ValueError('not a time of day')
    return int(match.group(1)) * 60 + int(match.group(2))


def days(text):
    """The days a window starts on: a comma list of Mon..Sun (any case). Empty: every day (None). ValueError for
    anything else."""
    items = _lines(text)
    if not items:
        return None
    out = set()
    for item in items:
        name = item[:1].upper() + item[1:].lower()
        if name not in DAYS:
            raise ValueError(item)
        out.add(DAYS.index(name))
    return frozenset(out)


def window(day_text, start, end):
    """A window {'days', 'start', 'end'} from the screen's three fields, or None when from and to are both empty (no
    restriction at this level). Raises SettingError (tc_bad_time, tc_bad_days)."""
    try:
        a, b = minutes(start), minutes(end)
    except ValueError:
        raise SettingError('From and To must be times of day, such as 09:00.', 'tc_bad_time') from None
    if a is None and b is None:
        if _lines(day_text):
            raise SettingError('Days need a From and a To time.', 'tc_bad_time')
        return None
    if a is None or b is None:
        raise SettingError('A time window needs both From and To.', 'tc_bad_time')
    if a == b:
        raise SettingError('From and To must differ (a window from 22:00 to 06:00 runs overnight).', 'tc_bad_time')
    try:
        d = days(day_text)
    except ValueError as exc:
        raise SettingError(f'Days must be a comma list of Mon, Tue, Wed, Thu, Fri, Sat, Sun ("{exc}" is not).',
                           'tc_bad_days') from None
    return {'days': d, 'start': a, 'end': b}


def _choice(value):
    """A rule's Personal column: 'Allowed' True, 'Not allowed' False, empty None (no say at this level)."""
    text = str(value or '').strip().lower()
    return True if text == 'allowed' else False if text == 'not allowed' else None


def _key(level, value):
    value = str(value or '').strip()
    return value.lower() if level in ('Site', 'Person') else value


# ---------- the settings screen ----------

def check(values, devices=(), personal_rules=(), role_exists=None, user_exists=None):
    """Refuse what the settings screen must not save. values: the single's fields; devices and personal_rules: the two
    tables' rows (dicts). role_exists and user_exists: callables, when the site can say (None: not checked)."""
    for key, (_default, low, high, _what) in SETTINGS.items():
        raw = values.get(key)
        if raw in (None, ''):
            continue
        number = _number(raw)
        if number is None:
            raise SettingError(f'{key} must be a whole number from {low} to {high}.', 'tc_setting_not_a_number')
        if not low <= number <= high:
            raise SettingError(f'{key} must be from {low} to {high}; {number} is outside.')
    window(values.get('personal_days'), values.get('personal_from'), values.get('personal_to'))
    for role in _lines(values.get('log_reader_roles')):
        if role_exists is not None and not role_exists(role):
            raise SettingError(f'Log readers: there is no role "{role}".', 'tc_bad_role')
    lists = {}
    for field in ('extensions_allowed', 'extensions_blocked'):
        ids = _lines(values.get(field))
        if len(ids) > EXTENSIONS_MAX:
            raise SettingError(f'{field}: at most {EXTENSIONS_MAX} extension IDs.', 'tc_bad_extension_id')
        for ext in ids:
            if not EXTENSION_ID.match(ext):
                raise SettingError(f'{field}: "{ext[:40]}" is not an extension ID (32 letters a to p).',
                                   'tc_bad_extension_id')
        lists[field] = set(ids)
    both = lists['extensions_allowed'] & lists['extensions_blocked']
    if both:
        raise SettingError(f'An extension cannot be both allowed and blocked: {sorted(both)[0]}.',
                           'tc_bad_extension_id')
    seen = set()
    for row in devices or ():
        device = str(row.get('device') or '').strip()
        site = str(row.get('site') or '').strip()
        if not DEVICE.match(device):
            raise SettingError(f'"{device[:40]}" is not a thin client name (as the Devices page shows it).',
                               'tc_bad_device')
        if device in seen:
            raise SettingError(f'The thin client {device} is listed twice.', 'tc_bad_device')
        seen.add(device)
        if not 1 <= len(site) <= SITE_MAX:
            raise SettingError(f'The thin client {device} needs a site name of 1 to {SITE_MAX} characters.',
                               'tc_bad_device')
    seen = set()
    for row in personal_rules or ():
        level = str(row.get('applies_to') or '').strip()
        value = str(row.get('value') or '').strip()
        if level not in LEVELS or not value or len(value) > 140:
            raise SettingError('Each rule needs "Applies to" (Company, Site, Role or Person) and a value.',
                               'tc_setting_out_of_range')
        if (level, _key(level, value)) in seen:
            raise SettingError(f'There are two rules for {level} "{value}".', 'tc_duplicate_rule')
        seen.add((level, _key(level, value)))
        if level == 'Role' and role_exists is not None and not role_exists(value):
            raise SettingError(f'There is no role "{value}".', 'tc_bad_role')
        if level == 'Person' and user_exists is not None and not user_exists(value):
            raise SettingError(f'There is no user "{value}".', 'tc_bad_user')
        if str(row.get('personal') or '') not in ('', 'Allowed', 'Not allowed'):
            raise SettingError('Personal must be empty, Allowed or Not allowed.', 'tc_setting_out_of_range')
        window(row.get('days'), row.get('from_time'), row.get('to_time'))


def clean(values, devices=(), personal_rules=()):
    """The settings in force. A stored value out of range falls back to its default; a row that does not pass the
    checks is left out (it cannot be saved that way; this guards rows written some other way)."""
    values = values or {}
    out = {}
    for key, (default, low, high, _what) in SETTINGS.items():
        number = _number(values.get(key))
        out[key] = number if number is not None and low <= number <= high else default
    enabled = _number(values.get('personal_enabled'))
    out['personal_enabled'] = bool(enabled) if enabled is not None else PERSONAL_ENABLED_DEFAULT
    try:
        out['window'] = window(values.get('personal_days'), values.get('personal_from'), values.get('personal_to'))
    except SettingError:
        out['window'] = None
    out['log_reader_roles'] = _lines(values.get('log_reader_roles'))
    allowed = [e for e in _lines(values.get('extensions_allowed')) if EXTENSION_ID.match(e)][:EXTENSIONS_MAX]
    blocked = [e for e in _lines(values.get('extensions_blocked')) if EXTENSION_ID.match(e)][:EXTENSIONS_MAX]
    out['extensions_allowed'] = [e for e in allowed if e not in blocked]
    out['extensions_blocked'] = blocked
    out['devices'] = {}
    for row in devices or ():
        device, site = str(row.get('device') or '').strip(), str(row.get('site') or '').strip()
        if DEVICE.match(device) and 1 <= len(site) <= SITE_MAX and device not in out['devices']:
            out['devices'][device] = {'site': site, 'company': str(row.get('company') or '').strip()}
    out['rules'] = {}
    for row in personal_rules or ():
        level, value = str(row.get('applies_to') or '').strip(), str(row.get('value') or '').strip()
        if level not in LEVELS or not value:
            continue
        try:
            win = window(row.get('days'), row.get('from_time'), row.get('to_time'))
        except SettingError:
            continue
        out['rules'].setdefault((level, _key(level, value)), {'personal': _choice(row.get('personal')), 'window': win})
    return out


# ---------- time windows ----------

def is_open(win, now):
    """(open, ends) for a window at `now`, an aware datetime in the thin client's own time zone. ends: the aware
    datetime when the window closes, or None when there is no window (always open)."""
    if win is None:
        return True, None
    tz = now.tzinfo
    today = now.date()
    at = now.hour * 60 + now.minute
    start, end, on = win['start'], win['end'], win['days']

    def starts(day):
        return on is None or day.weekday() in on

    def moment(day, mins):
        return datetime.datetime.combine(day, datetime.time(mins // 60, mins % 60), tzinfo=tz)

    if start < end:
        if starts(today) and start <= at < end:
            return True, moment(today, end)
        return False, None
    # overnight: from start on the day it starts until end the next morning
    if starts(today) and at >= start:
        return True, moment(today + datetime.timedelta(days=1), end)
    yesterday = today - datetime.timedelta(days=1)
    if starts(yesterday) and at < end:
        return True, moment(today, end)
    return False, None


def _unix(moment):
    return int(moment.timestamp()) if moment is not None else None


def _rule(s, level, value):
    return s['rules'].get((level, _key(level, value))) if value else None


def _place(s, device):
    return s['devices'].get(device) or {'site': '', 'company': ''}


def _switch(s, place):
    for level, value in (('Site', place['site']), ('Company', place['company'])):
        rule = _rule(s, level, value)
        if rule and rule['personal'] is not None:
            return rule['personal']
    return s['personal_enabled']


def _place_window(s, place):
    for level, value in (('Site', place['site']), ('Company', place['company'])):
        rule = _rule(s, level, value)
        if rule and rule['window'] is not None:
            return rule['window']
    return s['window']


def offer(s, device, now):
    """Before anyone signs in: whether the thin client shows Personal at its start screen. Only the general switch,
    the company and the site (the person is not known yet). until: when the window in force closes (unix seconds)."""
    place = _place(s, device)
    if not _switch(s, place):
        return {'personal': False, 'until': None}
    is_on, ends = is_open(_place_window(s, place), now)
    return {'personal': bool(is_on), 'until': _unix(ends) if is_on else None}


def decide(s, device, user, roles, now):
    """After the company sign-in: may this person open Personal on this thin client now? Returns ends_at (unix seconds
    when the window in force closes, or None: no window). Raises Refused with tc_personal_off,
    tc_personal_not_for_you or tc_personal_outside_hours."""
    place = _place(s, device)
    if not _switch(s, place):
        raise Refused('tc_personal_off', 'Personal is not offered on this computer.')
    person = _rule(s, 'Person', user)
    role_rules = [r for r in (_rule(s, 'Role', role) for role in roles or ()) if r]
    if person and person['personal'] is not None:
        allowed = person['personal']
    else:
        allowed = not any(r['personal'] is False for r in role_rules)
    if not allowed:
        raise Refused('tc_personal_not_for_you', 'Personal is not open to you. Ask your administrator.')
    if person and person['window'] is not None:
        is_on, ends = is_open(person['window'], now)
    elif any(r['window'] is not None for r in role_rules):
        open_ends = [is_open(r['window'], now) for r in role_rules if r['window'] is not None]
        ends_list = [e for on, e in open_ends if on]
        is_on, ends = bool(ends_list), (max(ends_list) if ends_list else None)
    else:
        is_on, ends = is_open(_place_window(s, place), now)
    if not is_on:
        raise Refused('tc_personal_outside_hours', 'Personal is not open at this hour.')
    return _unix(ends)


def policy(s, device, user, roles, now):
    """What the thin client applies to a running Personal session (the answer to its start and every beat): the idle
    time, when the window closes, the extension lists, and whether the person may still use it."""
    try:
        ends, allowed = decide(s, device, user, roles, now), True
    except Refused as exc:
        ends, allowed = None, False
        if exc.code == 'tc_personal_outside_hours':
            ends = _unix(now)       # the window has closed: the thin client ends the session now (time-window)
    return {'allowed': allowed, 'idle_minutes': s['idle_minutes'], 'ends_at': ends,
            'extensions_allowed': list(s['extensions_allowed']), 'extensions_blocked': list(s['extensions_blocked'])}


def may_read(roles, s):
    """Who may read the session log: System Manager, and the roles the admin named."""
    roles = set(roles or ())
    return 'System Manager' in roles or bool(roles & set(s['log_reader_roles']))


# ---------- requests ----------

def check_request(profile, session_id, device):
    if profile not in PROFILES:
        raise Refused('tc_bad_request', 'profile must be work or personal')
    if not isinstance(session_id, str) or not SESSION_ID.match(session_id):
        raise Refused('tc_bad_request', 'session_id must be 32 lower-case hex digits')
    if not isinstance(device, str) or not DEVICE.match(device):
        raise Refused('tc_bad_request', 'device is not a thin client name')


def tz_name(text):
    """A time zone name as the thin client sends it (Area/City), or '' when it does not look like one."""
    return text if isinstance(text, str) and TZ_NAME.match(text) and '..' not in text else ''


def zone(name):
    """The time zone for a name, or None when it is not one this server knows. UTC needs no time zone database."""
    name = tz_name(name)
    if not name:
        return None
    if name in ('UTC', 'Etc/UTC', 'Etc/GMT', 'GMT'):
        return datetime.timezone.utc
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(name)
    except Exception:  # noqa: BLE001 - an unknown name, or no time zone database: the caller falls back
        return None


# ---------- the ticket ----------

def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _unb64(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def ticket_key(secret):
    """The ticket key: the site's own secret, domain-separated so it is used for nothing else."""
    raw = secret.encode('utf-8') if isinstance(secret, str) else bytes(secret)
    return hmac.new(raw, TICKET_DOMAIN, hashlib.sha256).digest()


def make_ticket(key, session_id, user, profile, device, tz, issued):
    body = json.dumps({'s': session_id, 'u': user, 'p': profile, 'd': device, 'z': tz, 't': int(issued)},
                      separators=(',', ':'), sort_keys=True).encode('utf-8')
    mac = hmac.new(key, b'v1.' + body, hashlib.sha256).digest()
    return 'v1.' + _b64(body) + '.' + _b64(mac)


def read_ticket(key, ticket):
    """The ticket's contents when its signature is ours; Refused tc_bad_ticket otherwise."""
    try:
        if not isinstance(ticket, str) or len(ticket) > 2048:
            raise ValueError
        version, body64, mac64 = ticket.split('.')
        if version != 'v1':
            raise ValueError
        body = _unb64(body64)
        if not hmac.compare_digest(_unb64(mac64), hmac.new(key, b'v1.' + body, hashlib.sha256).digest()):
            raise ValueError
        data = json.loads(body.decode('utf-8'))
        check_request(data['p'], data['s'], data['d'])
        if not isinstance(data['u'], str) or not data['u']:
            raise ValueError
        return data
    except (ValueError, KeyError, TypeError, Refused, UnicodeDecodeError):
        raise Refused('tc_bad_ticket', 'not a ticket from this server') from None


# ---------- the session log ----------

def clamp_at(at, start, now):
    """The thin client's time for an event, kept within a day before the session's start and two minutes ahead of the
    server's clock."""
    at = _number(at)
    if at is None:
        raise Refused('tc_bad_request', 'at must be a whole number of seconds')
    low = (start if start is not None else now) - CLOCK_BEHIND_SECONDS
    return max(low, min(at, now + CLOCK_AHEAD_SECONDS))


def apply_event(row, kind, at, reason, now):
    """The session row after one event from the thin client (row: a dict with started, last_seen, ended, reason,
    status; unix seconds). Every event may come more than once (the thin client sends again until it gets an answer):
    the result is the same. Returns the changed row (a new dict)."""
    if kind not in KINDS:
        raise Refused('tc_bad_request', 'kind must be start, beat or end')
    row = dict(row)
    at = clamp_at(at, row.get('started'), now)
    if kind == 'end':
        if reason not in END_REASONS:
            raise Refused('tc_bad_request', 'reason must be one of ' + ', '.join(END_REASONS))
    if row.get('status') == 'ended':
        # once ended it stays as it was, except a session the server closed as "unknown" (not heard from, or a new
        # session on the same thin client): the thin client's own end, when it arrives, replaces it
        if kind == 'end' and reason != 'unknown' and row.get('reason') == 'unknown' and row.get('closed_by_server'):
            row.update(ended=max(at, row.get('started') or at), reason=reason, closed_by_server=False)
            row['last_seen'] = max(row.get('last_seen') or at, at)
            row['duration'] = max(0, row['ended'] - (row.get('started') or row['ended']))
        return row
    if kind == 'start':
        row['started'] = min(row['started'], at) if row.get('started') is not None else at
    row['last_seen'] = max(row.get('last_seen') or at, at)
    if kind == 'end':
        row.update(status='ended', ended=max(at, row.get('started') or at), reason=reason, closed_by_server=False)
    if row.get('status') == 'ended' and row.get('ended') is not None and row.get('started') is not None:
        row['duration'] = max(0, row['ended'] - row['started'])
    return row


def stale(rows, now, minutes_=STALE_MINUTES):
    """The open rows not heard from for `minutes_`: each closed as unknown at its last word."""
    out = []
    for row in rows:
        if row.get('status') == 'open' and row.get('last_seen') is not None and now - row['last_seen'] >= minutes_ * 60:
            out.append(dict(row, status='ended', ended=row['last_seen'], reason='unknown', closed_by_server=True,
                            duration=max(0, row['last_seen'] - (row.get('started') or row['last_seen']))))
    return out


def live(rows, now, minutes_=LIVE_MINUTES):
    """"On Personal now": open Personal sessions heard from within `minutes_`, oldest first."""
    out = [r for r in rows if r.get('status') == 'open' and r.get('profile') == 'Personal'
           and r.get('last_seen') is not None and now - r['last_seen'] < minutes_ * 60]
    return sorted(out, key=lambda r: r.get('started') or 0)


def period_bounds(period, now):
    """[start, end) of today or this week (Monday first) at `now`, an aware datetime; unix seconds."""
    day = now.date()
    if period == 'week':
        day -= datetime.timedelta(days=day.weekday())
        length = 7
    elif period == 'day':
        length = 1
    else:
        raise Refused('tc_bad_request', 'period must be day or week')
    start = datetime.datetime.combine(day, datetime.time(0, 0), tzinfo=now.tzinfo)
    end = datetime.datetime.combine(day + datetime.timedelta(days=length), datetime.time(0, 0), tzinfo=now.tzinfo)
    return int(start.timestamp()), int(end.timestamp())


def totals(rows, start, end, now):
    """Seconds per person and profile within [start, end): each session clipped to the period; an open one counts to
    its last word (or now, if that is sooner)."""
    out = {}
    for r in rows:
        begin = r.get('started')
        if begin is None:
            continue
        finish = r.get('ended') if r.get('status') == 'ended' else min(now, max(r.get('last_seen') or begin, begin))
        if finish is None:
            continue
        seconds = max(0, min(finish, end) - max(begin, start))
        if not seconds:
            continue
        person = out.setdefault(r['user'], {'user': r['user'], 'full_name': r.get('full_name') or r['user'],
                                            'Work': 0, 'Personal': 0})
        person[r.get('profile') if r.get('profile') in ('Work', 'Personal') else 'Work'] += seconds
    return sorted(out.values(), key=lambda p: (-(p['Work'] + p['Personal']), p['user']))


def purge_before(now, retention_days):
    """Rows that started before this (unix seconds) are deleted; the retention is kept within 30 to 365 days."""
    _default, low, high, _what = SETTINGS['retention_days']
    days_ = _number(retention_days)
    days_ = days_ if days_ is not None and low <= days_ <= high else SETTINGS['retention_days'][0]
    return now - days_ * 86400
