import frappe
from frappe.model.document import Document


class PhoneAppSettingsVersion(Document):
    """One numbered version of the phone app's settings (P141, G7), written by the server after a settings page is
    saved. It is a record of what applied when, so it is never changed or deleted."""

    def validate(self):
        if not self.is_new():
            frappe.throw('A settings version is a record of what applied; it cannot be changed.')

    def on_trash(self):
        frappe.throw('A settings version is a record of what applied; it cannot be deleted.')
