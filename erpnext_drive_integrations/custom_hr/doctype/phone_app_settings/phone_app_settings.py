import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import app_settings


class PhoneAppSettings(Document):
    """The phone app's operational settings (P141). Ranges, the modules by role and the owner-only security settings
    are enforced here, whatever screen or route saves them; Frappe's version history records who changed what and
    when, and every change is kept as a numbered settings version (Phone App Settings Version)."""

    def validate(self):
        stored = {key: self.get(key) for key in app_settings.BY_KEY}
        before = self.get_doc_before_save()
        previous = {key: before.get(key) for key in app_settings.BY_KEY} if before else {}
        owner = frappe.session.user == 'Administrator' or app_settings.OWNER_ROLE in frappe.get_roles()
        roles = set(frappe.get_all('Role', pluck='name'))
        try:
            values = app_settings.validate(stored, previous, owner, roles)
            seen = set()
            for row in self.get(app_settings.MODULE_RULES) or []:
                role, modules = app_settings.module_rule(row.role, row.modules, roles)
                if role in seen:
                    raise app_settings.SettingError(f'Modules by role: {role} is listed twice.', 'role_twice')
                seen.add(role)
                row.modules = '\n'.join(modules)
        except app_settings.SettingError as error:
            frappe.throw(str(error))
        for setting in app_settings.SETTINGS:
            value = values[setting.key]
            self.set(setting.key, '\n'.join(value) if isinstance(value, list) else value)

    def on_update(self):
        app_settings.record_version(self.doctype)
