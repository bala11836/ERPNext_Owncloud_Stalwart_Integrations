"""Who installs the heads of the departments, the HR Head and the administrators (owner, 27 December 2026).

* **The owner does,** on the key phone. Before the handover, while the site has no owner, the **first administrator** does it: who holds
  the role without having got it from another person (the setup wizard and the server give it). After the handover they can install nobody.
* **The new owner sees the list once** (name, role, by whom, when) and confirms it or takes somebody off. Until then it is shown again and
  `waiting` tells the weekly report. Nobody's work waits for it.
* **An administrator is never the HR Head,** with a second account neither (`same_person`). `guard_two_roles` stands behind every way an
  account is saved, the owner's too. When the last administrator goes, the owner still becomes one and loses the HR Head's role in the same
  step (`owner_takes_over`). While a site has no owner, the first administrator may hold both: one person may be setting up everything. At
  the handover, and at a migrate of a site with an owner, the HR Head's role comes off (`separate`) and the owner's list says so; where that
  fails it is tried again every hour. At every confirmation of an owner a head who is an administrator, by whichever account, ends too, unless an
  owner chose them; and so does what the first administrator chose for themselves (`_end_heads`). Else two administrators could make each other heads.
* **A head of a department** is who was installed as one: the levels of Team Tasks and Chat ask here (`departments`). A designation or a
  row of `Team Task Scope` no longer makes one. Who was one before stays one (`setup`).

Everything is kept in the sealed owner record, under `installed`: {role: {account: {by, at}}} for the administrators and HR Heads,
{department: {account: {by, at}}} for the heads, `list` (it waits for the owner), `confirmed`, `log` (the changes of the last 100 days). Who holds one of the
two roles without standing there got it around the system (SQL on the server): the list shows them as `unknown`.
Guide: docs/guides/owner-and-administrators.md, section 3a.
"""
import contextlib
import datetime
import hashlib
import importlib
import json
import re

import frappe

from erpnext_drive_integrations.custom_hr import administrators, ownership
from erpnext_drive_integrations.custom_hr import owner_rules as rules

ADMIN, HR, HEAD = 'administrator', 'hr_head', 'department_head'
HR_ROLE = 'HR Manager'
TAKES_OVER = 'p398_owner_takes_over'
LEFT = {ADMIN: 'notice_left_administrator', HR: 'notice_left_hr_head'}
KEPT_DAYS = 100   # how long a change stays in the log: by age only, never by number, so none is lost before the weekly report took it
refuse = ownership.refuse


def _book(state):
    book = state.setdefault('installed', {})
    for key in (ADMIN, HR):
        book.setdefault(key, {})
    return book


def _mine(user, names):
    return next((each for each in names or () if rules.one_account(each, user)), None)


def holders(role=HR_ROLE):
    """Who holds the role, also with an account that is off or after they have left: the rules on two roles need all of them. Whether
    somebody is there to act is `access.works_here`."""
    rows = frappe.get_all('Has Role', filters={'role': role, 'parenttype': 'User'}, pluck='parent') or []
    return sorted({str(u) for u in rows if u not in administrators.BUILT_IN})


def accept(state):
    """The HR Heads as they are now count as known: at the first migrate with this rule, and when the server takes the roles over
    (`ownership.accept_on_server`, a record that starts afresh)."""
    book, now = _book(state), holders()
    book[HR] = {user: book[HR].get(_mine(user, book[HR])) or {'by': None, 'at': None} for user in now}
    book['hr_known'] = True


def _admins(state):
    """The administrators of the record and whoever holds the role without it."""
    return sorted({*state['admins'], *(u for u in holders(rules.ADMIN_ROLE) if not rules.among(u, state['admins']))})


def _log(book, act, role, user, by, department=None):
    now = ownership.now()
    first = now - datetime.timedelta(days=KEPT_DAYS)
    book['log'] = [*(row for row in book.get('log', []) if ownership.when(row['at']) >= first),
                   {'act': act, 'role': role, 'user': user, 'department': department, 'by': by, 'at': now.isoformat()}]


def stamp(state, before):
    """Called by `ownership.change` before the record is sealed: who became or stopped being an administrator in this change, by whom and
    when, whatever way it was."""
    was, now = before.get('admins') or [], state.get('admins') or []
    gone, new = [u for u in was if not rules.among(u, now)], [u for u in now if not rules.among(u, was)]
    if not (gone or new):
        return
    book, by = _book(state), frappe.session.user
    renames = [u for u in new if _mine(u, book[ADMIN])]   # `renamed` moved the entry already: the same person
    for user in gone:
        book[ADMIN].pop(_mine(user, book[ADMIN]), None)
        if not renames:
            _log(book, 'off', ADMIN, user, by)
    for user in new:
        if user in renames:
            continue
        book[ADMIN][user] = {'by': by, 'at': ownership.now().isoformat()}
        _log(book, 'on', ADMIN, user, by)


def quiet(actor=None):
    """Whether nobody is told of what `actor` does now: who was chosen or taken off, a missing HR Head, a browser pass. During set-up, until
    the first owner has confirmed, and in a window the owner opened (owner, 27 December 2026). All of it is written down and stands on the
    owner's list. The one place where this module and those that ask it find out. Alarms (a role changed around the system) always go out."""
    from erpnext_drive_integrations.custom_hr import personal_window
    asked = getattr(personal_window, 'quiet', None)
    return bool(asked and asked(actor))


