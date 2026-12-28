"""Numbered problems: faults that should never happen, in the administrators' alert inbox (owner, 27 December 2026;
docs/guides/admin-alerts.md, "Numbered problems").

Each application has its own series: HELP-4, DRIVE-12. The counter stands in Frappe's `tabSeries` under a row lock, so a number is
never given twice, also when the alert is deleted. The same fault again counts on the open number; after "Solved" it gets a new one.
Kept: the application, what failed, the error code, the persons and the times; never a file name, a text, a reason or a picture.

`raise_problem` answers None when nothing could be written: the caller then says its usual text, never a number that is not there.
A refusal of a call is `{"ok": false, "code": ...}`. Written with AI assistance (Claude).
"""
import datetime
import hashlib
import json

import frappe

from erpnext_drive_integrations.admin_alerts import api

# The one list of prefixes. P- and PP- are our work lists and stay out of it.
APPLICATIONS = ('DRIVE', 'MAIL', 'CHAT', 'HELP', 'DESK', 'ERP', 'WINDOWS', 'THIN', 'SIGNIN', 'PHONE')
# What the Desk may report: the kind, its application and the error codes; another code is kept as `other`.
KINDS = {'drive_not_saved': ('DRIVE', 'file_not_saved', (
    'signed-out', 'no-drive', 'no-answer', 'not-found', 'too-large', 'bad-request', 'no-space', 'not-read', 'not-told'))}
REPORTS_PER_HOUR = 5          # of one person, from the Desk
PEOPLE = 50                   # so many of the persons who met a fault are kept and told
REMIND_MINUTES = 60           # where the setting cannot be read
CAUSE = 140
FIELDS = ['name', 'status', 'problem', 'title', 'taken_by', 'waiting_since', 'reminded_at', 'people']
SERIES = 'PROBLEM-{}-'


def _now():
    from frappe.utils import now_datetime
    return now_datetime()


def _no(code, **more):
    return {'ok': False, 'code': code, **more}


def full_name(user):
    name = (frappe.db.get_value('User', user, 'full_name') if user else None) or user or ''
    return api.CONTROL.sub('', str(name))[:40]


def _hold(series):
    """Locks the application's counter until the request ends (it is made at the first problem), so its reports come one by one."""
    frappe.db.sql('INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, 0) ON DUPLICATE KEY UPDATE `current` = `current`', (series,))


def _next(series):
    frappe.db.sql('UPDATE `tabSeries` SET `current` = `current` + 1 WHERE `name` = %s', (series,))
    return int(frappe.db.sql('SELECT `current` FROM `tabSeries` WHERE `name` = %s FOR UPDATE', (series,))[0][0])


def _write(application, what, code, person, title, about):
    series, now = SERIES.format(application), _now()
    fault = f'{application}:{what}:{code}'
    if about:
        fault += ':' + hashlib.sha256(f'{person}\n{about}'.lower().encode('utf-8')).hexdigest()[:32]
    _hold(series)
    row = frappe.db.get_value(api.DOCTYPE, {'fault': fault, 'status': 'Open'}, ['name', 'problem', 'repeat_count', 'people'],
                              as_dict=True, for_update=True)
    if row:
        people = json.loads(row['people'] or '[]')
        if person not in people and len(people) < PEOPLE:
            people.append(person)
        frappe.db.set_value(api.DOCTYPE, row['name'], {'repeat_count': (row['repeat_count'] or 0) + 1, 'last_seen': now,
                                                       'people': json.dumps(people)}, update_modified=False)
        return row['problem']
    earlier = frappe.get_all(api.DOCTYPE, filters={'fault': fault}, pluck='problem', order_by='resolved_at desc', limit=1)
    number = f'{application}-{_next(series)}'
    detail = [f'what: {what}', f'code: {code}'] + ([f'earlier: {earlier[0]}'] if earlier else [])
    frappe.get_doc({
        'doctype': api.DOCTYPE, 'alert_key': f'problem:{number}', 'source': application, 'severity': 'warning', 'status': 'Open',
        'title': f'Problem {number}: {title}'[:140], 'detail': '\n'.join(detail), 'first_seen': now, 'last_seen': now, 'repeat_count': 1,
        'problem': number, 'fault': fault, 'earlier': earlier[0] if earlier else None, 'people': json.dumps([person]),
        'waiting_since': now}).insert(ignore_permissions=True)
    return number


