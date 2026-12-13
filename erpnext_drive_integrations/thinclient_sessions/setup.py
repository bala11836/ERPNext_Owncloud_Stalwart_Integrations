"""The role "Personal profile on thin clients" (P236; owner, 13 December 2026, final design): everyone has it by
default, and the admin removes it from anyone.

- New people get it when they are created (`before_insert` on User: the role goes into the new user's own roles
  table, so it is saved with the user and no later save of that document can drop it).
- People who existed before the feature get it once, at the first migrate after it is installed (`install`). The
  settings remember that this was done (`role_backfill_done`), so a later migrate never gives it back to someone the
  admin took it from.

The role has no Desk access, so a website user stays a website user. Written with AI assistance (Claude).
"""
import frappe

from erpnext_drive_integrations.thinclient_sessions.rules import ROLE

SETTINGS = 'Thin Client Profile Settings'
NOT_PEOPLE = ('Guest', 'Administrator')


def ensure_role():
    if not frappe.db.exists('Role', ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': ROLE, 'desk_access': 0}).insert(ignore_permissions=True)


def give_role(doc, method=None):
    """User before_insert: a new person has the role by default."""
    if doc.name in NOT_PEOPLE or doc.get('email') in NOT_PEOPLE:
        return
    if not frappe.db.exists('Role', ROLE):        # before the first migrate: nothing to give yet
        return
    if any(row.get('role') == ROLE for row in doc.get('roles') or []):
        return
    doc.append('roles', {'role': ROLE})


def install():
    """after_migrate: the role exists; everyone who existed before the feature gets it, once."""
    ensure_role()
    if frappe.db.get_single_value(SETTINGS, 'role_backfill_done'):
        return 0
    have = set(frappe.get_all('Has Role', filters={'role': ROLE, 'parenttype': 'User'}, pluck='parent'))
    given = 0
    for user in frappe.get_all('User', pluck='name'):
        if user in NOT_PEOPLE or user in have:
            continue
        frappe.get_doc({'doctype': 'Has Role', 'parent': user, 'parenttype': 'User', 'parentfield': 'roles',
                        'role': ROLE}).db_insert()
        given += 1
    frappe.db.set_single_value(SETTINGS, 'role_backfill_done', 1)
    if given:
        frappe.clear_cache()
    return given
