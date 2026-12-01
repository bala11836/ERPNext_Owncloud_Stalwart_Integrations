"""Attendance exceptions on a site (P156; owner, 1 December 2026). The rules are in exception_rules.py.

Two kinds open an exception:

- **Rejection:** `open_for` is called by `service.review_entry` when the project manager rejects an entry, in the
  same transaction; one exception per entry (a repeated Reject answers the one already there). A rejected face
  capture (`face_queue.reject`; owner, 1 December 2026) opens one the same way (`open_for_capture`): a capture is no
  entry, so the exception names the capture (`face_capture`) and the worker the server suggested, if any.
- **Supervisor review:** `open_supervisor_review` is called when a supervisor marked many workers by hand in a
  rolling seven days; at most one per supervisor in seven days. It has no entry.

HR and the admin are told in their bell (Notification Log), the exception waits in their Inbox (the notification
service, P108, when it is on) and the admin's alert inbox carries it (P72). The texts name no person. `remind`
(daily) reminds them of an exception still open after the days the admin set. `listing`, `read` and `review` are
the phone app's calls (custom_hr/api.py); the Desk form keeps the same rules through the doctype's controller
(`desk_review`). A rejection's review may link the HR Attendance that HR recorded itself (`attendance_record`, with
a `correction_reason`); nothing here creates attendance.
"""
import re

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.custom_hr import domain, exception_rules as rules, service
from erpnext_drive_integrations.custom_hr.access import require_user

DOCTYPE = rules.DOCTYPE
LINK = '/app/field-attendance-exception/'
# How the exception waits in the Inbox: a decision of the kind "something to check" (`verify`), about attendance.
INBOX_REASON = 'verify'
FIELDS = ['name', 'kind', 'entry', 'face_capture', 'site', 'project', 'employee', 'employee_name', 'attendance_date', 'captured_by',
          'rejected_by', 'rejected_at', 'rejection_remarks', 'supervisor', 'window_from', 'window_to', 'hand_marks',
          'team_marks', 'hand_mark_percent', 'opened_at', 'state', 'cause', 'action_taken', 'attendance_record',
          'correction_reason', 'reviewed_by', 'reviewed_at', 'revision']
# What HR sees of the rejected entry itself, to find the cause (`read`).
ENTRY_FIELDS = ['state', 'attendance_status', 'shift', 'entry_type', 'work_mode', 'asset', 'captured_at',
                'check_in_time', 'remarks', 'review_remarks', 'latitude', 'longitude', 'accuracy_m',
                'location_missing', 'captured_offline', 'face_chosen_by', 'face_score',
                'face_registration_unconfirmed', 'verified_by', 'verification_method', 'verification_flagged',
                'verification_remarks', 'photo']
# What HR sees of a rejected face capture (`read`).
CAPTURE_FIELDS = ['state', 'shift', 'captured_at', 'captured_offline', 'decision', 'note', 'suggested_employee',
                  'remarks', 'source', 'phone_how', 'server_score', 'reason', 'photo']


# ---------- settings and people ----------

def _stored():
    try:
        return frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False) or {}
    except Exception:  # before the migrate that creates the settings: the defaults
        return {}


def settings():
    """The two settings in force. A stored value that is somehow out of range (written around the form) gives way
    to the default rather than leaving exceptions without reviewers."""
    try:
        return rules.settings(_stored())
    except domain.RuleError:
        return rules.settings({})


def is_reviewer(user):
    return bool(user and user != 'Guest' and set(settings()['review_roles']) & set(frappe.get_roles(user)))


def reviewers():
    """Enabled people holding a review role (not Administrator or Guest)."""
    roles = list(settings()['review_roles'])
    users = frappe.get_all('Has Role', filters={'role': ['in', roles], 'parenttype': 'User'}, pluck='parent',
                           distinct=True)
    return sorted(u for u in set(users) if u not in ('Administrator', 'Guest')
                  and frappe.db.get_value('User', u, 'enabled'))


def concerned(doc):
    """The people an exception is about, who never review it: the project manager who rejected, the person who
    marked it, the worker (their user) and the supervisor under review."""
    employee_user = frappe.db.get_value('Employee', doc.get('employee'), 'user_id') if doc.get('employee') else None
    return (doc.get('rejected_by'), doc.get('captured_by'), employee_user, doc.get('supervisor'))


def may_review(doc, user):
    return rules.may_review(user, frappe.get_roles(user), settings()['review_roles'], *concerned(doc))


def may_see_entry(entry, user):
    """A reviewer may open the rejected entry of an exception (`entry`, `entry_photo`) to find the cause."""
    return is_reviewer(user) and bool(frappe.db.exists(DOCTYPE, {'entry': entry}))


