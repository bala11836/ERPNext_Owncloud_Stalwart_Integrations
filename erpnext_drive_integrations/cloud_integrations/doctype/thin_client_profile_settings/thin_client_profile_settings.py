"""The thin clients' profiles and session log, the admin's settings (P236). The rules, defaults and ranges are in
thinclient_sessions/rules.py; this only checks a save against them. Frappe's version history (track_changes) records
who changed what and when."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.thinclient_sessions import rules


class ThinClientProfileSettings(Document):
    def validate(self):
        values = {key: self.get(key) for key in (*rules.SETTINGS, *rules.SWITCHES, 'log_reader_roles',
                                                  'extensions_allowed', 'extensions_blocked')}
        devices = [{'device': r.device, 'site': r.site, 'company': r.company} for r in self.get('devices') or []]
        sites = [{'site': r.site, 'personal': r.personal, 'keep': r.keep} for r in self.get('sites') or []]
        restricted = [{'applies_to': r.applies_to, 'value': r.value, 'days': r.days, 'from_time': r.from_time,
                       'to_time': r.to_time} for r in self.get('restricted_hours') or []]
        office = [{key: r.get(key) for key in ('applies_to', 'company', 'site', 'from_time', 'to_time', *rules.OFFICE_TICKS)}
                  for r in self.get('office_hours') or []]
        try:
            rules.check(values, devices, sites, restricted, office=office,
                        role_exists=lambda name: bool(frappe.db.exists('Role', name)))
        except rules.SettingError as e:
            frappe.throw(f'{e} ({e.code})', title=e.code)

    def onload(self):
        from erpnext_drive_integrations.thinclient_sessions import api
        self.set_onload('holiday_notes', api.holiday_notes())
