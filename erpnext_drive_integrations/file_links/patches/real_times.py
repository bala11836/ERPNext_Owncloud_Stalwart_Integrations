"""P397: the ends of a file request are kept in UTC. A request that waits keeps its link's end; a code that is out and an
upload under way (minutes, in the old time) end, and the sender's page sends a new code. A second run changes nothing."""
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.file_links import file_requests, request_rules as asks


def execute():
    ahead = timedelta(seconds=round((now_datetime() - file_requests.utc_now()).total_seconds()))
    for row in frappe.get_all(asks.DOCTYPE, filters={'state': asks.ASKED, 'ends_utc': ['is', 'not set']}, fields=['name', 'expires_at']):
        frappe.db.set_value(asks.DOCTYPE, row['name'], {
            'ends_utc': get_datetime(row['expires_at']) - ahead if row['expires_at'] else None, 'code_digest': None, 'code_sent_at': None,
            'code_expires_at': None, 'ticket_digest': None, 'ticket_expires_at': None}, update_modified=False)
