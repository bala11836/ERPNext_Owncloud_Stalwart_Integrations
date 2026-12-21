"""P351: the phone-alert watch, run by a host timer every 5 minutes, outside the Frappe scheduler.

    bench --site <site> execute erpnext_drive_integrations.mobile_push.alert_watch.check

(`deployment/alert-watch.service.example`). It needs no scheduler job and no worker: it reads two things from the
database and opens or resolves one serious (critical) alert in the admin inbox, whose mail is sent at once, not
queued. The inbox row is the state, so one problem is one alert and one mail across restarts; it mails again only
after the problem cleared and came back. Its texts carry no names, hosts or counts (agreed on #225, 21 Dec 2026).
"""
import datetime

import frappe

from erpnext_drive_integrations.mobile_push import rules, sender

# ponytail: constants; an admin setting when an admin needs other numbers (the 5 minutes are in the host timer)
WAIT_MINUTES = 2   # a kept send this long past its next try: nothing is sending
BEAT_MINUTES = 3   # the every-minute sweep last started longer ago: the scheduler or its worker has stopped
KEY = 'alert-watch'
TITLE = 'Phone alerts are stuck'
STUCK = ("Phone alerts have not gone out for more than 2 minutes. The server's background work may have stopped. "
         "Please check the server.")
CLEARED = 'Phone alerts are going out again.'


def stuck(now=None):
    """True while the scheduler or worker is stopped (the push sweep, due every minute, has not started for
    BEAT_MINUTES or is switched off) or a `Mobile Push Send` waits more than WAIT_MINUTES past its next try; None when
    the push feature is not installed (no sweep job to judge by). On the test site only the push jobs run, and they
    are all this needs."""
    now = now or frappe.utils.now_datetime()
    beat = frappe.db.get_value('Scheduled Job Type', {'method': sender.JOB + 'sweep'},
                               ['stopped', 'last_execution', 'creation'], as_dict=True)
    if not beat:
        return None
    last = frappe.utils.get_datetime(beat.last_execution or beat.creation)   # Frappe's own fallback before a first run
    late = frappe.db.count(sender.SEND, {'state': rules.RETRY,
                                         'next_try': ['<', now - datetime.timedelta(minutes=WAIT_MINUTES)]})
    return bool(beat.stopped or last < now - datetime.timedelta(minutes=BEAT_MINUTES) or late)


def check():
    """The host timer's entry point: 'stuck', 'ok' or 'off'. Never a name, a host or a count."""
    problem = stuck()
    if problem is None:
        return 'off'
    from erpnext_drive_integrations.admin_alerts import api as alerts
    if not alerts.enabled():
        return 'stuck (no alert inbox)' if problem else 'ok'
    alerts.upsert(sender.ALERT_SOURCE, alerts.validate({
        'key': KEY, 'severity': 'critical', 'title': TITLE, 'detail': STUCK if problem else CLEARED,
        'state': 'open' if problem else 'resolved'}), mail_now=True)
    frappe.db.commit()
    return 'stuck' if problem else 'ok'
