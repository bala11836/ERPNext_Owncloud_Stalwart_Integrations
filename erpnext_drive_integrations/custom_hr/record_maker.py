"""Who made a record, and when, is never written again.

Frappe (v16.63.1) sets `owner` and `creation` when a record is made. A save, submit or change after the submit that sends others is refused by
Frappe itself ("Value cannot be changed", `Document.validate_set_only_once`). It does not look at a cancel (`frappe.client.save` with docstatus 2)
nor at the rows of a record, and stores what was sent there; and it asks for the rights on the sent record, where `owner` counts. Many rules
rest on the two: who made it never approves it, who linked an account, what somebody may read because they made it. So they are put back from
the database in one place, for every record type and everybody:

* `may`: a permission hook for "*". Frappe asks it before the hooks of the record type and before it compares the owner itself. It never
  objects, it only puts the two back in the record that was handed over.
* `keep`: before every save, submit, cancel and change after the submit, also where no rights are asked. It covers the rows of a record too: a
  row that is there keeps its own two, a new one has who adds it, now.

Work on the server itself (`ownership.console`: a bench command) may write them. Nothing is refused: what was sent is not taken. So a save that Frappe would refuse for these two goes through, with the real ones.
"""
import frappe

FIELDS = ('owner', 'creation')
READS = ('read', 'select', 'print', 'email', 'report')


def _put(doc, stored):
    for field in FIELDS:   # not `update`, which makes the rows of a record anew
        if isinstance(doc, dict):
            doc[field] = stored.get(field)
        else:
            doc.set(field, stored.get(field))


def _server():
    from erpnext_drive_integrations.custom_hr import ownership
    return ownership.console()


def may(doc, ptype=None, user=None, **_kwargs):
    """has_permission, "*": always True. For reading it asks the database only where the record says that this very person made it, or names
    nobody: nothing else that is sent there opens anything."""
    user = str(user or frappe.session.user or '').lower()
    if ptype == 'create' or not doc.get('name') or ptype in READS and str(doc.get('owner') or user).lower() != user or _server():
        return True
    meta = frappe.get_meta(doc.get('doctype'))
    if not meta.get('issingle') and not meta.get('is_virtual'):
        stored = frappe.db.get_value(doc.get('doctype'), doc.get('name'), FIELDS, as_dict=True)
        if stored:
            _put(doc, stored)
    return True


def keep(doc, method=None):
    """doc_events, "*": before_validate, before_cancel, before_update_after_submit."""
    if _server():
        return
    before = None if doc.is_new() else doc.get_doc_before_save()
    if before:
        _put(doc, before)
    # Frappe has set the two of a new record itself by now, but it takes those of its rows as sent.
    added = {'owner': frappe.session.user, 'creation': doc.get('modified')} if before else doc
    rows = {(row.get('doctype'), row.get('name')): row for row in (before.get_all_children() if before else ())}
    for row in doc.get_all_children():
        _put(row, rows.get((row.get('doctype'), row.get('name'))) or added)
