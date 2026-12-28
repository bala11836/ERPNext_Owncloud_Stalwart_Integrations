"""What other parts keep for the owner's Monday report and hand over as rows of their own form (P398): browser passes, and who was
installed as what. A part that can answer the hook `admin_record_told` itself does so in its own module."""
from erpnext_drive_integrations.custom_hr import owner_rules, ownership


def _role(account):
    """What the account `account` acted as when it installed somebody: only the owner and, before the handover, an administrator may."""
    if not _name(account):
        return 'server'
    return 'owner' if owner_rules.among(account, ownership.users()) else 'administrator'


def _name(account):
    return called(account) if account and account not in ownership.SERVER else None


def called(user):
    """The full name, and the sign-in name with it when somebody else has the same."""
    import frappe
    name = ownership.full_name(user)
    others = {*frappe.get_all('User', filters={'full_name': name}, pluck='name'), *frappe.get_all('Employee', filters={'employee_name': name}, pluck='user_id')}
    return f'{name} ({user})' if name != user and others - {user, None, ''} else name


def passes(first, until):
    """The hook: each 24-hour browser pass. Only an administrator gives one; one made on the server or at the sign-in service
    names nobody."""
    from erpnext_drive_integrations.portal import browser_block
    rows = browser_block.passes_between(first.timestamp(), until.timestamp())
    return [[row['given'], 'line_pass', {'by': _name(row['given_by']), 'role': 'administrator' if _name(row['given_by']) else 'server',
                                         'name': called(row['user']), 'until': row['until'], 'reason': row['reason']},
             [row['given_by'], row['user'], row['until']]] for row in rows]


def _installed():
    from erpnext_drive_integrations.custom_hr import installed
    if ownership.read() is ownership.UNREADABLE:
        raise ValueError('who is installed cannot be read')
    return installed


def installed_changes(first, until):
    """The hook: who was made, or is no longer, administrator, HR Head or head of a department."""
    installed, log = _installed(), (ownership.readable() or {}).get('installed', {}).get('log', [])
    found = [[int(ownership.when(row['at']).timestamp()), f'line_installed_{row["act"]}_{row["role"]}',
              {'by': _name(row['by']), 'role': _role(row['by']), 'name': called(row['user']), 'department': row.get('department')}, row]
             for row in installed.changes(first, until)]
    # While that log is cut by number (`KEPT`): it is full, and older changes of these days may be gone.
    if 0 < getattr(installed, 'KEPT', 0) <= len(log) and ownership.when(log[0]['at']) > first:
        # At the oldest change that is kept: the same on every run, until another falls out.
        found.append([int(ownership.when(log[0]['at']).timestamp()), 'line_lost', {}, 'full'])
    return found


def list_waits():
    """Whether the owner has not confirmed the list of heads and administrators."""
    return bool(_installed().waiting())
