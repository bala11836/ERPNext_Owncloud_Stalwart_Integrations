"""The record of what administrators do (P398): one sealed line each, chained to the one before.

A line holds who, when (UTC), from which address, which call, the kind and name of the record or report, the answer's code and
how many rows; never what was in it. It is written straight to its table: no role has a right on it, its text is encrypted and
each line carries a keyed mark over the line before, so a line changed, taken out or put in shows. The state (last number, last
mark, what was told) is one sealed row with a copy in the sign-in registry outside the database, so lines cut off at the end or
a database put back to an earlier day show too.

An act that takes something away, gives rights or takes data out is written before it starts too, so one whose request was killed
is not lost. Other modules call `refused` and `note`; the hook `admin_record_window` names functions that say whether a migration window is
open for a person.
"""
import base64
import contextlib
import functools
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import date, datetime, timedelta, timezone

import frappe

from erpnext_drive_integrations.admin_record import rules, sources
from erpnext_drive_integrations.custom_hr import owner_recovery, owner_rules, ownership

HELD = 'admin_record_acts'
WHO, ASKED, BEGUN = 'admin_record_who', 'admin_record_asked', 'admin_record_begun'
ROW = 'state'
HOLD, OVERLAP = 600, 86400   # an event of another part is taken when it is ten minutes old, and asked for again for a day
BROKEN, DAMAGED = 'line_broken', 'line_damaged'   # a part says its own record is broken; an event that cannot be read. Neither has a sentence
AT_ONCE = 200   # lines written while everybody else's next line waits
FIRST = {'rev': 0, 'seq': 0, 'chain': '', 'anchor': [0, ''], 'began': None, 'closed': None, 'first_day': None, 'verified': None,
         'series': None, 'told': [], 'untold': [], 'mailed_week': None, 'on_week': None, 'report_on': False,
         'warned': [], 'taken': {}, 'takes': 0, 'broken': []}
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
        db.execute('CREATE TABLE IF NOT EXISTS admin_record_counted (site TEXT NOT NULL, slot INTEGER NOT NULL, key TEXT NOT NULL, '
                   'number INTEGER NOT NULL, sealed TEXT NOT NULL, PRIMARY KEY (site, slot, key))')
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
    copy = _copy()   # first: a slow registry must not hold the row that everybody's next line waits for
    found = frappe.db.sql(f'SELECT `sealed` FROM `tab{rules.STATE}` WHERE name=%s' + (' FOR UPDATE' if lock else ''), (ROW,))
    states = [s for s in (_open(found[0][0]) if found else None, copy) if s]
    if states:
        return dict(json.loads(json.dumps(FIRST)), **max(states, key=lambda s: s['rev']))
    state = json.loads(json.dumps(FIRST))
    last = frappe.db.sql(f'SELECT `seq`, `chain`, `at` FROM `tab{rules.LINE}` ORDER BY `seq` DESC LIMIT 1')
    if last:
        state.update(seq=last[0][0], chain=last[0][1], began=rules.shown(last[0][2])[:10])
    return state


def setup():
    """After an install and every migrate: the one row, Frappe's own log days at their least, and its door for AI tools shut (its
    own default is open)."""
    if not frappe.db.sql(f'SELECT name FROM `tab{rules.STATE}` WHERE name=%s', (ROW,)):
        now = _utc().strftime(STAMP)
        frappe.db.sql(f'INSERT INTO `tab{rules.STATE}` (name, creation, modified, owner, modified_by, `sealed`) '
                      'VALUES (%s, %s, %s, %s, %s, %s)', (ROW, now, now, 'Administrator', 'Administrator', _seal(_state())))
    _least_days()
    if frappe.get_meta('System Settings').has_field('enable_mcp'):
        frappe.db.set_single_value('System Settings', 'enable_mcp', 0)


def _least_days():
    """The days of our logs, by a save of Frappe's own list (guards.log_settings lifts what is too short). A row of a record type that is gone,
    left by a removed app, would refuse that save and end the update half done: it goes, with one line in the error log. The others stay."""
    settings = frappe.get_doc('Log Settings')
    gone = [row for row in settings.get('logs_to_clear') or [] if not (row.get('ref_doctype') and frappe.db.exists('DocType', row.get('ref_doctype')))]
    for row in gone:
        settings.remove(row)
    settings.save(ignore_permissions=True)
    if gone:
        frappe.log_error(title='Log Settings: rows of record types that are gone were removed',
                         message=', '.join(str(row.get('ref_doctype') or '(empty)') for row in gone))


