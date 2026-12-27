"""P198 (owner, 27 December 2026): the ends of links to our files, and of the codes that are out, are kept in UTC too. Each
keeps its moment and its state: a link that was over stays over. `modified` is not touched; a second run changes nothing."""
import frappe

from erpnext_drive_integrations.file_links import rules, times


def execute():
    for row in frappe.get_all(rules.DOCTYPE, filters={'ends_utc': ['is', 'not set']},
                              fields=['name', 'expires_at', 'code_digest', 'code_expires_at']):
        ends = {'ends_utc': times.ends(row)}
        if row.get('code_digest'):
            ends['code_ends_utc'] = times.code_ends(row)
        frappe.db.set_value(rules.DOCTYPE, row['name'], ends, update_modified=False)
