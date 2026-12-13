"""The thin clients' profiles and session log, the admin's settings (P236). The rules, defaults and ranges are in
thinclient_sessions/rules.py; this only checks a save against them. Frappe's version history (track_changes) records
who changed what and when."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.thinclient_sessions import rules


class ThinClientProfileSettings(Document):
    def validate(self):
        values = {key: self.get(key) for key in ('idle_minutes', 'retention_days', 'personal_days', 'personal_from',
                                                  'personal_to', 'log_reader_roles', 'extensions_allowed',
                                                  'extensions_blocked')}
        devices = [{'device': r.device, 'site': r.site, 'company': r.company} for r in self.get('devices') or []]
        personal_rules = [{'applies_to': r.applies_to, 'value': r.value, 'personal': r.personal, 'days': r.days,
                           'from_time': r.from_time, 'to_time': r.to_time} for r in self.get('personal_rules') or []]
        try:
            rules.check(values, devices, personal_rules,
                        role_exists=lambda name: bool(frappe.db.exists('Role', name)),
                        user_exists=lambda name: bool(frappe.db.exists('User', name)))
        except rules.SettingError as e:
            frappe.throw(f'{e} ({e.code})', title=e.code)