def start_again():
    """On the server only, on a test site whose data was just replaced (tools/restore_test_data.py): the lines and both states are
    of another site or another day. Production has no such call: a restore there is told to the owner."""
    if not ownership.console() or os.environ.get('CLOUD_DEPLOYMENT_TIER') != 'test' or frappe.conf.get('cloud_test_copy') is not True:
        raise frappe.PermissionError
    from erpnext_drive_integrations.portal import sso
    if sso.enabled():
        with _registry() as db:
            for table in ('admin_record', 'admin_record_waiting', 'admin_record_counted'):
                db.execute(f'DELETE FROM {table} WHERE site=?', (frappe.local.site,))
    for table in (rules.LINE, rules.STATE):
        frappe.db.sql(f'DELETE FROM `tab{table}`')
    setup()
    frappe.db.commit()


@contextlib.contextmanager
def _change():
    """The one way to write: the state's row is locked, so the lines of requests at the same moment stand one after the other.
    Locked only from reading the row to the commit below: no other table, no mail, no registry and no long reading in the block.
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
    state.update(seq=seq, chain=chain, began=state['began'] or at[:10], series=state['series'] or secrets.token_hex(8))


# ---------- what other modules and the hooks call ----------

def _behind():
    data = getattr(frappe.session, 'data', None)
    return data.get('impersonated_by') if hasattr(data, 'get') else None


def _who():
    """(account, who is behind it) as the request or job began: code that goes on as `Administrator` hides nobody. Somebody who
    signed in during the request counts as themselves."""
    user, behind = getattr(frappe.local, WHO, None) or (None, None)
    return (user, behind) if user not in (None, '', 'Guest') else (frappe.session.user, _behind())


def _began():
    setattr(frappe.local, WHO, (frappe.session.user, _behind()))
    setattr(frappe.local, ASKED, None)
    setattr(frappe.local, BEGUN, None)


def watched(user=None):
    """Whether this session's acts are written down: an administrator's (by the owner's record; by the role while that cannot be
    read), the built-in account's, and those of a session opened as somebody else."""
    from erpnext_drive_integrations.custom_hr import administrators
    who, behind = _who()
    user = user or who
    if not user or user == 'Guest':
        return False
    if user == 'Administrator' or behind:
        return True
    state = ownership.readable()
    return owner_rules.among(user, state['admins']) if state else administrators.ADMIN_ROLE in set(frappe.get_roles(user))


def _held():
    held = getattr(frappe.local, HELD, None)
    if held is None:
        held = []
        setattr(frappe.local, HELD, held)
    return held


def note(kind, what='other', call='', doctype=None, name=None, rows=None, code=None, case=None, user=None, **more):
    """Keep one act; it is written when the request or job has ended, also when that was refused and rolled back."""
    word = lambda value: str(value)[:140] if value not in (None, '') else None
    _held().append({'kind': kind, 'what': what if what in rules.WHATS else 'other', 'call': word(call), 'type': word(doctype),
                    'name': word(name), 'rows': rows, 'code': word(code), 'case': word(case), 'user': user or _who()[0], **more})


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


def before_request():
    """The last of auth_hooks: the caller is known and the act has not begun. Kept for everybody: who it is. For an administrator:
    what was asked, and a line now where the act takes away, gives rights or takes out."""
    try:
        _began()
        if not getattr(frappe.local, 'db', None) or not watched():
            return
        request = frappe.local.request
        asked = (request.method, request.path, dict(frappe.local.form_dict or {}))   # the call may change its own copy
        setattr(frappe.local, ASKED, asked)
        act = _act(asked, 200)
        if act and act['kind'] in rules.BEFORE:
            begun = secrets.token_hex(8)
            _store([dict(act, user=_who()[0], begun=begun, intent=True)])
            setattr(frappe.local, BEGUN, begun)
        _follow_jobs()
    except Exception:  # noqa: BLE001 - the record never stops the work; after_request writes the act all the same
        frappe.log_error(title='An act of an administrator was not written before it began')


def _act(asked, status):
    return rules.act(*asked, status, _single, _personal_report)


def after_request(response=None, request=None):
    """Every answer, before any other hook: a failure here must not keep the others from their work."""
    try:
        _answered(response, request)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='An act of an administrator was not written')