def allows_hr_attendance(employee, attendance_date, user):
    """Whether this person may record HR attendance by hand for a field worker on this day (guards.validate_attendance):
    a reviewer, while a rejection exception for that employee and date is open (Open or Under review), and not the
    project manager who rejected it, the person who marked it or the worker. The exception then links to it."""
    if not is_reviewer(user):
        return False
    name = frappe.db.get_value(DOCTYPE, {'kind': rules.REJECTION, 'employee': employee,
                                         'attendance_date': attendance_date,
                                         'state': ['in', list(rules.NOT_CLOSED)]}, 'name')
    return bool(name) and may_review(frappe.get_doc(DOCTYPE, name), user)


def people_to_tell(doc):
    """The reviewers, without the people the exception is about."""
    about = {doc.get('rejected_by'), doc.get('captured_by'), doc.get('supervisor')}
    return [p for p in reviewers() if p not in about]


def _feature(name):
    return (frappe.conf.get('cloud_features') or {}).get(name, True) is not False


# ---------- opening one, telling, closing ----------

def exception_of(entry):
    return frappe.db.get_value(DOCTYPE, {'entry': entry}, 'name')


def _insert(values):
    doc = frappe.get_doc(dict(doctype=DOCTYPE, state=rules.OPEN, revision=1, **values))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    tell_opened(doc)
    return doc.name


def open_for(entry, user):
    """The rejected entry's exception, opened now in the rejection's transaction, or the one it already has."""
    existing = exception_of(entry.name)
    if existing:
        return existing
    at = entry.get('reviewed_at') or now_datetime()
    return _insert(dict(
        kind=rules.REJECTION, entry=entry.name, site=entry.site, project=entry.get('project'),
        employee=entry.employee, employee_name=entry.get('employee_name'), attendance_date=entry.attendance_date,
        captured_by=entry.captured_by, rejected_by=user, rejected_at=at, opened_at=at,
        rejection_remarks=entry.get('review_remarks') or ''))


def open_for_capture(capture, user):
    """The rejected face capture's exception (owner, 1 December 2026), opened in the rejection's transaction, or the
    one it already has. `employee` is the worker the server suggested (none when it suggested nobody)."""
    existing = frappe.db.get_value(DOCTYPE, {'face_capture': capture.name}, 'name')
    if existing:
        return existing
    at = capture.get('resolved_at') or now_datetime()
    employee = capture.get('suggested_employee')
    return _insert(dict(
        kind=rules.REJECTION, face_capture=capture.name, site=capture.site,
        project=frappe.db.get_value('Field Site', capture.site, 'project'), employee=employee,
        employee_name=frappe.db.get_value('Employee', employee, 'employee_name') if employee else None,
        attendance_date=capture.attendance_date, captured_by=capture.captured_by, rejected_by=user, rejected_at=at,
        opened_at=at, rejection_remarks=capture.get('remarks') or ''))


def open_supervisor_review(supervisor, site, hand_marks, team_marks, percent, window_from, window_to):
    """A supervisor who marked many workers by hand in a rolling seven days (P155's review calls this): one
    exception for HR and the admin, at most one per supervisor in seven days. Returns its name (the one already
    opened in the last seven days, if any). Refuses values that cannot be right (RuleError,
    `supervisor_review_invalid`)."""
    values = rules.supervisor_review(supervisor, site, hand_marks, team_marks, percent,
                                     get_datetime(window_from) if window_from else None,
                                     get_datetime(window_to) if window_to else None)
    # Two reviews of the same supervisor at the same moment wait for each other here.
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE', (supervisor,))
    now = now_datetime()
    existing = frappe.db.get_value(DOCTYPE, {'kind': rules.SUPERVISOR_REVIEW, 'supervisor': supervisor,
                                             'opened_at': ['>=', now - rules.SUPERVISOR_WINDOW]}, 'name')
    if existing:
        return existing
    project = frappe.db.get_value('Field Site', site, 'project')
    return _insert(dict(values, kind=rules.SUPERVISOR_REVIEW, project=project, opened_at=now))


def _link(doc):
    return frappe._dict(doctype=DOCTYPE, name=doc.name)


def tell_opened(doc):
    people = people_to_tell(doc)
    for person in people:
        service.notify(person, rules.opened_title(doc.get('kind')), _link(doc))
    if _feature('notifications'):
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify(people, notice_rules.DECIDE, DOCTYPE, doc.name, reason=INBOX_REASON, site=doc.get('site'))
    alert(doc)


