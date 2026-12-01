"""The rules of attendance exceptions (P156; owner, 1 December 2026), without Frappe.

A rejected attendance is a lapse somewhere: the supervisor, the process or a technical fault. When the project
manager rejects an entry, the server opens one **Field Attendance Exception** for it, and HR and the admin find the
cause and record what was done, so it does not repeat. The project manager makes no exception themself.

This module holds what can be decided without a site: the two admin settings with their defaults and ranges (one
place; checked when **Field Attendance Exception Settings** is saved), who may review an exception, what a review
may change, when a reminder is due, and the alert texts, which carry no person's name.
"""
import math
from datetime import timedelta

from erpnext_drive_integrations.custom_hr.domain import RuleError

DOCTYPE = 'Field Attendance Exception'
SETTINGS_DOCTYPE = 'Field Attendance Exception Settings'

CAUSES = ('Supervisor', 'Process', 'Technical', 'Other')
OPEN, UNDER_REVIEW, CLOSED = 'Open', 'Under review', 'Closed'
STATES = (OPEN, UNDER_REVIEW, CLOSED)
NOT_CLOSED = (OPEN, UNDER_REVIEW)
ACTION_LIMIT = 2000

# What the rejection wrote on the exception; a review never changes it (in the Desk form or through the app).
FIXED = ('entry', 'site', 'project', 'employee', 'employee_name', 'attendance_date', 'captured_by', 'rejected_by',
         'rejected_at', 'rejection_remarks')

# ---------- the admin settings: defaults and ranges, in one place ----------
# Who may review: HR managers and the admin (System Manager), by role. An admin may name other roles, one to ten,
# but never the field team's own roles nor the roles everyone has: the people whose lapse an exception may be do
# not review it (a floor, whatever is set).
DEFAULT_REVIEW_ROLES = ('HR Manager', 'System Manager')
ROLES_MAX = 10
NEVER_REVIEW = ('Guest', 'All', 'Desk User', 'Field Supervisor', 'Field Attendance Approver',
                'Field Attendance Verifier')
# How many days an exception may stay open (Open or Under review) before HR and the admin are reminded, and again
# every so many days while it stays open. Three days: long enough to look into a lapse, short enough that it is not
# forgotten within the week.
REMINDER_DAYS_DEFAULT, REMINDER_DAYS_LOW, REMINDER_DAYS_HIGH = 3, 1, 14

SETTINGS = (
    {'key': 'review_roles', 'label': 'Roles that review attendance exceptions',
     'default': '\n'.join(DEFAULT_REVIEW_ROLES), 'range': f'1 to {ROLES_MAX} roles; never ' + ', '.join(NEVER_REVIEW)},
    {'key': 'reminder_days', 'label': 'Days an exception may stay open before a reminder',
     'default': REMINDER_DAYS_DEFAULT, 'range': f'{REMINDER_DAYS_LOW} to {REMINDER_DAYS_HIGH}'},
)


def parse_roles(text):
    """The roles of the setting, one per line or comma-separated, each once, in the order given."""
    if isinstance(text, (list, tuple)):
        parts = [str(p) for p in text]
    else:
        parts = str(text or '').replace(',', '\n').splitlines()
    return tuple(dict.fromkeys(p.strip() for p in parts if p and p.strip()))


def check_review_roles(roles, existing=None):
    """The review roles, or a refusal: one to ten, none of the field team's or everyone's roles, and (when the
    site's roles are given, on save) each one a role that exists."""
    roles = parse_roles(roles)
    if not roles:
        raise RuleError('Name at least one role that reviews attendance exceptions.', 'roles_needed')
    if len(roles) > ROLES_MAX:
        raise RuleError(f'Name at most {ROLES_MAX} roles that review attendance exceptions.', 'roles_too_many')
    for role in roles:
        if role in NEVER_REVIEW:
            raise RuleError(f'{role} cannot review attendance exceptions: the field team does not review its own '
                            'lapses.', 'role_not_allowed')
        if existing is not None and role not in existing:
            raise RuleError(f'There is no role called {role}.', 'role_unknown')
    return roles


