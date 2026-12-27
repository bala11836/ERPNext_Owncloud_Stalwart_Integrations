"""Who installs the heads of the departments, the HR Head and the administrators (owner, 27 December 2026).

* **The owner does,** on the key phone. Before the handover, while the site has no owner, the **first administrator** does it: who holds
  the role without having got it from another person (the setup wizard and the server give it). After the handover they can install nobody.
* **The new owner sees the list once** (name, role, by whom, when) and confirms it or takes somebody off. Until then it is shown again and
  `waiting` tells the weekly report. Nobody's work waits for it.
* **An administrator is never the HR Head,** with a second account neither (`same_person`). `guard_two_roles` stands behind every way an
  account is saved. The owner's own account may hold both: the owner stands above them, and becomes the administrator when the last one goes.
  While a site has no owner, who already holds both keeps them: one person may be setting up everything. At the handover, and at a migrate
  of a site with an owner, the HR Head's role comes off such an administrator (`separate`) and the owner's list says so.
* **A head of a department** is who was installed as one: the levels of Team Tasks and Chat ask here (`departments`). A designation or a
  row of `Team Task Scope` no longer makes one. Who was one before stays one (`setup`).

Everything is kept in the sealed owner record, under `installed`: {role: {account: {by, at}}} for the administrators and HR Heads,
{department: {account: {by, at}}} for the heads, `list` (it waits for the owner), `confirmed`, `log` (the last changes).
Guide: docs/guides/owner-and-administrators.md, section 3a.
"""
import hashlib
import json
import re

import frappe

from erpnext_drive_integrations.custom_hr import administrators, ownership
from erpnext_drive_integrations.custom_hr import owner_rules as rules

ADMIN, HR, HEAD = 'administrator', 'hr_head', 'department_head'
HR_ROLE = 'HR Manager'
KEPT = 200   # changes in the log
refuse = ownership.refuse


def _book(state):
    book = state.setdefault('installed', {})
    for key in (ADMIN, HR):
        book.setdefault(key, {})
    return book


def _mine(user, names):
    return next((each for each in names or () if rules.one_account(each, user)), None)


def holders(role=HR_ROLE):
    rows = frappe.get_all('Has Role', filters={'role': role, 'parenttype': 'User'}, pluck='parent') or []
    return sorted({str(u) for u in rows if u not in administrators.BUILT_IN})


def _log(book, act, role, user, by, department=None):
    book['log'] = [*book.get('log', []), {'act': act, 'role': role, 'user': user, 'department': department, 'by': by,
                                          'at': ownership.now().isoformat()}][-KEPT:]


def stamp(state, before):
    """Called by `ownership.change` before the record is sealed: who became or stopped being an administrator in this change, by whom and
    when, whatever way it was."""
    was, now = before.get('admins') or [], state.get('admins') or []
    gone, new = [u for u in was if not rules.among(u, now)], [u for u in now if not rules.among(u, was)]
    if not (gone or new):
        return
    book, by = _book(state), frappe.session.user
    for user in gone:
        book[ADMIN].pop(_mine(user, book[ADMIN]), None)
        _log(book, 'off', ADMIN, user, by)
    for user in new:
        book[ADMIN][user] = {'by': by, 'at': ownership.now().isoformat()}
        _log(book, 'on', ADMIN, user, by)


# ---------- one person, one of the two roles ----------

def _digits(value):
    found = re.sub(r'\D', '', str(value or ''))[-10:]
    return found if len(found) == 10 else None


