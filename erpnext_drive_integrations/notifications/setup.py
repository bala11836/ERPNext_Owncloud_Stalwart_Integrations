"""At every migrate (P118): the marks on workflow transitions, and Frappe HR's own blocks on approving one's own leave
and expense claims.

Owner, 1 December 2026: nobody approves their own request, across the organisation.

* **The marks** (custom fields on Workflow Transition): "Sends for approval" and "Withdraws the request". Our save
  guard (`approvals.guard_own_approval`) lets the person a document belongs to move its state only through a
  transition with one of them ticked (or into a cancelled state, or back into the first state). When the marks are
  first made, the transitions out of a Draft-like first state that its editing role holds are ticked "Sends for
  approval" (`rules.sending_transitions`), so existing Draft to Pending workflows keep working. After that the admin
  ticks it on any new sending step (`docs/sop/workflow-approvals.md`).
* **Frappe HR's settings** `prevent_self_leave_approval` and `prevent_self_expense_approval` (leave and expense
  approvals also work without a workflow, through the leave and expense approver) are business rules here, not an
  admin's choice: they are put back on at every migrate, and `keep_self_approval_blocks` refuses unticking them. A
  Frappe HR version without a field is skipped (register entry FRAPPE-35).
"""
import frappe
from frappe import _

from erpnext_drive_integrations.notifications import rules

SETTINGS = 'HR Settings'
SELF_APPROVAL_BLOCKS = ('prevent_self_leave_approval', 'prevent_self_expense_approval')
TRANSITION = 'Workflow Transition'
MARKS = [
    dict(fieldname=rules.SENDS, label='Sends for approval', fieldtype='Check', default='0',
         insert_after='allow_self_approval',
         description='Only sends the document for approval; it decides nothing. Its own person (who made it, or the '
                     'employee it is for) may use it. Tick it on every sending step: without it, that person is '
                     'refused.'),
    dict(fieldname=rules.WITHDRAWS, label='Withdraws the request', fieldtype='Check', default='0',
         insert_after=rules.SENDS,
         description='Only takes the request back; it decides nothing. Its own person may use it.'),
]


def install():
    """After every migrate: the marks on workflow transitions, then Frappe HR's self-approval blocks."""
    return {'marked': install_marks(), 'switched': install_self_approval_blocks()}


def install_marks():
    """Make the two marks; the first time, tick "Sends for approval" on the existing sending steps. Answers the
    transitions ticked."""
    first_time = not frappe.db.exists('Custom Field', {'dt': TRANSITION, 'fieldname': rules.SENDS})
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({TRANSITION: MARKS}, update=True)
    if not first_time:
        return []
    marked = []
    for name in frappe.get_all('Workflow', pluck='name'):
        workflow = frappe.get_doc('Workflow', name)
        for transition in rules.sending_transitions(workflow.get('states'), workflow.get('transitions')):
            frappe.db.set_value(TRANSITION, transition.get('name'), rules.SENDS, 1, update_modified=False)
            marked.append(f"{name}: {transition.get('state')} -> {transition.get('next_state')}")
    if marked:
        frappe.clear_cache()
        frappe.logger('erpnext_drive_integrations').info('Workflow transitions marked "Sends for approval": %s',
                                                         '; '.join(marked))
    return marked


def install_self_approval_blocks():
    if not frappe.db.exists('DocType', SETTINGS):
        return []
    meta = frappe.get_meta(SETTINGS)
    switched = []
    for field in SELF_APPROVAL_BLOCKS:
        if meta.has_field(field) and not frappe.utils.cint(frappe.db.get_single_value(SETTINGS, field)):
            frappe.db.set_single_value(SETTINGS, field, 1)
            switched.append(field)
    if switched:
        frappe.logger('erpnext_drive_integrations').info('HR Settings: self-approval blocks switched on: %s',
                                                         ', '.join(switched))
    return switched


def keep_self_approval_blocks(doc, method=None):
    """HR Settings, on save: the two blocks stay on, for everyone (the System Manager too); only a migrate sets them."""
    flags = frappe.flags
    if flags.in_install or flags.in_migrate or flags.in_patch:
        return
    for field in SELF_APPROVAL_BLOCKS:
        if doc.meta.has_field(field) and not frappe.utils.cint(doc.get(field)):
            frappe.throw(_('Nobody may approve their own request: this setting stays on.'), frappe.PermissionError)