def raise_problem(application, what, code, person, title, about=None):
    """The number of this fault, new or the open one it counts on; None when it could not be written. `person`: the account that is
    told when it is solved. `title`: the administrators' line, with names of persons only. `about`: the other person of a fault between two;
    each pair has its own number."""
    if application not in APPLICATIONS:
        raise ValueError('no such application')
    try:
        if not api.enabled():
            return None
        frappe.db.savepoint('numbered_problem')
    except Exception as error:  # noqa: BLE001 - the caller's answer goes on without a number
        frappe.log_error(title='A problem could not be numbered', message=type(error).__name__)
        return None
    try:
        return _write(application, what, code, person, title, about)
    except Exception as error:  # noqa: BLE001
        try:
            frappe.db.rollback(save_point='numbered_problem')
        except Exception:  # noqa: BLE001 - a deadlock already took the whole transaction back, the savepoint with it
            frappe.db.rollback()
        frappe.log_error(title='A problem could not be numbered', message=type(error).__name__)
        return None


def _write_fault(application, what, code, tell, page, may_open):
    series, now = SERIES.format(application), _now()
    fault = f'{application}:{what}:{code}'
    _hold(series)
    row = frappe.db.get_value(api.DOCTYPE, {'fault': fault, 'status': 'Open'}, ['name', 'problem', 'repeat_count', 'mailed_state'],
                              as_dict=True, for_update=True)
    if not row and not may_open():
        return ''
    earlier = [] if row else frappe.get_all(api.DOCTYPE, filters={'fault': fault}, pluck='problem', order_by='resolved_at desc', limit=1)
    number = row['problem'] if row else f'{application}-{_next(series)}'
    said = tell(number)
    mail = said['severity'] == 'critical' and (not row or row['mailed_state'] != 'open')
    values = {'title': f"Problem {number}: {said['title']}"[:140], 'detail': said['detail'], 'last_seen': now}
    if mail:
        values.update(severity='critical', mailed_state='open', last_mailed=now, _seen=None)
    if row:           # once serious it stays so until it is solved; one mail for each number
        frappe.db.set_value(api.DOCTYPE, row['name'], {**values, 'repeat_count': (row['repeat_count'] or 0) + 1}, update_modified=False)
        name = row['name']
    else:
        name = frappe.get_doc({
            'severity': 'warning', **{k: v for k, v in values.items() if k != '_seen'}, 'doctype': api.DOCTYPE, 'alert_key': f'problem:{number}',
            'source': application, 'status': 'Open', 'link': page + number if page else '', 'first_seen': now, 'repeat_count': 1, 'problem': number, 'fault': fault,
            'earlier': earlier[0] if earlier else None, 'people': '[]', 'waiting_since': now}).insert(ignore_permissions=True).name
    if mail:
        api.notify(frappe.get_doc(api.DOCTYPE, name))
    return number


def fault_is_open(application, what, code):
    return bool(frappe.db.exists(api.DOCTYPE, {'fault': f'{application}:{what}:{code}', 'status': 'Open'}))


def raise_fault(application, what, code, tell, page, may_open=lambda: True):
    """A fault that PCs report by themselves (fault_logs): one open number for each kind, as `raise_problem`, but nobody is told when it is
    solved. `tell(number)`, under the series' lock, keeps the report and answers {title, detail, severity}; a problem that turns critical is mailed
    once. `page` + the number is where its log stands ('': nowhere). A fault without an open number
    gets one only when `may_open()` says so, else ''. None when nothing could be written; then nothing of the report was kept either."""
    if application not in APPLICATIONS:
        raise ValueError('no such application')
    try:
        if not api.enabled():
            return None
        frappe.db.savepoint('pc_fault')
    except Exception as error:  # noqa: BLE001
        frappe.log_error(title='A fault of a PC could not be kept', message=type(error).__name__)
        return None
    try:
        return _write_fault(application, what, code, tell, page, may_open)
    except Exception as error:  # noqa: BLE001 - the PC sends it again
        try:
            frappe.db.rollback(save_point='pc_fault')
        except Exception:  # noqa: BLE001 - a deadlock already took the whole transaction back
            frappe.db.rollback()
        frappe.log_error(title='A fault of a PC could not be kept', message=type(error).__name__)
        return None


# ---------- the Desk's report ----------

