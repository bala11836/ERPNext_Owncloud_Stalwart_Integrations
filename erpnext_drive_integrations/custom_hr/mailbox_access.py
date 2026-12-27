"""Who may open a mailbox that is not their own: the HR Head decides, on their key phone (owner, 27 December 2026).

* **A shared mailbox:** the HR Head names who opens it. **Somebody's personal mailbox:** only after the person has left, or in an
  emergency, which ends by itself after `mailbox_emergency_hours`; always with a reason.
* **Nobody decides for themselves,** also not through a second account. A mailbox of an HR Head is the owner's decision; so is a mailbox
  *for* an HR Head when there is no other one. An administrator decides nothing, and an administrator who is also HR Head is refused and
  the owner is told. Without an HR Head nobody decides.
* **It opens beside the person's own mailbox:** a small program on the mail server (integrations/mail/mailbox_access.py) asks here every
  minute and gives the person's own mail account access to the second mailbox, or takes it away. No password, no other sign-in.
* **The owner reads it on Monday** (`report_pages`); only the two roles in one person are told at once.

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
KEEP_SECONDS = 100 * 86400               # the lines of the weekly report, which shows twelve weeks
LINES = 1000
EMPTY = {'v': 0, 'adopted': False, 'open': {}, 'taken': [], 'noted': [], 'mail': {}, 'members': [], 'seen': 0, 'lines': []}


# ---------- what was decided ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS mailbox_access (site TEXT PRIMARY KEY, v INTEGER NOT NULL, sealed TEXT NOT NULL)')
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
    """Written only over the version it was made from."""
    was, now = state['v'], int(time.time())
    state['lines'] = [one for one in state['lines'] if now - one[0] < KEEP_SECONDS][-LINES:]
    sealed = ownership.seal(dict(state, v=was + 1))
    with _registry() as db:
        if was == 0:
            done = db.execute('INSERT OR IGNORE INTO mailbox_access (site, v, sealed) VALUES (?, 1, ?)', (frappe.local.site, sealed))
        else:
            done = db.execute('UPDATE mailbox_access SET v=?, sealed=? WHERE site=? AND v=?', (was + 1, sealed, frappe.local.site, was))
        if done.rowcount != 1:
            raise guard.Changed()
    if was == 0:
        frappe.db.set_global(STARTED, '1')
    state['v'] = was + 1


def _line(state, code, **values):
    """For Monday's report, and for the error log while its sentence is not agreed."""
    state['lines'].append([int(time.time()), code, values])
    guard.unsaid(code, values)


# ---------- who is who ----------

def _login(value):
    return str(value or '').strip().lower()


def _users(person):
    """The accounts here of one person of the sign-in service."""
    found = (frappe.db.get_value('User', {'name': name}, 'name') for name in {_login(person['username']), _login(person['email'])} if name)
    return {user for user in found if user}


def _person(user, people):
    """The one person of the sign-in service who is this account, else None."""
    name = signin_service.username(user)
    found = [uuid for uuid, p in people.items() if name in (_login(p['username']), _login(p['email']))]
    return found[0] if len(found) == 1 else None


def _employees(user):
    return frappe.get_all('Employee', filters={'user_id': user}, pluck='name')


def same(a, b, people):
    """Whether two accounts are one human: one name, one staff record, one mail or mobile on two of them, or one mail address there."""
    from erpnext_drive_integrations.custom_hr import work_from_home
    if rules.one_account(a, b):
        return True
    if any(work_from_home.same_human(a, each) for each in _employees(b)) or any(work_from_home.same_human(b, each) for each in _employees(a)):
        return True
    mails = [{_login(p['email']) for p in people.values() if signin_service.username(user) in (_login(p['username']), _login(p['email']))} - {''}
             for user in (a, b)]
    return bool(mails[0] & mails[1])


def _administrators(people):
    """Every administrator, of the business system or of the sign-in service."""
    from erpnext_drive_integrations.custom_hr import administrators
    found = set(administrators.holders())
    for person in people.values():
        if '*' in person['groups']:
            found |= _users(person)
    return found


