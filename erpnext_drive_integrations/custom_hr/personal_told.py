"""The person whose personal record an administrator read is told (owner, 27 December 2026: "build both, tell her at once").

* **One message for each approved case,** at the first reading, in the Desk and on their phone. Not by mail: a mail program shows the subject on
  the locked screen, and this names people. The alert on the locked screen has a fixed text without a name (portal/push.py, phone_app/home.py).
* **Nobody is told** when the record is about several people (a payroll run), when the person had left or is the reader, and during set-up
  (`personal_window.set_up`; not told later either). **Who the person is, their account, whether they had left and whether they are the reader is
  sealed with the yes** (`begins`): an administrator who changes the staff record or the account after it changes nothing of that.
* **After such a change** the message goes to the account they had, else to the one on their staff record now, but never to the reader's. While
  neither is there it waits. Either way the owner reads it on Monday (`report_lines`): once when the person was told although something changed
  (CHANGED), every week while an account is off or was taken away (UNTOLD), once for somebody who has left since or never had an account (NO_ACCOUNT).
* **What was arranged before the yes** is seen too: who approves is shown that the person has left or counts as who asks (`person_is` in the
  list), and the owner has a line when nobody was told because of it (HAD_LEFT, IS_READER), and when the account that was told was linked to
  the person in the LINKED_DAYS before the yes (NEW_ACCOUNT). Then every account the staff record had in that time is told as well (`_before`).
  A linking that was itself part of moving the data in (`_moved_in`) is no such change: else every reading after a migration were a line. Silent only: several people, nobody known, set-up.
  An open window silences nothing here: the act is that of who approved it.
* **Only the owner holds it back,** as with a mailbox opened in an emergency (mailbox_message.py): the HR Head asks, with the approval or
  before the first reading, and the owner signs. While the owner has not answered it waits no longer than the case is open: then the person is told. After the owner's
  yes it waits `mailbox_hold_days` (the owner's setting, the same as for mailboxes); then the owner is asked again every day. Without an
  answer the person is told `owner_rules.NO_ANSWER_DAYS` after that first question: nobody is left untold for ever.

It stands in the sealed owner record under `tell`, by case. A message that could not be written is tried again every ten minutes.
"""
import datetime
import json

import frappe

from erpnext_drive_integrations.custom_hr import ownership, personal_texts
from erpnext_drive_integrations.custom_hr.owner_rules import NO_ANSWER_DAYS   # by name: mailbox_message.py reads it here too

HOLD_DAYS = 'mailbox_hold_days'   # app_settings.py: 14, 1 to 90; the owner's
# Their sentences are not agreed yet: no line until they stand in admin_record.rules.SAID.
UNTOLD, NO_ACCOUNT, CHANGED = 'line_record_untold', 'line_record_no_account', 'line_record_changed'
HAD_LEFT, IS_READER, NEW_ACCOUNT = 'line_record_had_left', 'line_record_is_reader', 'line_record_new_account'
LINKED_DAYS = 90
TOLD = 'erpnext_drive_integrations.custom_hr.personal_told.report_lines'
LEFT_DAYS = 90   # so long the message still waits for somebody who left after the yes: they may be back
AGAIN_DAYS = 7
HOLD = 'Hold'        # the state of the owner's alert (notifications/service.py): this case waits for their word about the message


def _window():
    from erpnext_drive_integrations.custom_hr import personal_window
    return personal_window


def begins(state, row, until, whose):
    state.setdefault('tell', {})[row.name] = {'whose': whose, 'approver': frappe.session.user, 'until': until, 'read': None,
                                              'hold': '', 'hold_by': '', 'hold_reason': '', 'hold_until': None, 'asked': None, 'untold': None,
                                              **_who(row, frappe.get_doc(row.record_type, row.record_name))}


def _who(row, doc):
    """Whom the record is about, as sealed with the yes. `person_is`: why nobody is told, `left` or `asker` (they count as the reader)."""
    from erpnext_drive_integrations.custom_hr import personal_who
    employee = personal_who.subject(doc)
    now = _staff(employee)
    account = (now or {}).get('user_id') or None
    person_is = None if not now else 'asker' if _reads_own(row, employee) or personal_who.same_person(account, row.administrator) else \
        'left' if now.status == 'Left' else None
    return {'employee': employee if now else None, 'account': account, 'person_is': person_is, **_links(employee, account)}


