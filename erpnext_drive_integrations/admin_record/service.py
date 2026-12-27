"""The record of what administrators do (P398): one sealed line each, chained to the one before.

A line holds who, when (UTC), from which address, which call, the kind and name of the record or report, the answer's code and
how many rows; never what was in it. It is written straight to its table: no role has a right on it, its text is encrypted and
each line carries a keyed mark over the line before, so a line changed, taken out or put in shows. The state (last number, last
mark, what was told) is one sealed row with a copy in the sign-in registry outside the database, so lines cut off at the end or
a database put back to an earlier day show too.

Other modules call `refused` and `note`; the hook `admin_record_window` names functions that say whether a migration window is
open for a person.
"""
import base64
import contextlib
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone

import frappe

from erpnext_drive_integrations.admin_record import rules
from erpnext_drive_integrations.custom_hr import owner_recovery, owner_rules, ownership

HELD = 'admin_record_acts'
ROW = 'state'
FIRST = {'rev': 0, 'seq': 0, 'chain': '', 'anchor': [0, ''], 'began': None, 'closed': None, 'first_day': None, 'verified': None,
         'told': [], 'untold': [], 'mailed_week': None, 'on_week': None, 'report_on': False}
STAMP = '%Y-%m-%d %H:%M:%S'


# ---------- sealed ----------

def _box():
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(ownership.secret('admin-record-seal'))))


def _seal(value):
    return _box().encrypt(json.dumps(value, separators=(',', ':'), default=str).encode()).decode()


def _open(sealed):
    from cryptography.fernet import InvalidToken
    try:
        return json.loads(_box().decrypt(str(sealed or '').encode()))
    except (InvalidToken, ValueError):
        return None


def mark(before, seq, at, day, sealed):
    text = '|'.join((before, str(seq), str(at), str(day or ''), sealed))
    return hmac.new(ownership.secret('admin-record-chain').encode(), text.encode(), hashlib.sha256).hexdigest()


# ---------- the state ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS admin_record (site TEXT PRIMARY KEY, rev INTEGER NOT NULL, sealed TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS admin_record_waiting (site TEXT NOT NULL, sealed TEXT NOT NULL)')
        yield db


def _copy():
    try:
        with _registry() as db:
            row = db.execute('SELECT sealed FROM admin_record WHERE site=?', (frappe.local.site,)).fetchone()
        return _open(row['sealed']) if row else None
    except Exception:  # noqa: BLE001 - the row in the database counts then
        return None


def _keep_copy(state):
    from erpnext_drive_integrations.portal import sso
    if not sso.enabled():   # a site without the sign-in service has no registry
        return
    try:
        with _registry() as db:
            db.execute('INSERT INTO admin_record (site, rev, sealed) VALUES (?, ?, ?) ON CONFLICT(site) DO UPDATE SET '
                       'rev=excluded.rev, sealed=excluded.sealed WHERE excluded.rev>=admin_record.rev',
                       (frappe.local.site, state['rev'], _seal(state)))
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The copy of the state of the administrators record was not written')


def _state(lock=False):
    """The newer of the row and its copy: a row put back older, emptied or taken away does not count. With neither, the numbers
    go on after the last line, and the check says what does not fit."""
    found = frappe.db.sql(f'SELECT `sealed` FROM `tab{rules.STATE}` WHERE name=%s' + (' FOR UPDATE' if lock else ''), (ROW,))
    states = [s for s in (_open(found[0][0]) if found else None, _copy()) if s]
    if states:
        return dict(json.loads(json.dumps(FIRST)), **max(states, key=lambda s: s['rev']))
    state = json.loads(json.dumps(FIRST))
    last = frappe.db.sql(f'SELECT `seq`, `chain`, `at` FROM `tab{rules.LINE}` ORDER BY `seq` DESC LIMIT 1')
    if last:
        state.update(seq=last[0][0], chain=last[0][1], began=rules.shown(last[0][2])[:10])
    return state


def setup():
    """After an install and every migrate: the one row, and Frappe's own log days at their least."""
    if not frappe.db.sql(f'SELECT name FROM `tab{rules.STATE}` WHERE name=%s', (ROW,)):
        now = _utc().strftime(STAMP)
        frappe.db.sql(f'INSERT INTO `tab{rules.STATE}` (name, creation, modified, owner, modified_by, `sealed`) '
                      'VALUES (%s, %s, %s, %s, %s, %s)', (ROW, now, now, 'Administrator', 'Administrator', _seal(_state())))
    frappe.get_doc('Log Settings').save(ignore_permissions=True)   # guards.log_settings lifts what is too short