def _answered(response, request):
    """Costs next to nothing for people who are not administrators."""
    if not getattr(frappe.local, 'db', None):
        return
    if request is not None and watched():
        status = getattr(response, 'status_code', 200)
        asked = getattr(frappe.local, ASKED, None) or (request.method, request.path, frappe.local.form_dict or {})
        act = _act(asked, status)
        answer = getattr(frappe.local, 'response', None) or {}
        if act and act['what'] == 'other' and answer.get('code') == 'owner_only':
            act['what'] = 'owner'
        if act and not (act['kind'] == 'refused' and any(a['kind'] in ('refused', 'tamper') for a in _held())):
            if act['rows'] is None and act['kind'] in ('open', 'list', 'export'):
                act['rows'] = rules.rows(answer)
            kind = act.pop('kind')
            note(kind, act.pop('what'), act.pop('call'), act.pop('type'), act.pop('name'), act.pop('rows'),
                 answer.get('code') or status, **act, asked=asked if kind in ('open', 'list') else None)
    flush()


def before_job(method=None, kwargs=None, transaction_type=None, **_):
    """Whose job it is, before its code goes on as somebody else."""
    _began()
    try:
        if frappe.session.user != 'Administrator' and watched():
            _follow_jobs()
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The jobs an administrator starts are not followed')


def after_job(method=None, kwargs=None, result=None, **_):
    """A job somebody asked for runs as that person; the scheduler's own work is nobody's."""
    if _who()[0] != 'Administrator' and watched():
        _note_job(method, kwargs)
    flush()


def _note_job(method, kwargs, **more):
    form = {key: value for key, value in (kwargs if isinstance(kwargs, dict) else {}).items() if key != 'cmd'}
    act = rules.act('POST', f'/api/method/{method}', form, 200, _single, _personal_report)
    if act:
        note(act['kind'], act['what'], act['call'], act['type'], act['name'], act['rows'], **more)


def _follow_jobs():
    """Frappe does not keep who queued a job that runs as `Administrator`. So the queue says it to this record, from the first
    request of an administrator in this process on; for everybody else that is one comparison."""
    from rq import Queue
    plain = Queue.enqueue_call
    if getattr(plain, 'follows', False):
        return

    @functools.wraps(plain)
    def enqueue_call(self, *args, **more):
        try:
            _queued(more.get('kwargs'))
        except Exception:  # noqa: BLE001 - the job goes on
            pass
        return plain(self, *args, **more)
    enqueue_call.follows = True
    Queue.enqueue_call = enqueue_call


def _queued(job):
    if isinstance(job, dict) and job.get('user') == 'Administrator' and \
            (getattr(frappe.local, WHO, None) or (None,))[0] not in (None, '', 'Guest', 'Administrator') and watched():
        method = job.get('method')
        _note_job(method if isinstance(method, str) else f'{method.__module__}.{method.__qualname__}', job.get('kwargs'),
                  runs_as='Administrator')


def _single(doctype):
    try:
        return bool(frappe.get_meta(doctype).issingle)
    except Exception:  # noqa: BLE001 - no such kind of record
        return None


def _personal_report(name):
    """A report over a kind of record that is personal, by the list of custom_hr/personal_rules.py."""
    try:
        return frappe.db.get_value('Report', name, 'ref_doctype') in rules.PRIVATE
    except Exception:  # noqa: BLE001 - no such report
        return False


def _key(*parts):
    return 'admin_record:' + hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def _again(act, asked):
    """The same refused try, or the same record opened again, within a minute (a page that asks by itself). One with more rows
    than the line that stands is written, with what that line had."""
    if act['kind'] not in ('refused', 'open', 'list', 'tamper') or act.get('begun'):
        return False
    if act['kind'] == 'open' and act['what'] in rules.PERSONAL and act['name']:
        # The screen of one record asks many calls: together they opened it once.
        asked, same = act.get('case'), ('user', 'type', 'name')
    else:
        same = ('user', 'kind', 'call', 'type', 'name', 'code')
    key = _key('again', _who(), asked, *(act[k] for k in same))
    had, rows = frappe.cache.get_value(key), act.get('rows') or 0
    if had is not None and rows <= had:
        return True
    frappe.cache.set_value(key, rows, expires_in_sec=rules.AGAIN_SECONDS)
    if had is not None:
        act['had'] = had or 1
    return False


def _up(key):
    key = frappe.cache.make_key(key)
    number = frappe.cache.incrby(key, 1)
    if number == 1:
        frappe.cache.expire(key, 6 * rules.FLOOD_SECONDS)
    return number


def _slot():
    return int(ownership.now().timestamp()) // rules.FLOOD_SECONDS


