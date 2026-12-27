"""Who may look into a department or a project that is not their own (owner, 27 December 2026).

* **Two dimensions:** a project manager is top in their projects, a head in their department across all projects. The level "Top management"
  opens nothing by itself, in tasks and in chat. Everybody's own place stays as it was.
* **Somebody else is let in by the top person of that area,** signed on the key phone, and taken out again by whoever is its top person then.
  Nobody lets in themselves or a second account of theirs. An administrator, HR or the owner cannot do it in their place.
* **A group** is a chat room that belongs to no project and to no single department (company-wide, management), or one that the company's
  list marks closed (pay, one person's record, an investigation). Only the HR Head lets people in there: no administrator, not the owner, nor
  the list of spaces or a designation. The HR Head's own entry needs the owner's yes. Without an HR Head nobody is let in.
* **What it opens:** reading the tasks and the chat rooms of the area. Directing its tasks stays with the top person.
* **It ends by itself** when the person leaves, is locked, or their account is no longer the one of their employee record.
* **The first day** is the day the owner switches the rule on (`SETTING`, off by default: who sees what stays as it was, by the old level).
  Nobody is let in by the old level then. Each top person sees who had access to their area through it, and answers. Only the owner switches it,
  on the key phone, on and off; both are lines of the Monday report. What counts is the sealed record, not the setting's field.

What was decided stands sealed in the sign-in registry, outside the database, as in custom_hr/mailbox_access.py: no form, no import, no REST
call and no role reaches it. Guide: docs/guides/team-tasks-and-inbox.md. Written with AI assistance (Claude).
"""
import contextlib
import json
import time

import frappe

from erpnext_drive_integrations.custom_hr import installed, owner_rules, ownership, request_log
from erpnext_drive_integrations.team_tasks import rules

DEPARTMENT, PROJECT, GROUP = 'department', 'project', 'group'   # a group: the address of its room (chat_rooms/rules.py `belongs`)
DOCTYPES = {DEPARTMENT: ('Department', 'department_name'), PROJECT: ('Project', 'project_name')}
ONLY = {DEPARTMENT: 'area_head_only', PROJECT: 'area_manager_only', GROUP: 'area_hr_head_only'}   # who else tries gets this sentence
SETTING = 'areas_by_top_person'
STARTED = 'areas_started'
LOCAL = 'team_task_areas'      # (is the rule on, who was let in), read once a request
KEEP_SECONDS = 100 * 86400   # the lines of the weekly report, which shows twelve weeks
LINES = 2000
MOST = 200                   # names in one answer to the first day's list
# `on`: the rule is in force. `open`: {area: {account: {employee, by, at}}}; `before`: {account: {employee, all, projects}}, who had access through the old level when it was switched on, None
# before that; `answered`: {area: [accounts]}; `lines`: [seconds, code, values].
EMPTY = {'v': 0, 'on': False, 'open': {}, 'before': None, 'answered': {}, 'lines': []}
NO_SCREEN = 'area_no_screen'   # shown as the code: its text is proposed, not agreed
refuse = ownership.refuse


class Changed(Exception):
    """Somebody else wrote meanwhile."""


# ---------- what was decided ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS team_areas (site TEXT PRIMARY KEY, v INTEGER NOT NULL, sealed TEXT NOT NULL)')
        yield db


def read():
    """The state, or ownership.UNREADABLE: also when it was there once and is gone."""
    with _registry() as db:
        row = db.execute('SELECT v, sealed FROM team_areas WHERE site=?', (frappe.local.site,)).fetchone()
    if row is None:
        return ownership.UNREADABLE if frappe.db.get_global(STARTED) else json.loads(json.dumps(EMPTY))
    state = ownership.unseal(row['sealed'])
    if state is ownership.UNREADABLE or not isinstance(state.get('open'), dict):
        return ownership.UNREADABLE
    return dict(json.loads(json.dumps(EMPTY)), **dict(state, v=row['v']))


def _read():
    state = read()
    if state is ownership.UNREADABLE:
        refuse('server_only')
    return state


