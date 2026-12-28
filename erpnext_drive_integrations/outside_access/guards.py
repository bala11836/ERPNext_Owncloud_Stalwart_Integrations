"""An outside reader changes nothing and opens only our own few calls (P409).

1. **At the door** (`request`, the last check of who is calling): the period, the hours of the sign-in, and then only the calls in CALLS and the pages
   of signing in and out. Every other address is refused: every call of Frappe and of every app, today's and later ones, saving, deleting,
   comments, uploads, lists, search, reports, print, files, the Desk itself, tokens and keys. It is a list of what is open, never of what is closed.
2. **Behind it**, should something get past the door: no right on any record (`may`, `rows`), no document saved or deleted (`document`), no
   job run in such a person's name (`job`).

The account itself: only the one role, no key, no employee record, and it cannot be renamed, deleted or turned into another (`account`).
"""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.outside_access import readers, rules, texts

API = 'erpnext_drive_integrations.outside_access.api.'
CALLS = frozenset(API + name for name in ('mine', 'records', 'record', 'ledger', 'attachment', 'take_out'))
PAGES = frozenset({'/login', '/signed-out'})
# What signing in and out, and our own record, write in such a session. Nothing else is saved in one.
WRITTEN = frozenset({'Activity Log', 'Error Log', rules.EVENT})


def refuse(code, error=None, **values):
    frappe.local.response['code'] = code
    frappe.throw(texts.text(code, **values), error or frappe.PermissionError)


def request():
    """Of auth_hooks, after every hook that signs somebody in: a key or a token is known here too."""
    user = frappe.session.user
    if user in ('Guest', 'Administrator'):
        return
    try:
        mine = readers.reader(user)
    except readers.NotKnown:
        # The record cannot be read. The people of the company go on working; whoever may be an outside reader does not.
        if frappe.db.get_value('User', user, 'user_type') == 'System User' and rules.ROLE not in frappe.get_roles(user):
            return
        refuse('outside_not_known')
    if mine is None:
        return
    from erpnext_drive_integrations.portal import sso
    path = frappe.request.path
    method = sso.method_of(path)
    if 'cmd' in (frappe.form_dict or {}):
        refuse('outside_closed')
    if method in sso.SIGN_OUTS or method == sso.BACKCHANNEL or sso.is_callback(path) or path in PAGES and frappe.request.method == 'GET':
        return
    record = None if frappe.get_request_header('Authorization') or not sso.enabled() else sso.current_record()
    if record is None:
        refuse('outside_closed')            # a key, a token or a password: only the common sign-in counts
    if not mine['runs']:
        if readers.clock() < mine['starts']:
            _out(user, None, 'outside_not_yet', first=frappe.utils.formatdate(frappe.db.get_value(rules.CASE, mine['case'], 'first_day')))
        _out(user, None, 'outside_ended')
    if readers.clock() - int(record['created'] or 0) >= mine['session_hours'] * 3600:
        _out(user, record['browser'], 'outside_sign_in_again')
    if method not in CALLS:
        refuse('outside_closed' if frappe.request.method in ('GET', 'HEAD') else 'outside_read_only')
    if path.rstrip('/') != '/api/method/' + method or frappe.request.method != 'POST':
        refuse('outside_closed')
    frappe.local.outside_reader = mine


def _out(user, browser, code, **values):
    """The sign-in ends now: every one of this person, or only this browser's."""
    from erpnext_drive_integrations.portal import sso
    if browser is None:
        sso.end_sessions(user)
    else:
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=1 WHERE id=?', (browser,))
    frappe.local.login_manager.logout()
    frappe.db.commit()
    refuse(code, frappe.AuthenticationError, **values)


def here():
    """The access of whoever calls one of our calls; for nobody else, an administrator neither."""
    mine = getattr(frappe.local, 'outside_reader', None)
    if not mine or mine['user'] != frappe.session.user:
        refuse('outside_closed')
    return mine


# ---------- behind the door ----------

def may(doc, ptype=None, user=None, debug=False):
    """has_permission of every kind of record."""
    return not readers.is_outside(user or frappe.session.user)


def rows(user=None, doctype=None):
    """permission_query_conditions of every kind of record."""
    return '1=0' if readers.is_outside(user or frappe.session.user) else ''


def document(doc, method=None, *_args, **_kwargs):
    if frappe.session.user in ('Guest', 'Administrator') or doc.doctype in WRITTEN:
        return
    if readers.is_outside(frappe.session.user):
        refuse('outside_read_only')


def job(method=None, kwargs=None, transaction_type=None):
    if readers.is_outside(frappe.session.user):
        raise frappe.PermissionError('outside_closed')


# ---------- the account ----------

def account(doc, method=None, *args, **_kwargs):
    """User. An outside reader's account holds the one role and nothing else, whoever saves it; nobody else holds that role."""
    ours, outside = bool((doc.flags or {}).get('outside_access')), _known(doc.name)
    if method in ('on_trash', 'before_rename'):
        if outside or any(_known(each) for each in args[:2]):
            refuse('outside_account_fixed')
        return
    if not ours and not outside:
        if any(row.get('role') == rules.ROLE for row in doc.get('roles') or []):
            refuse('outside_account_fixed')
        return
    if not ours and doc.get('enabled') and not (doc.get_doc_before_save() or {}).get('enabled'):
        refuse('outside_account_fixed')     # it is switched on by an approval only
    # Other parts give every new account a role, and Frappe chooses the kind of account by the roles before this runs.
    doc.set('roles', [{'role': rules.ROLE}])
    doc.user_type = 'Website User'
    for field in ('role_profile_name', 'module_profile', 'api_key', 'api_secret', 'new_password', 'mobile_no', 'phone'):
        if doc.meta.has_field(field):
            doc.set(field, None)
    if doc.meta.has_field('role_profiles'):
        doc.set('role_profiles', [])


def _known(user):
    try:
        return str(user or '').lower() in readers.everybody()
    except Exception:  # noqa: BLE001 - in doubt it is one: its account is not changed
        return True


def employee(doc, method=None):
    """Employee: an outside reader is never linked to a staff record, or the staff's rules would open pay and papers for them."""
    if doc.get('user_id') and _known(doc.get('user_id')):
        refuse('outside_account_fixed')


class Kept(Document):
    """Records that only this module writes. A form, an import or a call that saves one is refused, for an administrator too."""

    def validate(self):
        if not self.flags.outside_access or self.doctype == rules.EVENT and not self.is_new():
            refuse('server_only')

    def on_trash(self):
        refuse('server_only')

    def before_rename(self, *_args, **_kwargs):
        refuse('server_only')

    def on_update(self):
        if self.doctype == rules.CASE:
            readers.forget()