def _counted(act):
    """Above rules.FLOOD lines of one person in ten minutes: True when a repeat is only counted. Its 1st, 2nd, 4th, 8th ... is a
    line with how many it stands for, the rest comes with `_floods`. What counts most (`rules.whole`) is always a line of its own.
    The number of a repeat stands in the sign-in registry, not in the cache: whoever clears the cache only starts the ten minutes anew."""
    try:
        slot, who = _slot(), _who()
        if _up(f'admin_record:lines:{slot}:{_key(who)}') <= rules.FLOOD:
            return False
        act['flood'] = True
        if act.get('begun') or rules.whole(act) and not act.get('failed'):
            return False
        same = {k: act.get(k) for k in ('user', 'kind', 'what', 'failed')}
        # Names the server knows; made-up ones are counted together, or each would be a row in the registry.
        if act['kind'] != 'refused' and not act.get('failed') and not str(act.get('through')).startswith(rules.TOOL_DOOR) and str(act['call'])[:1] != '/':
            same['call'] = act['call']
        if act['type'] and _single(act['type']) is not None:
            same['type'] = act['type']
        from erpnext_drive_integrations.portal import sso
        if not sso.enabled():   # nowhere to count
            return False
        key = (frappe.local.site, slot, _key(who, same))
        with _registry() as db:
            db.execute('INSERT INTO admin_record_counted (site, slot, key, number, sealed) VALUES (?, ?, ?, 1, ?) '
                       'ON CONFLICT(site, slot, key) DO UPDATE SET number=number+1', (*key, _seal(dict(same, flood=True, behind=who[1]))))
            number = db.execute('SELECT number FROM admin_record_counted WHERE site=? AND slot=? AND key=?', key).fetchone()['number']
        if number & (number - 1):
            return True
        act['times'] = max(1, number // 2)
    except Exception:  # noqa: BLE001 - no cache or no registry: every line is written
        pass
    return False


def _floods():
    """What was counted after the last line of a repeat, once its ten minutes are over."""
    from erpnext_drive_integrations.portal import sso
    if not sso.enabled():
        return
    try:
        with _registry() as db:
            rows = db.execute('SELECT slot, key, number, sealed FROM admin_record_counted WHERE site=? AND slot<? ORDER BY slot',
                              (frappe.local.site, _slot())).fetchall()
        for row in rows:
            left, act = row['number'] - (1 << row['number'].bit_length() >> 1), _open(row['sealed'])
            if left > 0 and act:
                at = datetime.fromtimestamp((row['slot'] + 1) * rules.FLOOD_SECONDS - 1, timezone.utc).strftime(STAMP)
                _write([{k: v for k, v in dict(act, times=left, happened=at).items() if v is not None}])
            with _registry() as db:
                db.execute('DELETE FROM admin_record_counted WHERE site=? AND slot=? AND key=?', (frappe.local.site, row['slot'], row['key']))
    except Exception:  # noqa: BLE001 - the days are closed all the same
        frappe.db.rollback()
        frappe.log_error(title='What was counted in a flood was not written')


def flush():
    """Write what was kept. The work it tells of has ended (done or rolled back); this is a transaction of its own."""
    held = getattr(frappe.local, HELD, None) or []
    setattr(frappe.local, HELD, None)
    if not held:
        return
    begun, acts = getattr(frappe.local, BEGUN, None), []
    for act in held:
        asked = act.pop('asked', None)
        if begun:
            act['begun'] = begun
        if not _again(act, asked) and not _counted(act):
            acts.append(act)
    if acts:
        _store(acts)
    # Every try is a line; the owner's mail is one in ten minutes for each person, so a program that tries does not flood it.
    for user in sorted({_who()[1] or a['user'] for a in acts if a['kind'] == 'tamper'}):
        if not frappe.cache.get_value(f'admin_record:alarm:{user}'):
            frappe.cache.set_value(f'admin_record:alarm:{user}', 1, expires_in_sec=600)
            tell_owner([rules.text('tamper', name=sources.called(user), moment=rules.moment(_local()))])


def _store(acts):
    now, behind = _utc().strftime(STAMP), _who()[1]
    whole = [{k: v for k, v in dict(a, address=getattr(frappe.local, 'request_ip', None), behind=behind, happened=now,
                                    window=_window(behind or a['user'])).items() if v not in (None, '')} for a in acts]
    try:
        if not frappe.flags.get('read_only'):   # maintenance: the database takes nothing
            _write(whole)
            return
    except Exception:  # noqa: BLE001 - kept outside the database until the next job
        frappe.db.rollback()
    try:
        _wait(whole)
    except Exception:  # noqa: BLE001 - both took nothing
        _lost()


LOST = 'admin_record:lost'
_told_lost = [0.0]   # by this process; for when the cache is gone too


def _lost():
    """Neither the database nor the registry took a line. The owner hears it now, once in ten minutes; when the mail cannot go
    out either, the next job that can says it. The work goes on."""
    try:
        frappe.logger('admin_record').error('A line of the record of administrators could be written nowhere')
    except Exception:  # noqa: BLE001
        pass
    try:
        known = frappe.cache.get_value(LOST)
    except Exception:  # noqa: BLE001
        known = 'said' if time.monotonic() - _told_lost[0] < 600 and _told_lost[0] else None
    if known != 'said':
        _say_lost()


def _say_lost():
    try:
        sent = _send([rules.text('lost')], bell=False)
    except Exception:  # noqa: BLE001
        sent = False
    if sent:
        _told_lost[0] = time.monotonic()
    try:
        frappe.cache.set_value(LOST, 'said' if sent else 'to say', expires_in_sec=600 if sent else 7 * 86400)
    except Exception:  # noqa: BLE001
        pass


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
    for at in range(0, len(rows), AT_ONCE):
        some = rows[at:at + AT_ONCE]
        _write([each for each in (_open(r['sealed']) for r in some) if each])
        with _registry() as db:
            db.executemany('DELETE FROM admin_record_waiting WHERE rowid=?', [(r['rowid'],) for r in some])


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
    if frappe.cache.get_value(LOST) == 'to say':
        _say_lost()
    _waiting()
    _floods()
    _take()
    today, one, late = _utc().date(), timedelta(days=1), []
    counts = _counts(today)
    with _change() as state:
        untold, state['untold'] = state['untold'], []
        began = date.fromisoformat(state['began']) if state['began'] else today
        last = date.fromisoformat(state['closed']) if state['closed'] else began - one
        while last < today - one:
            last += one
            count, by = counts[last] if last in counts else _count(last)
            late += [last] if last < today - one else []
            # The number in the mail is the start of the last mark before the closing line.
            _line(state, {'kind': 'day', 'count': count, **by, 'number': state['chain'][:12]}, day=str(last))
            state.update(closed=str(last), first_day=state['first_day'] or str(last))
        state['began'] = str(began)
        for day in late[-7:]:   # this job stood still: a line for Monday's report
            _line(state, {'kind': 'told', 'what': 'other', 'code': 'line_late', 'values': {'day': str(day)}, 'happened': _utc().strftime(STAMP)})
    for sentences in untold:
        tell_owner(sentences, bell=False)
    try:
        _many()
    except Exception:  # noqa: BLE001 - neither the daily check nor Monday's mail waits for it
        frappe.db.rollback()
        if not frappe.cache.get_value('admin_record:many'):
            frappe.cache.set_value('admin_record:many', 1, expires_in_sec=86400)
            frappe.log_error(title='Whether an administrator did far more than usual could not be seen')
    if state['verified'] != str(today):
        _daily(today)
    if state['report_on'] and state['mailed_week'] != str(rules.monday(_local().date())):
        _weekly()


def _count(day, lines=None):
    """How many lines, and for the closing line how many acts and records of each account and its usual day. `lines`: the closing lines
    of the 28 days before, and this one is added."""
    found = frappe.db.sql(f'SELECT `sealed` FROM `tab{rules.LINE}` WHERE `at`>=%s AND `at`<%s AND `day` IS NULL',
                          (f'{day} 00:00:00', f'{day + timedelta(days=1)} 00:00:00'))
    found = rules.settle([_open(sealed) or {} for sealed, in found])
    line = {kind: rules.per_account(found, kind) for kind in rules.COUNTED}
    lines, (times, kinds) = _closed(day) if lines is None else lines, _limits()
    lines[day] = line
    line['usual'] = {kind: rules.usual(day, lines, kind, new / times, least / times) for kind, (least, new, _) in kinds.items()}
    return len(found), line


def _closed(day):
    """{day: closing line} of the 28 days before `day`."""
    return {date.fromisoformat(str(each)[:10]): _open(sealed) or {} for each, sealed in frappe.db.sql(
        f'SELECT `day`, `sealed` FROM `tab{rules.LINE}` WHERE `day`>=%s AND `day`<%s', (str(day - timedelta(days=rules.USUAL_DAYS)), str(day)))}


def _counts(today):
    """The lines of each day that is over and not closed, read before the row is locked: a day that is over gets no more lines."""
    state, one, counts = _state(), timedelta(days=1), {}
    day = date.fromisoformat(state['closed']) + one if state['closed'] else date.fromisoformat(state['began']) if state['began'] else today
    lines = _closed(day) if day < today else {}
    while day < today:
        counts[day] = _count(day, lines)
        day += one
    frappe.db.commit()   # the next reading sees the lines of the meantime
    return counts


def _limits():
    """The settings of "far more than usual": how many times, and for each kind the floor, the start value and the upper limit."""
    def of(name, among):
        return rules.keep_days(frappe.conf.get(f'admin_record_{name}'), among)
    return of('many_times', rules.MANY_TIMES), {
        'by': (of('many_least', rules.MANY_LEAST), of('many_new', rules.MANY_NEW), of('many_lines', rules.MANY_LINES)),
        'rows': (of('rows_least', rules.ROWS_LEAST), of('rows_new', rules.ROWS_NEW), of('rows_lines', rules.ROWS_LINES))}


def _surely(account):
    """What surely says whose account it is: the staff record it is linked to, or the only one on which HR wrote its sign-in name as a
    mail address, and its identity at the sign-in service. A phone number, a name or an address that two accounts share says nothing."""
    records = set(frappe.get_all('Employee', filters={'user_id': account}, pluck='name'))
    written = set().union(*(frappe.get_all('Employee', filters={field: account}, pluck='name') for field in ('company_email', 'personal_email')))
    records |= written if len(written) == 1 else set()
    return {('employee', name) for name in records} | {('sign-in', row['provider'], row['userid']) for row in frappe.get_all(
        'User Social Login', filters={'parent': account, 'parenttype': 'User'}, fields=['provider', 'userid']) if row.get('userid')}


def _persons(accounts):
    """The accounts that surely belong to one person, as sets of two and more."""
    found = []
    try:
        for account in accounts:
            own, marks = {account}, _surely(account)
            for each in [each for each in found if each[1] & marks]:
                found.remove(each)
                own, marks = own | each[0], marks | each[1]
            found.append((own, marks))
    except Exception:  # noqa: BLE001 - each account is judged alone all the same
        return []
    return [own for own, _ in found if len(own) > 1]


def _many():
    """Somebody who did far more in a day than usual, or opened, exported or deleted far more records: the owner hears it, and again each
    time the number has doubled. A day is a calendar day or any 24 hours. Each account is judged alone, and the accounts that surely belong
    to one person together, against the lowest usual day of those that did a real share. Data moving in a window the owner opened does not
    count. The usual day stands in the closing line before, and it is read only for somebody above the floor."""
    today, known, found = _local().date(), {}, []
    times, kinds = _limits()
    lately = rules.settle(list(acts(today - timedelta(days=1), today + timedelta(days=1))))
    warned = _state()['warned']
    for kind, (least, new, most) in kinds.items():
        events, floor = rules.events(lately, kind), min(least, most)
        if sum(n for *_, n in events) < floor:
            continue
        accounts = sorted({who for _, who, _ in events})
        for own in [{who} for who in accounts] + _persons(accounts):
            for part in rules.stretches([each for each in events if each[1] in own]):
                n, days, by = sum(each[2] for each in part), sorted({str(each[0].date()) for each in part}), {}
                told = max((each[3] for each in warned if each[0] in days and each[1] in own and each[2] == kind), default=0)
                if n < max(floor, 2 * told):
                    continue
                for _, who, number in part:
                    by[who] = by.get(who, 0) + number
                if days[0] not in known:
                    line = frappe.db.sql(f'SELECT `sealed` FROM `tab{rules.LINE}` WHERE `day`<%s ORDER BY `day` DESC LIMIT 1', (days[0],))
                    known[days[0]] = (_open(line[0][0]) or {}).get('usual') or {} if line else {}
                usual = known[days[0]].get(kind) or {}
                if n >= min(rules.many_from(usual.get(who), times, least, new, most) for who in rules.measured(by)):
                    found.append((len(days), -n, kind, days, sorted(by, key=lambda who: (-by[who], who))))
    if not found:
        return
    found.sort()
    with _change() as state:
        state['warned'] = [each for each in state['warned'] if each[0] >= str(today - timedelta(days=2))] + [
            [day, who, kind, -n] for _, n, kind, days, own in found for day in days for who in own]
    said = set()
    for _, n, _, days, own in found:   # one message for one person and day, with the highest number
        about = {(day, who) for day in days for who in own}
        if not about & said:
            name = sources.called(own[0]) if len(own) == 1 else ' and '.join(f'{ownership.full_name(who)} ({who})' for who in own)
            tell_owner([rules.text('many_lines', name=name, n=f'{-n:,}', day=' and '.join(f'{date.fromisoformat(day):%A}' for day in days))])
        said |= about


def _daily(today):
    problems = verify()
    with _change() as state:
        new = rules.not_told(problems, state['told'])
        state['told'] = problems   # one that is gone and comes back is news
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
    """What does not fit: 'missing:<day>' for a day without its closing line, 'changed:<first>:<last>' for the lines of one break.
    Reads every line. Nobody can make a fitting mark without the server's key."""
    with _change() as state:   # locked for a moment, so the copy is not ahead of the lines read next
        pass
    broken, days = [], set()
    seq, chain = state['anchor']
    for each, at, day, sealed, found in _lines(seq, state['seq']):
        if each != seq + 1 or found != mark(chain, each, at, day, sealed):
            broken += [seq + 1, each]
        if day:
            days.add(day)
        seq, chain = each, found
    if (seq, chain) != (state['seq'], state['chain']):
        broken.append(seq + 1)
    problems = rules.runs(broken)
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
            state.update(anchor=[seq, chain], first_day=str(date.fromisoformat(str(day)[:10]) + timedelta(days=1)))
        until = state['anchor'][0]
    # After the row is free again; what stands before the anchor belongs to nothing any more.
    frappe.db.sql(f'DELETE FROM `tab{rules.LINE}` WHERE `seq`<=%s', (until,))
    frappe.db.commit()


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
        if each['kind'] != 'told':
            by.setdefault(each.get('behind') or each['user'], []).append(each)   # an act as somebody else is the doer's
    people = {u for u, found in by.items() if any(a['at'].date() >= first for a in found)} | set(administrators.holders())
    since = date.fromisoformat(state['began']) if state['began'] else None
    pages = []
    for name, user in sorted((sources.called(u), u) for u in people):
        try:
            found = rules.page(by.get(user, []), first, since, name, _windows(by.get(user, []), first))
        except Exception:  # noqa: BLE001 - one page that fails takes no other away, and says so
            frappe.log_error(title='A page of the weekly report could not be made')
            pages.append({'title': f'{name}, {rules.week_text(first)}', 'parts': [], 'nothing': rules.text('failed'), 'too_little': None})
            continue
        pages.append({'title': f'{name}, {rules.week_text(first)}', 'parts': [{'heading': h, 'lines': t} for h, t in found.items()],
                      'nothing': None if found else rules.text('nothing', name=name),
                      'too_little': rules.text('too_little') if rules.whole_weeks(first, since) < rules.ENOUGH_WEEKS else None})
    try:
        return pages + told(first)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='A page of the weekly report could not be made')
        return [*pages, _told_page(first, rules.said([], False))]