def _keep(state):
    """Written only over the version it was made from."""
    was, now = state['v'], int(time.time())
    state['lines'] = [one for one in state['lines'] if now - one[0] < KEEP_SECONDS][-LINES:]
    sealed = ownership.seal(dict(state, v=was + 1))
    with _registry() as db:
        if was == 0:
            done = db.execute('INSERT OR IGNORE INTO team_areas (site, v, sealed) VALUES (?, 1, ?)', (frappe.local.site, sealed))
        else:
            done = db.execute('UPDATE team_areas SET v=?, sealed=? WHERE site=? AND v=?', (was + 1, sealed, frappe.local.site, was))
        if done.rowcount != 1:
            raise Changed()
    if was == 0:
        frappe.db.set_global(STARTED, '1')
    state['v'] = was + 1
    setattr(frappe.local, LOCAL, None)


def _save(state):
    try:
        _keep(state)
    except Changed:
        refuse('request_too_old')


def _key(kind, area):
    return f'{kind}:{area}'


def _line(state, act, key, user, by=None):
    """For the area's own list and the owner's Monday report. `act`: in, off, no (the first day's list), over (by itself)."""
    kind, _, area = key.partition(':')
    values = {'name': ownership.full_name(user), 'user': user, kind: label(kind, area), 'area': key}
    if by:
        values.update(by=ownership.full_name(by), role='owner' if ownership.is_owner_account(by) and kind == GROUP else 'hr_head')
        if kind != GROUP:
            values.pop('role')   # the sentence says it: head of Accounts, project manager of project A
    state['lines'].append([int(time.time()), f'line_area_{act}_{kind}', values])


# ---------- who is who ----------

def _groups():
    from erpnext_drive_integrations.chat_rooms import sync
    return sync.groups()


def label(kind, area):
    if kind == GROUP:
        return _groups().get(area, {}).get('name') or area
    doctype, field = DOCTYPES[kind]
    return frappe.db.get_value(doctype, area, field) or area


def _place(kind, area):
    """As the agreed texts name it: Accounts, project A."""
    return ('project ' if kind == PROJECT else '') + label(kind, area)