def person_is(row):
    """For who answers, before the yes: the same answer that is sealed with it."""
    return _who(row, frappe.get_doc(row.record_type, row.record_name))['person_is']


def _links(employee, account):
    """`linked`: whether the account came onto the staff record, or the record itself was made, in the last LINKED_DAYS. `before`: the other
    accounts that stood on it in that time."""
    if not account:
        return {'linked': False, 'before': []}
    since, before, linked = frappe.utils.now_datetime() - datetime.timedelta(days=LINKED_DAYS), set(), False
    made = frappe.db.get_value('Employee', employee, ['creation', 'owner'], as_dict=True) or {}
    first = True
    for row in sorted(frappe.get_all('Version', filters={'ref_doctype': 'Employee', 'docname': employee, 'data': ['like', '%"user_id"%']},
                                     fields=['data', 'creation', 'owner']), key=lambda each: str(each.get('creation') or '')):
        try:
            changed = json.loads(row.get('data') or '{}').get('changed') or []
        except ValueError:
            continue
        for each in changed:
            if isinstance(each, (list, tuple)) and len(each) > 2 and each[0] == 'user_id':
                first_link, first = first and not each[1], False
                at = row.get('creation') and frappe.utils.get_datetime(row['creation'])
                if at and at >= since and not _moved_in(at, row.get('owner'), first_link):
                    linked = True
                    before.update(str(user) for user in each[1:3] if user)
    at = made.get('creation') and frappe.utils.get_datetime(made['creation'])
    new = bool(at) and at >= since and not _moved_in(at, made.get('owner'))   # made with its account, as far as anybody can tell
    return {'linked': linked or new, 'before': sorted(before - {account})}


def _moved_in(at, by, first=True):
    """Whether what that account did at that moment (the site's time: made a staff record, linked an account) was part of the set-up, or, when
    it was the first linking, done by the administrator of a window for Employees while it was open. When the record was made says nothing
    about a later linking: an account linked after the set-up is news, however old the record. In a record that was rebuilt after damage
    the end of set-up is only the moment of the rebuilding: it counts for nothing, a few lines too many rather than one too few."""
    state = ownership.readable() or {}
    ends = [] if state.get('rebuilt') else [ownership.when(each) for each in (state.get('handed'), (state.get('owner') or {}).get('since')) if each]
    if _window().set_up() or ends and ownership.when(at.isoformat()) <= min(ends):
        return True
    return bool(first and by) and any(row.get('opened_at') and frappe.utils.get_datetime(row['opened_at']) <= at <= frappe.utils.get_datetime(row.get('closed_at') or row['ends_at'])
               and 'employees' in str(row.get('data_kinds'))
               for row in frappe.get_all(_window().DOCTYPE, filters={'kind': _window().WINDOW, 'administrator': by}, fields=['opened_at', 'closed_at', 'ends_at', 'data_kinds']))


def _before(row, one):
    """Of the accounts linked before: switched on, not the reader's, and on nobody else's staff record."""
    from erpnext_drive_integrations.custom_hr import personal_who
    return [user for user in one.get('before') or [] if frappe.db.get_value('User', user, 'enabled') and not personal_who.same_person(user, row.administrator)
            and not set(frappe.get_all('Employee', filters={'user_id': user}, pluck='name')) - {one['employee']}]


def _staff(employee):
    return frappe.db.get_value('Employee', employee, ['user_id', 'status'], as_dict=True) if employee else None


def _reads_own(row, employee):
    from erpnext_drive_integrations.custom_hr import work_from_home
    return bool(work_from_home.own_among(row.administrator, {employee}))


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
    with ownership.change() as state:
        one = (state.get('tell') or {}).get(case)
        if not one or one['read']:
            return
        if not one['employee']:   # about several people or nobody known at the yes: as it is now
            one.update(_who(row, doc))
        if not one['employee'] or one['person_is'] or _window().set_up():
            if one['employee'] and not _window().set_up():
                _line(state, row, one, IS_READER if one['person_is'] == 'asker' else HAD_LEFT)
            del state['tell'][case]
            return
        one['read'] = ownership.now().isoformat()
        if not one['hold'] and _told(state, row, one):
            del state['tell'][case]