def heads(people):
    """(the HR Heads who may decide, those who are an administrator too, by whichever account)."""
    holders = [u for u in sorted(access_holders()) if frappe.db.get_value('User', u, 'enabled')]
    admins = _administrators(people)
    both = [u for u in holders if any(same(u, a, people) for a in admins)]
    return [u for u in holders if u not in both], both


def access_holders():
    return {u for u in frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': access.HR_HEAD_ROLE}, pluck='parent')
            if u not in ownership.SERVER}


# ---------- whose mailbox it is ----------

def _whose(mailbox, state, approved, people):
    """{'kind': shared or personal, 'people': [names here], 'known': somebody is known}. Personal is what one person signs in with, or had:
    what only somebody typed in the sign-in service makes no mailbox a shared one. Nobody known and no group: personal, so only an emergency
    opens it."""
    holders = [uuid for uuid, p in approved['people'].items() if _login(p['mailbox']) == mailbox]
    if len(holders) > 1:
        return {'kind': 'shared', 'users': set(), 'known': True, 'name': ''}
    had = [entry for value, entry in approved['had'].get('mailbox', {}).items() if _login(value) == mailbox]
    typed = [uuid for uuid, p in people.items() if _login(p['mailbox']) == mailbox]
    uuids = list(dict.fromkeys(holders + [entry[0] for entry in had] + ([] if holders or had else typed)))
    users, names = set(), []
    for uuid in uuids:
        person = people.get(uuid) or approved['people'].get(uuid)
        if person:
            users |= _users(person)
            names.append(person['name'] or person['username'])
    for row in frappe.get_all('Employee', filters={'company_email': mailbox}, fields=['name', 'user_id', 'employee_name']):
        if row.get('company_email') == mailbox:
            users |= {row['user_id']} if row.get('user_id') else set()
            names.append(row.get('employee_name') or row['name'])
    if not uuids and not names and state['mail'].get(mailbox) == 'Group':
        return {'kind': 'shared', 'users': set(), 'known': True, 'name': ''}
    return {'kind': 'personal', 'users': users, 'known': bool(users), 'name': ', '.join(dict.fromkeys(names))}


def _left(users):
    """The staff record says so, for every record of the person; an account that is only switched off does not."""
    rows = [row for user in users for row in frappe.get_all('Employee', filters={'user_id': user}, fields=['name', 'status'])]
    return bool(rows) and all(row['status'] == 'Left' for row in rows)


# ---------- who decides ----------

def _refuse_administrator(user, code):
    from erpnext_drive_integrations.admin_record import service
    service.refused('other', code=code, call='custom_hr.mailbox_access')
    ownership.refuse(code)


def decides(user, about, people, reader=None):
    """Refuses unless this person decides. `about`: the accounts whose mailbox it is; `reader`: who would open it."""
    good, both = heads(people)
    if rules.among(user, both):
        _refuse_administrator(user, 'mailbox_two_roles')
    for one in [reader, *about]:
        if one and same(user, one, people):
            ownership.refuse('mailbox_not_for_yourself')
    owner = access.is_owner(user)
    of_a_head = any(same(one, head, people) for one in about for head in good + both)
    if of_a_head:
        if not owner:
            ownership.refuse('mailbox_owner_decides')
        return 'owner'
    if rules.among(user, good):
        return 'hr_head'
    if owner and reader and any(same(reader, head, people) for head in good):
        return 'owner'
    if not good:
        ownership.refuse('mailbox_no_hr_head')
    if rules.among(user, _administrators(people)):
        _refuse_administrator(user, 'mailbox_hr_head_only')
    ownership.refuse('mailbox_hr_head_only')


def _now():
    """The people as the sign-in service has them and as they were approved."""
    approved = guard.read()
    if approved is None or approved is ownership.UNREADABLE:
        ownership.refuse('server_only')
    try:
        return approved, guard.look()[0]
    except signin_service.Unavailable as error:
        guard._not_read(error)


