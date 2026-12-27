"""What other parts keep for the owner's Monday report and hand over as rows of their own form (P398): browser passes, and who was
installed as what. A part that can answer the hook `admin_record_told` itself does so in its own module."""
from erpnext_drive_integrations.custom_hr import owner_rules, ownership


def _role(account):
    """What the account `account` acted as when it installed somebody: only the owner and, before the handover, an administrator may."""
    if account in (None, '', *ownership.SERVER):
        return None
    return 'owner' if owner_rules.among(account, ownership.users()) else 'administrator'


def _name(account):
    return ownership.full_name(account) if account and account not in ownership.SERVER else None


def passes(first, until):
    """The hook: each 24-hour browser pass. Only an administrator gives one; one made on the server or at the sign-in service names nobody."""
    from erpnext_drive_integrations.portal import browser_block
    rows = getattr(browser_block, 'passes_between', lambda *_: [])(first.timestamp(), until.timestamp())
    return [[row['given'], 'line_pass', {'by': _name(row['given_by']), 'role': 'administrator' if _name(row['given_by']) else None,
                                         'name': ownership.full_name(row['user']), 'until': row['until'], 'reason': row['reason']}] for row in rows]


def _installed():
    try:
        from erpnext_drive_integrations.custom_hr import installed
    except ImportError:   # not joined yet
        return None
    if ownership.read() is ownership.UNREADABLE:
        raise ValueError('who is installed cannot be read')
    return installed


def installed_changes(first, until):
    """The hook: who was made, or is no longer, administrator, HR Head or head of a department."""
    part = _installed()
    return [[int(ownership.when(row['at']).timestamp()), f'line_installed_{row["act"]}_{row["role"]}',
             {'by': _name(row['by']), 'role': _role(row['by']), 'name': ownership.full_name(row['user']), 'department': row.get('department')}]
            for row in (part.changes(first, until) if part else [])]


def list_waits():
    """Since when the owner has not confirmed the list of installed people (an aware datetime), or None."""
    part = _installed()
    since = part.waiting() if part else None
    return ownership.when(since) if since else None
