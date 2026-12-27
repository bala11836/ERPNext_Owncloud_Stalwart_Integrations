"""The person whose personal record an administrator read is told (owner, 27 December 2026: "build both, tell her at once").

* **One message for each approved case,** at the first reading, in the Desk and on their phone. Not by mail: a mail program shows the subject on
  the locked screen, and this names people. The alert on the locked screen has a fixed text without a name (portal/push.py, phone_app/home.py).
* **Nobody is told** when the record is about several people (a payroll run), when the person has left (their staff record says so), when they
  read it themselves, and during set-up (`personal_window.set_up`; not told later either). An account that is off or not there is no such
  reason, because an administrator can arrange that: the message waits, and the owner reads every week that it does (`report_lines`). For somebody who
  never had an account it waits too, but the owner reads it once. An open window silences nothing here: the act
  is that of who approved it.
* **Only the owner holds it back,** as with a mailbox opened in an emergency (mailbox_message.py): the HR Head asks, with the approval or
  before the first reading, and the owner signs. While nobody answered it waits no longer than the case is open. After HOLD_DAYS the owner is asked again,
  every day. There is no setting.

It stands in the sealed owner record under `tell`, by case. A message that could not be written is tried again every ten minutes.
"""
import datetime

import frappe

from erpnext_drive_integrations.custom_hr import ownership, personal_texts

HOLD_DAYS = 14   # as `mailbox_hold_days` starts with
# Their sentences are not agreed yet: no line until they stand in admin_record.rules.SAID. The account is off or was taken away; there never was one.
UNTOLD, NO_ACCOUNT = 'line_record_untold', 'line_record_no_account'
AGAIN_DAYS = 7


def _window():
    from erpnext_drive_integrations.custom_hr import personal_window
    return personal_window


def begins(state, row, until, whose):
    from erpnext_drive_integrations.custom_hr import personal_who
    employee = personal_who.subject(frappe.get_doc(row.record_type, row.record_name))
    state.setdefault('tell', {})[row.name] = {'whose': whose, 'employee': None, 'approver': frappe.session.user, 'until': until, 'read': None,
                                              'hold': '', 'hold_by': '', 'hold_reason': '', 'hold_until': None, 'asked': None, 'untold': None,
                                              'account': bool(employee and _account(employee))}


def ends(state, case):
    """The case is over: nothing was read, or a question about holding back has waited long enough."""
    one = (state.get('tell') or {}).get(case)
    if one and not one['read']:
        del state['tell'][case]
    elif one:
        one['until'] = min(one['until'], ownership.now().isoformat(), key=ownership.when)


def first_read(case, row, doc):
    """Called at every reading; only the first one counts."""
    one = ((ownership.readable() or {}).get('tell') or {}).get(case)
    if not one or one['read']:
        return
    from erpnext_drive_integrations.custom_hr import personal_who, work_from_home
    employee = personal_who.subject(doc)
    with ownership.change() as state:
        one = (state.get('tell') or {}).get(case)
        if not one or one['read']:
            return
        if _gone(employee) or work_from_home.own_among(row.administrator, {employee}) or _window().set_up():
            del state['tell'][case]
            return
        one.update(employee=employee, read=ownership.now().isoformat())
        if not one['hold'] and _told(row, one):
            del state['tell'][case]


def _gone(employee):
    """Nobody to tell: several people, somebody unknown, or their staff record says that they left."""
    found = frappe.db.get_value('Employee', employee, ['name', 'status'], as_dict=True) if employee else None
    return not found or found.status == 'Left'


def _account(employee):
    """The account of an employee, while it is there and switched on."""
    user = frappe.db.get_value('Employee', employee, 'user_id')
    return user if user and frappe.db.get_value('User', user, 'enabled') else None


def _had_account(one):
    """Whether this person has or ever had an account: when the record was approved, on their staff record now or by its history, or one that
    signs in with a mail address of theirs, also a deleted one."""
    from erpnext_drive_integrations.custom_hr import work_from_home
    if one.get('account'):
        return True
    row = frappe.db.get_value('Employee', one['employee'], work_from_home.PERSON, as_dict=True) or {}
    if row.get('user_id') or work_from_home._last_change('Employee', one['employee'], lambda data: any(
            each and each[0] == 'user_id' for each in data.get('changed') or []), 'user_id'):
        return True
    mails = {str(row.get(field) or '').strip().lower() for field in ('company_email', 'personal_email', 'prefered_email')} - {''}
    return any(frappe.db.get_value('User', {'name': mail}, 'name') or frappe.db.get_value(
        'Deleted Document', {'deleted_doctype': 'User', 'deleted_name': mail}, 'name') for mail in mails)


def _told(row, one):
    """`_tell`; what could not be told is kept with the moment for the owner's weekly report: anew every AGAIN_DAYS, once for somebody who
    never had an account."""
    if _tell(row, one):
        return True
    now = ownership.now()
    if not one.get('looked') or now - ownership.when(one['looked']) >= datetime.timedelta(days=AGAIN_DAYS):
        had = _had_account(one)
        if had or not one.get('untold'):
            one.update(untold=now.isoformat(), account=had)
        one['looked'] = now.isoformat()
    return False


def _moment(read):
    """"Tuesday at 11:05"; the date when that Tuesday is longer ago than a week (a message that was held back)."""
    at, now = (ownership.when(each).astimezone(ownership.zone()) for each in (read, ownership.now().isoformat()))
    return f'{at:%A} at {at:%H:%M}' if (now.date() - at.date()).days < 7 else f'{at.day} {at:%B} at {at:%H:%M}'