def _reader(user, people, approved):
    """The person's own mail login, approved and used by nobody else: access given to a login somebody shares would open it for them too."""
    uuid = _person(user, people)
    login = _login(people[uuid]['mailbox']) if uuid else ''
    if not login or _login((approved['people'].get(uuid) or {}).get('mailbox')) != login or not _alone(login, people):
        ownership.refuse('mailbox_reader_own')
    return uuid, login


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


def _open(mailbox, reader, reason, emergency, asked):
    mailbox, reason = _login(mailbox), str(reason or '').strip()[:1000]
    state = _read()
    approved, people = _now()
    if time.time() - state['seen'] > SILENT_SECONDS:
        ownership.refuse('mailbox_not_ready')
    if mailbox not in state['mail'] or not (reader := frappe.db.get_value('User', {'name': str(reader or '')}, 'name')) \
            or not frappe.db.get_value('User', reader, 'enabled'):
        ownership.refuse('not_found')
    whose = _whose(mailbox, state, approved, people)
    by = decides(asked, whose['users'], people, reader)
    if any(same(reader, one, people) for one in whose['users']):
        ownership.refuse('mailbox_own_already')
    kind = 'shared'
    if whose['kind'] == 'personal':
        if any(ownership.is_owner_account(one) for one in whose['users']):
            ownership.refuse('mailbox_of_the_owner')
        if len(reason) < 5:
            ownership.refuse('mailbox_reason')
        if not ownership.is_owner_account(reader) and any(same(reader, one, people) for one in _administrators(people)):
            ownership.refuse('mailbox_reader_admin')
        kind = 'left' if whose['known'] and _left(whose['users']) else 'emergency'
        if kind == 'emergency' and not emergency:
            ownership.refuse('mailbox_still_here')
    uuid, login = _reader(reader, people, approved)
    if login == mailbox:
        ownership.refuse('mailbox_own_already')
    _end(state)
    if any(one['mailbox'] == mailbox and one['login'] == login for one in state['open'].values()):
        ownership.refuse('mailbox_open_already')
    now = int(time.time())
    mark = hashlib.sha256(json.dumps([mailbox, login, now]).encode()).hexdigest()[:16]
    until = now + _hours() * 3600 if kind == 'emergency' else 0
    state['open'][mark] = {'id': mark, 'mailbox': mailbox, 'kind': kind, 'reader': reader, 'person': uuid, 'login': login, 'reason': reason,
                           'by': asked, 'at': now, 'until': until, 'whose': sorted(whose['users']), 'whose_name': whose['name']}
    state['taken'] = [pair for pair in state['taken'] if pair != [login, mailbox]]
    _line(state, 'line_mailbox_' + kind, by=ownership.full_name(asked), name=ownership.full_name(reader), mailbox=mailbox, whose=whose['name'],
          hours=_hours(), reason=reason)
    _save(state)
    ownership.record(f'{by}: {kind} mailbox {mailbox} opened for {reader}', reason)
    return {'code': 'done', 'id': mark, 'kind': kind, 'until': until or None}


def _finish(state, mark, code, **values):
    one = state['open'].pop(mark)
    if one['kind'] in ('found', 'shared') and [one['login'], one['mailbox']] not in state['taken']:
        state['taken'].append([one['login'], one['mailbox']])
    _line(state, code, name=ownership.full_name(one['reader']) if one['reader'] else one['login'], mailbox=one['mailbox'], **values)


def _end(state):
    """An emergency that is over, a person who came back, a reader who is gone: closed without anybody asked."""
    for mark, one in list(state['open'].items()):
        if _over(one):
            _finish(state, mark, 'line_mailbox_ended')


def _over(one):
    return one['kind'] != 'found' and bool(one['until'] and time.time() >= one['until'] or not frappe.db.get_value('User', one['reader'], 'enabled')
                                           or one['kind'] == 'left' and not _left(one['whose']))


