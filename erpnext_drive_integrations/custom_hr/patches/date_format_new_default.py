import json

import frappe

OLD, NEW = 'd MMM yyyy', 'dd-MMM-yy'


def execute():
    """P363: the new default date format reaches a site whose settings page was saved before it. A save stores every
    value, so the old default is stored there like a choice. It changes only when no settings version ever held another
    format; a site that once chose one keeps what it has. Nothing on a fresh site; after the change the versions hold
    the new format, so running it again never undoes an admin's later choice. The version is written by the install step
    at the end of the same migrate."""
    from erpnext_drive_integrations.custom_hr import app_settings
    if app_settings._stored()[0].get('date_format') != OLD:
        return
    for text in frappe.get_all(app_settings.VERSION_DOCTYPE, pluck='settings'):
        if (json.loads(text or '{}').get('app') or {}).get('date_format', OLD) != OLD:
            return
    frappe.db.set_single_value(app_settings.DOCTYPE, 'date_format', NEW)
