"""Operational settings of the Desk's Web app on thin clients (P219), and the site's locale (owner, 22 December 2026).
The rules and ranges are in portal/web_app.py and portal/site_locale.py. The name on the screen is changed only by the owner
(`web_app.OWNER_ONLY`, `custom_hr.access.is_owner`). Every change is kept in the document's versions (track_changes)."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.portal import site_locale, web_app


class DeskWebSettings(Document):
    def validate(self):
        try:
            for table in (web_app.SETTINGS, web_app.NAME_SETTINGS):
                web_app.check({key: self.get(key) for key in table}, table)
            from erpnext_drive_integrations.custom_hr.access import is_owner
            web_app.check_owner({key: self.get(key) for key in web_app.OWNER_ONLY},
                                frappe.db.get_singles_dict(web_app.DOCTYPE, cast=False) or {}, is_owner())
            site_locale.check(self.get(site_locale.FIELD))
        except (web_app.SettingError, site_locale.SettingError) as e:
            frappe.throw(str(e), title=e.code)

    def on_update(self):
        # A new locale rewrites the System Settings formats still untouched (empty, Frappe's own or the old locale's).
        before = self.get_doc_before_save()
        previous = before.get(site_locale.FIELD) if before else None
        if previous != self.get(site_locale.FIELD):
            site_locale.apply(previous=previous, name=self.get(site_locale.FIELD))