def _tell(row, one):
    """True when the message is written, or nobody is left to tell."""
    from erpnext_drive_integrations.custom_hr import personal_who
    if _gone(one['employee']):
        return True
    account = _account(one['employee'])
    if not account:
        return False
    if personal_who.same_person(account, row.administrator):
        return True
    from erpnext_drive_integrations.admin_record import rules
    what = rules.TRIED.get(rules.PRIVATE.get(row.record_type), rules.TRIED['personnel'])[0]
    line = personal_texts.text('notice_record_read', name=ownership.full_name(row.administrator), record=what.removeprefix('a ').removeprefix('an '),
                               moment=_moment(one['read']), by=ownership.full_name(one['approver']), reason=str(row.reason or '').rstrip(' .'))
    if not ownership.tell([account], 'notice_record_read', mail=False, line=line):
        return False
    _window()._step('told', row)
    return True


# ---------- the hold-back ----------

def _ready():
    """Without agreed texts the owner would not learn of the question, or that the time is over: nothing is held then."""
    if not {'notice_record_hold_asked', 'notice_record_hold_again'} <= set(personal_texts.TEXTS):
        _window().refuse('hold_not_ready')


def hold_back(state, row, reason):
    """Whoever approves, or approved, wants the person not to be told yet: the owner's word counts at once, an HR Head's is a question."""
    from erpnext_drive_integrations.custom_hr import access
    _ready()
    one = (state.get('tell') or {}).get(row.name)
    if not one or one['hold'] == 'held':
        _window().refuse('case_closed')
    reason, by = _window()._reason(reason), ownership.full_name(frappe.session.user)
    one.update(hold='asked', hold_by=by, hold_reason=reason)
    if access.is_owner():
        _hold(one)
        _window()._step('held', row, reason=reason)
        return
    _window()._step('hold_asked', row, reason=reason)
    _window()._tell(ownership.users(), 'notice_record_hold_asked', by=by, whose=one['whose'] or row.record_name)


def _hold(one):
    one.update(hold='held', hold_until=(ownership.now() + datetime.timedelta(days=HOLD_DAYS)).isoformat(), asked=None)


def ask(case, reason):
    """Signed by who answers for this record, while the person was not told yet."""
    user, window = ownership.signed(), _window()
    ownership.current()
    row = window._locked(case)
    window._may_answer(row, user)
    with ownership.change() as state:
        hold_back(state, row, reason)
    return {'code': 'done', 'case': row.name}


def decide(case, hold):
    """The owner alone, signed: held back for HOLD_DAYS, or the person is told now (before the first reading: when it is read)."""
    ownership.signed_owner()
    row = _window()._locked(case)
    with ownership.change() as state:
        one = (state.get('tell') or {}).get(row.name)
        if not one:
            _window().refuse('case_closed')
        if hold:
            _ready()
            _hold(one)
        else:
            one.update(hold='', hold_until=None, asked=None)
        _window()._step('held' if hold else 'released', row, reason=one['hold_reason'])
        if not hold and one['read'] and _told(row, one):
            del state['tell'][row.name]
    return {'code': 'done', 'case': row.name, 'until': ownership.shown(one['hold_until'])}


def waiting(user, owner):
    """For the list: whom an approved case was not told yet. The owner sees all, an HR Head those they answer for."""
    found = []
    for case, one in sorted(((ownership.readable() or {}).get('tell') or {}).items()):
        row = _window()._row(case)
        if row and (owner or not _window()._why_not(row, user)):
            found.append({'case': case, 'whose': one['whose'], 'administrator_name': ownership.full_name(row.administrator),
                          'read_at': ownership.shown(one['read']), 'hold': one['hold'] or None, 'hold_by': one['hold_by'] or None,
                          'hold_reason': one['hold_reason'] or None, 'hold_until': ownership.shown(one['hold_until'])})
    return found


# ---------- every ten minutes ----------

def _due(one, now):
    if one['hold'] == 'held':
        return now >= ownership.when(one['hold_until']) and (not one['asked'] or now - ownership.when(one['asked']) >= datetime.timedelta(days=1))
    return bool(one['read']) and (not one['hold'] or now >= ownership.when(one['until']))


def tidy():
    now = ownership.now()
    due = [case for case, one in ((ownership.readable() or {}).get('tell') or {}).items() if _due(one, now)]
    for case in due:
        row = _window()._row(case)
        with ownership.change() as state:
            one = (state.get('tell') or {}).get(case)
            if not one or not _due(one, now):
                continue
            if one['hold'] == 'held':
                one['asked'] = now.isoformat()
                _window()._tell(ownership.users(), 'notice_record_hold_again', whose=one['whose'] or case)
            elif not row or _told(row, one):
                del state['tell'][case]


def report_lines(first, until):
    """The hook `admin_record_told`: who could not be told yet that their record was opened, once a week for each case while it lasts, or
    once in all (NO_ACCOUNT).
    `whose` and `name` (who read it). Fails when it cannot be read: then it is asked again."""
    from erpnext_drive_integrations.admin_record import rules
    state = ownership.read()
    if state is ownership.UNREADABLE:
        raise ValueError('who was not told cannot be read')
    found = []
    for case, one in sorted(((state or {}).get('tell') or {}).items()):
        code = UNTOLD if one.get('account') else NO_ACCOUNT
        if code in rules.SAID and one.get('untold') and first <= ownership.when(one['untold']) < until:
            row = _window()._row(case)
            found.append([int(ownership.when(one['untold']).timestamp()), code,
                          {'whose': one['whose'], 'name': ownership.full_name(row.administrator) if row else None}, [case, one['untold']]])
    return found