def _too_many(user):
    key = frappe.cache.make_key(f'admin-alerts:problem-reports:{user}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, 3600)
    return count > REPORTS_PER_HOUR


@frappe.whitelist(methods=['POST'])
def report(kind=None, code=None):
    """The Desk of a signed-in person reports a fault of a fixed kind. Nothing it sends is kept but a code of our own list."""
    user = frappe.session.user
    if not user or user == 'Guest':
        return _no('not_signed_in')
    if not isinstance(kind, str) or kind not in KINDS:
        return _no('bad_request')
    try:
        if _too_many(user):
            return _no('too_many')
    except Exception as error:  # noqa: BLE001 - without the count nothing is written
        frappe.log_error(title='A problem could not be numbered', message=type(error).__name__)
        return _no('not_available')
    application, what, codes = KINDS[kind]
    code = code if isinstance(code, str) and code in codes else 'other'
    # The administrators' words for this one are the owner's to give; until then the bare facts.
    number = raise_problem(application, what, code, user, f'{full_name(user)}: {what}, {code}')
    return {'ok': True, 'problem': number} if number else _no('not_available')


# ---------- the administrators ----------

def _administrator(user):
    return bool(user) and user != 'Guest' and api.is_admin(user) and (user == 'Administrator' or bool(
        frappe.db.get_value('User', user, 'enabled')))


def _locked(problem):
    """The problem's row, locked until the call ends: of two administrators at the same moment one is first."""
    if not isinstance(problem, str) or not problem:
        return None
    return frappe.db.get_value(api.DOCTYPE, {'problem': problem}, FIELDS, as_dict=True, for_update=True)


def _open_row(problem):
    if not api.enabled() or not _administrator(frappe.session.user):
        return None, _no('not_allowed')
    row = _locked(problem)
    if not row:
        return None, _no('not_known')
    return (row, None) if row['status'] == 'Open' else (None, _no('solved'))


def _change(row, values):
    frappe.db.set_value(api.DOCTYPE, row['name'], values, update_modified=False)


def _free(row):
    """Back to everyone; the time until the reminder starts anew."""
    _change(row, {'taken_by': None, 'taken_at': None, 'waiting_since': _now(), 'reminded_at': None, '_seen': None})


@frappe.whitelist(methods=['POST'])
def take(problem=None):
    """"Take it": the first administrator has it."""
    row, no = _open_row(problem)
    if no:
        return no
    user = frappe.session.user
    if row['taken_by'] and row['taken_by'] != user:
        return _no('taken_by_other', text=line(row, user))
    if not row['taken_by']:
        _change(row, {'taken_by': user, 'taken_at': _now()})
    return {'ok': True}


def _mine(problem):
    row, no = _open_row(problem)
    if no or row['taken_by'] == frappe.session.user:
        return row, no
    return None, _no('not_yours')


@frappe.whitelist(methods=['POST'])
def give_back(problem=None):
    row, no = _mine(problem)
    if no:
        return no
    _free(row)
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
def solve(problem=None, cause=None):
    """"Solved", with one line on the cause; the persons who met the fault are told."""
    row, no = _mine(problem)
    if no:
        return no
    cause = ' '.join(api.CONTROL_KEEP_LINES.sub('', cause).split()) if isinstance(cause, str) else ''
    if not cause or len(cause) > CAUSE:
        return _no('cause_missing' if not cause else 'cause_too_long')
    _change(row, {'status': 'Resolved', 'resolved_at': _now(), 'cause': cause})
    for person in json.loads(row['people'] or '[]'):
        if person == frappe.session.user or not frappe.db.get_value('User', person, 'enabled'):
            continue
        frappe.get_doc({'doctype': 'Notification Log', 'subject': f"Problem {row['problem']} is solved.", 'for_user': person,
                        'type': 'Alert'}).insert(ignore_permissions=True)
    return {'ok': True}


def line(row, user):
    """What this administrator reads about an open problem."""
    if row['taken_by'] and row['taken_by'] != user:
        return f"{full_name(row['taken_by'])} is working on problem {row['problem']}."
    if not row['taken_by'] and row['reminded_at']:
        return f"Nobody has taken problem {row['problem']} yet."
    return row['title']


def shown(row, user):
    """The same with who has it: `open` ("Take it"), `mine` ("Solved") or `other`."""
    state = 'open' if not row['taken_by'] else 'mine' if row['taken_by'] == user else 'other'
    return {'number': row['problem'], 'state': state, 'text': line(row, user)}


def _remind_minutes():
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        return int(app_settings.value('problem_remind_minutes'))
    except Exception:  # noqa: BLE001 - the reminder does not depend on the settings page
        return REMIND_MINUTES


def remind():
    """Every 5 minutes: a problem nobody took is told again, once; one whose taker is no administrator any more goes back to all."""
    if not api.enabled():
        return
    before = _now() - datetime.timedelta(minutes=_remind_minutes())
    for problem in frappe.get_all(api.DOCTYPE, filters={'problem': ['is', 'set'], 'status': 'Open'}, pluck='problem'):
        row = _locked(problem)
        if row and row['status'] == 'Open':
            if row['taken_by']:
                if not _administrator(row['taken_by']):
                    _free(row)
            elif not row['reminded_at'] and row['waiting_since'] and frappe.utils.get_datetime(row['waiting_since']) <= before:
                _change(row, {'reminded_at': _now(), 'last_seen': _now(), '_seen': None})   # first and unread again
        frappe.db.commit()    # one by one, so no administrator waits for the whole list