# ---------- the calls of the phone app ----------

@frappe.whitelist(methods=['GET'])
def mailbox_list():
    """For the HR Head and the owner. `decides`: hr_head or owner; `open`: who opens what now (`id`, `mailbox`, `kind`: shared, left,
    emergency, found; `name`, `whose`, `until`); `mailboxes`: `address`, `kind`, `whose`, `left`; `readers`: `user`, `name`; `changes`: own
    mailboxes that wait for an answer (`id`, `name`, `before`, `after`, `others`); `hours`. Nothing about what is in a mailbox.
    Refusals: phone_only, mailbox_hr_head_only, mailbox_no_hr_head, mailbox_two_roles, server_only, signin_service_error."""
    user = ownership.require_app()
    state = _read()
    approved, people = _now()
    good, both = heads(people)
    if rules.among(user, both):
        _refuse_administrator(user, 'mailbox_two_roles')
    if not rules.among(user, good) and not access.is_owner(user):
        ownership.refuse('mailbox_hr_head_only' if good else 'mailbox_no_hr_head')
    mine = 'hr_head' if rules.among(user, good) else 'owner'
    boxes = []
    for address in sorted(state['mail']):
        whose = _whose(address, state, approved, people)
        boxes.append({'address': address, 'kind': whose['kind'], 'whose': whose['name'], 'left': whose['kind'] == 'personal' and _left(whose['users'])})
    readers = [{'user': u, 'name': ownership.full_name(u)} for uuid, p in people.items() if p['mailbox'] and _alone(_login(p['mailbox']), people)
               for u in sorted(_users(p)) if frappe.db.get_value('User', u, 'enabled')]
    return {'code': 'done', 'decides': mine, 'hours': _hours(), 'mailboxes': boxes, 'readers': readers,
            'open': [{'id': o['id'], 'mailbox': o['mailbox'], 'kind': o['kind'], 'whose': o['whose_name'], 'until': o['until'] or None,
                      'name': ownership.full_name(o['reader']) if o['reader'] else o['login']} for o in state['open'].values() if not _over(o)],
            'changes': [{'id': c['id'], 'name': c['name'], 'before': c['before'], 'after': c['after'], 'others': c['others']}
                        for c in guard._open()[2] if c['kind'] == 'mailbox' and whose_answer(c, people) == mine]}


@frappe.whitelist(methods=['POST'])
def mailbox_open(mailbox, reader, reason=None, emergency=0, request_id=None):
    """A second mailbox for a person, signed on the key phone. Answers `id`, `kind`, `until`. Refusals: those of every signed decision,
    not_found, server_only, signin_service_error, request_too_old, and every `mailbox_...` code of owner_rules.MAILBOX_CODES."""
    urgent = str(emergency).lower() in ('1', 'true')

    def act():
        return _open(mailbox, reader, reason, urgent, ownership.signed())
    return request_log.once('mailbox_open', request_id, act,
                            content={'mailbox': mailbox, 'reader': reader, 'reason': reason, 'emergency': urgent})


@frappe.whitelist(methods=['POST'])
def mailbox_close(id, request_id=None):   # noqa: A002 - the field's name in the list
    """Taken away again, by an HR Head or the owner. Refusals: those of every signed decision, not_found, mailbox_hr_head_only, mailbox_two_roles."""
    def act():
        user = ownership.signed()
        state = _read()
        _, people = _now()
        good, both = heads(people)
        if rules.among(user, both):
            _refuse_administrator(user, 'mailbox_two_roles')
        if not rules.among(user, good) and not access.is_owner(user):
            ownership.refuse('mailbox_hr_head_only')
        if str(id) not in state['open']:
            ownership.refuse('not_found')
        one = state['open'][str(id)]
        _finish(state, str(id), 'line_mailbox_closed', by=ownership.full_name(user))
        _save(state)
        ownership.record(f'mailbox {one["mailbox"]} closed for {one["login"]}')
        return {'code': 'done'}
    return request_log.once('mailbox_close', request_id, act, content={'id': id})