def _employee(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')


def _here(user, employee):
    """The same person, still working here and not locked."""
    from erpnext_drive_integrations.custom_hr import presence
    return bool(employee) and _employee(user) == employee and bool(frappe.db.get_value('User', user, 'enabled')) and not presence.suspended(user)


def heads():
    """`installed.heads()`. A record that cannot be read makes nobody a head: the designation decides only on a site that never had one."""
    found = installed.heads()
    return {} if found is None and ownership.read() is ownership.UNREADABLE else found


def _levels():
    return {row['designation']: rules.level_of(row['level']) for row in frappe.get_all('Team Task Level', fields=['designation', 'level'])}


def _rows():
    return frappe.get_all('Team Task Scope Item', filters={'parenttype': 'Team Task Scope'}, fields=['parent', 'project', 'department'])


def _staff():
    return frappe.get_all('Employee', filters={'status': 'Active'}, fields=['name', 'user_id', 'designation'])


def managers():
    """{account: {projects}} of the project managers, as the tasks and the chat know them: the designation's level and the rows."""
    levels, rows, found = _levels(), _rows(), {}
    for person in _staff():
        if person.get('user_id') and levels.get(person.get('designation')) == rules.PM:
            mine = {row['project'] for row in rows if row['parent'] == person['user_id'] and row.get('project')}
            if mine:
                found[person['user_id']] = mine
    return found


def _writes_rows(user):
    """An administrator or HR may write a designation, its level and a project's row, so they may have made themselves the project manager:
    such a one, by whichever account, lets nobody into a project."""
    return bool(installed.same_person(user, sorted({*installed.holders(owner_rules.ADMIN_ROLE), *installed.holders(installed.HR_ROLE)})))


def _hr_heads():
    """The accounts with the HR Head's role, whoever they are."""
    return installed.holders(installed.HR_ROLE)


def _hr_head(user):
    """The HR Head who decides: no administrator (with a second account neither) and not the owner."""
    return owner_rules.among(user, _hr_heads()) and not ownership.is_owner_account(user) and not installed.same_person(
        user, installed.holders(owner_rules.ADMIN_ROLE))


def top_of(user):
    """[(kind, area)] this person is the top person of."""
    if not _here(user, _employee(user)):
        return []
    known = heads() or {}
    found = [(DEPARTMENT, area) for area in known.get(installed._mine(user, known), ())]
    projects = managers().get(user, ())
    if projects and not _writes_rows(user):
        found += [(PROJECT, area) for area in projects]
    if _hr_head(user):
        found += [(GROUP, area) for area in _groups()]
    return sorted(found)


# ---------- what the tasks and the chat ask ----------

def on():
    """Is the rule in force. A record that cannot be read means yes: nothing opens because of a damage."""
    return _now()[0]


def let_in():
    """{(account, employee): {'department': {...}, 'project': {...}, 'group': {...}}} of everybody let in, read once a request. A record that cannot be read
    lets nobody in, and no task or room fails for it."""
    return _now()[1]


def _now():
    local = getattr(frappe, 'local', None)
    kept = getattr(local, LOCAL, None)
    if kept is not None or local is None:
        return kept or (False, {})
    try:
        state = read()
    except Exception:  # noqa: BLE001 - a site that never switched it on goes on as before
        state = ownership.UNREADABLE if frappe.db.get_global(STARTED) else EMPTY
    found = {}
    if state is ownership.UNREADABLE:
        frappe.log_error(title='Who was let into a department or project cannot be read: nobody is')
        state = dict(EMPTY, on=True)
    for key, people in state['open'].items():
        kind, _, area = key.partition(':')
        for user, one in people.items():
            found.setdefault((user, one['employee']), {DEPARTMENT: set(), PROJECT: set(), GROUP: set()})[kind].add(area)
    setattr(local, LOCAL, (bool(state['on']), found))
    return getattr(local, LOCAL)


def opened(user, employee):
    """(departments, projects, groups) somebody was let into and still is; nothing while the rule is off."""
    mine = let_in().get((user, employee)) if employee and on() else None
    return (mine[DEPARTMENT], mine[PROJECT], mine[GROUP]) if mine and _here(user, employee) else (set(), set(), set())


# ---------- telling people ----------

def _quiet(by):
    """The one place that asks whether people hear of it (owner, 27 December 2026: not during implementation and migration). The answer is the
    common function's; while the branch that brings it is not joined, a missing one means "not quiet"."""
    from erpnext_drive_integrations.custom_hr import personal_window
    ask = getattr(personal_window, 'quiet', None)
    return bool(ask and ask(by))


def _tell(user, key, by):
    """Who was let in reads it in the app. No text is agreed for who was taken out. Such a notice wakes no phone, so nothing of it stands on a
    lock screen."""
    if not _quiet(by):
        kind, _, area = key.partition(':')
        ownership.tell([user], 'notice_area_let_in', mail=False, by=ownership.full_name(by), area=_place(kind, area))


def _rooms(users):
    """Their rooms follow at once, not only with the hourly run. The tasks need nothing: they ask at every call."""
    from erpnext_drive_integrations.chat_rooms import sync
    for user in users:
        sync.follow(user)


# ---------- letting in and taking out ----------

def _top(kind, area, people=()):
    """The signed top person of this area, or a refusal. Of an HR Head in a group the owner decides, also when there are two HR Heads. An
    administrator's try is a line of the record of administrators."""
    from erpnext_drive_integrations.custom_hr import access
    user = ownership.signed()
    if not on():
        refuse('area_not_on')
    if kind not in ONLY or not area or not (area in _groups() if kind == GROUP else frappe.db.exists(DOCTYPES[kind][0], area)):
        refuse('not_found')
    of_hr_heads = [bool(installed.same_person(each, _hr_heads())) for each in people if kind == GROUP]
    if any(of_hr_heads):
        if all(of_hr_heads) and access.is_owner(user):
            return user
        if (kind, area) in top_of(user):
            refuse('owner_only')
    elif (kind, area) in top_of(user):
        return user
    from erpnext_drive_integrations.custom_hr import administrators
    if owner_rules.among(user, administrators.holders()):
        from erpnext_drive_integrations.admin_record import service as record
        record.refused('other', code=ONLY[kind], call='team_tasks.areas')
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(owner_rules.text(ONLY[kind], area=label(kind, area)), ONLY[kind], frappe.PermissionError)


def _put(state, key, user, by):
    """One person in; the caller has checked the area."""
    from erpnext_drive_integrations.team_tasks import service
    person = ownership._person(user)
    if installed.same_person(person, [by]):
        refuse('area_not_for_yourself')
    employee = _employee(person)
    if person not in service.assignable() or not _here(person, employee):
        refuse('person_inactive', frappe.ValidationError)
    kind, _, area = key.partition(':')
    if kind != GROUP and (kind, area) in top_of(person) or person in state['open'].get(key, {}):
        refuse('area_already')
    state['open'].setdefault(key, {})[person] = {'employee': employee, 'by': by, 'at': int(time.time())}
    _answered(state, key, person)
    _line(state, 'in', key, person, by)
    return person


def _answered(state, key, user):
    if user in (state['before'] or {}) and user not in state['answered'].setdefault(key, []):
        state['answered'][key].append(user)


def _out(state, key, user, act, by=None):
    state['open'][key].pop(user)
    if not state['open'][key]:
        state['open'].pop(key)
    _line(state, act, key, user, by)


def _end(state):
    """Who left, is locked or is somebody else by now: out, without anybody asked, and not in again by coming back."""
    gone = [(key, user) for key, people in state['open'].items() for user, one in people.items() if not _here(user, one['employee'])]
    for key, user in gone:
        _out(state, key, user, 'over')
    return sorted({user for _key_, user in gone})


def _waiting(state, key):
    """Who had access to this area through the old level, is not its top person and got no answer yet."""
    kind, _, area = key.partition(':')
    return [user for user, had in sorted((state['before'] or {}).items())
            if (had['all'] or kind == PROJECT and area in had['projects']) and user not in state['answered'].get(key, ())
            and user not in state['open'].get(key, {}) and _here(user, had['employee']) and (kind == GROUP or (kind, area) not in top_of(user))]


def without_top():
    """For the first owner's list at the handover: {'projects': [names], 'departments': [names]} of the open projects without a project
    manager and the departments without a head who could let somebody in now."""
    known, plans = heads() or {}, managers()
    headed = {area for user, mine in known.items() if _here(user, _employee(user)) for area in mine}
    led = {area for user, mine in plans.items() if _here(user, _employee(user)) and not _writes_rows(user) for area in mine}
    projects = frappe.get_all('Project', filters={'status': 'Open'}, fields=['name', 'project_name'])
    departments = frappe.get_all('Department', filters={'is_group': 0, 'disabled': 0}, fields=['name', 'department_name'])
    return {'projects': sorted(row.get('project_name') or row['name'] for row in projects if row['name'] not in led),
            'departments': sorted(row.get('department_name') or row['name'] for row in departments if row['name'] not in headed)}


# ---------- the calls of the phone app ----------

@frappe.whitelist(methods=['GET'])
def areas_list():
    """For the head of a department, a project manager and the HR Head (the groups), and for the owner the groups with the HR Heads only, whose
    own entry the owner decides. `on`: the owner switched the rule on; until then `areas` is empty for everybody, as it is for everybody else later. Each: `kind` (department, project, group), `area`, `label`, `people` (`user`, `name`, `by`, `at`: seconds), `waiting` (`user`, `name`: had access through the old level, yes or no is
    asked), `history` (`act`: in, off, no, over; `name`, `by`, `at`), newest first. `people`: whom one may let in (`owner_decides`: in a group only
    the owner). Refusals: phone_only, server_only."""
    from erpnext_drive_integrations.team_tasks import service
    from erpnext_drive_integrations.custom_hr import access
    user = ownership.require_app()
    _seen(user)
    if not on():
        return {'code': 'done', 'on': False, 'areas': [], 'people': []}
    mine, state, hr = top_of(user), _read(), _hr_heads()
    owner, out = access.is_owner(user), []
    heads_of_hr = {u for u in service.assignable() if installed.same_person(u, hr)}
    if owner:
        mine += [(GROUP, area) for area in _groups()]
    for kind, area in mine:
        key = _key(kind, area)
        inside = {u: one for u, one in state['open'].get(key, {}).items() if _here(u, one['employee'])}
        shown = heads_of_hr if owner and kind == GROUP else None   # the owner decides for the HR Heads, and sees only them
        out.append({
            'kind': kind, 'area': area, 'label': label(kind, area),
            'people': [{'user': u, 'name': ownership.full_name(u), 'by': ownership.full_name(one['by']), 'at': one['at']}
                       for u, one in sorted(inside.items()) if shown is None or u in shown],
            'waiting': [{'user': u, 'name': ownership.full_name(u)} for u in _waiting(state, key) if shown is None or u in shown],
            'history': [{'act': code.split('_')[2], 'name': values['name'], 'by': values.get('by'), 'at': at}
                        for at, code, values in reversed(state['lines']) if values.get('area') == key and (shown is None or values['user'] in shown)]})
    people = [{'user': u, 'name': p['label'], 'owner_decides': u in heads_of_hr} for u, p in sorted(service.assignable().items()) if u != user] if mine else []
    return {'code': 'done', 'on': True, 'areas': out, 'people': people}


def _once(method, request_id, action, **content):
    return request_log.once(method, request_id, action, content=content)


@frappe.whitelist(methods=['POST'])
def area_let_in(kind, area, user, request_id=None):
    """Let somebody look into my department or project; signed. Refusals: those of every signed decision, area_not_on, not_found, person_inactive,
    area_head_only, area_manager_only, area_hr_head_only, owner_only (an HR Head's own entry into a group), area_not_for_yourself,
    area_already, request_too_old, server_only."""
    def act():
        by, state, key = _top(kind, area, [str(user)]), _read(), _key(kind, area)
        _end(state)
        person = _put(state, key, user, by)
        _save(state)
        ownership.record(f'{person} let into {key}')
        _tell(person, key, by)
        _rooms([person])
        return {'code': 'done'}
    return _once('area_let_in', request_id, act, kind=kind, area=area, user=user)


@frappe.whitelist(methods=['POST'])
def area_take_back(kind, area, user, request_id=None):
    """Take somebody out again; signed, by whoever is the top person now. Refusals: those of every signed decision, area_not_on, not_found, the three
    area_..._only, owner_only, area_not_in, request_too_old, server_only."""
    def act():
        by, state, key = _top(kind, area, [str(user)]), _read(), _key(kind, area)
        if str(user) not in state['open'].get(key, {}):
            refuse('area_not_in')
        _out(state, key, str(user), 'off', by)
        _end(state)
        _save(state)
        ownership.record(f'{user} no longer let into {key}')
        _rooms([str(user)])
        return {'code': 'done'}
    return _once('area_take_back', request_id, act, kind=kind, area=area, user=user)


def _names(value):
    try:
        value = json.loads(value) if isinstance(value, str) and value.strip() else value or []
    except ValueError:
        value = None
    if not isinstance(value, list) or len(value) > MOST or not all(isinstance(one, str) for one in value):
        refuse('not_found')
    return list(dict.fromkeys(value))


@frappe.whitelist(methods=['POST'])
def area_answer(kind, area, yes=None, no=None, request_id=None):
    """The first day's list of one area, with one fingerprint: `yes` and `no` are lists of accounts from `waiting`; who is in neither waits on.
    All or nothing. Refusals: as area_let_in; request_too_old also when a name no longer waits: read the list again."""
    def act():
        good, bad = _names(yes), _names(no)
        by, state, key = _top(kind, area, good + bad), _read(), _key(kind, area)
        if not (good or bad) or set(good) & set(bad) or not set(good + bad) <= set(_waiting(state, key)):
            refuse('request_too_old')
        for person in good:
            _put(state, key, person, by)
        for person in bad:
            _answered(state, key, person)
            _line(state, 'no', key, person, by)
        _save(state)
        ownership.record(f'{key}: {len(good)} let in, {len(bad)} not, of the first list')
        for person in good:
            _tell(person, key, by)
        _rooms(good)
        return {'code': 'done'}
    return _once('area_answer', request_id, act, kind=kind, area=area, yes=yes, no=no)


# ---------- by itself ----------

def tidy():
    """Every hour, and when an account, an employee record or a lock changed."""
    state = read()
    gone = [] if state is ownership.UNREADABLE else _end(state)
    if gone:
        with contextlib.suppress(Changed):   # the next hour does it; who is gone is out already (`opened`)
            _keep(state)
            _rooms(gone)


def person_changed(doc, method=None):
    """User, Employee and Presence Incident, on_update. It never stops the save."""
    try:
        touched = {doc.name, doc.get('user_id'), doc.get('user')} - {None}
        if any(touched & set(pair) for pair in let_in()):
            if doc.doctype == 'Presence Incident':   # the answer of a moment ago is kept for some minutes
                from erpnext_drive_integrations.custom_hr import presence
                presence.forget_suspended(doc.get('user'))
            tidy()
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Who was let into a department or project was not looked at after a change')


def locked(user):
    """The hook `person_locked`: an administrator blocked or paused this person. The key is suspended at the sign-in service then, which no
    record here says, so it ends now and not by `_here`."""
    for _try in range(3):
        state = read()
        inside = [] if state is ownership.UNREADABLE else [key for key, people in state['open'].items() if user in people]
        for key in inside:
            _out(state, key, user, 'over')
        try:
            if inside:
                _keep(state)
                _rooms([user])
            return
        except Changed:
            continue
    raise Changed()


def account_gone(doc, method=None, old=None, *_more):
    """User after_delete and after_rename: a new account of the same name was never let in."""
    name, state = old or doc.name, read()
    if state is ownership.UNREADABLE:
        return
    inside = [key for key, people in state['open'].items() if name in people]
    for key in inside:
        _out(state, key, name, 'over')
    if (state['before'] or {}).pop(name, None) or inside:
        _save(state)


def _kind(doc):
    return DEPARTMENT if doc.doctype == 'Department' else PROJECT


def area_gone(doc, method=None):
    """Department and Project after_delete: a new one of the same name begins empty."""
    _move(_kind(doc), doc.name, None)


def area_renamed(doc, method=None, old=None, new=None, merge=False):
    """Department and Project after_rename: who was let in goes along, but not into another area it is merged with."""
    if old and new:
        _move(_kind(doc), old, None if merge else new)


def _move(kind, old, new):
    state = read()
    if state is ownership.UNREADABLE:
        return
    was, now, before = _key(kind, old), _key(kind, new), json.dumps(state)
    if new is None:
        for user in list(state['open'].get(was, {})):
            _out(state, was, user, 'over')
        state['answered'].pop(was, None)
    else:
        for part in (state['open'], state['answered']):
            if was in part:
                part[now] = part.pop(was)
        for _at, _code, values in state['lines']:
            if values.get('area') == was:
                values['area'] = now
    if kind == PROJECT:
        for had in (state['before'] or {}).values():
            had['projects'] = [new if one == old else one for one in had['projects'] if new or one != old]
    if json.dumps(state) != before:
        _save(state)


# ---------- the owner's switch ----------

def _seen(user):
    """This person's phone app asks for the list, so it has the screen."""
    with _registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS team_areas_seen (site TEXT NOT NULL, user TEXT NOT NULL, PRIMARY KEY(site, user))')
        db.execute('INSERT OR IGNORE INTO team_areas_seen (site, user) VALUES (?, ?)', (frappe.local.site, user))


def why_not_on(user):
    """Why the owner may not switch it on yet, as a code, or None. An app without the screen never asks for the list, and without the screen
    nobody could be let in: the owner's own phone must have it."""
    with _registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS team_areas_seen (site TEXT NOT NULL, user TEXT NOT NULL, PRIMARY KEY(site, user))')
        seen = db.execute('SELECT 1 FROM team_areas_seen WHERE site=? AND user=?', (frappe.local.site, user)).fetchone()
    return None if seen else 'area_no_screen'


def switched(value):
    """The owner saved the setting (Phone App Settings, which takes it from nobody else). On: today is the first day. Nobody who had access through
    the old level is let in; the top persons are asked. Who was let in before stays let in."""
    state, now = _read(), value == 'yes'
    if state['on'] == now:
        return
    state['on'] = now
    if now:
        state['before'], state['answered'] = _old_level(), {}
        _end(state)
    by = frappe.session.user
    state['lines'].append([int(time.time()), 'line_area_switch_on' if now else 'line_area_switch_off',
                           {'by': ownership.full_name(by), 'role': 'owner'}])
    _save(state)
    ownership.record('Only the top person of an area lets people in: ' + ('on' if now else 'off'))
    from erpnext_drive_integrations.chat_rooms import sync
    if sync.settings():
        frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_spaces', queue='short', enqueue_after_commit=True)


def _old_level():
    """Who sees areas through the old level: {account: {employee, all, projects}}."""
    levels, rows, found = _levels(), _rows(), {}
    for person in _staff():
        user, level = person.get('user_id'), levels.get(person.get('designation'))
        given = sorted({row['project'] for row in rows if row['parent'] == user and row.get('project')})
        if user and (level == rules.TOP or level == rules.HEAD and given):   # a head with a project's row saw that project
            found[user] = {'employee': person['name'], 'all': level == rules.TOP, 'projects': given}
    return found


# ---------- the owner's Monday report ----------

def report_lines(first, until):
    """The hook `admin_record_told`: [seconds, code, values] between two moments (aware datetimes). The sentences are those of
    admin_record/rules.py. Unreadable is said, never an empty week."""
    state = read()
    if state is ownership.UNREADABLE:
        raise ValueError('who was let into an area cannot be read')
    return [[at, code, {key: value for key, value in values.items() if key not in ('area', 'user')}]
            for at, code, values in state['lines'] if first.timestamp() <= at < until.timestamp()]
