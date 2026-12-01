"""At every migrate (P118): switch on Frappe HR's own blocks on approving one's own leave and expense claims.

Owner, 1 December 2026: nobody approves their own request, across the organisation. Our save guard
(`approvals.guard_own_approval`) holds documents under a workflow to it; Frappe HR's leave and expense approvals also
work without a workflow (the leave approver, the expense approver), and Frappe HR has its own setting for each. They
are business rules here, not an admin's choice, so they are put back on at every migrate. A Frappe HR version without
a field is skipped (the register entry FRAPPE-35 says what to check at an upgrade).
"""
import frappe

SETTINGS = 'HR Settings'
SELF_APPROVAL_BLOCKS = ('prevent_self_leave_approval', 'prevent_self_expense_approval')


def install():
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
