"""For the test site, on the server: one outside reader tries every installed kind of record, with Frappe's real rights (P409).

    bench --site <test site> execute erpnext_drive_integrations.outside_access.check.every_kind

It makes an account of its own inside a transaction that is never stored, reads a record of each kind and a list of it, tries to save a new
one, and puts the session back. Answers {kinds, open}: `open` must be empty. The unit tests ask the same of the sources; this asks it of
the site as it is, with its custom fields, rights and every app it runs.
"""
import frappe

from erpnext_drive_integrations.outside_access import guards, readers, rules

WHO = 'outside-check@example.com'


def every_kind():
    if frappe.session.user != 'Administrator' or getattr(frappe.local, 'request', None):
        raise frappe.PermissionError('server_only')
    if frappe.db.exists('User', WHO):
        raise ValueError(f'{WHO} is there already; look at it first')
    wide, commit = readers.everybody, frappe.db.commit
    found = []
    try:
        frappe.db.commit = lambda *_, **__: None      # nothing of this is stored, whatever a hook does
        now = readers.clock()
        readers.everybody = lambda: {WHO: [{'case': 'check', 'starts': now - 60, 'ends': now + 3600, 'on': True}]}
        doc = frappe.get_doc({'doctype': 'User', 'email': WHO, 'first_name': WHO, 'send_welcome_email': 0, 'enabled': 1})
        doc.flags.outside_access = doc.flags.no_welcome_mail = True
        doc.insert(ignore_permissions=True)
        held = frappe.get_roles(WHO)
        if set(held) - {rules.ROLE, 'All', 'Guest'}:
            found.append(['roles', sorted(held)])
        kinds = frappe.get_all('DocType', fields=['name', 'issingle', 'istable', 'is_virtual'], order_by='name')
        for kind in kinds:
            found += _try(kind)
        return {'kinds': len(kinds), 'open': found}
    finally:
        readers.everybody, frappe.db.commit = wide, commit
        frappe.set_user('Administrator')
        frappe.db.rollback()
        frappe.clear_cache(user=WHO)


def _try(kind):
    name, found = kind['name'], []
    if not kind['istable'] and not kind['is_virtual']:
        one = name if kind['issingle'] else next(iter(frappe.get_all(name, pluck='name', limit=1)), None)
        frappe.set_user(WHO)
        if one:
            for right in ('read', 'write', 'submit', 'cancel', 'delete', 'print', 'export', 'share'):
                try:
                    if frappe.has_permission(name, right, doc=one, user=WHO):
                        found.append([right, name])
                except (frappe.PermissionError, frappe.DoesNotExistError):
                    pass
        if not kind['issingle']:
            try:
                if frappe.get_list(name, limit=1):
                    found.append(['list', name])
            except frappe.PermissionError:
                pass
    frappe.set_user(WHO)
    if name not in guards.WRITTEN:
        try:
            guards.document(frappe._dict(doctype=name), 'validate')
            found.append(['save', name])
        except frappe.PermissionError:
            pass
    frappe.set_user('Administrator')
    return found
