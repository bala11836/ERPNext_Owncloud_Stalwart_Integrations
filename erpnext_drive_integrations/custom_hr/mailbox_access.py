"""Who may open a mailbox that is not their own: the HR Head decides, on their key phone (owner, 27 December 2026).

* **A shared mailbox:** the HR Head names who opens it. **Somebody's personal mailbox:** only after the person has left, or in an
  emergency, which ends by itself after `mailbox_emergency_hours`; always with a reason. After somebody left it ends after `mailbox_left_days`
  (mailbox_left.py, also: their address takes no mail and sends none).
* **Nobody decides for themselves,** also not through a second account. A mailbox of an HR Head is the owner's decision; so is a mailbox
  *for* an HR Head when there is no other one. An administrator decides nothing, and an administrator who is also HR Head is refused and
  the owner is told. Without an HR Head nobody decides.
* **It opens beside the person's own mailbox:** a small program on the mail server (integrations/mail/mailbox_access.py) asks here every
  minute and gives the person's own mail account access to the second mailbox, or takes it away. No password, no other sign-in.
* **The owner reads it on Monday** (`report_lines`); only the two roles in one person are told at once.

What was decided stands sealed in the sign-in registry, outside the database, as in content_guard.py.
Guide: docs/guides/content-privacy.md. Written with AI assistance (Claude).
"""
import contextlib
import datetime
import hashlib
import hmac
import json
import time

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.custom_hr import access, content_guard as guard, owner_rules as rules, ownership, request_log, signin_service

CONFIG_KEY = 'cloud_mailbox_access'      # {"token_sha256": "<64 hex digits>"}: the program on the mail server
HEADER = 'X-Mailbox-Access-Token'
HOURS = 'mailbox_emergency_hours'        # app_settings.py: 24, 1 to 72, the owner's
STARTED = 'mailbox_access_started'
SILENT_SECONDS = 900                     # the program asks every minute; without it nothing would open or close
MISSING_TIMES = 5                        # so many answers in a row without it, before something counts as gone from the mail server
# mail: {address: {id, kind: person, shared or other}}; shared: the list of shared mailboxes; staff: {person: their staff records}
EMPTY = {'v': 0, 'adopted': False, 'open': {}, 'taken': [], 'noted': [], 'mail': {}, 'shared': [], 'staff': {}, 'members': [], 'special': [], 'seen': 0,
         'lines': [], 'last': [0, ''], 'anchor': [0, ''], 'tell': {}, 'when': 'at_once', 'off': {}, 'follow': {}}
# lines: not written down yet; last, anchor: number and mark of the newest line, and of the one before the oldest; tell, when: mailbox_message.py;
# off: {person: who has left and was switched off}, follow: {person: their successor}: mailbox_left.py


# ---------- what was decided ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS mailbox_access (site TEXT PRIMARY KEY, v INTEGER NOT NULL, sealed TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS mailbox_lines (site TEXT NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL, sealed TEXT NOT NULL, '
                   'chain TEXT NOT NULL, PRIMARY KEY (site, seq))')
        yield db


def read():
    with _registry() as db:
        row = db.execute('SELECT v, sealed FROM mailbox_access WHERE site=?', (frappe.local.site,)).fetchone()
    if row is None:
        return ownership.UNREADABLE if frappe.db.get_global(STARTED) else json.loads(json.dumps(EMPTY))
    state = ownership.unseal(row['sealed'])
    if state is ownership.UNREADABLE or not isinstance(state.get('open'), dict):
        return ownership.UNREADABLE
    return dict(json.loads(json.dumps(EMPTY)), **dict(state, v=row['v']))


def _read():
    state = read()
    if state is ownership.UNREADABLE:
        ownership.refuse('server_only')
    return state


def _keep(state):
    """Written only over the version it was made from, and with it the new lines of the record: both or none."""
    was, rows, (seq, chain) = state['v'], [], state['last']
    for at, code, values in state['lines']:
        seq, at = seq + 1, _stamp(at)
        text = ownership.seal({'at': at, 'code': code, 'values': values})
        chain = _mark(chain, seq, at, text)
        rows.append((frappe.local.site, seq, at, text, chain))
    sealed = ownership.seal(dict(state, v=was + 1, lines=[], last=[seq, chain]))
    with _registry() as db:
        if was == 0:
            done = db.execute('INSERT OR IGNORE INTO mailbox_access (site, v, sealed) VALUES (?, 1, ?)', (frappe.local.site, sealed))
        else:
            done = db.execute('UPDATE mailbox_access SET v=?, sealed=? WHERE site=? AND v=?', (was + 1, sealed, frappe.local.site, was))
        if done.rowcount != 1:
            raise guard.Changed()
        db.executemany('INSERT INTO mailbox_lines (site, seq, at, sealed, chain) VALUES (?, ?, ?, ?, ?)', rows)
        db.execute('DELETE FROM mailbox_lines WHERE site=? AND seq<=?', (frappe.local.site, state['anchor'][0]))
    state.update(lines=[], last=[seq, chain])
    if was == 0:
        frappe.db.set_global(STARTED, '1')
    state['v'] = was + 1


def _line(state, code, **values):
    """For Monday's report, and for the error log while its sentence is not agreed: whose personal mailbox it is does not stand there, because
    administrators read it, and one of them may be the person."""
    state['lines'].append([int(time.time()), code, values])
    guard.unsaid(code, values if code in ('line_mailbox_shared', 'line_mailbox_own', 'line_mailbox_unknown', 'line_mailbox_listed', 'line_mailbox_when') else {})