def _word(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().casefold() or None


def _marks(user):
    """What tells that two accounts belong to one person: the employee record, a mobile number, a private mail address, an ID paper, the
    same name with the same day of birth, or the same sign-in."""
    found = set()
    account = (frappe.get_all('User', filters={'name': user}, fields=['*']) or [{}])[0]
    records = frappe.get_all('Employee', filters={'user_id': user}, fields=['*']) or []
    found |= {('mobile', _digits(account.get('mobile_no'))), ('mail', _word(account.get('email')))}
    found |= {('sign-in', (row.get('provider'), row.get('userid'))) for row in frappe.get_all(
        'User Social Login', filters={'parent': user, 'parenttype': 'User'}, fields=['provider', 'userid']) or [] if row.get('userid')}
    if account.get('birth_date'):
        found.add(('born', (_word(account.get('full_name')), str(account['birth_date']))))
    for row in records:
        found |= {('employee', row.get('name')), ('mobile', _digits(row.get('cell_number'))), ('mail', _word(row.get('personal_email'))),
                  ('paper', _word(row.get('passport_number'))), ('paper', _word(row.get('pan_number')))}
        if row.get('date_of_birth'):
            found.add(('born', (_word(row.get('employee_name')), str(row['date_of_birth']))))
    return {mark for mark in found if mark[1]}


def same_person(user, others):
    """The first of `others` that belongs to the same person as `user`, or None."""
    others = [each for each in others if each]
    own = _mine(user, others)
    if own or not others:
        return own
    marks = _marks(user)
    return next((each for each in others if marks & _marks(each)), None)


def guard_two_roles(doc, method=None):
    """User before_save, after every other rule on the account: nobody becomes the HR Head who is an administrator, nor the other way."""
    has = {row.get('role') for row in doc.get('roles') or []}
    if not has & {rules.ADMIN_ROLE, HR_ROLE} or doc.name in administrators.BUILT_IN:
        return
    before = None if doc.is_new() else (doc.get_doc_before_save() or frappe.get_doc('User', doc.name))
    gained = has - {row.get('role') for row in (before.get('roles') if before else None) or []}
    if not gained & {rules.ADMIN_ROLE, HR_ROLE}:
        return
    if not ownership.users() and (frappe.session.user == 'Administrator' or ownership.console()):
        return   # the setup wizard and the server's own steps on a new site
    if ownership.read() is not ownership.UNREADABLE and ownership.is_owner_account(doc.name):
        return
    if {rules.ADMIN_ROLE, HR_ROLE} <= has:
        refuse('two_roles')
    # The owner's own account counts for neither side.
    others = holders(HR_ROLE if rules.ADMIN_ROLE in gained else rules.ADMIN_ROLE)
    if same_person(doc.name, [u for u in others if not rules.among(u, ownership.users())]):
        refuse('two_roles')


def separate(state):
    """Once there is an owner: an administrator who is the HR Head too stays the administrator. Not the owner's own account."""
    owners = [state['owner']['user']] if state['owner'] else ownership.users()
    both = [u for u in holders() if rules.among(u, state['admins']) and not rules.among(u, owners)] if owners else []
    book = _book(state)
    for user in list(both):
        try:
            _role(user, HR_ROLE, False)
        except (frappe.PermissionError, frappe.ValidationError):   # a role profile puts it back: the handover goes on, the list shows both
            frappe.log_error(title='P398: an administrator is still the HR Head too')
            both.remove(user)
            continue
        book[HR].pop(_mine(user, book[HR]), None)
        book['was_both'] = sorted({*book.get('was_both', []), user})
        _log(book, 'off', HR, user, 'Administrator')
    return both


def holds_power(user):
    """The owner, an administrator or the HR Head."""
    return ownership.is_owner_account(user) or bool({rules.ADMIN_ROLE, HR_ROLE} & set(frappe.get_roles(user)))


# ---------- set-up and handover ----------

def setup(state):
    """At every install and migrate, from `ownership.setup`: who heads a department already stays its head, once; an owner who has never
    seen the list gets it."""
    book = _book(state)
    if HEAD not in book and frappe.db.exists('DocType', 'Team Task Level'):
        book[HEAD] = {}
        for user, departments in _heads_before().items():
            for department in departments:
                book[HEAD].setdefault(department, {})[user] = {'by': None, 'at': None}
    separate(state)
    if state['owner']:
        if not book.get('confirmed') and not book.get('list'):
            book['list'] = {'since': ownership.now().isoformat()}


def handover(state):
    """The last step of `ownership.confirm`: the new owner gets the list, and one person no longer holds both roles."""
    book = _book(state)
    book.update(list={'since': ownership.now().isoformat()}, confirmed=None)
    separate(state)


def waiting(state=None):
    """For the weekly report: since when (UTC) the owner's list waits, or None."""
    state = state or ownership.readable()
    found = (state or {}).get('installed', {}).get('list')
    return found['since'] if found and state['owner'] else None


def changes(first, until):
    """For the weekly report: the changes between two moments (aware datetimes): act (on, off), role, user, department, by, at."""
    log = (ownership.readable() or {}).get('installed', {}).get('log', [])
    return [dict(row) for row in log if first <= ownership.when(row['at']) < until]


# ---------- the heads of the departments ----------

def _heads_before():
    """{account: {departments}} of the heads as the designations and the rows made them until 27 December 2026: they stay heads."""
    from erpnext_drive_integrations.team_tasks import rules as levels_of
    levels = {row['designation']: levels_of.level_of(row['level']) for row in frappe.get_all('Team Task Level', fields=['designation', 'level'])}
    rows = frappe.get_all('Team Task Scope Item', filters={'parenttype': 'Team Task Scope'}, fields=['parent', 'department'])
    found = {}
    for employee in frappe.get_all('Employee', filters={'status': 'Active'}, fields=['user_id', 'designation', 'department']):
        user, level = employee.get('user_id'), levels.get(employee.get('designation'))
        if user and level in levels_of.MANAGERS:
            mine = {row['department'] for row in rows if row['parent'] == user and row.get('department')}
            mine = mine or ({employee['department']} if level == levels_of.HEAD and employee.get('department') else set())
            if mine:
                found[user] = mine
    return found


def heads():
    """{account: {departments}} of the installed heads; None while the record does not keep them (before the first migrate, or a record
    that cannot be read): the designation then decides, as before."""
    found = (ownership.readable() or {}).get('installed', {}).get(HEAD)
    if found is None:
        return None
    out = {}
    for department, people in found.items():
        for user in people:
            out.setdefault(user, set()).add(department)
    return out


def level(user, level, departments, known, top, head, manager, supervisor):
    """(level, departments) of a person for Team Tasks and Chat. `known`: `heads()`; the words of the calling module's levels follow."""
    if known is None:
        return level, departments
    mine = known.get(_mine(user, known), set())
    if mine:
        return (level if level in (top, manager) else head), set(mine)
    return (supervisor if level == head else level), set()   # a head's designation alone still opens the people who report to them


def department_renamed(doc, method=None, old=None, new=None, merge=False):
    if (heads() is None) or not old or not new:
        return
    with ownership.change() as state:
        found = state['installed'][HEAD]
        if old in found:
            found[new] = {**found.pop(old), **found.get(new, {})}


def renamed(state, old, new):
    """An account was renamed (administrators.after_rename; on the server only)."""
    book = _book(state)
    for people in (book[ADMIN], book[HR], *(book.get(HEAD) or {}).values()):
        if (kept := _mine(old, people)):
            people[new] = people.pop(kept)


# ---------- installing and taking off ----------

def is_first(user, state):
    """An administrator nobody installed: made by the setup wizard or on the server."""
    kept = _book(state)[ADMIN]
    by = (kept.get(_mine(user, kept)) or {}).get('by')
    return administrators.is_admin(user, state) and by in (None, *ownership.SERVER)


def _actor():
    """Who may install: the owner; while there is none, the first administrator."""
    if ownership.users():
        return ownership.signed_owner(), True
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    user = administrators.require_admin()
    if not is_first(user, ownership.current()):
        refuse('owner_only')
    return user, False


def _still(state, actor, owner):
    """Under the lock: the handover may have happened meanwhile, or the actor may have been paused or taken off."""
    if not owner and (state['owner'] or not is_first(actor, state)):
        refuse('owner_only')
    if owner and state['owner'] and not rules.one_account(state['owner']['user'], actor):
        refuse('owner_only')
    if rules.among(actor, state['paused']):
        refuse('admin_paused')


def _role(user, role, give):
    from erpnext_drive_integrations.custom_hr import admin_phone
    if role == rules.ADMIN_ROLE:
        return administrators._set_role(user, give)
    doc = frappe.get_doc('User', user)
    if give == (role in {row.get('role') for row in doc.get('roles') or []}):
        return None
    if give:
        doc.append('roles', {'role': role})
    else:
        doc.set('roles', [row for row in doc.get('roles') or [] if row.get('role') != role])
    with administrators._authority():
        admin_phone._save_account(doc)
    if give != (role in {row.get('role') for row in doc.get('roles') or []}):
        refuse('role_profile', frappe.ValidationError)   # a role profile on the account sets its roles again
    return None


def _checked(role, department):
    if role not in (ADMIN, HR, HEAD) or (role == HEAD) != bool(department) or \
            department and not frappe.db.exists('Department', department):
        refuse('not_found', frappe.ValidationError)


def give(user, role, department=None):
    """Install a person as administrator, HR Head or head of a department."""
    department = str(department or '').strip() or None
    _checked(role, department)
    if role == ADMIN and ownership.users():
        return dict(administrators.add(user), role=role)
    actor, owner = _actor()
    with ownership.change() as state:
        _still(state, actor, owner)
        person = ownership._person(user)
        if rules.among(person, state['paused']):
            refuse('admin_paused')
        if role != ADMIN and not frappe.db.get_value('Employee', {'user_id': person, 'status': 'Active'}, 'name'):
            refuse('person_inactive', frappe.ValidationError)
        book = _book(state)
        if role == ADMIN:
            if rules.among(person, state['admins']):
                refuse('already_admin', frappe.ValidationError)
            _role(person, rules.ADMIN_ROLE, True)
            state['admins'] = sorted({*state['admins'], person})   # `stamp` writes down by whom and when
        else:
            people = book[HR] if role == HR else book.setdefault(HEAD, {}).setdefault(department, {})
            if rules.among(person, holders() if role == HR else people):
                refuse('already_admin', frappe.ValidationError)
            if role == HR:
                _role(person, HR_ROLE, True)
                book['was_both'] = [u for u in book.get('was_both', []) if not rules.one_account(u, person)]
            people[person] = {'by': actor, 'at': ownership.now().isoformat()}
            _log(book, 'on', role, person, actor, department)
        others = administrators.active(state, but=actor)
    ownership.record(f'{person} installed as {role}' + (f' of {department}' if department else ''))
    if role == ADMIN:
        ownership.tell([person], 'notice_you_are_admin')
        ownership.tell([u for u in others if u != person], 'notice_admin_added', name=ownership.full_name(person))
    return {'code': 'done', 'user': person, 'role': role}


def take(user, role, department=None):
    """Take a person off again. Nobody has to stand in their place first: the owner sees on the list what is missing."""
    department = str(department or '').strip() or None
    if role not in (ADMIN, HR, HEAD) or (role == HEAD) != bool(department):
        refuse('not_found', frappe.ValidationError)
    if role == ADMIN and ownership.users():
        return dict(administrators.remove(user), role=role)
    actor, owner = _actor()
    with ownership.change() as state:
        _still(state, actor, owner)
        book = _book(state)
        people = {ADMIN: state['admins'], HR: holders()}.get(role)
        if people is None:
            people = (book.get(HEAD) or {}).get(department) or {}
        person = _mine(str(user or '').strip(), people)
        if not person:
            refuse('not_admin', frappe.ValidationError)
        if role == ADMIN:
            if is_first(person, state):
                refuse('administrator_protected')   # nor themselves: stepping down is `administrators.leave`
            _role(person, rules.ADMIN_ROLE, False)
            state['admins'] = [u for u in state['admins'] if u != person]
        else:
            if role == HR:
                _role(person, HR_ROLE, False)
                book[HR].pop(_mine(person, book[HR]), None)
            else:
                people.pop(person)
                if not people:
                    book[HEAD].pop(department)
            _log(book, 'off', role, person, actor, department)
        others = administrators.active(state, but=actor)
    ownership.record(f'{person} is no longer {role}' + (f' of {department}' if department else ''))
    if role == ADMIN:
        ownership.tell([person, *others], 'notice_admin_removed', name=ownership.full_name(person))
    return {'code': 'done', 'user': person, 'role': role}


# ---------- the list ----------

def items(state):
    """Everybody installed: role, department, account, name, by whom and when (None: from before this rule)."""
    book, owners, found = _book(state), ownership.users(), []
    hr = holders()

    def row(role, user, kept, department=None):
        by = (kept or {}).get('by')
        found.append({'role': role, 'user': user, 'full_name': ownership.full_name(user), 'department': department,
                      'by': by, 'by_name': ownership.full_name(by) if by and by not in ownership.SERVER else None,
                      'at': ownership.shown((kept or {}).get('at')), 'enabled': bool(frappe.db.get_value('User', user, 'enabled')),
                      'owner': rules.among(user, owners)})
    for user in sorted(state['admins']):
        row(ADMIN, user, book[ADMIN].get(_mine(user, book[ADMIN])))
    for user in hr:
        row(HR, user, book[HR].get(_mine(user, book[HR])))
    for department, people in sorted((book.get(HEAD) or {}).items()):
        for user, kept in sorted(people.items()):
            row(HEAD, user, kept, department)
    names = {}
    for each in found:
        if each['role'] in (ADMIN, HR) and not each['owner']:
            names.setdefault(_word(each['full_name']), set()).add((each['role'], each['user']))
    for each in found:
        other = [u for u in (hr if each['role'] == ADMIN else state['admins'] if each['role'] == HR else []) if not rules.among(u, owners)]
        each['both_roles'] = not each['owner'] and same_person(each['user'], other) or None
        each['same_name'] = not each['owner'] and len({role for role, _u in names.get(_word(each['full_name']), ())}) > 1
        each['was_hr_head'] = each['role'] == ADMIN and rules.among(each['user'], book.get('was_both'))
    return found


def _mark(found):
    """What the owner confirms is what they saw."""
    seen = sorted([each['role'], each['user'], each['department'] or ''] for each in found)
    return hashlib.sha256(json.dumps(seen).encode()).hexdigest()[:16]


@frappe.whitelist(methods=['GET'])
def installed_list():
    """For the owner, and before the handover for the first administrator. `items` (`role`: administrator, hr_head, department_head; `user`,
    `full_name`, `department`, `by`, `by_name`, `at`, `enabled`, `owner`, `both_roles`, `same_name`, `was_hr_head`), `to_confirm`, `mark`,
    `no_hr_head`. Refusals: phone_only, owner_only."""
    from erpnext_drive_integrations.custom_hr import access
    user, state = ownership.require_app(), ownership.current()
    owner = access.is_owner(user)
    if not state or not (owner or not ownership.users() and is_first(user, state)):
        refuse('owner_only')
    found = items(state)
    return {'code': 'done', 'items': found, 'to_confirm': owner and bool(waiting(state)), 'mark': _mark(found),
            'no_hr_head': not any(each['role'] == HR and each['enabled'] for each in found)}


def confirm(mark):
    ownership.signed_owner()
    with ownership.change() as state:
        if not waiting(state):
            refuse('already_admin', frappe.ValidationError)
        if not rules.same(mark, _mark(items(state))):
            refuse('request_too_old', frappe.ValidationError)   # somebody came or went since: look again
        _book(state).update(list=None, confirmed={'by': frappe.session.user, 'at': ownership.now().isoformat()})
    ownership.record('the list of heads and administrators was confirmed')
    return {'code': 'done'}


def _once(method, request_id, action, **content):
    from erpnext_drive_integrations.custom_hr import request_log
    return request_log.once(method, request_id, action, content=content)


@frappe.whitelist(methods=['POST'])
def installed_give(user, role, department=None, request_id=None):
    """Install a person. Refusals: phone_only, signature_*, owner_only, not_found, person_inactive, already_admin, two_roles, admin_paused,
    role_profile, account_rule, stale_decision."""
    return _once('installed_give', request_id, lambda: give(user, role, department), user=user, role=role, department=department)


@frappe.whitelist(methods=['POST'])
def installed_take(user, role, department=None, request_id=None):
    """Take a person off. Refusals: phone_only, signature_*, owner_only, not_found, not_admin, administrator_protected, and those of
    `administrator_remove`."""
    return _once('installed_take', request_id, lambda: take(user, role, department), user=user, role=role, department=department)


@frappe.whitelist(methods=['POST'])
def installed_confirm(mark, request_id=None):
    """The owner confirms the list they saw (`mark` of `installed_list`). Refusals: phone_only, signature_*, owner_only, already_admin,
    request_too_old."""
    return _once('installed_confirm', request_id, lambda: confirm(mark), mark=mark)