def reminder_days(value):
    """Whole days, from 1 to 14; empty means the default."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return REMINDER_DAYS_DEFAULT
    if isinstance(value, bool):
        raise RuleError('The days before a reminder must be a whole number.', 'reminder_days_range')
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise RuleError('The days before a reminder must be a whole number.', 'reminder_days_range')
    if not math.isfinite(number) or number != int(number):
        raise RuleError('The days before a reminder must be a whole number.', 'reminder_days_range')
    if not REMINDER_DAYS_LOW <= number <= REMINDER_DAYS_HIGH:
        raise RuleError(f'The days before a reminder must lie between {REMINDER_DAYS_LOW} and '
                        f'{REMINDER_DAYS_HIGH}.', 'reminder_days_range')
    return int(number)


def settings(stored=None, existing_roles=None):
    """Both settings as they apply: the stored values checked, an empty one meaning its default."""
    stored = stored or {}
    roles = parse_roles(stored.get('review_roles'))
    return {'review_roles': check_review_roles(roles, existing_roles) if roles else DEFAULT_REVIEW_ROLES,
            'reminder_days': reminder_days(stored.get('reminder_days'))}


# ---------- who reviews, and what a review changes ----------

def may_review(user, user_roles, review_roles, rejected_by, captured_by, employee_user):
    """A person holding one of the review roles, who is neither the project manager who rejected the entry, nor the
    person who marked it, nor the worker whose attendance it is."""
    if not user or user == 'Guest':
        return False
    if user in {rejected_by, captured_by, employee_user} - {None, ''}:
        return False
    return bool(set(review_roles or ()) & set(user_roles or ()))


def review_change(current_state, state, cause, action_taken):
    """(state, cause, action_taken) after a review, or a refusal.

    A closed exception is final. `state` is where the reviewer moves it: `Under review` or `Closed`; none keeps it
    where it is, except that the first review of an open one puts it under review. Closing needs a cause and the
    action taken. Nobody moves an exception back to `Open`."""
    if current_state == CLOSED:
        raise RuleError('This exception is closed. A closed exception is final.', 'exception_closed')
    if state in (None, ''):
        state = UNDER_REVIEW if current_state in (OPEN, None, '') else current_state
    if state not in (UNDER_REVIEW, CLOSED):
        raise RuleError('Move the exception to Under review or Closed.', 'state_unknown')
    cause = str(cause or '').strip() or None
    if cause is not None and cause not in CAUSES:
        raise RuleError('The cause is Supervisor, Process, Technical or Other.', 'cause_unknown')
    action_taken = str(action_taken or '').strip()
    if len(action_taken) > ACTION_LIMIT:
        raise RuleError('Keep the action taken under 2,000 characters.', 'action_too_long')
    if state == CLOSED:
        if not cause:
            raise RuleError('Say what caused the rejection before closing the exception.', 'cause_needed')
        if not action_taken:
            raise RuleError('Say what was done before closing the exception.', 'action_needed')
    return state, cause, action_taken


def fixed_unchanged(before, after):
    """A review in the Desk form changes only the review: what the rejection wrote stays as it was."""
    for field in FIXED:
        if (before.get(field) or None) != (after.get(field) or None):
            raise RuleError('What the rejection recorded cannot be changed; only the review.', 'fixed_field')


def reminder_due(now, opened_at, last_reminder, days):
    """An exception still open `days` after it was opened, or `days` after its last reminder, is reminded of."""
    since = last_reminder or opened_at
    return since is not None and now - since >= timedelta(days=days)


def days_open(now, opened_at):
    return max(0, (now - opened_at).days) if opened_at else 0


# ---------- texts: no worker, supervisor or project manager is named ----------
OPENED_TITLE = 'A rejected attendance opened an exception: please review'
ALERT_TITLE = 'Rejected attendance: an exception to review'


def reminder_title(days):
    return f'An attendance exception has been open for {days} days: please review'


def alert_detail(attendance_date, name, days=None):
    """The admin inbox's text: the day, the exception and what is asked; never a person."""
    waited = f' It has been open for {days} days.' if days else ''
    return (f'An attendance entry of {attendance_date} was rejected by the project manager, and exception {name} '
            f'was opened.{waited} HR and the admin find the cause (supervisor, process, technical or other) and '
            'record the action taken, then close it.')
