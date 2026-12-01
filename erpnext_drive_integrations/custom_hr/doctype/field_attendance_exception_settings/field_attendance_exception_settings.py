import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import domain, exception_rules


class FieldAttendanceExceptionSettings(Document):
    """Who reviews attendance exceptions and when they are reminded (P156). The ranges are enforced here, whatever
    screen or route saves the settings; Frappe's version history records who changed what and when."""

    def validate(self):
        stored = {'review_roles': self.review_roles, 'reminder_days': self.reminder_days}
        try:
            values = exception_rules.settings(stored, set(frappe.get_all('Role', pluck='name')))
        except domain.RuleError as error:
            frappe.throw(str(error))
        self.review_roles = '\n'.join(values['review_roles'])
        self.reminder_days = values['reminder_days']
