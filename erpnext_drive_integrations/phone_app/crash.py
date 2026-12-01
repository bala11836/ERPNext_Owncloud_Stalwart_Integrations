"""Crash reports from the phone app, on the site (P150). The rules are in `crash_rules.py`; this file stores, counts,
alerts and cleans up.

- Only signed-in people send reports (the app keeps a report from before sign-in until the person signs in), and the
  sender is not stored: they are counted for the hourly limit by a one-way hash in the cache, for an hour.
- One report ID is saved once: a repeat answers `repeated: true`; the same ID with other content is refused with
  `request_id_mismatch` (P157).
- A new kind of crash (a new group) opens one alert in the admin inbox; many reports in an hour open "crashes are
  rising", which the hourly check resolves when it falls below the line again.
- Reports older than the retention setting are deleted every day.
"""
from datetime import datetime, timezone

import frappe
from frappe.utils import add_days, now_datetime

from erpnext_drive_integrations.phone_app import crash_rules as rules

SOURCE = 'phone-app'  # the admin inbox's source for these alerts


def refuse(message, code, exc=None):
    """Refuse with the sentence and, beside it in the answer, a `code` the app can tell apart without reading it."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    frappe.throw(message, exc or frappe.ValidationError)


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        for spec in rules.SETTINGS:
            values[spec['key']] = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, spec['key'])
    return rules.settings_from(values)


def require_user():
    user = frappe.session.user
    if not user or user == 'Guest':
        refuse('Please sign in again.', 'not_signed_in', frappe.AuthenticationError)
    return user


def count_person(user, limit):
    """Count this report against the person's hourly limit, or refuse it (`crash_rate_limited`)."""
    hour = now_datetime().strftime('%Y-%m-%d %H')
    key = rules.person_key(user, hour)
    sent = int(frappe.cache.get_value(key) or 0)
    if sent >= limit:
        refuse(f'This phone has sent {limit} crash reports this hour. The rest wait for the next hour.',
               'crash_rate_limited', frappe.ValidationError)
    frappe.cache.set_value(key, sent + 1, expires_in_sec=3700)


def _alerts():
    """The admin inbox, when it is switched on; None otherwise."""
    if (frappe.conf.get('cloud_features') or {}).get('admin_alerts', True) is False:
        return None
    from erpnext_drive_integrations.admin_alerts import api as alerts
    return alerts


def raise_alert(alert):
    """Open or resolve an alert; a failure of the inbox never loses the report."""
    alerts = _alerts()
    if not alerts:
        return
    try:
        alerts.upsert(SOURCE, alert)
    except Exception:
        frappe.log_error(title='Phone app crash alert not raised')


def last_hour():
    return frappe.db.count(rules.DOCTYPE, {'received_at': ['>=', frappe.utils.add_to_date(now_datetime(), hours=-1)]})


def receive(report):
    """Store one crash report. Answers {ok, report_id, repeated, group}."""
    user = require_user()
    values = settings()
    try:
        record = rules.check(report, values['max_report_kb'], datetime.now(timezone.utc))
    except rules.CrashError as error:
        refuse(str(error), error.code)
    found = frappe.db.get_value(rules.DOCTYPE, {'report_id': record['report_id']},
                                ['name', 'content_hash', 'group_key'], as_dict=True)
    if found:
        if found.content_hash != record['content_hash']:
            refuse('This report ID was already used for another report.', 'request_id_mismatch')
        return {'ok': True, 'report_id': record['report_id'], 'repeated': True, 'group': found.group_key}
    count_person(user, values['reports_per_person_hour'])
    new_group = not frappe.db.exists(rules.DOCTYPE, {'group_key': record['group_key']})
    doc = frappe.get_doc({'doctype': rules.DOCTYPE, 'received_at': now_datetime(), 'new_group': int(new_group),
                          **{key: value for key, value in record.items()}})
    try:
        doc.insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        # The same report arrived twice at the same moment: the first one is kept.
        frappe.db.rollback()
        return {'ok': True, 'report_id': record['report_id'], 'repeated': True, 'group': record['group_key']}
    if new_group:
        raise_alert(rules.alert_for_group(record))
    count = last_hour()
    if count >= values['rising_per_hour']:
        raise_alert(rules.alert_rising(count, values['rising_per_hour']))
    return {'ok': True, 'report_id': record['report_id'], 'repeated': False, 'group': record['group_key']}


def check_rising():
    """Hourly: resolve "crashes are rising" when the last hour is below the line again (the inbox ignores a resolve
    of an alert that is not open)."""
    values = settings()
    count = last_hour()
    if count < values['rising_per_hour']:
        raise_alert(rules.alert_rising(count, values['rising_per_hour'], open_it=False))


def clean_up():
    """Daily: delete reports older than the retention setting, for good (not to Deleted Document)."""
    cutoff = add_days(now_datetime(), -settings()['retention_days'])
    for name in frappe.get_all(rules.DOCTYPE, filters={'received_at': ['<', cutoff]}, pluck='name', limit=5000):
        frappe.delete_doc(rules.DOCTYPE, name, ignore_permissions=True, force=True, delete_permanently=True)
