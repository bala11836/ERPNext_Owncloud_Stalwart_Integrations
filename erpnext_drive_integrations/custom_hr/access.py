import frappe
from frappe import _

# The admin is the System Manager (and the user Administrator). The role "Field Attendance Manager" is retired (owner,
# 1 December 2026: the organisation has no such designation); a site may still have users holding it, which now gives
# nothing here.
ADMIN_ROLE = 'System Manager'
HR_ROLES = frozenset({'HR Manager', 'HR User'})
SUPERVISOR = 'Field Supervisor'
APPROVER = 'Field Attendance Approver'
VERIFIER = 'Field Attendance Verifier'


def is_manager(user=None):
    """The admin: the user Administrator or a System Manager."""
    user = user or frappe.session.user
    return user == 'Administrator' or ADMIN_ROLE in set(frappe.get_roles(user))


def is_hr_or_admin(user=None):
    """HR (HR Manager, HR User) or the admin (owner, 1 December 2026): who removes a face and moves workers."""
    user = user or frappe.session.user
    return is_manager(user) or bool(HR_ROLES & set(frappe.get_roles(user)))


OWNERS_KEY = 'custom_hr_owners'


def owner_subject(user, owners):
    """The sign-in subject the server's `custom_hr_owners` binds to this user: entries are {"user", "sub"}, the user
    and the sign-in service's subject (the `sub` of their sign-in); an entry without a subject binds nobody."""
    for entry in owners if isinstance(owners, (list, tuple)) else ():
        if isinstance(entry, dict) and entry.get('user') == user and str(entry.get('sub') or '').strip():
            return str(entry['sub']).strip()
    return None


