"""The name on the screen starts at strength 1 (owner, 28 December 2026; 2 before). Desk Web Settings keeps every field once somebody
saves the page, and an update writes the default into an empty field (settings_fill.py, in the page's history "by an update"), so a
stored 2 may be the old default only: it becomes 1 unless the page's history shows that a person changed this field. Any other value was chosen and stays. Runs once."""
import json

import frappe

DOCTYPE, FIELD = 'Desk Web Settings', 'name_on_screen_strength'


def execute():
    if str((frappe.db.get_singles_dict(DOCTYPE) or {}).get(FIELD) or '') != '2' or chosen():
        return
    frappe.db.set_single_value(DOCTYPE, FIELD, 1)


def chosen():
    """A version of the page, not written by an update, that names the field among its changes. An entry that cannot be read counts as
    one: nothing is overwritten."""
    for data in frappe.get_all('Version', filters={'ref_doctype': DOCTYPE}, pluck='data'):
        try:
            entry = json.loads(data or '{}')
            if str((entry.get('updater_reference') or {}).get('label') or '').startswith('by an update'):
                continue
            if any(change[0] == FIELD for change in entry.get('changed') or []):
                return True
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            return True
    return False
