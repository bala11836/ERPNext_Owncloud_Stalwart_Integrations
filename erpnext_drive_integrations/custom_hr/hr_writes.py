"""HR's everyday work for other people from the key phone (P2xx; the developer's R29, 14 December 2026).

HR (HR Manager, HR User: `hr` of the start answer) asks for leave for an employee and withdraws or cancels it, marks
or corrects an office employee's day, and changes an employee's emergency contact and addresses. Every call runs as
the signed-in HR person (no `ignore_permissions` on the business document), so Frappe HR's own permissions and rules
decide again, exactly as on the Desk. What these calls add:

- **HR only, never one's own record** (`not_allowed`, `own_record`): one's own leave is the person's own path (P237);
- **a signed decision** (`presence.guard('approve')`, P217): the key phone, one fingerprint, `X-Signed-Decision`;
- **a reason** of 5 to 1,000 characters, written with the act in the Activity Log;
- **once per request ID** (`request_log.once`, in custom_hr/api.py);
- **never over newer data**: a change of an existing document sends the `modified` it showed (`changed`);
- **the field rules stay** (owner, 1 December 2026): a field worker's attendance comes only from the site's marking
  and its approvals (`guards.validate_attendance`; a rejected day only through the exception's `record_day`, behind
  the owner's switch). These calls refuse a field worker first, in words (`field_managed`), and the guard still
  decides at the save;
- **payroll done, fail closed** (money): a day a submitted Salary Slip covers is never marked, corrected, asked for or
  cancelled here (`payroll_done`) until the owner says otherwise;
- **what was saved is what was asked**: a day Frappe HR saved with another status is refused (`status_changed`);
- **safe fields only** on the Employee: CONTACT_FIELDS. Never bank, pay, salary, role, user, status or the mobile
  number (`cell_number` and the personal mail match a phone sign-up to its employee; OWNER-AGENT).

The rules that need no Frappe (`leave_fields`, `day`, `status_of`, `reason_of`, `contact_changes`, `leave_step`) are
tested on their own (tests/test_custom_hr_hr_writes.py).
"""
from datetime import date

import frappe

LEAVE = 'Leave Application'
ATTENDANCE = 'Attendance'
EMPLOYEE = 'Employee'
OPEN, CANCELLED = 'Open', 'Cancelled'
REASON_MIN, REASON_MAX = 5, 1000
DESCRIPTION_MAX = 2000
# OWNER-AGENT: the statuses HR may mark for an office employee. On Leave comes only from an approved leave.
STATUSES = ('Present', 'Absent', 'Half Day', 'Work From Home')
# The Employee fields HR may change from the phone, with their longest value.
CONTACT_FIELDS = {'person_to_be_contacted': 140, 'emergency_phone_number': 140, 'relation': 140,
                  'current_address': 1000, 'permanent_address': 1000}
ACTIVITY = 'hr-phone'


class Invalid(ValueError):
    def __init__(self, message, code='hr_invalid'):
        super().__init__(message)
        self.code = code


# ---------- the rules (no Frappe) ----------

def _date(value, name):
    if value in (None, ''):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise Invalid(f'The date {name} cannot be read. Update the app.')


def _yes(value):
    return value in (1, True) or str(value).strip().lower() in ('1', 'true', 'yes')


def reason_of(value):
    """HR's reason for the act, trimmed: 5 to 1,000 characters (`reason_needed`, `reason_too_long`)."""
    text = str(value or '').strip() if isinstance(value, (str, type(None))) else None
    if text is None:
        raise Invalid('The reason cannot be read. Update the app.')
    if len(text) < REASON_MIN:
        raise Invalid('Say why, in at least 5 characters.', 'reason_needed')
    if len(text) > REASON_MAX:
        raise Invalid('Keep the reason under 1,000 characters.', 'reason_too_long')
    return text