def _windows(acts, first):
    """{window: (its first day, its last)} of the windows in this week, as personal_window.py wrote them down."""
    from erpnext_drive_integrations.custom_hr import personal_window
    found = {}
    for case in {a['window'] for a in acts if a.get('window') and a['at'].date() >= first}:
        row = frappe.db.get_value(personal_window.DOCTYPE, case, ['opened_at', 'ends_at', 'closed_at'], as_dict=True) or {}
        if row.get('opened_at') and row.get('ends_at'):
            last = min(str(row[key])[:10] for key in ('ends_at', 'closed_at') if row.get(key))
            found[case] = (date.fromisoformat(str(row['opened_at'])[:10]), date.fromisoformat(last))
    return found


def _told_page(first, parts):
    return {'title': rules.SAID_TITLE.format(week=rules.week_text(first)), 'parts': parts, 'nothing': None, 'too_little': None}


def told(first):
    """The week's page of what others decided, the HR Head above all, whom this record does not watch: [] or one page."""
    begin, until = (datetime(d.year, d.month, d.day, tzinfo=ownership.zone()) for d in (first, first + timedelta(weeks=1)))
    # A line written later than it happened stands behind the week.
    found = [(a['at'], a['code'], a['values']) for a in acts(first, first + timedelta(weeks=2)) if a['kind'] == 'told' and begin <= a['at'] < until]
    taken, waits = _state()['taken'], False
    needed = min(until.timestamp(), ownership.now().timestamp() - 3600)
    whole = all(taken.get(path, 0) >= needed for path in frappe.get_hooks('admin_record_told') or [])
    if first == last_week():
        try:
            waits = sources.list_waits()
        except Exception:  # noqa: BLE001
            whole = False
    parts = rules.said(found, whole, waits)
    return [_told_page(first, parts)] if parts else []


