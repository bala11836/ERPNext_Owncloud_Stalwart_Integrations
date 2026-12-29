"""What a step after an update does when it meets an old record of somebody else that Frappe refuses to save.

A site that has lived for years holds such records: a field over a record type of an app that was removed, a row of rights nobody
finished. Frappe checks the whole form or the whole list of rights when we add our one row, refuses, and the update ends there, half done.

* `own_fields`: our fields are made all the same; the old one stays as it is and is named in the error log.
* `go_on`: for a step that only makes the Desk handy (a link in a menu). Never for one that keeps something closed: that one must
  stop the update, so the operator reads why (docs/guides/operations-release-and-promotion.md).

Written with AI assistance (Claude Code).
"""
import re

import frappe


def go_on(step, *args):
    """Runs one step of comfort. When it fails it is undone and named in the error log, and the update goes on; the next one tries again.
    Not after a deadlock: the database has undone the other steps' work too then."""
    title = f'{step.__name__}: not done at this update, the rest went on'
    frappe.db.savepoint('comfort_step')
    try:
        return step(*args)
    except frappe.QueryDeadlockError:
        raise
    except Exception:  # noqa: BLE001 - reported below
        trace = frappe.get_traceback()
        try:
            frappe.db.rollback(save_point='comfort_step')
        except Exception:  # noqa: BLE001 - a changed table ended the savepoint: what was done stays, and every such step can run again
            pass
        frappe.log_error(title=title, message=trace)
        print(title)


def _clash(fields):
    """Whether one of ours is itself what Frappe refuses: the app of the form has a field of that name now, or ours had another type."""
    for doctype, rows in fields.items():
        for row in rows:
            kept = frappe.db.get_value('Custom Field', {'dt': doctype, 'fieldname': row['fieldname']}, 'fieldtype')
            if kept != row['fieldtype'] if kept else frappe.get_meta(doctype).has_field(row['fieldname']):
                return True
    return False


def _names_ours(error, fields):
    """Whether Frappe's words name one of ours, by its name or label, or the record type of a table of ours. Then the mistake is ours, whatever it
    is. A word of ours in a message about another field stops the update too: rather once too often."""
    said = re.sub('<[^>]*>', ' ', str(error))
    words = {word for rows in fields.values() for row in rows
             for word in (row['fieldname'], row.get('label'), row.get('options') if row['fieldtype'].startswith('Table') else None) if word}
    return any(re.search(rf'(?<!\w){re.escape(word)}(?!\w)', said) for word in words | {str(frappe._(word)) for word in words})


def own_fields(fields):
    """Makes or puts back our custom fields ({form: [field]}). Frappe checks every field of the form with them; when an old one of somebody
    else does not pass, ours are made without that check. What is wrong with ours, or fails then, stops the update: our code reads them."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    frappe.db.savepoint('own_fields')
    try:
        return create_custom_fields(fields, update=True)
    except frappe.ValidationError as error:
        trace = frappe.get_traceback()
        # Before any table was changed, so the savepoint is still there: a field that was kept without its column would never get one.
        frappe.db.rollback(save_point='own_fields')
        for doctype in fields:
            frappe.clear_cache(doctype=doctype)
        if _names_ours(error, fields) or _clash(fields):   # the second try asks no rule about ours any more
            raise
    create_custom_fields(fields, ignore_validate=True, update=True)
    title = f'Fields made although an older one does not pass: {", ".join(fields)}'[:140]
    frappe.log_error(title=title, message=trace)
    print(title)
