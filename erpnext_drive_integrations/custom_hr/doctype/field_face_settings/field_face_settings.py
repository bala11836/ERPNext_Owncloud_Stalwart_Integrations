import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import face_settings


class FieldFaceSettings(Document):
    """The limits of face attendance (P135). Ranges and the owner-only security numbers are enforced here, whatever
    screen or route saves the settings; Frappe's version history records who changed what and when."""

    def validate(self):
        stored = {key: self.get(key) for key in face_settings.BY_KEY}
        before = self.get_doc_before_save()
        previous = {key: before.get(key) for key in face_settings.BY_KEY} if before else dict(face_settings.DEFAULTS)
        owner = frappe.session.user == 'Administrator' or face_settings.OWNER_ROLE in frappe.get_roles()
        try:
            face_settings.validate(stored, previous, owner)
        except face_settings.SettingError as error:
            frappe.throw(str(error))

    def on_update(self):
        # P141: the face numbers reach the phone in bootstrap's settings, so a change is a new settings version.
        from erpnext_drive_integrations.custom_hr import app_settings
        app_settings.record_version(self.doctype)