def quiet_roles(changed):
    """For the phone app's "your access changed" (mobile_push/events.py): only these two roles changed, while the site is being set up."""
    return bool(changed) and set(changed) <= {rules.ADMIN_ROLE, HR_ROLE} and quiet()


# ---------- one person, one of the two roles ----------

def _digits(value):
    found = re.sub(r'\D', '', str(value or ''))[-10:]
    return found if len(found) == 10 and len(set(found)) > 1 else None


def _paper(value):
    """The number of a passport or PAN; not what somebody writes for none (NA, NIL, 0000)."""
    found = re.sub(r'[^a-z0-9]', '', str(value or '').casefold())
    return found if len(found) >= 5 and len(set(found)) > 1 and re.search(r'\d', found) else None


def _mail(value):
    return _word(value) if '@' in str(value or '') else None


def _word(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().casefold() or None


def _marks(user, doc=None):
    """What tells that two accounts belong to one person: the employee record, a mobile number, a private mail address, an ID paper, the
    same name with the same day of birth, or the same sign-in. `doc`: the account as it is being saved."""
    found = set()
    account = (frappe.get_all('User', filters={'name': user}, fields=['*']) or [{}])[0]
    accounts = [account, *([{key: doc.get(key) for key in ('mobile_no', 'email', 'full_name', 'birth_date')}] if doc else [])]
    records = frappe.get_all('Employee', filters={'user_id': user}, fields=['*']) or []
    for each in accounts:
        found |= {('mobile', _digits(each.get('mobile_no'))), ('mail', _mail(each.get('email')))}
        if each.get('birth_date'):
            found.add(('born', (_word(each.get('full_name')), str(each['birth_date']))))
    found |= {('sign-in', (row.get('provider'), row.get('userid'))) for row in frappe.get_all(
        'User Social Login', filters={'parent': user, 'parenttype': 'User'}, fields=['provider', 'userid']) or [] if row.get('userid')}
    found |= {('sign-in', (row.get('provider'), row.get('userid'))) for row in (doc.get('social_logins') if doc else None) or [] if row.get('userid')}
    for row in records:
        found |= {('employee', row.get('name')), ('mobile', _digits(row.get('cell_number'))), ('mail', _mail(row.get('personal_email'))),
                  ('paper', _paper(row.get('passport_number'))), ('paper', _paper(row.get('pan_number')))}
        if row.get('date_of_birth'):
            found.add(('born', (_word(row.get('employee_name')), str(row['date_of_birth']))))
    return {mark for mark in found if mark[1]}


def same_person(user, others, doc=None):
    """The first of `others` that belongs to the same person as `user`, or None."""
    others = [each for each in others if each]
    own = _mine(user, others)
    if own or not others:
        return own
    marks = _marks(user, doc)
    return next((each for each in others if marks & _marks(each)), None)


def guard_two_roles(doc, method=None):
    """User before_save, after every other rule on the account: only the owner's signed call, the first administrator's (`give`) and the
    server give or take the HR Head's role; nobody holds it who is an administrator, nor the other way; and who gave it is written down."""
    has = {row.get('role') for row in doc.get('roles') or []}
    if doc.name in administrators.BUILT_IN:
        return
    before = None if doc.is_new() else (doc.get_doc_before_save() or frappe.get_doc('User', doc.name))
    had = {row.get('role') for row in (before.get('roles') if before else None) or []}
    gained, lost = has - had, had - has
    if HR_ROLE not in gained | lost and rules.ADMIN_ROLE not in gained:
        return
    setting_up = not ownership.users() and (frappe.session.user == 'Administrator' or ownership.console())
    if HR_ROLE in gained | lost and not setting_up and not administrators._may() and not (
            before and administrators._from_profiles(doc, before, {HR_ROLE})):
        refuse('owner_phone_only')
    if not setting_up and not getattr(frappe.local, TAKES_OVER, None):   # the setup wizard and the server's own steps on a new site give one person every role
        _refuse_both(doc, has, gained)
    if HR_ROLE in gained | lost and ownership.readable() is not None:
        with ownership.change() as state:
            book, by = _book(state), frappe.session.user
            book[HR].pop(_mine(doc.name, book[HR]), None)
            if HR_ROLE in gained:
                book[HR][doc.name] = {'by': by, 'at': ownership.now().isoformat()}
                book['was_both'] = [u for u in book.get('was_both', []) if not rules.one_account(u, doc.name)]
            _log(book, 'on' if HR_ROLE in gained else 'off', HR, doc.name, by)


def _sets_up(user, state):
    """The first administrator, choosing for themselves, while the site has no owner: one person may be setting up everything."""
    return bool(state) and not ownership.users() and rules.one_account(user, frappe.session.user) and is_first(user, state)


def _refuse_both(doc, has, gained):
    if not gained & {rules.ADMIN_ROLE, HR_ROLE} or HR_ROLE in gained and administrators._may() and _sets_up(doc.name, ownership.readable()):
        return
    if {rules.ADMIN_ROLE, HR_ROLE} <= has:
        refuse('two_roles')
    # The record too: under its lock it is newer than what this request read of the accounts.
    state = ownership.readable() or {}
    others = {*holders(HR_ROLE), *(state.get('installed') or {}).get(HR, ())} if rules.ADMIN_ROLE in gained else \
        {*holders(rules.ADMIN_ROLE), *(state.get('admins') or ())}
    if same_person(doc.name, sorted(others), doc):
        refuse('two_roles')


def guard_role_row(doc, method=None):
    """Has Role on_update and after_delete: a row written or deleted on its own (Frappe's REST) passes no rule of the account."""
    if doc.get('role') == HR_ROLE and doc.get('parenttype') in ('User', 'Role Profile') and not administrators._may():
        refuse('owner_phone_only')


def guard_profile(doc, method=None):
    """Role Profile before_save: a changed profile changes every account that has it, in a job later."""
    before = None if doc.is_new() else doc.get_doc_before_save()
    has, had = ({row.get('role') for row in (each.get('roles') if each else None) or []} for each in (doc, before))
    if HR_ROLE in has ^ had and not administrators._may():
        refuse('owner_phone_only')


@contextlib.contextmanager
def owner_takes_over(state, owner):
    """The last administrator goes and the owner becomes one (`administrators._hand_to_owner`): that never fails for the owner being the HR
    Head too, or having a second account that is. Their own HR Head's role comes off right after it."""
    setattr(frappe.local, TAKES_OVER, True)
    try:
        yield
    finally:
        setattr(frappe.local, TAKES_OVER, None)
    separate(state, [owner])   # also an owner of the site config who has not confirmed yet


def separate(state, only=None):
    """Once somebody confirmed as the owner: an administrator who is the HR Head too stays the administrator, the owner like everybody.
    `only`: these accounts, whether anybody confirmed or not."""
    if not state['owner'] and only is None:
        return []
    from erpnext_drive_integrations.custom_hr import personal_roles
    both, response = [], frappe.local.response
    for user in holders():
        if not rules.among(user, state['admins']) or only is not None and not rules.among(user, only):
            continue
        code, kept = response.get('code'), json.dumps(state)
        frappe.db.savepoint('one_of_two_roles')
        try:
            _role(user, HR_ROLE, False)
        except (frappe.PermissionError, frappe.ValidationError):   # a role profile puts it back: the handover goes on, the list shows both
            # The save may have failed after the roles were written: the account, the list and its log go back together.
            frappe.db.rollback(save_point='one_of_two_roles')
            state.clear()
            state.update(json.loads(kept))
            if callable(getattr(frappe, 'clear_cache', None)):
                frappe.clear_cache(user=user)   # the save forgot the roles kept for this account; nobody may have read the new ones
            frappe.log_error(title='P398: an administrator is still the HR Head too')
            response.pop('code', None) if code is None else response.update(code=code)
            if callable(getattr(frappe, 'clear_last_message', None)):
                frappe.clear_last_message()
            continue
        both.append(user)
        ownership.record(f'{user} is an administrator and no longer the HR Head')
    if both:
        book = _book(state)
        book['was_both'] = sorted({*book.get('was_both', []), *both})
        personal_roles.tell_taken({user: [HR_ROLE] for user in both})
    return both


def look_for_hr_head():
    """The administrators and the owner hear at once that no HR Head is left, once until there is one again: what needs one waits. Not
    before the handover, which looks itself. While nobody could be told it is tried again (`ownership.tell_once`)."""
    from erpnext_drive_integrations.custom_hr import access
    state = ownership.readable()
    if state is None or quiet():
        return
    missing = [] if any(access.works_here(user) for user in holders()) else [HR]
    if missing == (((state.get('installed') or {}).get('no_hr_head') or {}).get('told') or []):
        return
    with ownership.change() as state:   # locked: another request may have been first
        book, people = _book(state), [*administrators.told(state), *ownership.users()]
        book['no_hr_head'] = book.get('no_hr_head') or {}
        ownership.tell_once(book['no_hr_head'], missing, lambda _key, mail: ownership.tell(people, 'notice_no_hr_head', mail=mail))


def look_again():
    """Hourly: an HR Head's role that could not be taken off an administrator is tried again, and what no save showed (SQL) is seen."""
    state = ownership.readable()
    if state and state['owner'] and any(rules.among(user, state['admins']) for user in holders()):
        with ownership.change() as state:
            separate(state)
    _look_at_heads_again()
    look_for_hr_head()


def after_account(doc, method=None):
    """User on_update: the HR Head's role was given or taken, or an HR Head's account switched off or on."""
    look_for_hr_head()
    look_for_leavers()


def after_employee(doc, method=None):
    """Employee on_update: a state or a leaving date that makes an administrator or an HR Head count as gone, or as here again."""
    if any(doc.has_value_changed(field) for field in ('status', 'relieving_date', 'user_id')):
        look_for_hr_head()
        look_for_leavers()


def _gone(state):
    """{"role account"} of the administrators and HR Heads whose staff record says that they have left, also with the account off."""
    from erpnext_drive_integrations.custom_hr import access
    return {f'{role} {user}' for role, people in ((ADMIN, state['admins']), (HR, holders())) for user in people if access.gone_by_record(user)}


def look_for_leavers():
    """An administrator or HR Head does not count any more, by the staff record (`access.gone_by_record`): the owner and the person hear it at once,
    once for each change; with the account off the owner alone. Others write staff records: a mistake, or somebody put out of the way, must not pass
    unseen, so no window silences it. A last day in the future counts from the day after it. What no save shows (the clock, a script) is seen within
    the hour, by a job of its own: no other look can stop it. Not before the handover, and nothing of that time later (`handover`). While the owner
    could not be told it is tried again (`ownership.tell_once`)."""
    from erpnext_drive_integrations.custom_hr import personal_window
    state = ownership.readable()
    if state is None or personal_window.set_up():
        return
    if _gone(state) == set(((state.get('installed') or {}).get('gone') or {}).get('told') or []):
        return

    def send(key, mail):
        role, user = key.split(' ', 1)
        name = ownership.short(ownership.full_name(user))
        told = ownership.tell(ownership.users(), LEFT[role], mail=mail, name=name)
        if told:
            ownership.record(f'{user} no longer counts as {role}, by the staff record')
            ownership.tell([user], LEFT[role], mail=mail, name=name)   # nobody, with the account off
        return told
    with ownership.change() as state:   # locked: another request may have been first
        ownership.tell_once(_book(state).setdefault('gone', {}), _gone(state), send)


def holds_power(user):
    """The owner, an administrator or the HR Head. A record that cannot be read: yes, so that somebody hears of it."""
    return ownership.read() is ownership.UNREADABLE or ownership.is_owner_account(user) or \
        bool({rules.ADMIN_ROLE, HR_ROLE} & set(frappe.get_roles(user)))


# ---------- set-up and handover ----------

def setup(state):
    """At every install and migrate, from `ownership.setup`: who heads a department already stays its head, once; an owner who has never
    seen the list gets it."""
    book = _book(state)
    if not book.get('hr_known'):
        accept(state)
    if HEAD not in book and frappe.db.exists('DocType', 'Team Task Level'):
        book[HEAD] = {}
        for user, departments in _heads_before().items():
            for department in departments:
                book[HEAD].setdefault(department, {})[user] = {'by': None, 'at': None}
    separate(state)
    book = _book(state)
    book[HR] = {user: kept for user, kept in book[HR].items() if rules.among(user, holders())}   # a role taken by SQL on the server
    if state['owner']:
        book.setdefault('first_owner', None)   # an owner from before this rule: their set-up was long ago
        if not book.get('confirmed') and not book.get('list'):
            book['list'] = {'since': ownership.now().isoformat()}


def _every_admin(state):
    """The administrators here, and the accounts of those who administer the sign-in service only, as the owner approved them: no question goes
    to that service, so a handover never fails for it. Second: whether that approval could be read."""
    from erpnext_drive_integrations.custom_hr import personal_who
    found, read = set(_admins(state)), True
    try:
        found |= personal_who.administrators(live=False)
    except (ValueError, frappe.PermissionError, frappe.ValidationError):
        read = False
    return sorted(found - set(administrators.BUILT_IN)), read


def _by_an_owner(kept, owners):
    """Whether an owner, this one or an earlier one, made the entry: who made it counts, not a mark on it. Nobody known (from before this rule, or
    the server) is no owner. By the very account: what tells that two accounts are one person can be written by others."""
    return bool(kept.get('by')) and rules.among(kept['by'], owners)


def _ends(user, kept, owners, admins):
    """Whether this head ends when an owner confirms."""
    if _by_an_owner(kept, owners):
        return False
    chosen = kept.get('setup')   # `give` writes it before the handover only
    return bool(chosen == 'own' or chosen and same_person(user, [kept['by']])   # the second look: what tells it may have come later
                or _also_administrators([user], admins))


def _also_administrators(users, admins):
    """Which of these accounts belong to a person who is one of `admins`, by whichever account: by the marks of `same_person` here, or by the staff
    records (`personal_who.same_person`). In a few reads for a whole list."""
    from erpnext_drive_integrations.custom_hr import work_from_home
    admins = [each for each in admins if each]
    if not users or not admins:
        return set()
    marks = set().union(*map(_marks, admins))
    found = {user for user in users if _mine(user, admins) or marks & _marks(user)}
    staff = {}
    for row in frappe.get_all('Employee', filters={'user_id': ['in', sorted({*users, *admins})]}, fields=['name', 'user_id']) or []:
        staff.setdefault(row['user_id'], []).append(row['name'])
    theirs, others = [name for each in admins for name in staff.get(each, ())], [user for user in users if user not in found]
    ours = {name: user for user in others for name in staff.get(user, ())}
    if theirs:
        found |= {user for user in others if work_from_home.own_among(user, theirs)}
    if ours:
        found |= {ours[name] for each in admins for name in work_from_home.own_among(each, list(ours))}
    return found


def _would_end(users, state):
    """Which of these people would end as a head at the handover if whoever asks chose them now: the rule of `_ends`. Once there is an owner, nobody."""
    named = ownership._named(state)
    if ownership.users() or _by_an_owner({'by': frappe.session.user}, [named['user']] if named else []):
        return set()
    return _also_administrators(users, _every_admin(state)[0])   # whoever asks is an administrator, so their own second account is one of them


def _look_at_heads_again():
    """Hourly, while the approved list of the sign-in service could not be read at the handover: a head who is an administrator only there is still
    one. Once it can be read they end as at the handover, and an owner who has confirmed the list already gets it again."""
    state = ownership.readable()
    if not (state and state['owner'] and (state.get('installed') or {}).get('look_again')) or not _every_admin(state)[1]:
        return
    with ownership.change() as state:
        book = _book(state)
        was = book.get('ended') or []
        _end_heads(state)
        if book['ended'] and not book.get('list'):
            book['list'] = {'since': ownership.now().isoformat()}
        book['ended'] = [*was, *book['ended']]


def _end_heads(state, before=None):
    """At the confirmation of an owner; they see on the list who ended (`ended`) and may choose them again. `before`: the owner until now."""
    book, ended = _book(state), []
    admins, read = _every_admin(state)
    book['look_again'] = not read
    if not read:
        frappe.log_error(title='P398: who administers the sign-in service only was not known at the handover; it is looked at again every hour')
    known = [*book.get('owners', []), book.get('first_owner'), *(each['user'] for each in (before, state['owner']) if each),
             *(each['user'] for each in ownership._config())]
    book['owners'] = owners = sorted({each for each in known if each})
    for department, people in list((book.get(HEAD) or {}).items()):
        for user, kept in list(people.items()):
            if _ends(user, kept, owners, admins):
                people.pop(user)
                ended.append({'user': user, 'department': department, 'at': ownership.now().isoformat()})
                _log(book, 'off', HEAD, user, frappe.session.user, department)
            kept.pop('setup', None)
        if not people:
            book[HEAD].pop(department)
    book['ended'] = ended
    _tell_access([each['user'] for each in ended])


def handover(state, before=None):
    """The last step of `ownership.confirm`: the new owner gets the list, and one person no longer holds both roles."""
    book = _book(state)
    book.setdefault('first_owner', state['owner']['user'])
    book.update(list={'since': ownership.now().isoformat()}, confirmed=None, no_hr_head=None)   # a new owner hears it too
    separate(state)
    _end_heads(state, before)
    if not before and not state.get('handed'):
        book['gone'] = {'told': sorted(_gone(state))}   # who left during set-up: nobody is told later either
    look_for_hr_head()


def both_roles():
    """For the weekly report: who holds both roles now: `user`, `since` (UTC; None: from before this rule) and `until_handover`: the site is
    being set up and it ends at the handover. False: the HR Head's role could not be taken off yet; it is tried again every hour."""
    state = ownership.readable()
    if state is None:
        return []
    book, admins, setting_up = _book(state), _admins(state), not ownership.users()
    return [{'user': user, 'since': (book[HR].get(_mine(user, book[HR])) or {}).get('at'), 'until_handover': setting_up}
            for user in holders() if rules.among(user, admins)]


def waiting(state=None):
    """For the weekly report: since when (UTC) the owner's list waits, or None."""
    state = state or ownership.readable()
    found = (state or {}).get('installed', {}).get('list')
    return found['since'] if found and state['owner'] else None


def changes(first, until):
    """For the weekly report: the changes between two moments (aware datetimes), at most `KEPT_DAYS` back: act (on, off), role, user, department, by, at."""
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


def headed(user):
    """The departments this account heads, sorted."""
    known = heads() or {}
    return sorted(known.get(_mine(user, known), ()))


def _tell_access(people):
    """The phone app's alert "your access changed" to heads who were chosen or taken off: its kind only. For a role the save of the account
    sends it. Nothing where the phone channel is switched off."""
    if not quiet() and (frappe.conf.get('cloud_features') or {}).get('mobile_push', True) is not False:
        from erpnext_drive_integrations.mobile_push import events
        events.access_changed(people)


def level(user, level, departments, known, top, head, manager, supervisor):
    """(level, departments) of a person for Team Tasks and Chat. `known`: `heads()`; the words of the calling module's levels follow."""
    if known is None:
        return level, departments
    mine = known.get(_mine(user, known), set())
    if mine:
        return (level if level in (top, manager) else head), set(mine)
    return (supervisor if level == head else level), set()   # a head's designation alone still opens the people who report to them


def _labels(old, new):
    """The names people know: a department's record is called "Stores - AB", with the company's short name behind it."""
    label = frappe.db.get_value('Department', new, 'department_name') or new
    behind = new[len(label):] if new.startswith(label) else ''
    return [ownership.short(name) for name in (old[:-len(behind)] if behind and old.endswith(behind) else old, label)]


def department_renamed(doc, method=None, old=None, new=None, merge=False):
    if (heads() is None) or not old or not new:
        return
    with ownership.change() as state:
        book = _book(state)
        gone = book[HEAD].pop(old, None)
        if gone and not merge:
            book[HEAD][new] = gone
        elif gone:   # two departments became one: only the heads of the one that stays; the owner looks again
            for user in gone:
                _log(book, 'off', HEAD, user, frappe.session.user, old)
            _tell_access(gone)
            if state['owner']:
                book['list'] = {'since': ownership.now().isoformat()}
                book['merged'] = [*(book.get('merged') or []), _labels(old, new)]


def renamed(state, old, new):
    """An account was renamed (administrators.after_rename; on the server only)."""
    book = _book(state)
    if rules.one_account(book.get('first_owner'), old):
        book['first_owner'] = new
    if (was := _mine(old, book.get('owners'))):
        book['owners'] = sorted({*book['owners'], new} - {was})
    if book.get('gone'):
        def key(kept):
            role, user = kept.split(' ', 1)
            return f'{role} {new}' if rules.one_account(user, old) else kept
        gone = book['gone']
        book['gone'] = {'told': sorted(map(key, gone.get('told') or [])), 'mailed': {key(each): at for each, at in (gone.get('mailed') or {}).items()}}
    for people in (book[ADMIN], book[HR], *(book.get(HEAD) or {}).values()):
        if (kept := _mine(old, people)):
            people[new] = people.pop(kept)
        for each in people.values():   # who chose them goes on counting under the new name
            if each.get('by') and rules.one_account(each['by'], old):
                each['by'] = new


def deleted(user):
    """An account was deleted (administrators.after_user_deleted): a new one of the same name heads nothing."""
    kept = (ownership.readable() or {}).get('installed') or {}
    look_for_hr_head()
    if not _mine(user, [*(heads() or ()), *kept.get(HR, ())]):
        return
    with ownership.change() as state:
        book = _book(state)
        if book[HR].pop(_mine(user, book[HR]), None):
            _log(book, 'off', HR, user, frappe.session.user)
        for department, people in list((book.get(HEAD) or {}).items()):
            if (kept := _mine(user, people)):
                people.pop(kept)
                _log(book, 'off', HEAD, kept, frappe.session.user, department)
            if not people:
                book[HEAD].pop(department)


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
        doc.flags.ignore_links = True   # as in personal_roles.take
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
    from erpnext_drive_integrations.custom_hr import access
    actor, owner = _actor()
    with ownership.change() as state:
        _still(state, actor, owner)
        person = ownership._person(user)
        if rules.among(person, state['paused']):
            refuse('admin_paused')
        if role != ADMIN and not (frappe.db.get_value('Employee', {'user_id': person, 'status': 'Active'}, 'name') and access.works_here(person)):
            refuse('person_inactive', frappe.ValidationError)
        book = _book(state)
        if role == ADMIN:
            if rules.among(person, state['admins']):
                refuse('already_admin', frappe.ValidationError)
            _role(person, rules.ADMIN_ROLE, True)
            state['admins'] = sorted({*state['admins'], person})   # `stamp` writes down by whom and when
        else:
            people = book[HR] if role == HR else book.setdefault(HEAD, {}).setdefault(department, {})
            held = role == HR and rules.among(person, holders())
            if _mine(person, people) and (held or role == HEAD):
                refuse('already_admin', frappe.ValidationError)
            if role == HR and not held:
                _role(person, HR_ROLE, True)   # `guard_two_roles` writes down by whom and when
            else:   # an HR Head the record did not know is known from now on
                people[person] = {'by': actor, 'at': ownership.now().isoformat()}
                if role == HEAD and not owner:
                    people[person]['setup'] = 'own' if same_person(person, [actor]) else 'other'
                elif role == HEAD:
                    book['ended'] = [each for each in book.get('ended', []) if (each['user'], each['department']) != (person, department)]
                _log(book, 'on', role, person, actor, department)
                if role == HEAD:
                    _tell_access([person])
        others = administrators.told(state, but=actor)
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
        known = rules.among(str(user or '').strip(), ownership.current()['admins'])
        answer = dict(administrators.remove(user), role=role)
        if not known:   # `stamp` saw no change of the record
            with ownership.change() as state:
                _log(_book(state), 'off', ADMIN, answer['user'], frappe.session.user)
        return answer
    actor, owner = _actor()
    with ownership.change() as state:
        _still(state, actor, owner)
        book = _book(state)
        people = {ADMIN: _admins(state), HR: holders()}.get(role)
        if people is None:
            people = (book.get(HEAD) or {}).get(department) or {}
        person = _mine(str(user or '').strip(), people)
        if not person:
            refuse('not_admin', frappe.ValidationError)
        if role == ADMIN:
            if is_first(person, state):
                refuse('administrator_protected')   # nor themselves: stepping down is `administrators.leave`
            if not rules.among(person, state['admins']):
                _log(book, 'off', ADMIN, person, actor)
            _role(person, rules.ADMIN_ROLE, False)
            state['admins'] = [u for u in state['admins'] if u != person]
        else:
            if role == HR:
                _role(person, HR_ROLE, False)
            else:
                people.pop(person)
                if not people:
                    book[HEAD].pop(department)
                _log(book, 'off', role, person, actor, department)
                _tell_access([person])
        others = administrators.told(state, but=actor)
    ownership.record(f'{person} is no longer {role}' + (f' of {department}' if department else ''))
    if role == ADMIN:
        ownership.tell([person, *others], 'notice_admin_removed', name=ownership.full_name(person))
    return {'code': 'done', 'user': person, 'role': role}


# ---------- the list ----------

def _asked(module, name):
    """A function of another part, or None while that part or the function is not there yet."""
    path = f'erpnext_drive_integrations.{module}'
    try:
        return getattr(importlib.import_module(path), name, None)
    except ModuleNotFoundError as error:
        if error.name != path:
            raise
        return None


def _first_owner_reads(state):
    return bool(waiting(state)) and rules.one_account(_book(state).get('first_owner'), state['owner']['user'])


def without_top(state):
    """For the first owner, until they confirm the list: (one line naming the departments without a head and the projects without a project
    manager, as `areas.without_top()` answers them: {'projects': [names], 'departments': [names]}; whether they could be read). It blocks nothing."""
    if not _first_owner_reads(state):
        return None, True
    try:
        asked = _asked('team_tasks.areas', 'without_top')
        found = asked() if asked else {'projects': [], 'departments': []}
        names = [name if name.casefold().startswith('project') else f'project {name}' for name in map(str, found['projects'])]
        names += map(str, found['departments'])
    except Exception:  # noqa: BLE001 - the list itself is always shown
        frappe.log_error(title='P398: departments and projects without a top person could not be read')
        return None, False
    return (f"Nobody can let people in here yet: {', '.join(names)}." if names else None), True


def _done_in_setup(module):
    """How often the other part did its quiet thing during set-up, by its own `during_setup()`; None: it has no such function. It raises
    when its lines cannot be read."""
    asked = _asked(f'custom_hr.{module}', 'during_setup')
    if asked is None:
        return None
    count = asked()
    if type(count) is not int or count < 0:
        raise ValueError(f'{module}: no number')
    return count


def done_quietly(state):
    """For the first owner, until they confirm the list: (one line about what was done during set-up without a message, the parts that could
    not be counted). No line when nothing was done or a part does not count yet; when one could not be counted the line says so: never a wrong 0."""
    if not _first_owner_reads(state):
        return None, []
    found, failed = {}, []
    for module in ('mailbox_access', 'personal_window'):
        try:
            found[module] = _done_in_setup(module)
        except Exception:  # noqa: BLE001 - the list itself is always shown
            frappe.log_error(title=f'P398: what was done during set-up could not be counted ({module})')
            failed.append(module)
    mailboxes, records = found.get('mailbox_access'), found.get('personal_window')
    if failed:
        return rules.text('list_uncounted'), failed
    if mailboxes is None or records is None or not mailboxes + records:
        return None, []
    return (f"During set-up, {mailboxes} {'mailbox was' if mailboxes == 1 else 'mailboxes were'} opened in an emergency and "
            f"{records} personal {'record was' if records == 1 else 'records were'} read."), []


def items(state):
    """Everybody installed: role, department, account, name, by whom and when (None: from before this rule); `unknown`: holds the role, but
    the record does not know them;
    `left`: the account is on, but the staff record says that the person has left."""
    from erpnext_drive_integrations.custom_hr import access
    book, owners, found = _book(state), ownership.users(), []
    hr, admins = holders(), _admins(state)
    ending, named = [] if owners else _every_admin(state)[0], ownership._named(state)   # what the one who is named chose stays

    def row(role, user, kept, department=None, unknown=False):
        by = (kept or {}).get('by')
        on = bool(frappe.db.get_value('User', user, 'enabled'))
        found.append({'role': role, 'user': user, 'full_name': ownership.full_name(user), 'department': department,
                      'by': by, 'by_name': ownership.full_name(by) if by and by not in ownership.SERVER else None,
                      'at': ownership.shown((kept or {}).get('at')), 'enabled': on, 'left': on and access.gone_by_record(user),
                      'owner': rules.among(user, owners), 'unknown': unknown})
    for user in admins:
        row(ADMIN, user, book[ADMIN].get(_mine(user, book[ADMIN])), unknown=not rules.among(user, state['admins']))
    for user in hr:
        row(HR, user, book[HR].get(_mine(user, book[HR])), unknown=not _mine(user, book[HR]))
    for department, people in sorted((book.get(HEAD) or {}).items()):
        for user, kept in sorted(people.items()):
            row(HEAD, user, kept, department)
    names = {}
    for each in found:
        if each['role'] in (ADMIN, HR):
            names.setdefault(_word(each['full_name']), set()).add((each['role'], each['user']))
    for each in found:
        other = [u for u in (hr if each['role'] == ADMIN else admins if each['role'] == HR else [])]
        each['both_roles'] = same_person(each['user'], other) if other else None
        each['until_handover'] = not owners and (rules.one_account(each['both_roles'], each['user']) or each['role'] == HEAD and _ends(
            each['user'], book[HEAD][each['department']][each['user']], [named['user']] if named else [], ending))
        each['same_name'] = len({role for role, _u in names.get(_word(each['full_name']), ())}) > 1
        each['was_hr_head'] = each['role'] == ADMIN and (rules.among(each['user'], book.get('was_both')) or HR_ROLE in (
            (state.get('waiting') or {}).get(each['user']) or ()))   # personal_roles took it at a migrate
    return found


def _mark(found):
    """What the owner confirms is what they saw: who, as what, under which name, whether the account is on, and what the list says about them."""
    seen = sorted([each['role'], each['user'], each['department'] or '', each['full_name'] or '', each['enabled'], each['unknown'],
                   each['both_roles'] or ''] for each in found)
    return hashlib.sha256(json.dumps(seen).encode()).hexdigest()[:16]


def _may_use(user, state):
    """Whose page this is: the owner's, and before the handover the first administrator's."""
    from erpnext_drive_integrations.custom_hr import access
    return not rules.among(user, state['paused']) and (access.is_owner(user) or not ownership.users() and is_first(user, state))


def chooses_heads(user):
    """For the app's start answer: whether it shows the page "Heads and administrators". A hint only, every call asks again; it never stops a
    start, so a record that cannot be read is no."""
    try:
        state = ownership.readable()
        return bool(state and _may_use(user, state))
    except Exception:  # noqa: BLE001
        frappe.log_error(title='P398: whether the page of the heads is shown could not be read')
        return False


def _page():
    user, state = ownership.require_app(), ownership.current()
    if not state or not _may_use(user, state):
        refuse('admin_paused' if state and rules.among(user, state['paused']) else 'owner_only')   # as choosing answers
    return user, state


@frappe.whitelist(methods=['GET'])
def installed_choices():
    """Whom and for which department one may choose, for whoever `installed_list` answers: `people` (`user`, `full_name`, `department`, `sign_in_name`,
    `head_until_handover`: chosen as a head now, by whoever asks, they would end as one at the handover; enabled accounts only) and `departments` (`name`, which `installed_give` takes, and `label`). Refusals: phone_only, owner_only, admin_paused."""
    from erpnext_drive_integrations.portal.signin_name import PROVIDER
    _user, state = _page()
    accounts = frappe.get_all('User', filters={'enabled': 1, 'user_type': 'System User'}, fields=['name']) or []
    staff = {row['user_id']: row for row in frappe.get_all(
        'Employee', filters={'status': 'Active'}, fields=['user_id', 'department', 'employee_name']) or [] if row.get('user_id')}
    sign_in = {row['parent']: row.get('username') for row in frappe.get_all(
        'User Social Login', filters={'parenttype': 'User', 'provider': PROVIDER}, fields=['parent', 'username']) or []}
    people = [{'user': row['name'], 'full_name': staff.get(row['name'], {}).get('employee_name') or row['name'], 'department': staff.get(row['name'], {}).get('department') or None,
               'sign_in_name': sign_in.get(row['name']) or None} for row in accounts if row['name'] not in administrators.BUILT_IN]
    ending = _would_end([each['user'] for each in people], state)
    for each in people:
        each['head_until_handover'] = each['user'] in ending
    departments = [{'name': row['name'], 'label': row.get('department_name') or row['name']} for row in frappe.get_all(
        'Department', filters={'disabled': 0}, fields=['name', 'department_name', 'parent_department']) or []
        if row.get('parent_department')]   # not the root of the tree, "All Departments"
    return {'code': 'done', 'people': sorted(people, key=lambda each: (each['full_name'].casefold(), each['user'])),
            'departments': sorted(departments, key=lambda each: each['label'].casefold())}


@frappe.whitelist(methods=['GET'])
def installed_list():
    """For the owner, and before the handover for the first administrator. `items` (`role`: administrator, hr_head, department_head; `user`,
    `full_name`, `department`, `by`, `by_name`, `at`, `enabled`, `left`, `owner`, `unknown`, `both_roles`, `until_handover`, `same_name`, `was_hr_head`),
    `to_confirm`, `mark`, `no_hr_head`, `both_until_handover`: the one account that may be chosen as HR Head although it is an administrator,
    until the handover only; `handover_done`: false until the first owner has confirmed (nobody is told anything meanwhile, `quiet`); `setup_line`: for the
    first owner until they confirm, what was done during set-up without a message (or that it could not be counted), or null; `merged_lines`: until the
    owner confirms, one sentence for each department that became part of another; `setup_uncounted`: what could not be counted or
    read; `no_top_line`: for the first owner too, the departments and projects nobody is the top person of, or null; `ended`
    (`user`, `full_name`, `department`, `at`): until the owner confirms, who ended as a head at the handover (`_ends`). Refusals: phone_only, owner_only, admin_paused."""
    from erpnext_drive_integrations.custom_hr import access
    user, state = _page()
    owner = access.is_owner(user)
    found = items(state)
    line, uncounted = done_quietly(state) if owner else (None, [])
    no_top, read = without_top(state) if owner else (None, True)
    return {'code': 'done', 'items': found, 'to_confirm': owner and bool(waiting(state)), 'mark': _mark(found),
            'no_hr_head': not any(each['role'] == HR and access.works_here(each['user']) for each in found),
            'handover_done': bool(state['owner'] or state.get('handed')),
            'ended': [dict(each, full_name=ownership.full_name(each['user']), at=ownership.shown(each['at']))
                      for each in _book(state).get('ended', [])] if owner else [],
            'merged_lines': [rules.text('list_merged', old=old, new=new) for old, new in _book(state).get('merged') or []] if owner else [],
            'setup_line': line, 'setup_uncounted': uncounted + ([] if read else ['areas']), 'no_top_line': no_top,
            'both_until_handover': user if _sets_up(user, state) else None}


def confirm(mark):
    from erpnext_drive_integrations.custom_hr import presence
    ownership.signed_owner()
    with ownership.change() as state:
        if not waiting(state):
            refuse('already_admin', frappe.ValidationError)
        if not rules.same(mark, _mark(items(state))):
            presence.refuse(rules.text('list_changed'), 'request_too_old', frappe.ValidationError)   # somebody came or went since
        _book(state).update(list=None, ended=[], merged=[], confirmed={'by': frappe.session.user, 'at': ownership.now().isoformat()})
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
