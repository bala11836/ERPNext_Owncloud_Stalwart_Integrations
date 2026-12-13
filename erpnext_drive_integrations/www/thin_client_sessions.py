"""The thin clients' session log for administrators (P236): who is on Personal now, time per person (Work and
Personal), and the latest sessions. Every read is checked again in `thinclient_sessions.api`."""
import frappe

from erpnext_drive_integrations.thinclient_sessions import api

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fthin-client-sessions'
        raise frappe.Redirect
    if not api.may_read():
        raise frappe.PermissionError
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Thin client sessions'
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context