@contextlib.contextmanager
def _change():
    """The one way to write: the state's row is locked, so the lines of requests at the same moment stand one after the other.
    A transaction of its own, ended here; whoever calls it has ended theirs."""
    state = _state(lock=True)
    before = json.dumps(state, sort_keys=True)
    yield state
    changed = json.dumps(state, sort_keys=True) != before
    if changed:
        state['rev'] += 1
        frappe.db.sql(f'UPDATE `tab{rules.STATE}` SET `sealed`=%s, modified=%s WHERE name=%s', (_seal(state), _utc().strftime(STAMP), ROW))
    frappe.db.commit()
    if changed:
        _keep_copy(state)


def _utc():
    return ownership.now().astimezone(timezone.utc).replace(tzinfo=None)


def _local(at=None):
    at = at or ownership.now()
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(ownership.zone())


def _line(state, content, day=None):
    at = _utc().strftime(STAMP)
    sealed, seq = _seal(content), state['seq'] + 1
    chain = mark(state['chain'], seq, at, day, sealed)
    frappe.db.sql(f'INSERT INTO `tab{rules.LINE}` (name, creation, modified, owner, modified_by, `seq`, `at`, `day`, `sealed`, `chain`) '
                  'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
                  (f'{seq:012d}', at, at, 'Administrator', 'Administrator', seq, at, day, sealed, chain))
    state.update(seq=seq, chain=chain, began=state['began'] or at[:10])


# ---------- what other modules and the hooks call ----------

def watched(user=None):
    """Whether this session's acts are written down: an administrator's (by the owner's record; by the role while that cannot be
    read), the built-in account's, and those of a session opened as somebody else."""
    from erpnext_drive_integrations.custom_hr import administrators
    user = user or frappe.session.user
    if not user or user == 'Guest':
        return False
    if user == 'Administrator' or _behind():
        return True
    state = ownership.readable()
    return owner_rules.among(user, state['admins']) if state else administrators.ADMIN_ROLE in set(frappe.get_roles(user))


def _behind():
    data = getattr(frappe.session, 'data', None)
    return data.get('impersonated_by') if hasattr(data, 'get') else None


def _held():
    held = getattr(frappe.local, HELD, None)
    if held is None:
        held = []
        setattr(frappe.local, HELD, held)
    return held


def note(kind, what='other', call='', doctype=None, name=None, rows=None, code=None, case=None, user=None):
    """Keep one act; it is written when the request or job has ended, also when that was refused and rolled back."""
    word = lambda value: str(value)[:140] if value not in (None, '') else None
    _held().append({'kind': kind, 'what': what if what in rules.WHATS else 'other', 'call': word(call), 'type': word(doctype),
                    'name': word(name), 'rows': rows, 'code': word(code), 'case': word(case), 'user': user or frappe.session.user})


def refused(what=None, doctype=None, name=None, code=None, call=None):
    """For a guard that says no: call it just before the refusal. `what`: one of rules.WHATS; None finds it from `doctype`."""
    if watched():
        note('refused', what or rules.PRIVATE.get(doctype) or 'other', call, doctype, name, code=code)


def tampering(call, doctype=None, name=None):
    """Somebody tried to touch the records, their guard or the report: written, and the owner is told at once."""
    note('tamper', 'records', call, doctype, name)


def _window(user):
    for path in frappe.get_hooks('admin_record_window') or []:
        found = frappe.get_attr(path)(user)
        if found:
            return str(found)[:140]
    return None


def after_request(response=None, request=None):
    """Every answer. Costs next to nothing for people who are not administrators."""
    if not getattr(frappe.local, 'db', None):
        return
    if request is not None and watched():
        status = getattr(response, 'status_code', 200)
        act = rules.act(request.method, request.path, frappe.local.form_dict or {}, status, _single)
        if act and act['what'] == 'other' and (getattr(frappe.local, 'response', None) or {}).get('code') == 'owner_only':
            act['what'] = 'owner'
        if act and not (act['kind'] == 'refused' and any(a['kind'] in ('refused', 'tamper') for a in _held())):
            answer = getattr(frappe.local, 'response', None) or {}
            if act['rows'] is None and act['kind'] in ('open', 'list', 'export'):
                act['rows'] = rules.rows(answer)
            note(act['kind'], act['what'], act['call'], act['type'], act['name'], act['rows'], answer.get('code') or status)
    flush()


