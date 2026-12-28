"""The name of an account (P409; owner, 28 December 2026: "hr will record the legal name in the records and it doesn't change even by the
employee himself. for non-employee users, email is the only details we need and we dont allow him to name himself or change the same").

* With a staff record the account's name is the name in it, which HR writes. When HR corrects it, the account follows.
* Without one the account's name is its mail address and nothing else.

Nobody types another name into an account, an administrator neither: it is refused. Every screen that shows the name of an account shows
the stored one, so the rule stands in this one place.
"""
import frappe

FIELDS = ('first_name', 'middle_name', 'last_name')
BUILT_IN = ('Administrator', 'Guest')


def _plain(value):
    return ' '.join(str(value or '').split())


def _full(values):
    return _plain(' '.join(_plain(values.get(field)) for field in FIELDS))


def legal(user):
    """The name in the staff record of this account, also after the person has left; None without a record."""
    rows = frappe.get_all('Employee', filters={'user_id': user}, fields=['employee_name', 'status']) or []
    rows.sort(key=lambda row: row.get('status') != 'Active')
    return next((_plain(row.get('employee_name')) for row in rows if _plain(row.get('employee_name'))), None)


def parts(name):
    """As ERPNext writes an employee's name into the account, so that its own copy and ours are the same."""
    words = name.split(' ')
    return {'first_name': words[0], 'middle_name': words[1] if len(words) > 2 else None,
            'last_name': ' '.join(words[2:]) if len(words) > 2 else words[1] if len(words) == 2 else None}


def _right(user):
    name = legal(user)
    return parts(name) if name else {'first_name': user, 'middle_name': None, 'last_name': None}


def guard(doc, method=None):
    """User validate, after Frappe's own, which has put the full name together."""
    if doc.name in BUILT_IN:
        return
    right, before = _right(doc.name), doc.get_doc_before_save()
    if _full(doc) != _full(right) and before and _full(doc) != _full(before):
        frappe.local.response['code'] = 'name_fixed'
        # The nearest agreed words; a sentence of its own is proposed (docs/guides/outside-access.md).
        frappe.throw('Nothing was changed.', frappe.PermissionError)
    doc.update({**right, 'full_name': _full(right)})


def follow(doc, method=None):
    """Employee on_update: HR corrected the name, or linked an account."""
    if doc.get('user_id'):
        _write(doc.get('user_id'))


def _write(user):
    if user in BUILT_IN or not frappe.db.exists('User', user):
        return False
    right = _right(user)
    if frappe.db.get_value('User', user, 'full_name') == _full(right):
        return False
    frappe.db.set_value('User', user, {**right, 'full_name': _full(right)}, update_modified=False)
    frappe.clear_cache(user=user)
    return True


def settle():
    """After every migrate: accounts from before the rule. Answers how many were changed."""
    changed = 0
    for user in frappe.get_all('User', filters={'name': ['not in', BUILT_IN]}, pluck='name'):
        changed += _write(user)
    return changed
