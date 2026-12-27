import frappe
from erpnext_drive_integrations.portal.sso import FINISH
no_cache = 1
def get_context(context):
    if frappe.session.user != 'Guest':
        # Still signed in: on to the end of the sign-out. Inside a page Frappe knows only its own Redirect; another exception
        # becomes the error page. 302: a browser would keep a 301 and never show this page again.
        frappe.flags.redirect_location = FINISH
        raise frappe.Redirect(302)
    context.signin_url = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'
    return context
