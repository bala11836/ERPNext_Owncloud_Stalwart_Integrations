"""The Admin board at /admin-board (P196): an administrator's first page, read only. Every number comes from
`admin_board.api`, which checks the person again."""
import frappe
from frappe.utils.oauth import get_oauth2_authorize_url

from erpnext_drive_integrations.admin_board import api

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.response['type'] = 'redirect'
        frappe.local.response['location'] = get_oauth2_authorize_url('authentik', '/admin-board')
        raise frappe.Redirect
    if not api.allowed():
        raise frappe.PermissionError
    context.no_cache = 1
    context.title = 'Admin'
    context.update(api.collect())
    return context