# ---------- the record: every opening and closing, for a year at least ----------

def _stamp(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _mark(before, seq, at, sealed):
    """As in admin_record/service.py: each line's mark holds the one before it, and nobody makes a fitting one without the server's key."""
    return hmac.new(ownership.secret('mailbox-lines-chain').encode(), '|'.join((before, str(seq), at, '', sealed)).encode(), hashlib.sha256).hexdigest()


def _rows(after=0, size=-1):
    with _registry() as db:
        return [tuple(row) for row in db.execute('SELECT seq, at, sealed, chain FROM mailbox_lines WHERE site=? AND seq>? ORDER BY seq LIMIT ?',
                                                 (frappe.local.site, after, size)).fetchall()]


def written(state=None):
    """(the lines [seconds, code, values], whether all are there and unchanged). What can be read is answered also when others are missing."""
    state = state or read()
    good = state is not ownership.UNREADABLE
    lines, (seq, chain) = [], state['anchor'] if good else (0, '')
    for number, at, sealed, mark in _rows(seq):
        good = good and number == seq + 1 and hmac.compare_digest(mark, _mark(chain, number, at, sealed))
        seq, chain = number, mark
        one = ownership.unseal(sealed)
        if one is ownership.UNREADABLE or one.get('at') != at:
            good = False
            continue
        lines.append([int(datetime.datetime.strptime(at, '%Y-%m-%d %H:%M:%S').replace(tzinfo=datetime.timezone.utc).timestamp()), one['code'], one['values']])
    return lines, good and [seq, chain] == list(state['last'])


def lines_after(after, size=1000):
    """The next lines as they stand, sealed, for the copy on another server: the form of admin_record's `service.lines_after`."""
    state = _read()
    return {'lines': [{'seq': seq, 'at': at, 'day': None, 'sealed': sealed, 'chain': chain} for seq, at, sealed, chain in _rows(after, size) if seq <= state['last'][0]],
            'last': state['last'][0], 'first': state['anchor'][0] + 1, 'keep_days': _keep_days()}


def _keep_days():
    from erpnext_drive_integrations.admin_record import rules as record
    return max(365, record.keep_days(frappe.conf.get('admin_record_keep_days')))


def _look_at_the_record(state):
    """Once a day: what does not fit is told to the owner and nothing is deleted; else what is older than the administrators' record goes."""
    if frappe.cache.get_value('mailbox:record'):
        return
    frappe.cache.set_value('mailbox:record', 1, expires_in_sec=86400)
    if not written(state)[1]:
        guard._say('notice_content_unreadable')
        return
    cut = _stamp(time.time() - (_keep_days() + 1) * 86400)
    old = [(seq, chain) for seq, at, _, chain in _rows(state['anchor'][0]) if at < cut]
    if old:
        state['anchor'] = list(old[-1])


def note(code, **values):
    """A line that belongs to a decision made elsewhere (content_guard.py)."""
    for _ in range(5):
        state = _read()
        _line(state, code, **values)
        try:
            return _keep(state)
        except guard.Changed:
            continue
    ownership.refuse('request_too_old')


# ---------- who is who ----------

def _login(value):
    return str(value or '').strip().lower()


def _names(uuid, approved, people):
    """Every sign-in name and mail address this person has, was approved with, or had: one that an administrator changes does not hide who it is."""
    found = {_login(p.get(field)) for p in (people.get(uuid) or {}, approved['people'].get(uuid) or {}) for field in ('username', 'email')}
    found |= {_login(value) for field in ('username', 'email') for value, entry in approved['had'].get(field, {}).items() if entry[0] == uuid}
    return found - {''}


def _name_waits(uuid, approved, people):
    """A changed sign-in name or address of this person that the owner has not answered."""
    now, was = people.get(uuid), approved['people'].get(uuid)
    return bool(now) and (not was or any(_login(now[f]) != _login(was[f]) for f in ('username', 'email')))


def _users(uuid, approved, people):
    """The accounts here of one person of the sign-in service."""
    found = (frappe.db.get_value('User', {'name': name}, 'name') for name in sorted(_names(uuid, approved, people)))
    return {user for user in found if user}


def _person(user, approved, people):
    """The one person of the sign-in service who is this account, else None."""
    name = signin_service.username(user)
    found = [uuid for uuid in people if name in _names(uuid, approved, people)]
    return found[0] if len(found) == 1 else None


def _employees(user):
    return frappe.get_all('Employee', filters={'user_id': user}, pluck='name')


def same(a, b, approved, people):
    """Whether two accounts are one human: one name, one staff record, one mail or mobile on two of them, or one person or address there."""
    from erpnext_drive_integrations.custom_hr import work_from_home
    if rules.one_account(a, b):
        return True
    if any(work_from_home.same_human(a, each) for each in _employees(b)) or any(work_from_home.same_human(b, each) for each in _employees(a)):
        return True
    every = {uuid: _names(uuid, approved, people) for uuid in {*people, *approved['people']}}
    mine, theirs = (set().union(*(names for names in every.values() if signin_service.username(user) in names)) for user in (a, b))
    return bool(mine & theirs)


def _administrators(approved, people):
    """Every administrator, of the business system or of the sign-in service."""
    from erpnext_drive_integrations.custom_hr import administrators
    found = set(administrators.holders())
    for uuid in {*people, *approved['people']}:
        if any('*' in (p.get(uuid) or {}).get('groups', ()) for p in (people, approved['people'])):
            found |= _users(uuid, approved, people)
    return found


def heads(approved, people):
    """(the HR Heads who may decide, those who are an administrator too, by whichever account)."""
    holders = [u for u in sorted(access_holders()) if frappe.db.get_value('User', u, 'enabled')]
    admins = _administrators(approved, people)
    both = [u for u in holders if any(same(u, a, approved, people) for a in admins)]
    return [u for u in holders if u not in both], both


def access_holders():
    return {u for u in frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': access.HR_HEAD_ROLE}, pluck='parent')
            if u not in ownership.SERVER}


# ---------- whose mailbox it is ----------

def _whose(mailbox, state, approved, people):
    """{'kind', 'uuid', 'users', 'name'}. Only two kinds open at all: `shared`, a group on the list of shared mailboxes (`adopt`, `mailbox_share`), and
    `personal`, which belongs to exactly one person we know. Everything else has no kind: the archive, its reader, the account of a
    program, a mailbox several people sign in with or nobody is known for."""
    there = state['mail'].get(mailbox) or {}
    uuids = {uuid for uuid, p in approved['people'].items() if _login(p['mailbox']) == mailbox}
    uuids |= {entry[0] for value, entry in approved['had'].get('mailbox', {}).items() if _login(value) == mailbox}
    named = {uuid for uuid in {*people, *approved['people']} if mailbox in _names(uuid, approved, people)}
    staff = [row for row in frappe.get_all('Employee', filters={'company_email': mailbox}, fields=['name', 'user_id', 'company_email'])
             if _login(row.get('company_email')) == mailbox]
    account = frappe.db.get_value('User', {'name': mailbox}, 'name')
    nothing = {'kind': None, 'uuid': None, 'users': set(), 'name': ''}
    if there.get('kind') == 'shared' and mailbox in state['shared'] and not uuids | named and not staff and not account:
        return dict(nothing, kind='shared')
    if there.get('kind') != 'person' or len(uuids) != 1 or named - uuids:
        return nothing
    uuid = next(iter(uuids))
    users = _users(uuid, approved, people)
    if not users or account and account not in users or any(row.get('user_id') not in users for row in staff):
        return nothing
    person = people.get(uuid) or approved['people'].get(uuid) or {}
    return {'kind': 'personal', 'uuid': uuid, 'users': users, 'name': person.get('name') or person.get('username') or sorted(users)[0]}


def _records(users):
    return {row['name']: row['status'] for user in users for row in frappe.get_all('Employee', filters={'user_id': user}, fields=['name', 'status'])}


def _left(whose, state):
    """Every account of the person is switched off and every staff record says Left: those linked now, and those we knew as theirs before (`staff`),
    so neither a record of somebody else nor one that was linked away makes it so."""
    known = set(state['staff'].get(whose['uuid'], []))
    linked = _records(whose['users'])
    if not known or not set(linked) <= known or any(frappe.db.get_value('User', user, 'enabled') for user in whose['users']):
        return False
    return all(frappe.db.get_value('Employee', name, 'status') == 'Left' for name in known)


def _learn(state, approved, people, first=False):
    """Whose staff record is whose, kept while the person works here; what is linked later with the status Left is not theirs."""
    for uuid, person in approved['people'].items():
        if not person['mailbox'] or _name_waits(uuid, approved, people):
            continue
        linked = {name for name, status in _records(_users(uuid, approved, people)).items() if first or status == 'Active'}
        new = linked - set(state['staff'].get(uuid, []))
        if new:
            state['staff'][uuid] = sorted(new | set(state['staff'].get(uuid, [])))


# ---------- who decides ----------

def _refuse_administrator(user, code):
    from erpnext_drive_integrations.admin_record import service
    service.refused('other', code=code, call='custom_hr.mailbox_access')
    ownership.refuse(code)


def decides(user, about, approved, people, reader=None):
    """Refuses unless this person decides. `about`: the accounts whose mailbox it is; `reader`: who would open it."""
    good, both = heads(approved, people)
    one = lambda a, b: same(a, b, approved, people)
    if rules.among(user, both):
        _refuse_administrator(user, 'mailbox_two_roles')
    if any(each and one(user, each) for each in [reader, *about]):
        ownership.refuse('mailbox_not_for_yourself')
    owner = access.is_owner(user)
    if any(one(each, head) for each in about for head in good + both):
        if not owner:
            ownership.refuse('mailbox_owner_decides')
        return 'owner'
    if rules.among(user, good):
        return 'hr_head'
    if owner and reader and any(one(reader, head) for head in good):
        return 'owner'
    if not good:
        ownership.refuse('mailbox_no_hr_head')
    if rules.among(user, _administrators(approved, people)):
        _refuse_administrator(user, 'mailbox_hr_head_only')
    ownership.refuse('mailbox_hr_head_only')


def _now():
    """The people as they were approved, and as the sign-in service has them."""
    approved = guard.read()
    if approved is None or approved is ownership.UNREADABLE:
        ownership.refuse('server_only')
    try:
        return approved, guard.look()[0]
    except signin_service.Unavailable as error:
        guard._not_read(error)


def _alone(login, people):
    return sum(_login(p['mailbox']) == login for p in people.values()) == 1


def _hours():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(HOURS)


def _save(state):
    try:
        _keep(state)
    except guard.Changed:
        ownership.refuse('request_too_old')


def _ready(state):
    if time.time() - state['seen'] > SILENT_SECONDS:
        ownership.refuse('mailbox_not_ready')


def _open(mailbox, reader, reason, emergency, asked, hold_back=None, successor=False):
    mailbox, reason = _login(mailbox), str(reason or '').strip()[:1000]
    state = _read()
    approved, people = _now()
    _ready(state)
    if mailbox not in state['mail'] or not (reader := frappe.db.get_value('User', {'name': str(reader or '')}, 'name')) \
            or not frappe.db.get_value('User', reader, 'enabled'):
        ownership.refuse('not_found')
    whose = _whose(mailbox, state, approved, people)
    by = decides(asked, whose['users'], approved, people, reader)
    if not whose['kind']:
        ownership.refuse('mailbox_not_one_person')
    uuid = _person(reader, approved, people)
    if any(each and _name_waits(each, approved, people) for each in (uuid, whose['uuid'])):
        ownership.refuse('mailbox_name_waits')
    if any(same(reader, each, approved, people) for each in whose['users']):
        ownership.refuse('mailbox_own_already')
    admins = _administrators(approved, people)
    kind = 'shared'
    if whose['kind'] == 'personal':
        if any(ownership.is_owner_account(each) for each in whose['users']):
            ownership.refuse('mailbox_of_the_owner')
        if len(reason) < 5:
            ownership.refuse('mailbox_reason')
        if _administers(reader, admins, approved, people):
            ownership.refuse('mailbox_reader_admin')
        kind = 'left' if _left(whose, state) else 'emergency'
        if kind == 'emergency' and not emergency:
            ownership.refuse('mailbox_still_here')
    login = _login(people[uuid]['mailbox']) if uuid else ''
    # Access given to a login somebody shares would open it for them too.
    if not _own(uuid, login, state, approved, people):
        ownership.refuse('mailbox_reader_own')
    _end(state, approved, people)
    if any(one['mailbox'] == mailbox and one['login'] == login for one in state['open'].values()):
        ownership.refuse('mailbox_open_already')
    now = int(time.time())
    mark = hashlib.sha256(json.dumps([mailbox, login, now]).encode()).hexdigest()[:16]
    from erpnext_drive_integrations.custom_hr import mailbox_left
    lasts = {'emergency': _hours(), 'left': mailbox_left.days() * 24}.get(kind, 0)
    until = now + lasts * 3600 if lasts else 0
    if successor and kind != 'left':
        ownership.refuse('mailbox_still_here')
    state['open'][mark] = {'id': mark, 'mailbox': mailbox, 'kind': kind, 'reader': reader, 'person': uuid, 'login': login, 'reason': reason,
                           'by': asked, 'at': now, 'until': until, 'whose': whose['uuid'] or '', 'whose_name': whose['name'],
                           'login_id': state['mail'][login]['id'], 'mailbox_id': state['mail'][mailbox]['id'], 'gone': 0}
    state['taken'] = [t for t in state['taken'] if (t['login_id'], t['mailbox_id']) != (state['open'][mark]['login_id'], state['open'][mark]['mailbox_id'])]
    _line(state, 'line_mailbox_' + kind, by=ownership.full_name(asked), name=ownership.full_name(reader), mailbox=mailbox, whose=whose['name'],
          hours=lasts, reason=reason)
    if successor:
        mailbox_left.follow(state, whose['uuid'], reader, asked, approved, people)
    from erpnext_drive_integrations.custom_hr import mailbox_message
    mailbox_message.setting_seen(state)
    if kind == 'emergency':
        mailbox_message.begins(state, state['open'][mark])
    if hold_back:
        mailbox_message.ask(state, mark, asked, hold_back)
    _save(state)
    # Administrators read this record, and one of them may be the person: Monday's report has the rest.
    ownership.record(f'{by}: shared mailbox {mailbox} opened for {reader}' if kind == 'shared' else f'{by}: a personal mailbox opened')
    return {'code': 'done', 'id': mark, 'kind': kind, 'until': until or None}


def _administers(user, admins, approved, people):
    return not ownership.is_owner_account(user) and any(same(user, each, approved, people) for each in admins)


def _own(uuid, login, state, approved, people):
    """Whether this mail login is this person's own: approved, nobody else's, and an ordinary person's account on the mail server."""
    was = approved['people'].get(uuid) or {}
    return bool(login) and _login(was.get('mailbox')) == login and _alone(login, people) and (state['mail'].get(login) or {}).get('kind') == 'person'


def _finish(state, mark, code, **values):
    """No longer open. It stays under `taken` until the program has looked and says it is gone."""
    from erpnext_drive_integrations.custom_hr import mailbox_message
    one = state['open'].pop(mark)
    mailbox_message.ends(state, mark)
    state['taken'].append({'login': one['login'], 'mailbox': one['mailbox'], 'login_id': one['login_id'], 'mailbox_id': one['mailbox_id'], 'gone': 0})
    _line(state, code, name=ownership.full_name(one['reader']) if one['reader'] else one['login'], mailbox=one['mailbox'], **values)


def _end(state, approved, people):
    """An emergency that is over, a person who came back, a reader who is gone or became an administrator: closed without anybody asked."""
    admins = _administrators(approved, people)
    for mark, one in list(state['open'].items()):
        if _over(one, state, admins, approved, people):
            _finish(state, mark, 'line_mailbox_ended')


def _over(one, state, admins, approved, people):
    if one['kind'] == 'found':
        return False
    if one['until'] and time.time() >= one['until'] or not frappe.db.get_value('User', one['reader'], 'enabled'):
        return True
    if one['kind'] == 'shared':
        return False
    whose = {'uuid': one['whose'], 'users': _users(one['whose'], approved, people)}
    return _administers(one['reader'], admins, approved, people) or any(ownership.is_owner_account(u) for u in whose['users']) \
        or one['kind'] == 'left' and not _left(whose, state)


def _still(one, state, both, approved, people):
    """Asked again at every answer. What is not in order now is held back, and comes back by itself when it is."""
    if one['kind'] == 'found':
        return True
    whose = _whose(one['mailbox'], state, approved, people)
    return (whose['kind'] == ('shared' if one['kind'] == 'shared' else 'personal') and (whose['uuid'] or '') == one['whose']
            and one['person'] in people and _login(people[one['person']]['mailbox']) == one['login']
            and _own(one['person'], one['login'], state, approved, people)
            and not any(each and _name_waits(each, approved, people) for each in (one['person'], one['whose']))
            and not any(same(one['reader'], each, approved, people) for each in both))


# ---------- the calls of the phone app ----------

@frappe.whitelist(methods=['GET'])
def mailbox_list():
    """For the HR Head and the owner. `decides`: hr_head or owner; `open`: who opens what now (`id`, `mailbox`, `kind`: shared, left,
    emergency, found; `name`, `whose`, `until`, `may_extend`, `ends_soon`); `left_days`: how long the mailbox of somebody who left opens; `mailboxes`: `address`, `kind`
    (shared, personal), `whose`, `left`, `takes_no_mail`, `successor` (the user whose address senders are told, or None); `new_shared`: groups that are
    not on the list of shared mailboxes yet; `readers`: `user`, `name`, and whether they may be
    chosen now for a `shared` or a `personal` mailbox (not oneself, no administrator for a personal one); `changes`: own
    mailboxes that wait for an answer (`id`, `name`, `before`, `after`, `others`); `hours`; `message`: when the person hears of an emergency (at_once, over);
    `messages`: who has not heard yet (`id`, `whose`, `name`, `start`, `end`, `hold`: asked, held; `hold_by`, `hold_reason`, `hold_until`). An HR Head does
    not see here that their own mailbox is open. Nothing about what is in a mailbox.
    Refusals: phone_only, mailbox_hr_head_only, mailbox_no_hr_head, mailbox_two_roles, server_only, signin_service_error."""
    user = ownership.require_app()
    state = _read()
    approved, people = _now()
    good, both = heads(approved, people)
    if rules.among(user, both):
        _refuse_administrator(user, 'mailbox_two_roles')
    if not rules.among(user, good) and not access.is_owner(user):
        ownership.refuse('mailbox_hr_head_only' if good else 'mailbox_no_hr_head')
    from erpnext_drive_integrations.custom_hr import mailbox_left, mailbox_message
    mine = 'hr_head' if rules.among(user, good) else 'owner'
    boxes = []
    for address in sorted(state['mail']):
        whose = _whose(address, state, approved, people)
        if whose['kind']:
            named = (state['follow'].get(whose['uuid']) or {}).get('user')
            boxes.append({'address': address, 'kind': whose['kind'], 'whose': whose['name'], 'left': whose['kind'] == 'personal' and _left(whose, state),
                          'takes_no_mail': whose['uuid'] in state['off'], 'successor': named if mailbox_left.address(named, state, approved, people) else None})
    admins, readers = _administrators(approved, people), []
    for uuid, p in people.items():
        if _own(uuid, _login(p['mailbox']), state, approved, people):
            for each in sorted(_users(uuid, approved, people)):
                if frappe.db.get_value('User', each, 'enabled'):
                    shared = not (same(user, each, approved, people) or any(same(each, b, approved, people) for b in both) or _name_waits(uuid, approved, people))
                    readers.append({'user': each, 'name': ownership.full_name(each), 'shared': shared,
                                    'personal': shared and not _administers(each, admins, approved, people)})
    sees = lambda uuid: not any(same(user, each, approved, people) for each in _users(uuid, approved, people))
    return {'code': 'done', 'message': mailbox_message._setting(mailbox_message.WHEN), 'messages': mailbox_message.waiting(state, sees), 'decides': mine, 'hours': _hours(), 'left_days': mailbox_left.days(), 'mailboxes': boxes, 'readers': readers,
            'new_shared': _unlisted(state),
            'open': [{'id': o['id'], 'mailbox': o['mailbox'], 'kind': o['kind'], 'whose': o['whose_name'], 'until': o['until'] or None, 'may_extend': o['kind'] == 'left',
                      'ends_soon': o['kind'] == 'left' and o['until'] - time.time() <= mailbox_left.REMIND_SECONDS,
                      'name': ownership.full_name(o['reader']) if o['reader'] else o['login']} for o in sorted(state['open'].values(), key=lambda o: (o['mailbox'], o['login']))
                     if not _over(o, state, admins, approved, people) and (not o['whose'] or sees(o['whose']))],
            'changes': [{'id': c['id'], 'name': c['name'], 'before': c['before'], 'after': c['after'], 'others': c['others']}
                        for c in guard._open()[2] if c['kind'] == 'mailbox' and whose_answer(c, approved, people) == mine]}


def _unlisted(state):
    return sorted(a for a, there in state['mail'].items() if there['kind'] == 'shared' and a not in state['shared'])


@frappe.whitelist(methods=['POST'])
def mailbox_open(mailbox, reader, reason=None, emergency=0, request_id=None, hold_back=None, successor=0):
    """A second mailbox for a person, signed on the key phone. Answers `id`, `kind`, `until`. `hold_back`: why the owner should hold back
    the message to the person (mailbox_message.py). `successor` 1, for somebody who has left: the reader takes over, and new senders are told the
    reader's own address (mailbox_left.py). Refusals: those of every signed decision,
    not_found, server_only, signin_service_error, request_too_old, and every `mailbox_...` code of owner_rules.MAILBOX_CODES."""
    urgent, follows = (str(value).lower() in ('1', 'true') for value in (emergency, successor))

    def act():
        return _open(mailbox, reader, reason, urgent, ownership.signed(), hold_back, follows)
    return request_log.once('mailbox_open', request_id, act,
                            content={'mailbox': mailbox, 'reader': reader, 'reason': reason, 'emergency': urgent, 'hold_back': hold_back, 'successor': follows})


@frappe.whitelist(methods=['POST'])
def mailbox_share(mailbox, request_id=None):
    """The HR Head puts a new group of the mail server on the list of shared mailboxes; nobody is a member by that. Refusals: those of every signed
    decision, not_found, mailbox_not_one_person (somebody's own, or a group with rights of its own), mailbox_hr_head_only, mailbox_two_roles, ..."""
    def act():
        user, address, state = ownership.signed(), _login(mailbox), _read()
        approved, people = _now()
        decides(user, (), approved, people)
        _ready(state)
        if address not in state['mail']:
            ownership.refuse('not_found')
        if address in state['shared']:
            return {'code': 'done'}
        state['shared'] = sorted([*state['shared'], address])
        if _whose(address, state, approved, people)['kind'] != 'shared':
            ownership.refuse('mailbox_not_one_person')
        _line(state, 'line_mailbox_listed', by=ownership.full_name(user), mailbox=address)
        _save(state)
        ownership.record(f'shared mailbox {address} listed')
        return {'code': 'done'}
    return request_log.once('mailbox_share', request_id, act, content={'mailbox': mailbox})


@frappe.whitelist(methods=['POST'])
def mailbox_close(id, request_id=None):   # noqa: A002 - the field's name in the list
    """Taken away again, by an HR Head or the owner. Refusals: those of every signed decision, not_found, mailbox_hr_head_only, mailbox_two_roles."""
    def act():
        user = ownership.signed()
        state = _read()
        good, both = heads(*_now())
        if rules.among(user, both):
            _refuse_administrator(user, 'mailbox_two_roles')
        if not rules.among(user, good) and not access.is_owner(user):
            ownership.refuse('mailbox_hr_head_only')
        if str(id) not in state['open']:
            ownership.refuse('not_found')
        one = state['open'][str(id)]
        _finish(state, str(id), 'line_mailbox_closed', by=ownership.full_name(user))
        _save(state)
        ownership.record('a personal mailbox closed' if one['whose'] else f'mailbox {one["mailbox"]} closed for {one["login"]}')
        return {'code': 'done'}
    return request_log.once('mailbox_close', request_id, act, content={'id': id})


@frappe.whitelist(methods=['POST'])
def mailbox_change_decide(ids, approve, request_id=None):
    """A person's own mailbox, typed in the sign-in service: yes or no by the HR Head (the owner for an HR Head). It is never somebody
    else's: that opens as a second one. Refusals: those of every signed decision, not_found, mailbox_second_only, mailbox_hr_head_only, ..."""
    yes = str(approve).lower() in ('1', 'true')

    def act():
        user = ownership.signed()
        return guard._decide(ids, yes, lambda change, approved, people: may_change(user, change, yes, approved, people))
    return request_log.once('mailbox_change_decide', request_id, act, content={'ids': ids, 'approve': yes})


def whose_answer(change, approved, people):
    """'owner' for the own mailbox of an HR Head, 'hr_head' for everybody else's."""
    good, both = heads(approved, people)
    return 'owner' if any(same(u, head, approved, people) for u in _users(change['person'], approved, people) for head in good + both) else 'hr_head'


def may_change(user, change, approve, approved, people):
    """content_guard asks for each chosen difference. `approve` None: the owner's list, where only an HR Head's mailbox can be decided."""
    if change['kind'] != 'mailbox':
        ownership.refuse('owner_only')
    uuid, after = change['person'], _login(change['after'])
    who = _users(uuid, approved, people)
    decides(user, who, approved, people)
    if not approve or not after:
        return
    state = _read()
    _ready(state)
    if not who:
        ownership.refuse('mailbox_not_one_person')
    if _name_waits(uuid, approved, people):
        ownership.refuse('mailbox_name_waits')
    # Somebody else's, by the field, by a name or address of theirs, by an account here or by a staff record; or a shared one.
    kind = (state['mail'].get(after) or {}).get('kind')
    others = [each for each in {*people, *approved['people']} if each != uuid and after in _names(each, approved, people)]
    account = frappe.db.get_value('User', {'name': after}, 'name')
    staff = [row for row in frappe.get_all('Employee', filters={'company_email': after}, fields=['name', 'user_id', 'company_email'])
             if _login(row.get('company_email')) == after and row.get('user_id') not in who]
    if change['others'] or kind == 'shared' or others or staff or account and account not in who:
        ownership.refuse('mailbox_second_only')
    if kind != 'person':       # the archive, its reader, a program's account, or none
        ownership.refuse('mailbox_not_one_person')


# ---------- the program on the mail server ----------

def _known():
    asked = hashlib.sha256((frappe.get_request_header(HEADER) or '').encode()).hexdigest()
    known = frappe.conf.get(CONFIG_KEY)
    known = known.get('token_sha256') if isinstance(known, dict) else None
    if not isinstance(known, str) or len(known) != 64 or not hmac.compare_digest(asked, known.lower()):
        frappe.throw('Not permitted', frappe.PermissionError)


def _shrunk(state, accounts, members):
    """An answer that has lost much at once is a fault of the mail server, or somebody's try: nothing is learnt from it."""
    lost = lambda before, now: len(before) - len([each for each in before if each in now])
    much = lambda before, now: lost(before, now) > max(2, len(before) // 5)
    return much(list(state['mail']), accounts) or much(state['members'], members)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=600, seconds=3600)
def openings(accounts, members, gone=None):
    """The program on the mail server, with its token. It says which mailboxes there are ({address: {id, kind}}), who is a member of which
    ([[login, address]]) and which openings it has looked for and not found any more (`gone`: [[login id, mailbox id]]). It gets `open` (`login`,
    `mailbox`, their ids, `until`, `read_only`) and `remove` (the same without the end), and `left`: whose
    address takes no mail and sends none (`mailbox`, `mailbox_id`, `name`, `successor`), None: leave it as it is. `refused`: nothing was learnt from it."""
    _known()
    accounts, members, gone = (json.loads(v) if isinstance(v, str) else v for v in (accounts, members, gone or []))
    if not isinstance(accounts, dict) or not isinstance(members, list) or not isinstance(gone, list):
        frappe.throw('Not permitted', frappe.PermissionError)
    accounts = {_login(a): {'id': str(one['id']), 'kind': one['kind'] if one['kind'] in ('person', 'shared') else 'other'} for a, one in accounts.items() if a}
    members = sorted([_login(a), _login(b)] for a, b in members)
    state, refused = _read(), None
    if _shrunk(state, accounts, members):
        if not frappe.cache.get_value('mailbox:shrunk'):
            frappe.cache.set_value('mailbox:shrunk', 1, expires_in_sec=86400)
            guard._say('notice_mailbox_shrunk')
        accounts, members = state['mail'], state['members']      # what we knew: closing goes on, and nobody is forgotten
        refused = 'shrunk'
    approved, people = _now()
    before = json.dumps(state, sort_keys=True)
    state['mail'], state['members'] = accounts, members
    now = int(time.time())
    if not refused and now - state['seen'] > SILENT_SECONDS / 3:
        state['seen'] = now
    ids = {one['id'] for one in accounts.values()}
    # Taken away on the mail server: nobody is asked, and it does not come back by being typed there again.
    for mark, one in list(state['open'].items()):
        if one['kind'] == 'found':
            there = [one['login'], one['mailbox']] in members or not {one['login_id'], one['mailbox_id']} <= ids
            one['gone'] = 0 if there else one['gone'] + 1
            if one['gone'] >= MISSING_TIMES:
                del state['open'][mark]
    _end(state, approved, people)
    for one in state['taken']:
        one['gone'] = 0 if {one['login_id'], one['mailbox_id']} <= ids else one['gone'] + 1     # an account that is deleted took its rights along
    state['taken'] = [t for t in state['taken'] if [t['login_id'], t['mailbox_id']] not in gone and t['gone'] < MISSING_TIMES]
    given = [[o['login'], o['mailbox']] for o in state['open'].values()]
    taken = [[t['login'], t['mailbox']] for t in state['taken']]
    logins = {_login(p['mailbox']) for p in people.values()} - {''}
    # A member nobody signs in as is a program, no person.
    typed = [pair for pair in members if pair[0] in logins and pair not in given and pair not in taken] if state['adopted'] else []
    for pair in typed:
        if pair not in state['noted']:
            _line(state, 'line_mailbox_unknown', name=pair[0], mailbox=pair[1])
    state['noted'] = typed
    special = sorted(a for a, one in accounts.items() if one['kind'] == 'other' and (a in state['shared'] or any(pair[1] == a and pair[0] in logins for pair in members)))
    for address in special:
        if address not in state['special']:
            guard._say('notice_mailbox_special', mailbox=address)
    state['special'] = special
    from erpnext_drive_integrations.custom_hr import mailbox_left
    left = mailbox_left.sent_off(state, approved, people)
    if json.dumps(state, sort_keys=True) != before:
        _keep(state)
    both = heads(approved, people)[1]
    entry = lambda login, mailbox: {'login': login, 'mailbox': mailbox, 'login_id': accounts[login]['id'], 'mailbox_id': accounts[mailbox]['id']}
    remove = [{k: v for k, v in t.items() if k != 'gone'} for t in state['taken']]
    if guard.mode() == 'on':
        remove += [entry(*pair) for pair in typed if pair[0] in accounts and pair[1] in accounts]
    return {'refused': refused, 'left': left, 'open': [dict({k: o[k] for k in ('login', 'mailbox', 'login_id', 'mailbox_id', 'until')}, read_only=o['kind'] in ('left', 'emergency'), found=o['kind'] == 'found')
                     for o in state['open'].values() if _still(o, state, both, approved, people)], 'remove': remove}


# ---------- every five minutes ----------

def tidy():
    """What is over is closed and written down, and whose staff record is whose is learnt. Told to the owner at once, and every day while it lasts:
    two roles in one person, and a program on the mail server that has not asked for an hour, because only it takes away what has ended."""
    state, approved = read(), guard.read()
    if state is ownership.UNREADABLE or not isinstance(approved, dict):
        return      # content_guard says it: both stand in the same place
    try:
        people = guard.look()[0]
    except signin_service.Unavailable:
        people = {}
    before = json.dumps(state, sort_keys=True)
    _end(state, approved, people)
    if people and state['adopted']:
        _learn(state, approved, people)
    from erpnext_drive_integrations.custom_hr import mailbox_left, mailbox_message
    mailbox_message.setting_seen(state)
    _look_at_the_record(state)
    if people:
        mailbox_message.tidy(state, approved, people)
        mailbox_left.remind(state, approved, people)
    if json.dumps(state, sort_keys=True) != before:
        try:
            _keep(state)
        except guard.Changed:
            if state['tell'] or any(one.get('told') for one in state['open'].values()):
                raise      # the job is undone with what it sent, and runs again: nobody is told twice
            return
    if state['seen'] and time.time() - state['seen'] > 3600 + SILENT_SECONDS / 3 and not frappe.cache.get_value('mailbox:silent'):
        frappe.cache.set_value('mailbox:silent', 1, expires_in_sec=86400)
        guard._say('notice_content_silent')
    for user in heads(approved, people)[1]:
        if not frappe.cache.get_value('mailbox:two-roles:' + user):
            frappe.cache.set_value('mailbox:two-roles:' + user, 1, expires_in_sec=86400)
            guard._say('notice_mailbox_two_roles', name=ownership.full_name(user))


# ---------- Monday ----------

def report_lines(first, until):
    """The hook `admin_record_told`: what was opened between two moments (aware datetimes), and what the comparison found, as
    [seconds, code, values]. The sentences are those of admin_record/rules.py. What is missing or changed is a line without a sentence,
    `line_broken`: the page then says that it is not complete, and still shows the rest."""
    lines, whole = written()
    found = guard.read()
    if found is ownership.UNREADABLE:
        whole = False
    else:
        lines += (found or {}).get('lines', [])
    return [line for line in lines if first.timestamp() <= line[0] < until.timestamp()] + ([] if whole else [[int(first.timestamp()), 'line_broken', {}]])


# ---------- on the server ----------

def adopt():
    """Once: who is a member of which mailbox now becomes the beginning, the groups there become the list of shared mailboxes, and each person's staff
    records are known as theirs. Answers the lists, for the HR Head to read."""
    guard._server()
    state = _read()
    approved, people = _now()
    if state['adopted']:
        return {'code': 'already_started'}
    if not state['seen']:
        return {'code': 'not_seen'}
    logins = {_login(p['mailbox']) for p in people.values()} - {''}
    state['shared'] = sorted([*state['shared'], *_unlisted(state)])
    state['shared'] = [a for a in state['shared'] if _whose(a, state, approved, people)['kind'] == 'shared']
    found = [pair for pair in state['members'] if pair[0] in logins and all(a in state['mail'] for a in pair)]
    now = int(time.time())
    for login, mailbox in found:
        mark = hashlib.sha256(json.dumps([mailbox, login, 'found']).encode()).hexdigest()[:16]
        state['open'][mark] = {'id': mark, 'mailbox': mailbox, 'kind': 'found', 'reader': '', 'person': '', 'login': login, 'reason': '', 'by': '',
                               'at': now, 'until': 0, 'whose': '', 'whose_name': '', 'login_id': state['mail'][login]['id'],
                               'mailbox_id': state['mail'][mailbox]['id'], 'gone': 0}
    _learn(state, approved, people, first=True)
    state['adopted'] = True
    _keep(state)
    return {'code': 'started', 'members': found, 'shared': state['shared'],
            'refused': sorted(a for a, one in state['mail'].items() if one['kind'] == 'other')}


def accept_smaller():
    """Many mailboxes were really deleted, and the owner was told of it: the next answer of the program counts, whatever it lacks."""
    guard._server()
    state = _read()
    state['mail'], state['members'] = {}, []
    _keep(state)
    frappe.cache.set_value('mailbox:shrunk', None)
    return {'code': 'done'}


def forget():
    """With content_guard's own way back, and after a refresh of the test site. What is open on the mail server closes at the program's next
    run, or with its `close`. The record of openings and closings stays and goes on; only one that this server cannot read (a copy of another
    site's) is started anew."""
    state = read()
    if state is not ownership.UNREADABLE and state['v']:
        fresh = json.loads(json.dumps(EMPTY))
        return _keep(dict(fresh, v=state['v'], last=state['last'], anchor=state['anchor']))
    with _registry() as db:
        db.execute('DELETE FROM mailbox_lines WHERE site=?', (frappe.local.site,))
        db.execute('DELETE FROM mailbox_access WHERE site=?', (frappe.local.site,))
    frappe.db.set_global(STARTED, None)
