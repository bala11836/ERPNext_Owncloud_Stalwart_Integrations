"""The owner's weekly report on the administrators at /admin-report (P398). The page holds nothing itself: it asks
`admin_record.api.report`, which answers the owner only."""
import frappe
from frappe.sessions import get_csrf_token
from frappe.utils.oauth import get_oauth2_authorize_url

from erpnext_drive_integrations.admin_record import rules

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.response['type'] = 'redirect'
        frappe.local.response['location'] = get_oauth2_authorize_url('authentik', '/admin-report')
        raise frappe.Redirect
    context.no_cache = 1
    context.csrf_token = get_csrf_token()
    context.failed = rules.text('failed')
    return context