def _reach(row, one):
    """The account to tell: the one they had at the yes, else the one of their staff record now, but never the reader's."""
    from erpnext_drive_integrations.custom_hr import personal_who
    now = (_staff(one['employee']) or {}).get('user_id')
    for user in (one['account'], None if not now or personal_who.same_person(now, row.administrator) else now):
        if user and frappe.db.get_value('User', user, 'enabled'):
            return user
    return None


def _changed(row, one):
    """Whether the staff record says something else than at the yes."""
    now = _staff(one['employee'])
    return not now or now.status == 'Left' or (now.user_id or None) != one['account'] or _reads_own(row, one['employee'])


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


def _told(state, row, one):
    """Tells the person, and the owner's weekly report where that did not simply work. True when nothing is left to do."""
    changed, now = _changed(row, one), ownership.now()
    if _tell(row, one):
        if (changed or one['linked']) and not one['untold']:
            _line(state, row, one, CHANGED if changed else NEW_ACCOUNT)
        return True
    staff = _staff(one['employee'])
    left = not staff or staff.status == 'Left'
    if not one.get('looked') or now - ownership.when(one['looked']) >= datetime.timedelta(days=AGAIN_DAYS):
        had = _had_account(one)
        if not one['untold'] or had and not left:   # anew every AGAIN_DAYS, once for who left or never had an account
            _line(state, row, one, UNTOLD if had else NO_ACCOUNT)
            one['untold'] = now.isoformat()
        one['looked'] = now.isoformat()
    return left and now - ownership.when(one['read']) >= datetime.timedelta(days=LEFT_DAYS)


def _line(state, row, one, code):
    """Kept by itself, so that nothing that happens to the message later takes it away before the report has it."""
    from erpnext_drive_integrations.custom_hr import mailbox_access
    values = {'whose': one['whose'], 'name': ownership.full_name(row.administrator)}
    state['tell_lines'] = [*mailbox_access.still_needed(state.get('tell_lines') or [], TOLD), [int(ownership.now().timestamp()), code, values,
                                                                                                  [row.name, ownership.now().isoformat()]]]


def _moment(read):
    """"Tuesday at 11:05"; the date when that Tuesday is longer ago than a week (a message that was held back)."""
    at, now = (ownership.when(each).astimezone(ownership.zone()) for each in (read, ownership.now().isoformat()))
    return f'{at:%A} at {at:%H:%M}' if (now.date() - at.date()).days < 7 else f'{at.day} {at:%B} at {at:%H:%M}'


def _tell(row, one):
    """Whether the message is written to the person's account. An account that was linked before gets its own once, and never counts as the person."""
    account, told = _reach(row, one), one.setdefault('told', [])
    people = [user for user in dict.fromkeys([account, *_before(row, one)]) if user and user not in told]
    if not people:
        return bool(account)
    from erpnext_drive_integrations.admin_record import rules
    what = rules.TRIED.get(rules.PRIVATE.get(row.record_type), rules.TRIED['personnel'])[0]
    line = personal_texts.text('notice_record_read', name=ownership.full_name(row.administrator), record=what.removeprefix('a ').removeprefix('an '),
                               moment=_moment(one['read']), by=ownership.full_name(one['approver']), reason=str(row.reason or '').rstrip(' .'))
    for user in people:
        if ownership.tell([user], 'notice_record_read', mail=False, line=line):
            told.append(user)
    if account not in told or set(people) - set(told):
        return False
    _window()._step('told', row)
    return True


# ---------- the hold-back ----------

def hold_back(state, row, reason):
    """Whoever approves, or approved, wants the person not to be told yet: the owner's word counts at once, an HR Head's is a question."""
    from erpnext_drive_integrations.custom_hr import access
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
    if one['employee'] and not one['person_is'] and not _window().set_up():   # else nobody is told anyway
        _window()._tell(ownership.users(), 'notice_record_hold_asked', by=by, whose=one['whose'])


def _hold(one):
    from erpnext_drive_integrations.custom_hr import presence
    one.update(hold='held', hold_until=(ownership.now() + datetime.timedelta(days=int(presence.setting(HOLD_DAYS)))).isoformat(), asked=None, again=None)


def question(one):
    """The code of what the owner is asked about this message now, or None: whether to hold it back, or to do so longer."""
    if not one or not one['employee'] or one['person_is']:
        return None
    if one['hold'] == 'asked':
        return 'notice_record_hold_asked' if ownership.now() < ownership.when(one['until']) else None
    return 'notice_record_hold_again' if one['hold'] == 'held' and one['asked'] else None


