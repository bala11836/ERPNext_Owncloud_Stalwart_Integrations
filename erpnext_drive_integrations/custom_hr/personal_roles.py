"""The roles that open personal data are the owner's to give (owner, 27 December 2026).

* **Which roles** (`opening_roles`): HR Manager and every role that reads a personal record type or an own level of Employee, as
  the rights stand now. Not the roles the system gives with an employee's record or an approver's work.
* **Only the owner gives one**, with a signed call on the key phone (`set_role`, `administrators`' guards refuse every other
  way). An administrator may take one away, but not HR Manager.
* **An administrator holds one only if the owner gave it.** The sealed owner record keeps what was given (`given`). At every
  migrate (`settle`) an administrator who holds one from before loses it and stands in `waiting` until the owner gives it once.
  The owner's own account keeps what it holds.
* **Nobody signs in as somebody else**, and nobody puts a key, a password or a sign-in on another person's account: it would
  open what that person sees of themselves.
"""
import frappe

from erpnext_drive_integrations.custom_hr import owner_rules, ownership
from erpnext_drive_integrations.custom_hr import personal_rules as rules

ROLES_LOCAL = 'personal_opening_roles'
NOT_COUNTED = owner_rules.SYSTEM_GIVEN | {rules.ADMIN_ROLE, 'Administrator', 'Request Approver', None}
refuse = ownership.refuse


def system_roles():
    """Roles only the system gives, for as long as their reason holds: nobody else ever does, the owner neither."""
    from erpnext_drive_integrations.custom_hr import personal_window
    return frozenset({rules.OWNER_ROLE, *personal_window.ROLES.values()})


def opening_roles():
    """HR Manager and every role that reads a personal record type or an own level of Employee, by the rights that count."""
    kept = getattr(frappe.local, ROLES_LOCAL, None)
    if kept is not None:
        return kept
    parents, found, own = sorted({*rules.TYPES, 'Employee'}), {rules.HEAD} | system_roles(), set()
    for doctype in ('Custom DocPerm', 'DocPerm'):   # a type with custom rights has only those
        rows = frappe.get_all(doctype, filters={'parent': ['in', parents]}, fields=['parent', 'role', 'permlevel', 'read']) or []
        rows = [row for row in rows if row.get('parent') not in own]
        for row in rows:
            if row.get('read') and (row.get('parent') != 'Employee' or int(row.get('permlevel') or 0)):
                found.add(row.get('role'))
        own |= {row.get('parent') for row in rows}
    found -= NOT_COUNTED
    setattr(frappe.local, ROLES_LOCAL, frozenset(found))
    return getattr(frappe.local, ROLES_LOCAL)


def _held(doc):
    return {row.get('role') for row in doc.get('roles') or [] if row.get('role')}


def _given(state, user):
    return next((set(roles) for each, roles in ((state or {}).get('given') or {}).items() if owner_rules.one_account(each, user)), set())


def _without(rows, roles):
    return [row for row in rows or [] if row.get('role') not in roles]


# ---------- the guards, called by administrators.guard_* ----------

def guard_user(doc, before, actor):
    """User validate, for everybody but the owner's signed call and the server."""
    from erpnext_drive_integrations.custom_hr import administrators
    has, had, opening = _held(doc), _held(before) if before else set(), opening_roles()
    admin = rules.ADMIN_ROLE in has
    own = owner_rules.one_account(doc.name, actor)
    # Another administrator's account has its own guard, right after this one (administrator_protected).
    theirs = bool(before) and not own and administrators._protected(doc.name)
    gained = (has - had) & (opening | rules.EVERYDAY if admin and own else opening)
    if gained and not theirs and not (admin and rules.ADMIN_ROLE not in had) and not (before and administrators._from_profiles(doc, before, gained)):
        refuse('owner_phone_only')
    lost = (had - has) & {rules.HEAD}
    if lost and not theirs and not administrators._from_profiles(doc, before, lost):
        refuse('owner_phone_only')
    if before and not own and not theirs:
        _guard_sign_in(doc, before, administrators)


def owner_role(doc, admin):
    """The owner's account holds Owner Records while it is an administrator: put on or taken off in the same save."""
    if frappe.db.exists('Role', rules.OWNER_ROLE):
        doc.set('roles', _without(doc.get('roles'), {rules.OWNER_ROLE}))
        if admin and ownership.is_owner_account(doc.name):
            doc.append('roles', {'role': rules.OWNER_ROLE})


def strip(doc):
    """What a role profile or the setup wizard put on an administrator and the owner did not give comes off again."""
    if rules.ADMIN_ROLE in _held(doc) and not ownership.is_owner_account(doc.name):
        from erpnext_drive_integrations.custom_hr import personal_window
        extra = _held(doc) & opening_roles() - _given(ownership.readable(), doc.name) - personal_window.live_roles(doc.name)
        if extra:
            doc.set('roles', _without(doc.get('roles'), extra))


