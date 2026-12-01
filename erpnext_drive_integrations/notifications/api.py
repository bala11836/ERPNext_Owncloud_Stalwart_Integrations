"""The app's calls: "what waits for me" (read only), and the other approvals (P118). For the signed-in person only."""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import request_log
from erpnext_drive_integrations.notifications import approvals as approval_calls
from erpnext_drive_integrations.notifications import service


@frappe.whitelist(methods=['GET'])
def waiting():
    """How many decisions wait for the signed-in person, since when the oldest waits and the nearest deadline: in
    total, per kind of thing and per site; and the things themselves (`items`), each with the mark its phone alert
    carried and the Desk link it opens at (`path`), so the app can open the right one and set its list right. The
    app asks `approvals` for what an approval's screen shows. Chat and mail unread counts are not here: the app asks
    those servers."""
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw(_('Please sign in again.'), frappe.AuthenticationError)
    return service.waiting(user)


@frappe.whitelist(methods=['GET'])
def approvals():
    """The other approvals waiting for the signed-in person (payment, purchase, leave, petty cash, store and any
    other document under a workflow; not attendance or tasks), oldest first, with what each screen shows."""
    return approval_calls.listing()


@frappe.whitelist(methods=['GET'])
def approval(doctype, name):
    """One approval as the signed-in person may see it now, with the actions they may take."""
    return approval_calls.read(doctype, name)


@frappe.whitelist(methods=['POST'])
def approval_decide(doctype, name, action, version=None, state=None, request_id=None):
    """Take one of the workflow's actions on the version and state the person saw, once per request ID."""
    return request_log.once('approval_decide', request_id,
                            lambda: approval_calls.decide(doctype, name, action, version, state))
