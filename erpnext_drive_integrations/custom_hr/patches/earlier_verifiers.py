"""P325 (owner's agent, 22 December 2026): who verified an earlier version of an attendance entry is kept on it from now
on. The entries that lost a verifier before (returned and captured or sent again, or rejected and sent again) get them
back from Frappe's version history, where it exists. `modified` is not touched; run again, nothing changes."""
import json

import frappe

ENTRY, EARLIER = 'Field Attendance Entry', 'Field Attendance Earlier Verifier'


def execute():
    lost = {}
    for version in frappe.get_all('Version', filters={'ref_doctype': ENTRY, 'data': ['like', '%"verified_by"%']},
                                  fields=['docname', 'data'], order_by='creation asc'):
        for change in json.loads(version.data or '{}').get('changed') or []:
            if change[0] == 'verified_by' and change[1]:
                lost.setdefault(version.docname, {})[change[1]] = True
    for entry, users in lost.items():
        row = frappe.db.get_value(ENTRY, entry, ['verified_by'], as_dict=True)
        if not row:
            continue
        kept = frappe.get_all(EARLIER, filters={'parenttype': ENTRY, 'parent': entry}, pluck='user')
        for user in users:
            if user == row.verified_by or user in kept or not frappe.db.exists('User', user):
                continue  # still the verifier, kept already, or an account that is gone or has another name now
            kept.append(user)
            frappe.get_doc({'doctype': EARLIER, 'parenttype': ENTRY, 'parentfield': 'earlier_verifiers',
                            'parent': entry, 'idx': len(kept), 'user': user}).insert(ignore_permissions=True)