def _guard_sign_in(doc, before, administrators):
    """Another person's account: no key, password or sign-in is put on it; the HR Head's address and name stay too. Switching
    an account off always works (somebody who left)."""
    if not is_person(doc.name):
        return   # a machine's account holds nobody's data
    fields = rules.SECRETS
    if rules.HEAD in _held(before):
        fields = [f for f in owner_rules.PROTECTED_FIELDS if f != 'enabled' or doc.get('enabled')]
    for field in fields:
        now, was = administrators._shown(doc.get(field)), administrators._shown(before.get(field))
        if field in ('new_password', 'api_secret') and now and set(now) == {'*'}:
            continue   # Frappe's mask of an unchanged secret
        if now and now != was or now != was and field not in rules.SECRETS:
            refuse('owner_only')
    if administrators._names(doc, 'social_logins', 'provider', 'userid') != administrators._names(before, 'social_logins', 'provider', 'userid'):
        refuse('owner_only')


def is_person(user):
    """Whether the account belongs to an employee or opens records of others; not one a machine signs in with."""
    user = ownership.stored(user)
    return bool(frappe.db.get_value('Employee', {'user_id': user}, 'name')) or bool(set(frappe.get_roles(user)) & opening_roles())


def is_head(user):
    return rules.HEAD in set(frappe.get_roles(ownership.stored(user)))


def guard_role_row(row, method):
    role, own = row.get('role'), owner_rules.one_account(row.get('parent'), frappe.session.user)
    opening = opening_roles()
    if role == rules.HEAD or role in opening and method != 'on_trash' or \
            own and method != 'on_trash' and role in rules.EVERYDAY and rules.ADMIN_ROLE in set(frappe.get_roles(frappe.session.user)):
        refuse('owner_phone_only')


# ---------- the owner gives and takes ----------

def set_role(user, role, action):
    """The owner gives or takes one of these roles. Refusals: phone_only, signature_*, owner_only, role_not_allowed, not_found,
    person_inactive, role_profile."""
    ownership.signed_owner()
    return give(user, role, action == 'add')


def give(user, role, add):
    """`set_role` after the owner's signed call was checked (also by admin_phone.set_role)."""
    from erpnext_drive_integrations.custom_hr import administrators, admin_phone, presence
    role = str(role or '').strip()
    if role not in opening_roles() - system_roles():
        presence.refuse('This role cannot be given or taken on the phone.', 'role_not_allowed', frappe.PermissionError)
    with ownership.change() as state:
        person = ownership._person(user)
        doc = frappe.get_doc('User', person)
        if add != (role in _held(doc)):
            doc.set('roles', _without(doc.get('roles'), {role}))
            if add:
                doc.append('roles', {'role': role})
            with administrators._authority():
                admin_phone._save_account(doc)
            if (role in _held(doc)) != add:
                refuse('role_profile', frappe.ValidationError)
        _keep(state['given'], person, role, add)
        _keep(state['waiting'], person, role, False)
    ownership.record(f'{person}: {"given" if add else "taken"} the role {role}')
    return {'code': 'done', 'user': person, 'role': role, 'roles': sorted(_held(doc))}


def _keep(table, user, role, add):
    roles = (set(table.pop(user, ())) | {role}) if add else set(table.pop(user, ())) - {role}
    if roles:
        table[user] = sorted(roles)


# ---------- administrators who held one before ----------

def affected(state=None):
    """{administrator: [roles]} that `settle` would take now, for a look before a release. The owner's account is never in it."""
    state = state or ownership.readable() or {}
    return {user: sorted(extra) for user in state.get('admins') or () if not ownership.is_owner_account(user)
            for extra in [set(frappe.get_all('Has Role', filters={'parent': user, 'parenttype': 'User'}, pluck='role') or [])
                          & opening_roles() - system_roles() - _given(state, user)] if extra}


def settle():
    """After every migrate and a restored copy (server only): an administrator keeps such a role only if the owner gave it.
    What is taken stands in `waiting` for the owner. Answers {administrator: [roles]}."""
    if not ownership.console():
        refuse('server_only')
    if not isinstance(ownership.read(), dict):
        return {}
    with ownership.change() as state:
        for user in state['admins']:
            if ownership.is_owner_account(user):   # nothing is taken from the owner without the owner's word
                for role in set(frappe.get_all('Has Role', filters={'parent': user, 'parenttype': 'User'}, pluck='role') or []) \
                        & opening_roles() - system_roles():
                    _keep(state['given'], user, role, True)
        found = affected(state)
        for user, roles in found.items():
            take(state, user, roles)
    for user, roles in found.items():
        ownership.record(f'{user} is an administrator: {", ".join(roles)} waits for the owner')
    return found


def take(state, user, roles):
    """Off the account, and into `waiting`."""
    from erpnext_drive_integrations.custom_hr import administrators
    doc = frappe.get_doc('User', user)
    doc.set('roles', _without(doc.get('roles'), set(roles)))
    with administrators._authority():
        doc.save(ignore_permissions=True)
    for role in roles:
        _keep(state['waiting'], user, role, True)
