import frappe


def execute():
    """4.5 on #225 (owner, 2 December 2026): a day that waits for HR's confirmation now waits in the Inbox as
    `hr_confirm`, in the state `Waiting for HR`. The items made before, as `approval` in the entry's own state, would
    be closed as "moved on" by the next save or the hourly heal, and nothing would replace them. So each open one of a
    person who confirms such a day is relabelled in place (the same record, its alert untouched); one of anybody else
    is left for the heal to close, as before."""
    if not frappe.db.table_exists('Notification Record'):
        return
    from erpnext_drive_integrations.custom_hr import service
    from erpnext_drive_integrations.notifications import rules
    rows = frappe.get_all('Notification Record', filters={'open_key': ['is', 'set'], 'kind': rules.DECIDE,
                                                          'reference_doctype': rules.ATTENDANCE, 'reason': 'approval'},
                          fields=['name', 'user', 'reference_name'])
    for row in rows:
        entry = frappe.db.get_value(rules.ATTENDANCE, row.reference_name,
                                    ['state', 'site', 'hr_confirmation_required', 'hr_confirmed_at'], as_dict=True)
        if not entry or rules.attendance_state(entry.state, entry.hr_confirmation_required,
                                               entry.hr_confirmed_at) != rules.WAITING_FOR_HR:
            continue
        if service.may_confirm_away(entry.site, row.user):
            frappe.db.set_value('Notification Record', row.name, {'reason': 'hr_confirm', 'state': rules.WAITING_FOR_HR},
                                update_modified=False)