def after_job(method=None, kwargs=None, result=None, **_):
    """A job somebody asked for runs as that person; the scheduler's own work is nobody's."""
    if frappe.session.user != 'Administrator' and watched():
        act = rules.act('POST', f'/api/method/{method}', {}, 200)
        if act:
            note(act['kind'], act['what'], act['call'])
    flush()


def _single(doctype):
    try:
        return bool(frappe.get_meta(doctype).issingle)
    except Exception:  # noqa: BLE001 - no such kind of record
        return False


def _again(act):
    """The same refused try, or the same record opened again, within a minute (a page that asks by itself)."""
    if act['kind'] not in ('refused', 'open', 'list', 'tamper'):
        return False
    same = json.dumps([act[k] for k in ('user', 'kind', 'call', 'type', 'name', 'code')])
    key = 'admin_record:' + hashlib.sha256(same.encode()).hexdigest()
    if frappe.cache.get_value(key):
        return True
    frappe.cache.set_value(key, 1, expires_in_sec=rules.AGAIN_SECONDS)
    return False


def flush():
    """Write what was kept. The work it tells of has ended (done or rolled back); this is a transaction of its own."""
    held = getattr(frappe.local, HELD, None) or []
    setattr(frappe.local, HELD, None)
    acts = [a for a in held if not _again(a)]
    if not acts:
        return
    now = _utc().strftime(STAMP)
    whole = [{k: v for k, v in dict(a, address=getattr(frappe.local, 'request_ip', None), behind=_behind(), happened=now,
                                    window=_window(a['user'])).items() if v not in (None, '')} for a in acts]
    if frappe.flags.get('read_only'):   # maintenance: the database takes nothing
        _wait(whole)
    else:
        try:
            _write(whole)
        except Exception:  # noqa: BLE001 - never lost: kept outside the database until the next job
            frappe.db.rollback()
            _wait(whole)
    # Every try is a line; the owner's mail is one in ten minutes for each person, so a program that tries does not flood it.
    for user in sorted({a['user'] for a in acts if a['kind'] == 'tamper'}):
        if not frappe.cache.get_value(f'admin_record:alarm:{user}'):
            frappe.cache.set_value(f'admin_record:alarm:{user}', 1, expires_in_sec=600)
            tell_owner([rules.text('tamper', name=ownership.full_name(user), moment=rules.moment(_local()))])


def _write(acts):
    with _change() as state:
        for each in acts:
            _line(state, each)


def _wait(acts):
    with _registry() as db:
        db.executemany('INSERT INTO admin_record_waiting (site, sealed) VALUES (?, ?)', [(frappe.local.site, _seal(a)) for a in acts])


def _waiting():
    """Lines kept outside the database while it could not take them."""
    from erpnext_drive_integrations.portal import sso
    if not sso.enabled():
        return
    with _registry() as db:
        rows = db.execute('SELECT rowid, sealed FROM admin_record_waiting WHERE site=? ORDER BY rowid', (frappe.local.site,)).fetchall()
    if rows:
        _write([each for each in (_open(r['sealed']) for r in rows) if each])
        with _registry() as db:
            db.executemany('DELETE FROM admin_record_waiting WHERE rowid=?', [(r['rowid'],) for r in rows])


# ---------- the owner hears ----------

def _address(user):
    state = ownership.readable()
    if state and state['owner'] and owner_rules.one_account(state['owner']['user'], user) and state['private'].get('mail'):
        return state['private']['mail']
    return frappe.db.get_value('User', user, 'email') or user


def _send(sentences, bell):
    users = ownership.users()
    for user in users if bell else ():
        for each in sentences:
            frappe.get_doc({'doctype': 'Notification Log', 'subject': owner_rules.bell(each), 'for_user': user, 'type': 'Alert',
                            'link': '/admin-report'}).insert(ignore_permissions=True)
    # Straight to the mail server: Frappe's list of sent mails is open to administrators.
    return bool(users) and all([owner_recovery._send(_address(user), sentences[0], '\n\n'.join(sentences)) for user in users])