def is_owner(user=None):
    """The owner, who alone changes the security settings (P141 review): a user listed in the server's private site
    config `custom_hr_owners` (entries {"user": ERP user, "sub": the sign-in service's subject}; set on the server,
    never from the Desk), enabled, and signed in in this very session through the sign-in service as that subject.
    A password session, someone else's session, or an ERP account renamed or made again under the owner's name is not
    the owner: the subject comes from the verified sign-in, which the ERP's admin cannot set. The user Administrator
    counts only while the site is installed, migrated or patched (the settings are written then)."""
    user = user or frappe.session.user
    if user == 'Administrator':
        flags = getattr(frappe, 'flags', None)
        return bool(flags and (flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch')))
    subject = owner_subject(user, frappe.conf.get(OWNERS_KEY) or [])
    if not subject or user != frappe.session.user or not frappe.db.get_value('User', user, 'enabled'):
        return False
    try:
        from erpnext_drive_integrations.portal import sso
    except ImportError:
        return False
    return sso.session_subject() == subject


def require_user():
    user = frappe.session.user
    if user == 'Guest' or not frappe.db.get_value('User', user, 'enabled'):
        frappe.throw(_('Please sign in again.'), frappe.AuthenticationError)
    return user


def is_hr(user=None):
    """HR (HR Manager, HR User): may use the phone app without an Employee record of their own (P158, R5)."""
    user = user or frappe.session.user
    return bool(HR_ROLES & set(frappe.get_roles(user)))


def site_ids(user=None, role=None):
    user = user or require_user()
    if is_manager(user):
        return frappe.get_all('Field Site', filters={'enabled': 1}, pluck='name')
    return member_site_ids(user, role)


def member_site_ids(user, role=None):
    """The enabled sites where the person really is a team member in this role (and holds the role), whatever an
    admin may see: what bootstrap's `supervisor` and `approver` say (P158, R6). The server's permissions use
    `site_ids`, which lets an admin act at every site."""
    roles = set(frappe.get_roles(user))
    permitted = []
    if SUPERVISOR in roles and role in (None, 'Supervisor'):
        permitted.append('Supervisor')
    if APPROVER in roles and role in (None, 'Approver'):
        permitted.append('Approver')
    if VERIFIER in roles and role in (None, 'Verifier'):
        permitted.append('Verifier')
    if not permitted:
        return []
    return frappe.db.sql('''SELECT DISTINCT m.parent FROM `tabField Site Member` m
        JOIN `tabField Site` s ON s.name=m.parent
        WHERE m.user=%s AND m.enabled=1 AND m.team_role IN %s AND s.enabled=1''',
        (user, permitted), pluck=True)


PM_EVERYWHERE = ('A project manager approves and does not mark attendance or register faces, at any site.')


def project_manager_anywhere(user):
    """A project manager (an enabled Approver member of an enabled site) at any site counts as one at every site
    (owner, 1 December 2026, G1): no team marking, no face registration and no face files on their phone, at any
    site, whatever other roles they hold. Their own check-in and their approvals are unchanged."""
    return bool(user) and user not in ('Guest',) and bool(member_site_ids(user, 'Approver'))


def refuse_project_manager(user):
    """Refuse a team mark or a face registration by a project manager (G1), with the code `not_allowed`."""
    if project_manager_anywhere(user):
        response = getattr(getattr(frappe, 'local', None), 'response', None)
        if isinstance(response, dict):
            response['code'] = 'not_allowed'
        frappe.throw(_(PM_EVERYWHERE), frappe.PermissionError)


def site_access(site, role=None, user=None):
    return site in site_ids(user, role)


def require_site(site, role=None):
    user = require_user()
    if not site_access(site, role, user):
        frappe.throw(_('You do not have access to this site.'), frappe.PermissionError)
    return frappe.get_doc('Field Site', site)


def eligible_supervisor(site, user):
    return bool(user and frappe.db.get_value('User', user, 'enabled') and
                SUPERVISOR in frappe.get_roles(user) and frappe.db.exists('Field Site Member', {
                    'parent': site, 'parenttype': 'Field Site', 'user': user,
                    'team_role': 'Supervisor', 'enabled': 1}))


def has_membership(site, user, member_role, user_role):
    return (bool(user) and user_role in frappe.get_roles(user)
            and bool(frappe.db.get_value('User', user, 'enabled'))
            and bool(frappe.db.get_value('Field Site', site, 'enabled'))
            and bool(frappe.db.exists('Field Site Member', {
                'parent': site, 'parenttype': 'Field Site', 'team_role': member_role,
                'enabled': 1, 'user': user,
            })))


def approval_access(doc, user):
    if doc.state == 'Verified' or doc.verification_required:
        return has_membership(doc.site, user, 'Approver', APPROVER)
    return site_access(doc.site, 'Approver', user)


def verifier_for(site, supervisor):
    return frappe.db.get_value('Field Site Member', {
        'parent': site, 'parenttype': 'Field Site', 'team_role': 'Supervisor',
        'enabled': 1, 'user': supervisor,
    }, 'verifier')


def supervised_users(site, verifier):
    if not has_membership(site, verifier, 'Verifier', VERIFIER):
        return []
    return frappe.get_all('Field Site Member', filters={
        'parent': site, 'parenttype': 'Field Site', 'team_role': 'Supervisor',
        'enabled': 1, 'verifier': verifier,
    }, pluck='user')


def engineer_at(site, user):
    """One rule for an engineer (P158, R7): the person counts as the engineer at a site only when at least one
    enabled supervisor there is assigned to them. Used by bootstrap's `verifier` and by who gets the face part
    (face_phone.needs_face_part), so the two never disagree."""
    return bool(supervised_users(site, user))


def engineer_anywhere(user):
    """Whether the person is the engineer (engineer_at) at any enabled site of theirs."""
    return any(engineer_at(site, user) for site in member_site_ids(user, 'Verifier'))


def can_verify(doc, user):
    return (doc.get('entry_type') != 'Self' and doc.captured_by != user
            and doc.responsible_supervisor in supervised_users(doc.site, user)
            and frappe.db.get_value('Employee', doc.employee, 'user_id') != user)


def require_manager():
    require_user()
    if not is_manager():
        frappe.throw(_('Only the admin can configure this module.'), frappe.PermissionError)


def entry_access(doc, user=None):
    user = user or frappe.session.user
    if user == 'Guest':
        return False
    if is_manager(user):
        return True
    if doc.captured_by == user and site_access(doc.site, 'Supervisor', user):
        return True
    if doc.captured_by == user and site_access(doc.site, 'Verifier', user):
        return True
    if doc.state != 'Draft' and doc.responsible_supervisor in supervised_users(doc.site, user):
        return True
    if doc.get('entry_type') == 'Self' and doc.captured_by == user:
        return True
    if doc.get('hr_confirmation_required') and is_hr_or_admin(user):
        return True  # a project manager's check-in away from the site, which HR or the admin confirm
    return doc.state != 'Draft' and site_access(doc.site, 'Approver', user)


def self_sites(user=None):
    """Sites where the user may check in themselves: any enabled membership (Staff, Supervisor or Approver)."""
    user = user or require_user()
    return frappe.db.sql('''SELECT DISTINCT m.parent FROM `tabField Site Member` m
        JOIN `tabField Site` s ON s.name=m.parent
        WHERE m.user=%s AND m.enabled=1 AND s.enabled=1''', (user,), pluck=True)