@frappe.whitelist(methods=['POST'])
def mailbox_change_decide(ids, approve, request_id=None):
    """A person's own mailbox, typed in the sign-in service: yes or no by the HR Head (the owner for an HR Head). It is never somebody
    else's: that opens as a second one. Refusals: those of every signed decision, not_found, mailbox_second_only, mailbox_hr_head_only, ..."""
    yes = str(approve).lower() in ('1', 'true')

    def act():
        user = ownership.signed()
        return guard._decide(ids, yes, lambda change, people: may_change(user, change, yes, people))
    return request_log.once('mailbox_change_decide', request_id, act, content={'ids': ids, 'approve': yes})


def whose_answer(change, people):
    """'owner' for the own mailbox of an HR Head, 'hr_head' for everybody else's."""
    good, both = heads(people)
    return 'owner' if any(same(u, head, people) for u in _users(people[change['person']]) for head in good + both) else 'hr_head'


def may_change(user, change, approve, people):
    """content_guard asks for each chosen difference. `approve` None: the owner's list, where only an HR Head's mailbox can be decided."""
    if change['kind'] != 'mailbox':
        ownership.refuse('owner_only')
    who = _users(people[change['person']])
    decides(user, who, people)
    after = _login(change['after'])
    if approve is not False and after and (change['others'] or _read()['mail'].get(after) == 'Group'):
        ownership.refuse('mailbox_second_only')


# ---------- the program on the mail server ----------

def _known():
    asked = hashlib.sha256((frappe.get_request_header(HEADER) or '').encode()).hexdigest()
    known = frappe.conf.get(CONFIG_KEY)
    known = known.get('token_sha256') if isinstance(known, dict) else None
    if not isinstance(known, str) or len(known) != 64 or not hmac.compare_digest(asked, known.lower()):
        frappe.throw('Not permitted', frappe.PermissionError)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=600, seconds=3600)
def openings(accounts, members):
    """The program on the mail server, with its token. It says which mailboxes there are ({address: User or Group}) and who is a member of
    which ([[login, address]]); it gets `open` (`login`, `mailbox`, `until`, `read_only`) and `remove` ([[login, address]]). No mail, no names."""
    _known()
    accounts, members = (json.loads(v) if isinstance(v, str) else v for v in (accounts, members))
    state = _read()
    _, people = _now()
    before = json.dumps(state, sort_keys=True)
    if not isinstance(accounts, dict) or not isinstance(members, list):
        frappe.throw('Not permitted', frappe.PermissionError)
    state['mail'] = {_login(a): 'Group' if k == 'Group' else 'User' for a, k in accounts.items() if a}
    state['members'] = there = sorted([_login(a), _login(b)] for a, b in members)
    now = int(time.time())
    if now - state['seen'] > SILENT_SECONDS / 3:
        state['seen'] = now
    # Taken away on the mail server: nobody is asked, and it does not come back by being typed there again.
    for mark, one in list(state['open'].items()):
        if one['kind'] == 'found' and [one['login'], one['mailbox']] not in there:
            del state['open'][mark]
    _end(state)
    state['taken'] = [pair for pair in state['taken'] if pair in there]
    given = [[o['login'], o['mailbox']] for o in state['open'].values()]
    logins = {_login(p['mailbox']) for p in people.values()} - {''}
    # A member nobody signs in as is a program, no person.
    typed = [pair for pair in there if pair[0] in logins and pair not in given and pair not in state['taken']] if state['adopted'] else []
    for pair in typed:
        if pair not in state['noted']:
            _line(state, 'line_mailbox_unknown', name=pair[0], mailbox=pair[1])
    state['noted'] = typed
    if json.dumps(state, sort_keys=True) != before:
        _keep(state)
    return {'open': [{'login': o['login'], 'mailbox': o['mailbox'], 'until': o['until'], 'read_only': o['kind'] in ('left', 'emergency')}
                     for o in state['open'].values() if o['kind'] == 'found' or _still(o, people)],
            'remove': state['taken'] + (typed if guard.mode() == 'on' else [])}


