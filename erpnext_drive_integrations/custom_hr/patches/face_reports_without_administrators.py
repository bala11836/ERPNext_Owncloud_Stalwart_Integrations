import frappe


def execute():
    """The role System Manager may no longer be named for the face check report (owner, 27 December 2026: no administrator sees
    personal data). A settings page saved before stored it like a choice; it goes, whatever else is named stays."""
    from erpnext_drive_integrations.custom_hr import app_settings
    stored = app_settings._stored()[0].get('face_report_roles')
    lines = stored if isinstance(stored, list) else str(stored or '').splitlines()
    roles = [each.strip() for each in lines if str(each).strip()]
    if 'System Manager' in roles:
        kept = [role for role in roles if role in app_settings.FACE_REPORT_ROLES] or list(app_settings.FACE_REPORT_ROLES)
        frappe.db.set_single_value(app_settings.DOCTYPE, 'face_report_roles', '\n'.join(kept))
