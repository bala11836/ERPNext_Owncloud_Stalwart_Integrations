"""The page "Open a window for data moving" at /data-window (P398): the owner chooses, on their own computer; their key phone opens it.
The page holds nothing itself: `custom_hr.personal_api` checks the owner and the sign-in at every call. Written with AI assistance (Claude)."""
import frappe

from erpnext_drive_integrations.custom_hr import access, owner_rules

no_cache = 1
TITLE = 'Open a window for data moving'


def get_context(context):
    # Shown inside our own Desk, never inside another site, as /admin-computer.
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fdata-window'
        raise frappe.Redirect
    context.no_cache = 1
    context.show_sidebar = False
    if not is_owner():
        context.http_status_code = 403
        context.refusal = owner_rules.text('owner_only')
        return context
    context.title = TITLE
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context


def is_owner():
    """For this page and its entry in the Desk; whatever cannot be told is no."""
    try:
        return access.is_owner() is True
    except Exception:  # noqa: BLE001 - never stops the Desk
        return False