def _take():
    """What others decided becomes lines of this record, in the chain and in the copy outside. The parts that carry it out keep it
    themselves and hand it over by the hook `admin_record_told`: function(first, until), two aware datetimes, answers
    [seconds, code, values] or [seconds, code, values, what tells it from others], and raises when it cannot read. Each is asked again
    for the day before what was taken (OVERLAP), for an event that was stored late or while the clock was wrong; what stands in this
    record already is not written twice. One that fails, or says `line_broken`, is asked again from the same moment, and the page
    says that it is not complete."""
    until = int(ownership.now().timestamp()) - HOLD
    for path in frappe.get_hooks('admin_record_told') or []:
        state = _state()
        began = int(datetime.fromisoformat(state['began'] or str(_utc().date())).replace(tzinfo=timezone.utc).timestamp())
        since = max(began, min(state['taken'].get(path, began), until) - OVERLAP)
        if since >= until:
            continue
        try:
            rows = list(frappe.get_attr(path)(*(datetime.fromtimestamp(each, timezone.utc) for each in (since, until))))
        except Exception:  # noqa: BLE001
            frappe.db.rollback()
            if not frappe.cache.get_value(f'admin_record:source:{path}'):
                frappe.cache.set_value(f'admin_record:source:{path}', 1, expires_in_sec=86400)
                frappe.log_error(title='A part of the weekly report could not be read')
            continue
        broken, lines, times = False, [], {}
        for row in rows:
            line = _told_line(path, row, since, until)
            if line is None:
                continue
            if line['code'] == BROKEN:
                broken = True
                continue
            times[line['key']] = times.get(line['key'], 0) + 1   # the same twice in one second are two
            lines.append(dict(line, key=f'{line["key"]}:{times[line["key"]]}'))
        known = _keys(since) if lines else set()
        new = sorted((line for line in lines if line['key'] not in known), key=lambda line: line['happened'])
        frappe.db.commit()
        with _change() as now:
            if (now['takes'], now['taken'].get(path)) != (state['takes'], state['taken'].get(path)):
                continue   # another job was faster
            if broken and path not in now['broken']:   # once, until it is whole again
                new.append({'kind': 'told', 'what': 'other', 'code': BROKEN, 'values': {}, 'happened': _utc().strftime(STAMP)})
            for line in new:
                _line(now, line)
            now['takes'] += bool(new)
            now['broken'] = sorted({*now['broken'], path} if broken else {*now['broken']} - {path})
            if not broken:
                now['taken'] = dict(now['taken'], **{path: until})