def leave_fields(payload):
    """The Leave Application fields HR may set for an employee, checked: kind, first and last day, a half day (its day
    within the leave), the leave's own description, an optional leave approver. Frappe HR checks the rest."""
    if not isinstance(payload, dict):
        raise Invalid('The request cannot be read. Update the app.')
    out = {}
    for name in ('leave_type', 'leave_approver', 'description'):
        value = payload.get(name)
        if value in (None, ''):
            continue
        if not isinstance(value, str):
            raise Invalid(f'The field {name} cannot be read. Update the app.')
        out[name] = value.strip()
    if not out.get('leave_type'):
        raise Invalid('Choose the kind of leave.', 'leave_type_needed')
    if len(out.get('description') or '') > DESCRIPTION_MAX:
        raise Invalid(f'The leave\'s reason is longer than {DESCRIPTION_MAX} characters.')
    start, end = _date(payload.get('from_date'), 'from_date'), _date(payload.get('to_date'), 'to_date')
    if not start or not end:
        raise Invalid('Choose the first and the last day.', 'leave_dates_needed')
    if end < start:
        raise Invalid('The last day is before the first day.', 'leave_dates_invalid')
    out.update(from_date=start, to_date=end, half_day=1 if _yes(payload.get('half_day')) else 0)
    if out['half_day']:
        half = _date(payload.get('half_day_date'), 'half_day_date') or (start if start == end else None)
        if not half or not start <= half <= end:
            raise Invalid('Choose the half day within the leave.', 'leave_dates_invalid')
        out['half_day_date'] = half
    return out


def day(value, today):
    """The attendance day as YYYY-MM-DD, never after [today] (`day_invalid`)."""
    found = _date(value, 'attendance_date')
    if not found:
        raise Invalid('Choose the day.', 'day_invalid')
    if found > today:
        raise Invalid('A day in the future cannot be marked.', 'day_invalid')
    return found


def status_of(value):
    if value not in STATUSES:
        raise Invalid('Choose Present, Absent, Half Day or Work From Home.', 'status_unknown')
    return value


def contact_changes(values, current):
    """The contact fields that change: only CONTACT_FIELDS, as text, trimmed, within their length; a field sent empty
    is cleared. Refused: another field (`field_not_allowed`), a value that is no text. Empty: nothing to change."""
    if not isinstance(values, dict) or not values:
        raise Invalid('Nothing to change was sent. Update the app.')
    out = {}
    for name, value in values.items():
        if name not in CONTACT_FIELDS:
            raise Invalid('Only the emergency contact and the addresses can be changed here.', 'field_not_allowed')
        if value is None:
            value = ''
        if not isinstance(value, str):
            raise Invalid(f'The field {name} cannot be read. Update the app.')
        value = value.strip()
        if len(value) > CONTACT_FIELDS[name]:
            raise Invalid(f'The field {name} is longer than {CONTACT_FIELDS[name]} characters.', 'too_long')
        if value != (current.get(name) or '').strip():
            out[name] = value
    return out


def leave_step(docstatus, status):
    """What cancelling a leave does: 'already' (cancelled already: answered as done, so a lost answer's resend is no
    error), 'withdraw' (an Open draft: Frappe HR's discard), 'cancel' (submitted: Frappe's Cancel). A draft that is no
    longer Open (decided, not submitted) is refused `leave_decided`."""
    if docstatus == 2 or (docstatus == 0 and status == CANCELLED):
        return 'already'
    if docstatus == 1:
        return 'cancel'
    if status == OPEN:
        return 'withdraw'
    raise Invalid('This leave request was decided but not submitted. Ask its leave approver.', 'leave_decided')


# ---------- on a site ----------

def stop(error, exc=None):
    from erpnext_drive_integrations.custom_hr import service
    service.stop(str(error), error.code, exc or frappe.ValidationError)


def checked(fn, *args):
    try:
        return fn(*args)
    except Invalid as error:
        stop(error)


def require_hr():
    """The signed-in HR person, or `not_allowed`."""
    from erpnext_drive_integrations.custom_hr.access import is_hr, require_user
    user = require_user()
    if not is_hr(user):
        stop(Invalid('Only HR does this.', 'not_allowed'), frappe.PermissionError)
    return user


