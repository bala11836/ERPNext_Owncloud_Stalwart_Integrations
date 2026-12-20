import frappe


def execute():
    """P311 (second security review, 20 December 2026): an upgrade never loosens. Before P311 `decision_resend_hours`
    governed every signed decision; a site that set it below a kind's new default keeps that lower value for the kind.
    Only ever lowers; nothing on a fresh site (no stored value); running it again changes nothing."""
    from erpnext_drive_integrations.custom_hr import app_settings
    stored = frappe.db.get_singles_dict(app_settings.DOCTYPE, cast=False) or {}
    changes = app_settings.never_looser(stored)
    for key, hours in changes.items():
        frappe.db.set_single_value(app_settings.DOCTYPE, key, hours)
    if changes:
        app_settings.record_version('P311: the kinds keep the lower decision_resend_hours')