def tell_owner(sentences, bell=True):
    """Now, to the owner's own address and in the Desk; a mail that cannot go out waits in the state for the next job."""
    try:
        sent = _send(sentences, bell)
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        sent = False
    if not frappe.flags.get('read_only'):
        frappe.db.commit()
        if not sent:
            with _change() as state:
                state['untold'] = (state['untold'] + [sentences])[-50:]
    return sent


# ---------- the days, the check, what is too old ----------

def tick():
    """Every ten minutes, a job of the scheduler."""
    frappe.db.commit()
    _waiting()
    today, one = _utc().date(), timedelta(days=1)
    with _change() as state:
        untold, state['untold'] = state['untold'], []
        began = date.fromisoformat(state['began']) if state['began'] else today
        last = date.fromisoformat(state['closed']) if state['closed'] else began - one
        while last < today - one:
            last += one
            count = frappe.db.sql(f'SELECT COUNT(*) FROM `tab{rules.LINE}` WHERE `at`>=%s AND `at`<%s AND `day` IS NULL',
                                  (f'{last} 00:00:00', f'{last + one} 00:00:00'))[0][0]
            # The number in the mail is the start of the last mark before the closing line.
            _line(state, {'kind': 'day', 'count': count, 'number': state['chain'][:12]}, day=str(last))
            state.update(closed=str(last), first_day=state['first_day'] or str(last))
        state['began'] = str(began)
    for sentences in untold:
        tell_owner(sentences, bell=False)
    if state['verified'] != str(today):
        _daily(today)
    if state['report_on'] and state['mailed_week'] != str(rules.monday(_local().date())):
        _weekly()


def _daily(today):
    problems = verify()
    with _change() as state:
        new = [p for p in problems if p not in state['told']]
        state['told'] = (state['told'] + new)[-400:]
        state['verified'] = str(today)
    missing = [p.partition(':')[2] for p in new if p.startswith('missing:')]
    if new:
        tell_owner([rules.text('missing', day=rules.day_text(day)) for day in missing[:7]] or [rules.text('changed')])
    else:
        _purge(today)


def _lines(after, until, size=2000):
    while True:
        found = frappe.db.sql(f'SELECT `seq`, `at`, `day`, `sealed`, `chain` FROM `tab{rules.LINE}` WHERE `seq`>%s AND `seq`<=%s '
                              f'ORDER BY `seq` LIMIT {int(size)}', (after, until))
        for seq, at, day, sealed, chain in found:
            yield seq, rules.shown(at), str(day)[:10] if day else None, sealed, chain
            after = seq
        if len(found) < size:
            return


def verify():
    """What does not fit: 'missing:<day>' for a day without its closing line, 'changed:<number>' for the first line of a break.
    Reads every line. Nobody can make a fitting mark without the server's key."""
    with _change() as state:   # locked for a moment, so the copy is not ahead of the lines read next
        pass
    problems, days = [], set()
    seq, chain = state['anchor']
    for each, at, day, sealed, found in _lines(seq, state['seq']):
        if each != seq + 1 or found != mark(chain, each, at, day, sealed):
            problems.append(f'changed:{seq + 1}')
        if day:
            days.add(day)
        seq, chain = each, found
    if (seq, chain) != (state['seq'], state['chain']):
        problems.append(f'changed:{seq + 1}')
    if state['first_day'] and state['closed']:
        day = date.fromisoformat(state['first_day'])
        while str(day) <= state['closed']:
            if str(day) not in days:
                problems.append(f'missing:{day}')
            day += timedelta(days=1)
    return list(dict.fromkeys(problems))


def keep_days():
    return rules.keep_days(frappe.conf.get('admin_record_keep_days'))


def _purge(today):
    """Up to and with the closing line of the last day that is old enough."""
    with _change() as state:
        cut = today - timedelta(days=keep_days() + 1)
        found = frappe.db.sql(f'SELECT `seq`, `chain`, `day` FROM `tab{rules.LINE}` WHERE `day`<%s ORDER BY `seq` DESC LIMIT 1', (str(cut),))
        if found:
            seq, chain, day = found[0]
            frappe.db.sql(f'DELETE FROM `tab{rules.LINE}` WHERE `seq`<=%s', (seq,))
            state.update(anchor=[seq, chain], first_day=str(date.fromisoformat(str(day)[:10]) + timedelta(days=1)))


# ---------- the report ----------