def other_employee(employee, user):
    """(name, company) of the active employee HR acts for; never HR's own record (`own_record`)."""
    row = isinstance(employee, str) and employee and frappe.db.get_value(
        EMPLOYEE, employee, ['name', 'company', 'status', 'user_id'], as_dict=True)
    if not row or row.get('status') != 'Active':
        stop(Invalid('This employee is not found or not active.', 'not_found'), frappe.DoesNotExistError)
    not_own(row.get('name'), user)
    return row.get('name'), row.get('company')


def field_managed(employee):
    """A field worker: attendance only from the site's marking (guards.validate_attendance's own test)."""
    return bool(frappe.db.exists('Field Worker Assignment', {'employee': employee})
                or frappe.db.get_value(EMPLOYEE, employee, 'custom_field_attendance_required'))


FIELD_MANAGED = Invalid('This worker\'s attendance comes from the site\'s marking. Use Attendance exceptions.',
                        'field_managed')


def unchanged(sent, current):
    from erpnext_drive_integrations.custom_hr import presence
    if not presence.same_value(sent, current, moment=True):
        stop(Invalid('This changed meanwhile. Read it again.', 'changed'), frappe.TimestampMismatchError)


def saved(write):
    """One save by Frappe as HR; its refusals with a code: `changed`, `not_allowed` (no permission), `refused` (a rule
    of Frappe HR's, its sentence kept). Anything else (a lock, read-only mode) passes unchanged: the phone tries again."""
    try:
        return write()
    except (frappe.TimestampMismatchError, frappe.PermissionError, frappe.ValidationError) as error:
        if (frappe.local.response.get('code') or getattr(error, 'http_status_code', 417) not in (403, 417)
                or isinstance(error, frappe.DocumentLockedError)):
            raise
        frappe.clear_messages()
        if isinstance(error, frappe.TimestampMismatchError):
            stop(Invalid('This changed meanwhile. Read it again.', 'changed'), frappe.TimestampMismatchError)
        if isinstance(error, frappe.PermissionError):
            stop(Invalid(str(error) or 'You are not allowed to do this.', 'not_allowed'), frappe.PermissionError)
        stop(Invalid(str(error) or 'Frappe HR did not accept this.', 'refused'))


def log(user, doctype, name, what, reason):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{ACTIVITY}: {what} {name}'[:140],
                    'content': f'{what} {doctype} {name} by {user}: {reason}'[:2000], 'operation': '',
                    'status': 'Success', 'user': user, 'reference_doctype': doctype,
                    'reference_name': name}).insert(ignore_permissions=True)


def own(employee, user):
    """HR's own record under any account (`work_from_home.same_human`: the linked user, or a record matched by mail or
    mobile), so an unlinked or second record of HR's own is refused too."""
    # OWNER-AGENT: should a mobile match alone count as one's own record?
    from erpnext_drive_integrations.custom_hr import work_from_home
    return bool(user and employee and work_from_home.same_human(user, employee))


def not_own(employee, user):
    if own(employee, user):
        stop(Invalid('This is your own record, or the record shares your mobile or mail. Another HR person can do this.',
                     'own_record'), frappe.PermissionError)


PAYROLL_DONE = Invalid('Payroll for these days is done (a submitted salary slip covers them), so they are not changed '
                       'here. Ask the owner.', 'payroll_done')


def payroll_done(employee, first, last=None):
    """A submitted Salary Slip of the employee covers a day from [first] to [last] (money: fail closed)."""
    # OWNER-AGENT: may HR change days after payroll (and how is the pay put right)? Until the owner answers: refused.
    # OWNER-AGENT: should a draft Salary Slip also block? Today only a submitted one does.
    return bool(frappe.db.exists('Salary Slip', {'employee': employee, 'docstatus': 1,
                                                 'start_date': ['<=', str(last or first)], 'end_date': ['>=', str(first)]}))


def not_paid(employee, first, last=None):
    if payroll_done(employee, first, last):
        stop(PAYROLL_DONE)