def _alert_key(name):
    return 'attendance-exception:' + re.sub(r'[^a-z0-9]', '', str(name).lower())[:50]


def _detail(doc, days=None):
    if doc.get('kind') == rules.SUPERVISOR_REVIEW:
        return rules.supervisor_detail(doc, doc.name, days)
    return rules.alert_detail(doc.get('attendance_date'), doc.name, days)


def alert(doc, resolved=False, days=None):
    """The admin's alert inbox (P72): one alert per exception, resolved when it is closed. Never fails the call."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({
                'key': _alert_key(doc.name), 'severity': 'warning', 'state': 'resolved' if resolved else 'open',
                'title': rules.alert_title(doc.get('kind')), 'detail': _detail(doc, days),
                'link': LINK + doc.name}))
    except Exception:  # the inbox is the admin's; the bell and the Inbox above already reached them
        frappe.log_error(title='Attendance exception alert not raised')


def closed(doc):
    """A closed exception waits for nobody: its Inbox items and its admin alert are closed."""
    if _feature('notifications'):
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(DOCTYPE, doc.name)
    alert(doc, resolved=True)


def _opened(doc):
    at = doc.get('opened_at') or doc.get('rejected_at')
    return get_datetime(at) if at else None


def remind():
    """Daily: an exception still open the set number of days after it was opened (or after its last reminder) is
    reminded of, in the bell of HR and the admin and in the admin's alert. Returns how many were reminded."""
    days, now, reminded = settings()['reminder_days'], now_datetime(), 0
    rows = frappe.get_all(DOCTYPE, filters={'state': ['in', list(rules.NOT_CLOSED)]},
                          fields=['name', 'kind', 'opened_at', 'rejected_at', 'last_reminder_at', 'rejected_by',
                                  'captured_by', 'supervisor', 'attendance_date', 'hand_marks', 'team_marks',
                                  'hand_mark_percent', 'window_from', 'window_to'])
    for row in rows:
        opened = _opened(row)
        last = get_datetime(row.last_reminder_at) if row.get('last_reminder_at') else None
        if not rules.reminder_due(now, opened, last, days):
            continue
        waited = rules.days_open(now, opened)
        for person in people_to_tell(row):
            service.notify(person, rules.reminder_title(waited), _link(row))
        alert(row, days=waited)
        frappe.db.set_value(DOCTYPE, row.name, 'last_reminder_at', now, update_modified=False)
        reminded += 1
    return reminded


# ---------- the phone app's calls ----------

def require_reviewer():
    user = require_user()
    if not is_reviewer(user):
        service.stop('Only HR and the admin review attendance exceptions.', 'not_allowed', frappe.PermissionError)
    return user


def _get(name):
    if not name or not frappe.db.exists(DOCTYPE, name):
        service.stop('This attendance exception was not found.', 'not_found', frappe.DoesNotExistError)
    return frappe.get_doc(DOCTYPE, name)


def _row(doc, user, now):
    out = {f: doc.get(f) for f in FIELDS}
    out['kind'] = out['kind'] or rules.REJECTION
    out['can_review'] = doc.get('state') != rules.CLOSED and may_review(doc, user)
    out['days_open'] = rules.days_open(now, _opened(doc))
    return out


def listing(site=None, state=None, kind=None):
    """The exceptions for the signed-in reviewer: by default those not closed (Open and Under review), oldest
    first, at most 200; `state` picks one state, `site` one site, `kind` one kind."""
    user = require_reviewer()
    if state not in (None, '') and state not in rules.STATES:
        service.stop('Choose Open, Under review or Closed.', 'state_unknown')
    if kind not in (None, '') and kind not in rules.KINDS:
        service.stop('Choose Rejection or Supervisor review.', 'kind_unknown')
    filters = {'state': state} if state else {'state': ['in', list(rules.NOT_CLOSED)]}
    if site:
        filters['site'] = site
    if kind:
        filters['kind'] = kind
    now = now_datetime()
    rows = frappe.get_all(DOCTYPE, filters=filters, fields=FIELDS, order_by='opened_at asc', limit=200)
    return [_row(row, user, now) for row in rows]


