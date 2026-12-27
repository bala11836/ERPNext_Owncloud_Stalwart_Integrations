"""The second check: is the business system's session the person whom the sign-in service let in now? (P198; owner, 27 December
2026.) The setting `signin_person_check`: `off`; `watch` (the default): a difference is only reported to the administrators'
alert inbox, at most once a day for each person, without names of pages; `on`: that session ends and the person signs in again.

**Where the name comes from.** The proxy asks the sign-in service before every ordinary request (forward auth) and writes the
answer into `X-authentik-uid` and `X-authentik-username`. On that route the proxy removes what a browser sent under these
names. Every other route to the business system empties them (tests/test_same_person.py reads every route), and on the open
pages (`OPEN`) nothing is compared at all. The phone app and other programs come with a token of their own: that token says who
they are, there is no second name to compare, so nothing is compared.

**What is compared.** The account's own mark (`sub`, one for each account number of the sign-in service), never the e-mail
address: two accounts may share one. A session that has none, made before it was kept, is compared by the sign-in name; one that
has neither is not compared. An unlock of a thin client signs in at the sign-in service only, in a browser of its own: it changes neither
name here, and one by the same account never differs.

**An administrator acting as somebody else** at the sign-in service: the business system signs that person in and cannot see
the administrator behind it. The sign-in service says it in `unformat_acting` (integrations/authentik/login-claim); it
counts as a difference.

**Nobody is locked out by it.** A missing name is no difference. Where the mark differs but the sign-in name is the same, the
sign-in service is set up in two ways (`not_comparable`): nobody's session ends. At most ENDS_AN_HOUR sessions end in an hour; the
others are only reported. An error compares nothing. Written with AI assistance (Claude).
"""
import frappe

from . import sso

SETTING = 'signin_person_check'
OFF, WATCH, ON = 'off', 'watch', 'on'
OTHER, ACTING, UNSURE, NOT_COMPARABLE = 'other_account', 'acting', 'old_session', 'not_comparable'
OPEN = ('/login', '/signed-out', '/signed-in', '/mail-signed-in', '/chat-signed-in')
OPEN_CALLS = ('start_signin', 'finish_logout', 'session_status', 'backchannel')
ENDS_AN_HOUR = 5
DAY = 86400
JOB = 'erpnext_drive_integrations.portal.same_person.report'


def mode():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(SETTING)


def named():
    """(the account's mark, its sign-in name) as the proxy says it for this request; ('', '') where it says nothing."""
    path = frappe.request.path
    method = sso.method_of(path) or ''
    if path.rstrip('/') in OPEN or path.startswith('/assets/') or method in [sso.__name__ + '.' + call for call in OPEN_CALLS] \
            or frappe.get_request_header('Authorization'):
        return '', ''
    return tuple(str(frappe.get_request_header(name, '') or '').strip() for name in ('X-Authentik-Uid', 'X-Authentik-Username'))


def difference(record):
    """Why this session is not the person at the sign-in service, as a code, or None: the same, or nothing to compare."""
    uid, name = named()
    if not uid and not name:
        return None
    kept = {key: record[key] if key in record.keys() else None for key in ('sub', 'signin_name', 'acting')}
    if kept['acting']:
        return ACTING
    same_name = kept['signin_name'].casefold() == name.casefold() if kept['signin_name'] and name else None
    if kept['sub'] and uid:
        if kept['sub'] == uid:
            return None
        return UNSURE if same_name is None else NOT_COMPARABLE if same_name else OTHER
    return OTHER if same_name is False else None


def _once(key, seconds):
    """Whether this is the first time; without a cache never: then nothing is reported or ended."""
    if frappe.cache.get_value(key):
        return False
    frappe.cache.set_value(key, 1, expires_in_sec=seconds)
    return True


def _may_end():
    """Not more than ENDS_AN_HOUR in an hour: a mistake in the set-up must never sign everybody out."""
    import time
    key = f'p198:same-person-ends:{int(time.time()) // 3600}'
    count = int(frappe.cache.get_value(key) or 0)
    if count >= ENDS_AN_HOUR:
        return False
    frappe.cache.set_value(key, count + 1, expires_in_sec=3600)
    return True


def ends(record):
    """Looks at this request. True: this session ends (only in the mode `on`). An error is no difference."""
    try:
        how = mode()
        if how not in (WATCH, ON):
            return False
        code = difference(record)
        if not code:
            return False
        end = how == ON and code in (OTHER, ACTING) and _may_end()
        who = '' if code == NOT_COMPARABLE else record['user']       # one line for everybody: it is the set-up, not a person
        if _once('p198:same-person:' + sso.digest(who), DAY):
            frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=who, code=code)
        return end
    except Exception:  # noqa: BLE001 - this check never stands in anybody's way
        return False


def report(user, code):
    """Background job: one line in the administrators' alert inbox. No text is agreed for it yet, so the code stands there."""
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.alert('signin-person-' + sso.digest(user)[:16], 'signin_person_differs', f'{user or "-"}: {code}')
    frappe.db.commit()
