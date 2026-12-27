"""API keys: a key signs a program in with no passkey, no phone and no gate, so none of the browser block's rules would hold for it
(P198). Only an account that the owner named in the setting `api_key_accounts` may have one; never a person's, an administrator's or the
owner's. Refused, and told to the owner: a new key on any other account, whoever makes it and however it is saved (`guard`, User
validate), and a request signed in with one, also with a key from before this rule or one written around the account's record
(`check_request`, after Frappe signed the caller in). Taking a key away is always allowed. A new or renewed key of a named account
comes from the owner or the server's command line only: whoever makes it holds it. Refused tries and new keys stand in the record of
administrators, and the owner is told of both.

Outside the list: the test-report reader, whom the server's own configuration names (phone_app/test_reports.py guards that account), and
the load test's made-up accounts on a marked test copy. `with_a_key` lists who has one, before a release. Written with AI assistance
(Claude).
"""
import frappe

SETTING = 'api_key_accounts'
PERSON, NOT_NAMED = 'api_key_person', 'api_key_not_named'
OWNER_ONLY, MADE = 'api_key_owner_only', 'api_key_made'
SCHEMES = ('basic', 'token')          # what Frappe takes for an API key (v16.63.1, auth.py); the phone app's is `bearer`
JOB = 'erpnext_drive_integrations.custom_hr.api_keys.report'
READER = 'phone_report_reader'          # site config: test_reports.READER_KEY
LOAD_TEST = 'fake-load-supervisor'      # load_test.PREFIX
DAY = 86400


def named():
    from erpnext_drive_integrations.custom_hr import app_settings
    try:
        return app_settings.value(SETTING) or []
    except Exception:  # noqa: BLE001 - what cannot be read names nobody
        return []


def of_a_person(user):
    """Whether this is somebody's own account: an employee's, an administrator's, the owner's or a built-in one."""
    from erpnext_drive_integrations.custom_hr import administrators, owner_rules, ownership
    return (user in administrators.BUILT_IN or administrators.ADMIN_ROLE in frappe.get_roles(user)
            or owner_rules.among(user, ownership.users())
            or bool(frappe.get_all('Employee', filters={'user_id': user}, pluck='name', limit=1)))


def _outside_the_list(user):
    if user and user == frappe.conf.get(READER):
        return True
    if not str(user).startswith(LOAD_TEST):
        return False
    from erpnext_drive_integrations.custom_hr import face_phone
    return str(user).endswith('@' + face_phone.QA_DOMAIN) and face_phone.test_copy()


def why_not(user):
    """Why this account may have no API key, as a code, or None."""
    from erpnext_drive_integrations.custom_hr import owner_rules
    if _outside_the_list(user):
        return None
    if of_a_person(user):
        return PERSON
    return None if owner_rules.among(user, named()) else NOT_NAMED


def _new(doc, before, field):
    now = str(doc.get(field) or '')
    if not now or field == 'api_secret' and not now.strip('*'):       # Frappe's mask of an unchanged secret
        return False
    return now != str((before.get(field) if before else '') or '')


def guard(doc, method=None):
    """User validate."""
    before = None if doc.is_new() else doc.get_doc_before_save()
    if not (_new(doc, before, 'api_key') or _new(doc, before, 'api_secret')):
        return
    user = doc.name or doc.get('email')
    from erpnext_drive_integrations.admin_record import service
    from erpnext_drive_integrations.custom_hr import access, ownership
    code = why_not(user) or (None if ownership.console() or access.is_owner() else OWNER_ONLY)
    if code:
        service.refused('owner', 'User', user, code=code, call='api_key')
        refuse(code, user, frappe.PermissionError)
    if not ownership.console():
        service.note('change', 'other', 'api_key', 'User', user, code=MADE)
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=True, code=MADE, user=user, by=frappe.session.user)


def check_request():
    """auth_hooks: after Frappe signed the caller in."""
    scheme, _, rest = str(frappe.get_request_header('Authorization', '') or '').strip().partition(' ')
    user = frappe.session.user
    if scheme.lower() not in SCHEMES or not rest or user in (None, '', 'Guest'):
        return
    code = why_not(user)
    if code:
        refuse(code, user, frappe.AuthenticationError)


def refuse(code, user, error):
    """The caller reads the nearest agreed text; the code stands beside it."""
    from erpnext_drive_integrations.custom_hr import owner_rules
    from erpnext_drive_integrations.portal import sso
    by = frappe.session.user
    key = 'p198:api-key:' + sso.digest(f'{by}|{user}|{code}')
    try:
        if not frappe.cache.get_value(key):
            frappe.cache.set_value(key, 1, expires_in_sec=DAY)
            frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, code=code, user=user, by=by)     # this request rolls back
    except Exception:  # noqa: BLE001 - refused all the same
        frappe.log_error(title='A refused API key was not told to the owner')
    frappe.local.response['code'] = code
    frappe.throw(owner_rules.text('not_allowed'), error)


def report(code, user, by):
    """Background job: the owner hears of it. No text is agreed yet, so the code stands there."""
    from erpnext_drive_integrations.custom_hr import app_settings, ownership
    from erpnext_drive_integrations.portal import sso
    said = f'{code}: {by}, {user}'
    app_settings.alert('api-key-' + sso.digest(f'{by}|{user}|{code}')[:16], code, said)
    ownership.tell(ownership.users(), code, line=said)      # Frappe commits when the job ends


def with_a_key():
    """From the server (`bench execute`), before a release: the accounts that have a key today and why each would be refused."""
    rows = frappe.get_all('User', filters={'api_key': ['is', 'set']}, fields=['name', 'enabled'], order_by='name')
    return [{'user': row['name'], 'enabled': bool(row['enabled']), 'refused': why_not(row['name'])} for row in rows]