def asks(case):
    return question(((ownership.readable() or {}).get('tell') or {}).get(case))


def ring(case):
    """The alert on the owner's phone follows the question."""
    if asks(case) and not _window().set_up():
        _window()._ring(case, ownership.users(), HOLD)
    else:
        _window()._ring_no_more(case)


def ask(case, reason):
    """Signed by who answers for this record, while the person was not told yet."""
    user, window = ownership.signed(), _window()
    ownership.current()
    row = window._locked(case)
    window._may_answer(row, user)
    with ownership.change() as state:
        hold_back(state, row, reason)
    ring(row.name)
    return {'code': 'done', 'case': row.name}


def decide(case, hold):
    """The owner alone, signed: held back for `mailbox_hold_days`, or the person is told now (before the first reading: when it is read)."""
    ownership.signed_owner()
    row = _window()._locked(case)
    with ownership.change() as state:
        one = (state.get('tell') or {}).get(row.name)
        if not one:
            _window().refuse('case_closed')
        if hold:
            _hold(one)
        else:
            one.update(hold='', hold_until=None, asked=None, again=None)
        _window()._step('held' if hold else 'released', row, reason=one['hold_reason'])
        if not hold and one['read'] and _told(state, row, one):
            del state['tell'][row.name]
    ring(row.name)
    return {'code': 'done', 'case': row.name, 'until': ownership.shown(one['hold_until'])}


def waiting(user, owner):
    """For the list: whom an approved case was not told yet. The owner sees all, an HR Head those they answer for."""
    found = []
    for case, one in sorted(((ownership.readable() or {}).get('tell') or {}).items()):
        row = _window()._row(case)
        code = question(one) if owner else None
        if row and (owner or not _window()._why_not(row, user)):
            found.append({'case': case, 'whose': one['whose'], 'administrator_name': ownership.full_name(row.administrator),
                          'read_at': ownership.shown(one['read']), 'hold': one['hold'] or None, 'hold_by': one['hold_by'] or None,
                          'hold_reason': one['hold_reason'] or None, 'hold_until': ownership.shown(one['hold_until']),
                          'question': {'notice_record_hold_asked': 'hold', 'notice_record_hold_again': 'longer'}.get(code),
                          'line': personal_texts.text(code, by=one['hold_by'], whose=one['whose']) if code else None})
    return found


# ---------- every ten minutes ----------

def _due(one, now):
    if one['hold'] == 'held':
        return now >= ownership.when(one['hold_until']) and (not one['asked'] or now - ownership.when(one['asked']) >= datetime.timedelta(days=1))
    return bool(one['read']) and (not one['hold'] or now >= ownership.when(one['until']))


def tidy():
    """Each case by itself: one that cannot be read or told never stops the others."""
    now = ownership.now()
    for case in list((ownership.readable() or {}).get('tell') or {}):
        if _window()._alone(f'the message about case {case}', lambda: _tidy(case, now)):
            _window()._alone(f'the alert about case {case}', lambda: ring(case))


def _tidy(case, now):
    """True when there was something to do."""
    if not _due(ownership.readable()['tell'][case], now):
        return False
    row = _window()._row(case)
    with ownership.change() as state:
        one = (state.get('tell') or {}).get(case)
        if not one or not _due(one, now):
            return False
        if one['hold'] == 'held' and one.get('again') and now - ownership.when(one['again']) >= datetime.timedelta(days=NO_ANSWER_DAYS):
            one.update(hold='', hold_until=None, asked=None)
            if row:
                _window()._step('released', row, 'no answer', reason=one['hold_reason'])
        if one['hold'] == 'held':
            one['asked'] = now.isoformat()
            one['again'] = one.get('again') or one['asked']
            _window()._tell(ownership.users(), 'notice_record_hold_again', whose=one['whose'] or case)
        elif not row or _told(state, row, one):
            del state['tell'][case]
    return True


def report_lines(first, until):
    """The hook `admin_record_told`: whose message did not simply arrive or went to nobody (the codes above). `whose` and `name` (who read it). Fails when
    it cannot be read: then it is asked again."""
    from erpnext_drive_integrations.admin_record import rules
    state = ownership.read()
    if state is ownership.UNREADABLE:
        raise ValueError('who was not told cannot be read')
    return [line for line in (state or {}).get('tell_lines') or [] if line[1] in rules.SAID and first.timestamp() <= line[0] < until.timestamp()]
