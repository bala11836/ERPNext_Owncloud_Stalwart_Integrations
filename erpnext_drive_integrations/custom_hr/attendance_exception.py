"""Attendance exceptions on a site (P156; owner, 1 December 2026). The rules are in exception_rules.py.

`open_for` is called by `service.review_entry` when the project manager rejects an entry, in the same transaction:
one exception per entry (a repeated Reject answers the one already there). HR and the admin are told in their bell
(Notification Log), the exception waits in their Inbox (the notification service, P108, when it is on) and the
admin's alert inbox carries it (P72). The texts name no person. `remind` (daily) reminds them of an exception still
open after the days the admin set. `listing`, `read` and `review` are the phone app's calls (custom_hr/api.py); the
Desk form keeps the same rules through the doctype's controller (`desk_review`).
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
FIELDS = ['name', 'entry', 'site', 'project', 'employee', 'employee_name', 'attendance_date', 'captured_by',
          'rejected_by', 'rejected_at', 'rejection_remarks', 'state', 'cause', 'action_taken', 'reviewed_by',
          'reviewed_at', 'revision']
# What HR sees of the rejected entry itself, to find the cause (`read`).
ENTRY_FIELDS = ['state', 'attendance_status', 'shift', 'entry_type', 'work_mode', 'asset', 'captured_at',
                'check_in_time', 'remarks', 'review_remarks', 'latitude', 'longitude', 'accuracy_m',
                'location_missing', 'captured_offline', 'face_chosen_by', 'face_score',
                'face_registration_unconfirmed', 'verified_by', 'verification_method', 'photo']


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


def may_review(doc, user):
    employee_user = frappe.db.get_value('Employee', doc.get('employee'), 'user_id') if doc.get('employee') else None
    return rules.may_review(user, frappe.get_roles(user), settings()['review_roles'], doc.get('rejected_by'),
                            doc.get('captured_by'), employee_user)


def may_see_entry(entry, user):
    """A reviewer may open the rejected entry of an exception (`entry`, `entry_photo`) to find the cause."""
    return is_reviewer(user) and bool(frappe.db.exists(DOCTYPE, {'entry': entry}))


def people_to_tell(doc):
    """The reviewers, without the project manager who rejected and the person who marked it."""
    return [p for p in reviewers() if p not in (doc.get('rejected_by'), doc.get('captured_by'))]


def _feature(name):
    return (frappe.conf.get('cloud_features') or {}).get(name, True) is not False


# ---------- opening one, telling, closing ----------

def exception_of(entry):
    return frappe.db.get_value(DOCTYPE, {'entry': entry}, 'name')


def open_for(entry, user):
    """The rejected entry's exception, opened now in the rejection's transaction, or the one it already has."""
    existing = exception_of(entry.name)
    if existing:
        return existing
    doc = frappe.get_doc(dict(
        doctype=DOCTYPE, entry=entry.name, site=entry.site, project=entry.get('project'), employee=entry.employee,
        employee_name=entry.get('employee_name'), attendance_date=entry.attendance_date,
        captured_by=entry.captured_by, rejected_by=user, rejected_at=entry.get('reviewed_at') or now_datetime(),
        rejection_remarks=entry.get('review_remarks') or '', state=rules.OPEN, revision=1))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    tell_opened(doc)
    return doc.name


def _link(doc):
    return frappe._dict(doctype=DOCTYPE, name=doc.name)


def tell_opened(doc):
    people = people_to_tell(doc)
    for person in people:
        service.notify(person, rules.OPENED_TITLE, _link(doc))
    if _feature('notifications'):
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify(people, notice_rules.DECIDE, DOCTYPE, doc.name, reason=INBOX_REASON, site=doc.get('site'))
    alert(doc)


def _alert_key(name):
    return 'attendance-exception:' + re.sub(r'[^a-z0-9]', '', str(name).lower())[:50]


def alert(doc, resolved=False, days=None):
    """The admin's alert inbox (P72): one alert per exception, resolved when it is closed. Never fails the call."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({
                'key': _alert_key(doc.name), 'severity': 'warning', 'state': 'resolved' if resolved else 'open',
                'title': rules.ALERT_TITLE, 'detail': rules.alert_detail(doc.get('attendance_date'), doc.name, days),
                'link': LINK + doc.name}))
    except Exception:  # the inbox is the admin's; the bell and the Inbox above already reached them
        frappe.log_error(title='Attendance exception alert not raised')