def kept_status(doc, asked):
    """The status Frappe HR saved; refused (`status_changed`, the whole request rolls back) when it is not the one HR
    asked for (HRMS may turn a day into On Leave or Half Day)."""
    doc.reload()
    if doc.get('status') != asked:
        stop(Invalid(f'The company system saved this day as {doc.get("status")}, not {asked}, so nothing was changed. '
                     'Read the person again.', 'status_changed'))
    return doc.get('status')


def parsed(value):
    try:
        return frappe.parse_json(value) if isinstance(value, str) else value
    except ValueError:
        stop(Invalid('The request cannot be read. Update the app.'))


# Each write is a signed decision (P217): the key phone, the fingerprint, guarded first (tests/test_presence_gates.py).
# A late resend (past `decision_signature_seconds`, within `decision_resend_hours`) of a change is judged against the
# document's `modified` the phone sent (`presence.decides` without a field: `stale_check` compares `modified`). A
# create overwrites no document: it is named `protective` so its late resend passes; `request_log.once` answers a
# repeat with the first answer, and Frappe HR's own rules (overlap, a day recorded already) decide again at the insert.
# OWNER-AGENT: confirm a create may be resent late on this rule.

def leave_apply(employee, payload, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee, protective=True)
    presence.guard('approve')
    user = require_hr()
    employee, company = other_employee(employee, user)
    values = checked(leave_fields, parsed(payload))
    why = checked(reason_of, reason)
    not_paid(employee, values['from_date'], values['to_date'])
    from erpnext_drive_integrations.custom_hr import work_from_home
    on_record = work_from_home.approvers_on_record(employee)
    sent = values.get('leave_approver')
    if sent and sent not in on_record:
        stop(Invalid('This leave approver is not the employee\'s on record. Leave it out to use theirs.',
                     'leave_approver_invalid'))
    if not sent:
        theirs = frappe.db.get_value(EMPLOYEE, employee, 'leave_approver')
        values.pop('leave_approver', None)
        if theirs in on_record:
            values['leave_approver'] = theirs
    doc = frappe.get_doc(dict(values, doctype=LEAVE, employee=employee, company=company, status=OPEN))
    saved(doc.insert)  # as HR: Frappe HR's permissions and rules (balance, overlap, blocked days) decide
    log(user, LEAVE, doc.name, 'leave asked for', why)
    return {'name': doc.name, 'status': doc.get('status'), 'docstatus': doc.get('docstatus'),
            'modified': str(doc.get('modified')), 'total_leave_days': doc.get('total_leave_days')}