def read(name):
    """One exception, what HR may do with it, and for a rejection the rejected entry as it is now (without the
    photograph itself: `entry_photo` serves it to a reviewer)."""
    user = require_reviewer()
    doc = _get(name)
    out = _row(doc, user, now_datetime())
    details = None
    if doc.get('entry'):
        entry = frappe.db.get_value('Field Attendance Entry', doc.entry, ENTRY_FIELDS, as_dict=True) or {}
        details = {f: entry.get(f) for f in ENTRY_FIELDS if f != 'photo'}
        details['has_photo'] = bool(entry.get('photo'))
    out['entry_details'] = details
    capture = None
    if doc.get('face_capture'):
        row = frappe.db.get_value('Field Face Capture', doc.face_capture, CAPTURE_FIELDS, as_dict=True) or {}
        capture = {f: row.get(f) for f in CAPTURE_FIELDS if f != 'photo'}
        capture['has_photo'] = bool(row.get('photo'))
    out['capture_details'] = capture
    out['causes'] = list(rules.CAUSES)
    return out


def _attendance(record):
    record = str(record or '').strip()
    if not record:
        return None
    return frappe.db.get_value('Attendance', record, ['employee', 'attendance_date', 'docstatus'], as_dict=True)


def checked_correction(doc, attendance_record, correction_reason):
    """The attendance link of a review, checked (rules.correction)."""
    return rules.correction(doc.get('kind') or rules.REJECTION, attendance_record, correction_reason,
                            _attendance(attendance_record), doc.get('employee'), doc.get('attendance_date'))


def review(name, cause=None, action_taken=None, state=None, revision=None, attendance_record=None,
           correction_reason=None):
    """Record the review: the cause, the action taken, Under review or Closed, and for a rejection the HR
    Attendance that HR recorded with its reason. `None` keeps what is there. Decided on the revision the person
    opened, when they send it."""
    user = require_reviewer()
    _get(name)
    doc = service.lock_doc(DOCTYPE, name)
    if not may_review(doc, user):
        service.stop('You cannot review this exception: it is about your own decision, marking or attendance.',
                     'not_allowed', frappe.PermissionError)
    if revision not in (None, '') and str(revision).strip() != str(doc.revision):
        service.stop('This exception changed after you opened it. Refresh before saving.', 'changed',
                     frappe.TimestampMismatchError)
    new_state, new_cause, action = service.fail_rule(
        rules.review_change, doc.state, state, doc.cause if cause is None else cause,
        doc.action_taken if action_taken is None else action_taken)
    record, reason = service.fail_rule(
        checked_correction, doc, doc.get('attendance_record') if attendance_record is None else attendance_record,
        doc.get('correction_reason') if correction_reason is None else correction_reason)
    doc.state, doc.cause, doc.action_taken = new_state, new_cause, action
    doc.attendance_record, doc.correction_reason = record, reason
    doc.reviewed_by, doc.reviewed_at = user, now_datetime()
    doc.revision = (doc.revision or 0) + 1
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    if new_state == rules.CLOSED:
        closed(doc)
    return {'name': doc.name, 'kind': doc.get('kind') or rules.REJECTION, 'state': doc.state, 'cause': doc.cause,
            'action_taken': doc.action_taken, 'attendance_record': doc.attendance_record,
            'correction_reason': doc.correction_reason, 'reviewed_by': doc.reviewed_by,
            'reviewed_at': str(doc.reviewed_at), 'revision': doc.revision}


# ---------- the Desk form and Frappe's permission hooks ----------

def desk_review(doc):
    """The doctype's validate() for a save that did not come from this module: only a reviewer, only the review,
    under the same rules as `review`."""
    before = doc.get_doc_before_save()
    if doc.is_new() or not before:
        frappe.throw('An attendance exception is opened only by a rejection or a supervisor review.',
                     frappe.PermissionError)
    user = frappe.session.user
    if not may_review(before, user):
        frappe.throw('You cannot review this exception.', frappe.PermissionError)
    try:
        rules.fixed_unchanged(before, doc)
        state = doc.state if doc.state != before.state else None
        doc.state, doc.cause, doc.action_taken = rules.review_change(before.state, state, doc.cause,
                                                                     doc.action_taken)
        doc.attendance_record, doc.correction_reason = checked_correction(before, doc.get('attendance_record'),
                                                                          doc.get('correction_reason'))
    except domain.RuleError as error:
        frappe.throw(str(error))
    doc.reviewed_by, doc.reviewed_at = user, now_datetime()
    doc.revision = (before.revision or 0) + 1


def has_permission(doc, ptype=None, user=None, permission_type=None, **kwargs):
    """Reviewers read every exception; they change one only when they may review it and it is not closed."""
    user = user or frappe.session.user
    ptype = ptype or permission_type
    if not is_reviewer(user):
        return False
    if ptype in (None, 'read', 'select', 'print', 'report', 'export'):
        return True
    return doc.get('state') != rules.CLOSED and may_review(doc, user)


def query(user=None):
    """The list: nothing for anyone without a review role."""
    return '' if is_reviewer(user or frappe.session.user) else '1=0'
