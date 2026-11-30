"""Failed face attempts, picked names and where each worker stands (P135). The rules are in face_offline.py.

Every failed face check of a worker and every picked name is one row of **Field Face Attempt**, whether it happened
online (`face_identify` with the picked worker) or on the phone offline (`face_sync`). A row from the phone carries
the phone's own ID, so a sync sent twice is counted once. A pick that the server checked keeps the server's face
numbers of that photo (encrypted, readable by no role): a re-registration must reach the match line against them,
so the person who failed is the person registered again.
"""
import json

import frappe
from frappe.utils import add_days, get_datetime, now_datetime
from frappe.utils.password import decrypt, encrypt

from erpnext_drive_integrations.custom_hr import face_offline

LOG = 'Field Face Attempt'
ENROLMENT = 'Field Face Enrolment'
REREGISTRATION = 'Field Face Reregistration'


def record(employee, kind, at, failure, source, user, site=None, attempt_id=None, capture=None, probe=None,
           outcome=None, score=None):
    """One attempt row; a known `attempt_id` is not written again. Returns True when a row was written."""
    if attempt_id and frappe.db.exists(LOG, {'attempt_id': attempt_id}):
        return False
    doc = frappe.get_doc(dict(doctype=LOG, employee=employee, kind=kind, at=at, counts_as_failure=1 if failure else 0,
                              source=source, recorded_by=user, site=site, attempt_id=attempt_id, capture=capture,
                              outcome=outcome, score=score, probe=encrypt(json.dumps(list(probe))) if probe else ''))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    return True


def _enrolment(employee):
    return frappe.db.get_value(ENROLMENT, employee, ['attempts_cleared_at', 'standing_reset_at', 'enrolled_at'],
                               as_dict=True) or frappe._dict()


def standing(employee, rules, now=None):
    """face_offline.standing for one worker, from the log (the counts the app shows are the server's)."""
    now = now or now_datetime()
    row = _enrolment(employee)
    reset_at = get_datetime(row.standing_reset_at or row.enrolled_at) if (row.standing_reset_at or row.enrolled_at) else None
    days = max(int(rules['reregistration_days']), 1)
    since = add_days(now, -days)
    rows = frappe.get_all(LOG, filters={'employee': employee, 'at': ['>=', min(since, reset_at) if reset_at else since]},
                          fields=['kind', 'at', 'counts_as_failure'], order_by='at asc', limit=5000)
    picks = [get_datetime(r.at) for r in frappe.get_all(LOG, filters={'employee': employee, 'kind': face_offline.PICK,
                                                                     **({'at': ['>', reset_at]} if reset_at else {})},
                                                       fields=['at'], limit=5000)]
    failures = [get_datetime(r.at) for r in rows if r.counts_as_failure]
    checks = [get_datetime(r.at) for r in rows if r.kind == face_offline.FAILED_CHECK]
    requested = bool(frappe.db.exists(REREGISTRATION, {'employee': employee, 'state': ['in', ['Open', 'Registered']]}))
    result = face_offline.standing(now, failures, picks, checks, rules,
                                   cleared_at=get_datetime(row.attempts_cleared_at) if row.attempts_cleared_at else None,
                                   reset_at=reset_at, requested=requested)
    result['employee'] = employee
    for key in ('next_counts_at', 'reregistration_earliest_at', 'first_attempt_at'):
        result[key] = str(result[key]) if result[key] else None
    return result


def clear(employee, at=None):
    """A recognition the server confirmed and recorded: the failed attempts before it no longer count. The moment
    never moves back (a late sync of an older capture does not bring old failures back to life)."""
    at = get_datetime(at) if at else now_datetime()
    current = frappe.db.get_value(ENROLMENT, employee, 'attempts_cleared_at')
    if frappe.db.exists(ENROLMENT, employee) and face_offline.later(at, get_datetime(current) if current else None):
        frappe.db.set_value(ENROLMENT, employee, 'attempts_cleared_at', at, update_modified=False)


def reset(employee, at=None):
    """A confirmed (re-)registration: the worker starts afresh (attempts, picks and the pick block)."""
    at = at or now_datetime()
    frappe.db.set_value(ENROLMENT, employee, {'standing_reset_at': at, 'attempts_cleared_at': at, 'pick_blocked': 0},
                        update_modified=False)


def note_pick_block(employee, standing_now):
    """Keep the pick block on the enrolment too, so the phone's download can say so without reading the log."""
    if frappe.db.exists(ENROLMENT, employee):
        frappe.db.set_value(ENROLMENT, employee, 'pick_blocked', 1 if standing_now['pick_blocked'] else 0,
                            update_modified=False)


def failed_probes(employee):
    """The server's face numbers of the worker's failed picks since the last (re-)registration."""
    row = _enrolment(employee)
    filters = {'employee': employee, 'probe': ['is', 'set']}
    reset_at = row.standing_reset_at or row.enrolled_at
    if reset_at:
        filters['at'] = ['>', reset_at]
    out = []
    for value in frappe.get_all(LOG, filters=filters, pluck='probe', order_by='at desc', limit=50):
        try:
            out.append(json.loads(decrypt(value)))
        except Exception:  # an unreadable row (another site key) is left out
            continue
    return out


def recent_workers(rules, now=None):
    """Workers with an attempt row in the counting window or a pick block."""
    now = now or now_datetime()
    since = add_days(now, -max(int(rules['reregistration_days']), 1))
    found = set(frappe.get_all(LOG, filters={'at': ['>=', since]}, pluck='employee', distinct=True, limit=20000))
    found |= set(frappe.get_all(ENROLMENT, filters={'pick_blocked': 1}, pluck='employee', limit=20000))
    found |= set(frappe.get_all(REREGISTRATION, filters={'state': ['in', ['Open', 'Registered']]}, pluck='employee',
                                limit=20000))
    return sorted(found)


def purge():
    """Daily: the face numbers kept on a row are removed after 30 days (a re-registration is checked against the
    recent failures only); the rows themselves after a year. The pick block counts since the last registration."""
    now = now_datetime()
    frappe.db.sql("UPDATE `tabField Face Attempt` SET probe='' WHERE at < %s AND IFNULL(probe, '') != ''",
                  (add_days(now, -30),))
    frappe.db.delete(LOG, {'at': ['<', add_days(now, -365)]})