def leave_cancel(name, modified, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(LEAVE, name)
    presence.guard('approve')
    user = require_hr()
    if not (isinstance(name, str) and name and frappe.db.exists(LEAVE, name)):
        stop(Invalid('This leave request is not found.', 'not_found'), frappe.DoesNotExistError)
    doc = frappe.get_doc(LEAVE, name, for_update=True)
    doc.check_permission('read')
    not_own(doc.get('employee'), user)
    why = checked(reason_of, reason)
    step = checked(leave_step, doc.get('docstatus'), doc.get('status'))
    if step != 'already':
        unchanged(modified, doc.get('modified'))
        not_paid(doc.get('employee'), doc.get('from_date'), doc.get('to_date'))
        saved(doc.discard if step == 'withdraw' else doc.cancel)
        doc.reload()
        log(user, LEAVE, doc.name, 'leave withdrawn' if step == 'withdraw' else 'leave cancelled', why)
    return {'name': doc.name, 'status': doc.get('status'), 'docstatus': doc.get('docstatus'),
            'modified': str(doc.get('modified')), 'already': step == 'already'}


def attendance_mark(employee, attendance_date, status, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee, protective=True)
    presence.guard('approve')
    user = require_hr()
    employee, company = other_employee(employee, user)
    when = checked(day, attendance_date, frappe.utils.nowdate())
    status = checked(status_of, status)
    why = checked(reason_of, reason)
    if field_managed(employee):
        stop(FIELD_MANAGED, frappe.PermissionError)
    not_paid(employee, when)
    from erpnext_drive_integrations.custom_hr import service
    service.lock_employee(employee)  # two HR people at once wait here
    existing = frappe.db.get_value(ATTENDANCE, {'employee': employee, 'attendance_date': when, 'docstatus': ['<', 2]},
                                   'name', for_update=True)
    if existing:
        frappe.local.response['attendance_record'] = existing
        stop(Invalid(f'This day already has an attendance record ({existing}). Correct that one.', 'attendance_exists'))
    doc = frappe.get_doc({'doctype': ATTENDANCE, 'employee': employee, 'attendance_date': when, 'status': status,
                          'company': company})
    saved(doc.insert)  # as HR: Frappe HR's permissions and guards.validate_attendance decide
    saved(doc.submit)
    kept = kept_status(doc, status)
    log(user, ATTENDANCE, doc.name, f'day marked {kept}', why)
    return {'name': doc.name, 'status': kept, 'attendance_date': when, 'docstatus': doc.get('docstatus')}


def attendance_correct(name, status, modified, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(ATTENDANCE, name)
    presence.guard('approve')
    user = require_hr()
    if not (isinstance(name, str) and name and frappe.db.exists(ATTENDANCE, name)):
        stop(Invalid('This attendance day is not found.', 'not_found'), frappe.DoesNotExistError)
    old = frappe.get_doc(ATTENDANCE, name, for_update=True)
    old.check_permission('read')
    not_own(old.employee, user)
    status = checked(status_of, status)
    why = checked(reason_of, reason)
    if old.docstatus != 1:
        stop(Invalid('Only a submitted day can be corrected here.', 'not_submitted'))
    if old.get('custom_field_entry') or field_managed(old.employee):
        stop(FIELD_MANAGED, frappe.PermissionError)
    unchanged(modified, old.get('modified'))
    not_paid(old.employee, old.get('attendance_date'))
    if old.status == status:
        stop(Invalid('This day already has this status.', 'nothing_to_do'))
    saved(old.cancel)  # Frappe's own correction: cancel, then the amended copy
    new = frappe.copy_doc(old)
    new.amended_from, new.status = old.name, status
    saved(new.insert)
    saved(new.submit)
    kept = kept_status(new, status)
    log(user, ATTENDANCE, new.name, f'day corrected {old.status} to {kept}', why)
    return {'name': new.name, 'amended_from': old.name, 'status': kept, 'docstatus': new.get('docstatus')}


def contact(employee):
    """The safe fields of an employee's record, read as HR (Frappe's read permission decides)."""
    user = require_hr()
    if not (isinstance(employee, str) and employee and frappe.db.exists(EMPLOYEE, employee)):
        stop(Invalid('This employee is not found.', 'not_found'), frappe.DoesNotExistError)
    doc = frappe.get_doc(EMPLOYEE, employee)
    doc.check_permission('read')
    return dict({f: doc.get(f) or '' for f in CONTACT_FIELDS}, employee=doc.name,
                employee_name=doc.get('employee_name'), modified=str(doc.get('modified')),
                own=own(doc.name, user))


def contact_save(employee, modified, values, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee)
    presence.guard('approve')
    user = require_hr()
    employee, _company = other_employee(employee, user)
    why = checked(reason_of, reason)
    doc = frappe.get_doc(EMPLOYEE, employee, for_update=True)
    unchanged(modified, doc.get('modified'))
    changes = checked(contact_changes, parsed(values),
                      {f: doc.get(f) for f in CONTACT_FIELDS})
    if not changes:
        stop(Invalid('Nothing changed.', 'nothing_to_do'))
    doc.update(changes)
    saved(doc.save)  # as HR: Frappe's write permission decides
    log(user, EMPLOYEE, doc.name, 'contact changed: ' + ', '.join(sorted(changes)), why)
    return {'employee': doc.name, 'modified': str(doc.get('modified')), 'changed': sorted(changes)}
