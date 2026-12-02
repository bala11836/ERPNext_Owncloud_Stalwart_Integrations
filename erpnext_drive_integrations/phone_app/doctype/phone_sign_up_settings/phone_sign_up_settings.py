"""Phone Sign-up Settings (P82): how long a sign-up request and its invitation wait, and the rate limits. The defaults
and ranges are in one place, `phone_app/signup_rules.py`; this record only refuses a value outside them on save.
Changes are kept in the document's versions (track_changes)."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.phone_app import signup_rules


class PhoneSignupSettings(Document):  # Frappe's class name: the DocType name without spaces and hyphens
    def validate(self):
        for spec in signup_rules.SETTINGS:
            try:
                self.set(spec['key'], signup_rules.checked_setting(spec['key'], self.get(spec['key'])))
            except ValueError as error:
                frappe.throw(str(error))
