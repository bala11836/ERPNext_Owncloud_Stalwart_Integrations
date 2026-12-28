"""The name on the screen starts at strength 1 (owner, 28 December 2026; 2 before). Desk Web Settings keeps every field once somebody
saves the page, so a stored 2 may be the old default only: it becomes 1 unless the page's history shows that a person changed this
field. Any other value was chosen and stays. Runs once."""
import json

import frappe

DOCTYPE, FIELD = 'Desk Web Settings', 'name_on_screen_strength'


def execute():
    if str((frappe.db.get_singles_dict(DOCTYPE) or {}).get(FIELD) or '') != '2' or chosen():
        return
    frappe.db.set_single_value(DOCTYPE, FIELD, 1)


def chosen():
    """A version of the page that names the field among its changes. An entry that cannot be read counts as one: nothing is overwritten."""
    for data in frappe.get_all('Version', filters={'ref_doctype': DOCTYPE}, pluck='data'):
        try:
            if any(change[0] == FIELD for change in json.loads(data or '{}').get('changed') or []):
                return True
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            return True
    return False
