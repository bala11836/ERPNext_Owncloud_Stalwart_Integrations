"""The owner's report on the administrators (P398), and the copy of the record for another server.

`report` and `switch` are the owner's alone (`access.is_owner`: the sealed record and this very sign-in). `copy` answers a server
with the token whose SHA-256 is in the site config `admin_record_copy`; what it gives is sealed.
"""
import hashlib
import hmac
from datetime import date, timedelta

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.admin_record import rules, service
from erpnext_drive_integrations.custom_hr import access, ownership

HEADER = 'X-Admin-Record-Token'
WEEKS_SHOWN = 12


@frappe.whitelist(methods=['GET'])
def report(week=None):
    """One page for each administrator. `week`: the Monday, as YYYY-MM-DD; without it, last week. `on` false: only `text`.
    Refusal: owner_only."""
    if not access.is_owner():
        service.refused('owner', code='owner_only', call='admin_record.api.report')
        ownership.refuse('owner_only')
    if not service.report_on():
        return {'on': False, 'text': rules.text('off'), 'ask': rules.text('ask_on')}
    last = service.last_week()
    try:
        first = min(last, rules.monday(date.fromisoformat(str(week)))) if week else last
    except ValueError:
        first = last
    weeks = [last - timedelta(weeks=n) for n in range(WEEKS_SHOWN)]
    return {'on': True, 'text': rules.text('on_now') if service.waits_for_monday() else None, 'week': str(first),
            'weeks': [{'week': str(each), 'title': rules.week_text(each)} for each in weeks if each != first],
            'pages': [] if service.waits_for_monday() else service.report(first)}


@frappe.whitelist(methods=['POST'])
def switch(on):
    """The weekly report on or off; the record itself is always on. An administrator who tries is told of at once. Refusal:
    owner_only."""
    if not access.is_owner():
        if service.watched():
            service.tampering('admin_record.api.switch')
        ownership.refuse('owner_only')
    service.switch(str(on).lower() in ('1', 'true'))
    return {'code': 'done'}


@frappe.whitelist(allow_guest=True, methods=['GET'])
@rate_limit(limit=600, seconds=3600)
def copy(after=0):
    """The next 1,000 lines after a number, sealed. A server with the token only."""
    asked = hashlib.sha256((frappe.get_request_header(HEADER) or '').encode()).hexdigest()
    known = frappe.conf.get('admin_record_copy')
    known = known.get('token_sha256') if isinstance(known, dict) else None
    if not isinstance(known, str) or len(known) != 64 or not hmac.compare_digest(asked, known.lower()):
        frappe.throw('Not permitted', frappe.PermissionError)
    return service.lines_after(max(0, int(after)) if str(after).isdigit() else 0)
