"""The Devices page (P196): the private network's devices, for administrators. The list and every action come from
`private_network.api`, which checks the person again on each call."""
import frappe

from erpnext_drive_integrations.private_network import api, rules

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fprivate-network'
        raise frappe.Redirect
    try:
        settings = api.config()
    except rules.SettingsError:
        settings = None
    if not api.allowed(settings):
        raise frappe.PermissionError
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Devices'
    context.csrf_token = frappe.sessions.get_csrf_token()
    context.tags = settings['tags']
    context.key_hours = settings['key_hours']
    context.key_low, context.key_high, _ = rules.KEY_HOURS
    context.expiry_days = settings['thinclient_expiry_days']
    return context
