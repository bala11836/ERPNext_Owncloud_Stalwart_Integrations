"""The second check: is the business system's session the person whom the sign-in service let in now? (P198; owner, 27 December
2026.) The setting `signin_person_check`: `off`; `watch` (the default): a difference is only reported to the administrators'
alert inbox, at most once a day for each person, without names of pages; `on`: that session ends and the person signs in again.

**Where the name comes from.** The proxy asks the sign-in service before every ordinary request (forward auth) and writes the
answer into `X-authentik-uid` and `X-authentik-username`. On that route the proxy removes what a browser sent under these
names. Every other route to the business system empties them (tests/test_same_person.py reads every route), and on the open
pages (`OPEN`) nothing is compared at all. Compared is every request that has a browser session of its own (a cookie). A program
with only a token has none. An `Authorization` header beside the cookie changes nothing here: Frappe (v16.63.1, `auth.py`,
`validate_auth`) goes on with the cookie's person when the token is unknown or the header is no token at all. With the header of
a real token the proxy takes the phone app's route, which asks about the token alone and refuses an unknown one.

**What is compared.** The account's own mark (`sub`, one for each account number of the sign-in service), never the e-mail
address: two accounts may share one. A session that has none, made before it was kept, is compared by the sign-in name; one that
has neither is not compared. An unlock of a thin client signs in at the sign-in service only, in a browser of its own: it changes neither
name here, and one by the same account never differs.

**An administrator acting as somebody else** at the sign-in service: the business system signs that person in and cannot see
the administrator behind it. The sign-in service says it in `unformat_acting` (integrations/authentik/login-claim), and
it is decided at the sign-in (`acting`): always reported, to the administrators and the owner, whatever the mode; in `on` refused
before anything is stored. Such a sign-in never ends the person's older computer (sso.on_session_creation) and never leads to a
token of the phone app (mobile.code_created). One that was let in under `watch` ends once the mode is `on`.

**Nobody is locked out by it.** A missing name is no difference. Where the mark differs but the sign-in name is the same, the
sign-in service is set up in two ways (`not_comparable`): nobody's session ends. At most ENDS_AN_HOUR sessions end in an hour; the
others are only reported, and the administrators are told that the limit is reached; one person counts once, and an acting
administrator never. An error compares nothing. Written with AI assistance (Claude).
"""
import frappe

from . import sso

SETTING = 'signin_person_check'
OFF, WATCH, ON = 'off', 'watch', 'on'
OTHER, ACTING, UNSURE, NOT_COMPARABLE = 'other_account', 'acting', 'old_session', 'not_comparable'
LIMIT = 'limit_reached'       # more people differ than may be ended in an hour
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
    if path.rstrip('/') in OPEN or path.startswith('/assets/') or method in [sso.__name__ + '.' + call for call in OPEN_CALLS]:
        return '', ''
    return tuple(str(frappe.get_request_header(name, '') or '').strip() for name in ('X-Authentik-Uid', 'X-Authentik-Username'))


def difference(record):
    """Why this session is not the person at the sign-in service, as a code, or None: the same, or nothing to compare."""
    kept = {key: record[key] if key in record.keys() else None for key in ('sub', 'signin_name', 'acting')}
    if kept['acting']:
        return ACTING
    uid, name = named()
    if not uid and not name:
        return None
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


def _may_end(user):
    """Not more than ENDS_AN_HOUR people in an hour: a mistake in the set-up must never sign everybody out. Each counts once, so
    nobody uses it up for the others."""
    import time
    hour = int(time.time()) // 3600
    key, person = f'p198:same-person-ends:{hour}', sso.digest(user)
    people = list(frappe.cache.get_value(key) or [])
    if person in people:
        return True
    if len(people) >= ENDS_AN_HOUR:
        if _once(f'p198:same-person-limit:{hour}', 3600):
            _tell('', LIMIT)
        return False
    frappe.cache.set_value(key, [*people, person], expires_in_sec=3600)
    return True


def _tell(user, code):
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, code=code)


def _tell_daily(user, code):
    """At most once a day for each person and code: one difference never hides another."""
    who = '' if code == NOT_COMPARABLE else user       # one line for everybody: it is the set-up, not a person
    if _once('p198:same-person:' + sso.digest(f'{who}|{code}'), DAY):
        _tell(who, code)


def acting(user, claims):
    """At a sign-in, before anything is stored: whether an administrator of the sign-in service acts as this person. Always
    reported (once a day for each person); in the mode `on` refused. Without a cache or a setting it is reported and let in."""
    if (claims or {}).get(sso.ACTING_CLAIM) is not True:
        return False
    try:
        _tell_daily(user, ACTING)
    except Exception:  # noqa: BLE001
        try:
            _tell(user, ACTING)
        except Exception:  # noqa: BLE001
            frappe.log_error(title='signin_person_differs', message=f'{user}: {ACTING}')
    try:
        refuse = mode() == ON
    except Exception:  # noqa: BLE001
        refuse = False
    if refuse:
        frappe.local.response['code'] = ACTING      # no text is agreed for it: the nearest one, and the code
        raise frappe.AuthenticationError('This identity is not approved')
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
        end = how == ON and (code == ACTING or code == OTHER and _may_end(record['user']))
        _tell_daily(record['user'], code)
        return end
    except Exception:  # noqa: BLE001 - this check never stands in anybody's way
        return False


def report(user, code):
    """Background job: one line in the administrators' alert inbox. No text is agreed for it yet, so the code stands there. That an
    administrator acted as somebody goes to the owner too, also when it was the owner."""
    from erpnext_drive_integrations.custom_hr import app_settings, ownership
    said = f'{user or "-"}: {code}'
    if code == ACTING and not ownership.tell(ownership.users(), None, said=f'signin_{said}'):
        said += ', owner_not_told'
    app_settings.alert('signin-person-' + sso.digest(f'{user}|{code}')[:16], 'signin_person_differs', said)
    frappe.db.commit()