def acts(first, until):
    """The opened lines from the local day `first` until before `until`, `at` in the site's time."""
    bounds = [datetime(d.year, d.month, d.day, tzinfo=ownership.zone()).astimezone(timezone.utc).strftime(STAMP) for d in (first, until)]
    for at, sealed in frappe.db.sql(f'SELECT `at`, `sealed` FROM `tab{rules.LINE}` WHERE `at`>=%s AND `at`<%s AND `day` IS NULL '
                                    'ORDER BY `seq`', tuple(bounds)):
        line = _open(sealed)
        if line:
            yield dict(line, at=_local(datetime.strptime(line.get('happened') or rules.shown(at), STAMP)))


def last_week():
    return rules.monday(_local().date()) - timedelta(weeks=1)


def report(first):
    """One page for each administrator of that week."""
    from erpnext_drive_integrations.custom_hr import administrators
    state, by = _state(), {}
    for each in acts(first - timedelta(weeks=rules.EARLIER_WEEKS), first + timedelta(weeks=1)):
        by.setdefault(each['user'], []).append(each)
    people = {u for u, found in by.items() if any(a['at'].date() >= first for a in found)} | set(administrators.holders())
    since = date.fromisoformat(state['began']) if state['began'] else None
    pages = []
    for name, user in sorted((ownership.full_name(u), u) for u in people):
        found = rules.page(by.get(user, []), first, since)
        pages.append({'title': f'{name}, {rules.week_text(first)}', 'parts': [{'heading': h, 'lines': t} for h, t in found.items()],
                      'nothing': None if found else rules.text('nothing', name=name),
                      'too_little': rules.text('too_little') if rules.whole_weeks(first, since) < rules.ENOUGH_WEEKS else None})
    for path in frappe.get_hooks('admin_record_pages') or []:      # another module's page of the same form
        pages += frappe.get_attr(path)(first)
    return pages


def report_on():
    return _state()['report_on']


def waits_for_monday():
    """Turned on this week: the first report comes on Monday."""
    return _state()['on_week'] == str(rules.monday(_local().date()))


def _weekly():
    """Monday's mail: nobody's name and nothing anybody did; the check number of each day, to hold against the copy outside."""
    this = rules.monday(_local().date())
    with _change() as state:
        if state['mailed_week'] == str(this) or not state['report_on']:
            return
        state['mailed_week'] = str(this)
    numbers = []
    for day, sealed in frappe.db.sql(f'SELECT `day`, `sealed` FROM `tab{rules.LINE}` WHERE `day`>=%s AND `day`<%s ORDER BY `seq`',
                                     (str(this - timedelta(weeks=1)), str(this))):
        line = _open(sealed) or {}
        numbers.append(rules.text('numbers', day=rules.day_text(str(day)[:10]), count=line.get('count'), number=line.get('number')))
    tell_owner([rules.text('monday'), *numbers], bell=False)
    for user in ownership.users():
        frappe.get_doc({'doctype': 'Notification Log', 'subject': rules.text('monday'), 'for_user': user, 'type': 'Alert',
                        'link': '/admin-report'}).insert(ignore_permissions=True)
    frappe.db.commit()


def switch(on):
    """The owner's switch (api.py asks who it is). The next mail is that of the coming Monday."""
    note('setting', 'records', 'admin_record.switch')
    with _change() as state:
        was, state['report_on'] = state['report_on'], bool(on)
        if on and not was:
            state['mailed_week'] = state['on_week'] = str(rules.monday(_local().date()))
    if bool(on) != was:
        tell_owner([rules.text('turned_on' if on else 'turned_off')])


# ---------- the copy outside ----------

def lines_after(seq, size=1000):
    """The next lines as they stand, sealed, for the copy on another server."""
    state = _state()
    return {'lines': [dict(zip(('seq', 'at', 'day', 'sealed', 'chain'), each)) for each, _ in
                      zip(_lines(seq, state['seq'], size), range(size))],
            'last': state['seq'], 'first': state['anchor'][0] + 1, 'closed': state['closed'], 'keep_days': keep_days()}


def read_copy(path):
    """On the server only (bench): print the lines of a file of the copy, opened, one JSON a line; what does not open is said."""
    if not ownership.console():
        raise frappe.PermissionError
    with open(path, encoding='utf-8') as lines:
        for each in map(json.loads, lines):
            print(json.dumps(dict({'seq': each['seq'], 'at': each['at'], 'day': each['day']}, **(_open(each['sealed']) or {'unreadable': True}))))