def closed(doc):
    """A closed exception waits for nobody: its Inbox items and its admin alert are closed."""
    if _feature('notifications'):
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(DOCTYPE, doc.name)
    alert(doc, resolved=True)


def remind():
    """Daily: an exception still open the set number of days after it was opened (or after its last reminder) is
    reminded of, in the bell of HR and the admin and in the admin's alert. Returns how many were reminded."""
    days, now, reminded = settings()['reminder_days'], now_datetime(), 0
    rows = frappe.get_all(DOCTYPE, filters={'state': ['in', list(rules.NOT_CLOSED)]},
                          fields=['name', 'rejected_at', 'last_reminder_at', 'rejected_by', 'captured_by',
                                  'attendance_date'])
    for row in rows:
        opened = get_datetime(row.rejected_at) if row.rejected_at else None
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
    out['can_review'] = doc.get('state') != rules.CLOSED and may_review(doc, user)
    opened = doc.get('rejected_at')
    out['days_open'] = rules.days_open(now, get_datetime(opened)) if opened else 0
    return out


def listing(site=None, state=None):
    """The exceptions for the signed-in reviewer: by default those not closed (Open and Under review), oldest
    first, at most 200; `state` picks one state, `site` one site."""
    user = require_reviewer()
    if state not in (None, '') and state not in rules.STATES:
        service.stop('Choose Open, Under review or Closed.', 'state_unknown')
    filters = {'state': state} if state else {'state': ['in', list(rules.NOT_CLOSED)]}
    if site:
        filters['site'] = site
    now = now_datetime()
    rows = frappe.get_all(DOCTYPE, filters=filters, fields=FIELDS, order_by='rejected_at asc', limit=200)
    return [_row(row, user, now) for row in rows]


def read(name):
    """One exception, what HR may do with it, and the rejected entry as it is now (without the photograph itself:
    `entry_photo` serves it to a reviewer)."""
    user = require_reviewer()
    doc = _get(name)
    out = _row(doc, user, now_datetime())
    entry = frappe.db.get_value('Field Attendance Entry', doc.entry, ENTRY_FIELDS, as_dict=True) or {}
    details = {f: entry.get(f) for f in ENTRY_FIELDS if f != 'photo'}
    details['has_photo'] = bool(entry.get('photo'))
    out['entry_details'] = details
    out['causes'] = list(rules.CAUSES)
    return out


def review(name, cause=None, action_taken=None, state=None, revision=None):
    """Record the review: the cause, the action taken, and Under review or Closed. `None` keeps what is there.
    Decided on the revision the person opened, when they send it."""
    user = require_reviewer()
    _get(name)
    doc = service.lock_doc(DOCTYPE, name)
    if not may_review(doc, user):
        service.stop('You cannot review this exception: you rejected or marked this attendance, or it is your own.',
                     'not_allowed', frappe.PermissionError)
    if revision not in (None, '') and str(revision).strip() != str(doc.revision):
        service.stop('This exception changed after you opened it. Refresh before saving.', 'changed',
                     frappe.TimestampMismatchError)
    new_state, new_cause, action = service.fail_rule(
        rules.review_change, doc.state, state, doc.cause if cause is None else cause,
        doc.action_taken if action_taken is None else action_taken)
    doc.state, doc.cause, doc.action_taken = new_state, new_cause, action
    doc.reviewed_by, doc.reviewed_at = user, now_datetime()
    doc.revision = (doc.revision or 0) + 1
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    if new_state == rules.CLOSED:
        closed(doc)
    return {'name': doc.name, 'state': doc.state, 'cause': doc.cause, 'action_taken': doc.action_taken,
            'reviewed_by': doc.reviewed_by, 'reviewed_at': str(doc.reviewed_at), 'revision': doc.revision}


# ---------- the Desk form and Frappe's permission hooks ----------

def desk_review(doc):
    """The doctype's validate() for a save that did not come from this module: only a reviewer, only the review,
    under the same rules as `review`."""
    before = doc.get_doc_before_save()
    if doc.is_new() or not before:
        frappe.throw('An attendance exception is opened only by a rejection.', frappe.PermissionError)
    user = frappe.session.user
    if not may_review(before, user):
        frappe.throw('You cannot review this exception.', frappe.PermissionError)
    try:
        rules.fixed_unchanged(before, doc)
        state = doc.state if doc.state != before.state else None
        doc.state, doc.cause, doc.action_taken = rules.review_change(before.state, state, doc.cause,
                                                                     doc.action_taken)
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
