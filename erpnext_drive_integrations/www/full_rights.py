"""The page "Full rights for a short time" at /full-rights (P398, P28): an administrator asks the owner for full rights in the sign-in service, takes the
question back or ends them; the owner answers, and their key phone says yes. The page holds nothing itself: `custom_hr.full_rights_api` checks who
asks at every call. Written with AI assistance (Claude)."""
import frappe

from erpnext_drive_integrations.custom_hr import full_rights, full_rights_texts, personal_texts

no_cache = 1
TITLE = full_rights_texts.SCREEN['title']


def get_context(context):
    # Shown inside our own Desk, never inside another site, as /admin-computer.
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Ffull-rights'
        raise frappe.Redirect
    context.no_cache = 1
    context.show_sidebar = False
    context.shown_for = shown_for()
    if not context.shown_for:
        context.http_status_code = 403
        context.refusal = personal_texts.ONLY_ADMIN
        return context
    context.title = TITLE
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context


def shown_for():
    """`administrator`, `owner`, both or nothing: which lists the page reads, and whether its entry stands in the Desk. Whatever cannot be told is no."""
    try:
        return ' '.join(who for who, yes in full_rights.may_open(frappe.session.user).items() if yes)
    except Exception:  # noqa: BLE001 - never stops the Desk
        return ''