def _still(one, people):
    """The reader's login is still theirs alone; otherwise the second mailbox is held back until it is again."""
    person = people.get(one['person'])
    return bool(person) and _login(person['mailbox']) == one['login'] and _alone(one['login'], people)


# ---------- every five minutes ----------

def tidy():
    """What is over is closed and written down. Told to the owner at once, and every day while it lasts: two roles in one person, and a program on the
    mail server that has not asked for an hour, because only it takes away what has ended."""
    state = read()
    if state is ownership.UNREADABLE:
        return      # content_guard says it: both stand in the same place
    try:
        people = guard.look()[0]
    except signin_service.Unavailable:
        people = {}
    before = json.dumps(state, sort_keys=True)
    _end(state)
    if json.dumps(state, sort_keys=True) != before:
        try:
            _keep(state)
        except guard.Changed:
            return
    if state['seen'] and time.time() - state['seen'] > 3600 + SILENT_SECONDS / 3 and not frappe.cache.get_value('mailbox:silent'):
        frappe.cache.set_value('mailbox:silent', 1, expires_in_sec=86400)
        guard._say('notice_content_silent')
    for user in heads(people)[1]:
        if not frappe.cache.get_value('mailbox:two-roles:' + user):
            frappe.cache.set_value('mailbox:two-roles:' + user, 1, expires_in_sec=86400)
            guard._say('notice_mailbox_two_roles', name=ownership.full_name(user))


# ---------- Monday ----------

def report_pages(first):
    """The hook `admin_record_pages`: what was opened in the week from the Monday `first`, and what the comparison found. Only agreed texts."""
    begin = datetime.datetime(first.year, first.month, first.day, tzinfo=ownership.zone())
    until = (begin + datetime.timedelta(days=7)).replace(hour=0)
    lines = []
    for state in (read(), guard.read()):
        if isinstance(state, dict):
            lines += state.get('lines', [])
    said = [rules.text(code, **values) for at, code, values in sorted(lines, key=lambda one: one[0])
            if begin.timestamp() <= at < until.timestamp() and code in rules.TEXTS]
    if not said or 'line_mailbox_title' not in rules.TEXTS:
        return []
    return [{'title': rules.text('line_mailbox_title'), 'parts': [{'heading': '', 'lines': list(dict.fromkeys(said))}], 'nothing': None, 'too_little': None}]


# ---------- on the server ----------

def adopt():
    """Once: who is a member of which mailbox now becomes the beginning. Answers the list, for the HR Head to read."""
    guard._server()
    state = _read()
    approved, people = _now()
    if state['adopted']:
        return {'code': 'already_started'}
    if not state['seen']:
        return {'code': 'not_seen'}
    logins = {_login(p['mailbox']) for p in people.values()} - {''}
    given = [[o['login'], o['mailbox']] for o in state['open'].values()]
    found = [pair for pair in state['members'] if pair[0] in logins and pair not in given]
    now = int(time.time())
    for login, mailbox in found:
        mark = hashlib.sha256(json.dumps([mailbox, login, 'found']).encode()).hexdigest()[:16]
        state['open'][mark] = {'id': mark, 'mailbox': mailbox, 'kind': 'found', 'reader': '', 'person': '', 'login': login, 'reason': '', 'by': '',
                               'at': now, 'until': 0, 'whose': [], 'whose_name': ''}
    state['adopted'] = True
    _keep(state)
    return {'code': 'started', 'members': found}


def forget():
    """With content_guard's own way back, and after a refresh of the test site. What is open on the mail server closes at the program's next
    run, or with its `close`."""
    with _registry() as db:
        db.execute('DELETE FROM mailbox_access WHERE site=?', (frappe.local.site,))
    frappe.db.set_global(STARTED, None)