def _told_line(path, row, since, until):
    """The line of one event, or None for one whose time has not come. One that cannot be read becomes a line without a sentence, so
    it stops no other and the page says that it is not complete."""
    line = {'kind': 'told', 'what': 'other'}
    try:
        at, code, values, *own = row
        if at >= until:
            return None
        if at < since or not isinstance(code, str):
            raise ValueError
        values = {str(k): v for k, v in values.items() if v not in (None, '')}
        json.dumps(values)
        line.update(code=code, values=values, happened=datetime.fromtimestamp(at, timezone.utc).strftime(STAMP),
                    key=_mark_of(path, int(at), code, *(own or [values])))
    except Exception:  # noqa: BLE001
        line.update(code=DAMAGED, values={}, happened=_utc().strftime(STAMP), key=_mark_of(path, DAMAGED, repr(row)))
    return line


def _mark_of(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:24]


def _keys(since):
    """The events that stand in this record already: written since then, because none is written before it happened."""
    return {(_open(sealed) or {}).get('key') for sealed, in frappe.db.sql(
        f'SELECT `sealed` FROM `tab{rules.LINE}` WHERE `at`>=%s AND `day` IS NULL', (datetime.fromtimestamp(since, timezone.utc).strftime(STAMP),))}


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
            'last': state['seq'], 'series': state['series'], 'first': state['anchor'][0] + 1, 'closed': state['closed'], 'keep_days': keep_days()}


def read_copy(path):
    """On the server only (bench): print the lines of a file of the copy, opened, one JSON a line; what does not open is said."""
    if not ownership.console():
        raise frappe.PermissionError
    with open(path, encoding='utf-8') as lines:
        for each in map(json.loads, lines):
            print(json.dumps(dict({'seq': each['seq'], 'at': each['at'], 'day': each['day']}, **(_open(each['sealed']) or {'unreadable': True}))))
