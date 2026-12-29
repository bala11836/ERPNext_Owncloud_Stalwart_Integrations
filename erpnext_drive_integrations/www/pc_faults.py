"""The log of a PC's fault, /pc-faults?problem=THIN-5: for administrators only (fault_logs)."""
import re

import frappe
from frappe.utils.oauth import get_oauth2_authorize_url

from erpnext_drive_integrations.admin_alerts import api as alerts
from erpnext_drive_integrations.fault_logs import service, words

no_cache = 1
NUMBER = re.compile(r'(?:THIN|WINDOWS)-\d{1,9}')


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.response['type'] = 'redirect'
        frappe.local.response['location'] = get_oauth2_authorize_url('authentik', '/admin-alerts')
        raise frappe.Redirect
    if not alerts.enabled() or not alerts.is_admin():
        frappe.throw('Only administrators can see the alerts.', frappe.PermissionError)
    number = str(frappe.form_dict.get('problem') or '')
    context.no_cache = 1
    context.title, context.empty = words.TITLE, words.EMPTY
    context.number = number if NUMBER.fullmatch(number) else ''
    context.problem = (frappe.db.get_value(alerts.DOCTYPE, {'problem': number}, ['title', 'detail'], as_dict=True) if context.number else None) or {}
    context.reports = service.shown(number) if context.number else []
    return context
