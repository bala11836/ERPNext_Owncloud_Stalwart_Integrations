"""The second check: is the business system's session the person whom the sign-in service let in now? (P198; owner, 27 December
2026: "ofcourse yes", on in production from day one.) The setting `signin_person_check`: `on` (the default): that session ends and
the person signs in again; `watch`: a difference is only reported to the administrators' alert inbox, at most once a day for each
person, without names of pages, for the test site until a clean run there (`check`); `off`. Only the owner sets it lower, and the
owner and the administrators are told (`lowered`).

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

**An administrator acting as somebody else** at the sign-in service (owner, 27 December 2026: "yes, always refuse and tell me"):
the claim `unformat_acting` says it (integrations/authentik/login-claim). Such a sign-in is refused whatever the setting says,
in `sso.callback`, before a session, a token of the phone app or anything of the person is stored, so it ends nobody's session
either (`refuse_acting`). The administrator reads why; the owner is told by mail and in the Desk's fixed place (`news`), the
other administrators in the alert inbox. The same again within REPEAT seconds is told once. Drive, mail and
chat are refused at the sign-in service (browser-block/, `acting`), and the owner hears of it within the hour:
`check` says whether the sign-in service sends the claim at all.

**Nobody is locked out by it.** A missing name is no difference. Where the mark differs but the sign-in name is the same, the
sign-in service is set up in two ways (`not_comparable`): nobody's session ends. At most ENDS_AN_HOUR people's sessions end in an hour and
ENDS_A_DAY in 24 hours; the others are only reported. The administrators are told that a limit is reached, the owner too at the day's, at once; one person counts once. An error compares nothing. Written with AI assistance (Claude).
"""
import frappe

from . import sso

SETTING = 'signin_person_check'
OFF, WATCH, ON = 'off', 'watch', 'on'
OTHER, UNSURE, NOT_COMPARABLE = 'other_account', 'old_session', 'not_comparable'
LIMIT = 'limit_reached'       # more people differ than may be ended in an hour
DAY_LIMIT = 'signin_person_check_day_limit'     # the same for a day: the owner is told at once
OPEN = ('/login', '/signed-out', '/signed-in', '/mail-signed-in', '/chat-signed-in')
OPEN_CALLS = ('start_signin', 'finish_logout', 'session_status', 'backchannel')
ENDS_AN_HOUR = 5
ENDS_A_DAY = 10               # so a mistake that goes on for hours cannot sign everybody out five at a time
DAY = 86400
BY_CLAIM = 'unformat_acting_by'       # {"name", "username"} of that administrator
REPEAT = 600                          # the same administrator as the same person: told once in this time
NEWS_DAYS = 30                        # so long the owner's notice stands in the Desk when it is not read
JOB = 'erpnext_drive_integrations.portal.same_person.report'
TELL_JOB = 'erpnext_drive_integrations.portal.same_person.tell'
LOWERED = 'signin_person_check_lowered'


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
    kept = {key: record[key] if key in record.keys() else None for key in ('sub', 'signin_name')}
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
    """Not more than ENDS_AN_HOUR people in an hour and ENDS_A_DAY in a day: a mistake in the set-up must never sign everybody out.
    Each counts once, so nobody uses it up for the others. The day is counted in the registry: emptying the cache does not begin it again."""
    now, person = _now(), sso.digest(user)
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS person_ends (site TEXT NOT NULL, person TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(site, person))')
        db.execute('DELETE FROM person_ends WHERE at<=?', (now - DAY,))
        ended = {row['person']: row['at'] for row in db.execute('SELECT person, at FROM person_ends WHERE site=?', (frappe.local.site,))}
        full = LIMIT if sum(at > now - 3600 for at in ended.values()) >= ENDS_AN_HOUR else None
        full = DAY_LIMIT if len(ended) >= ENDS_A_DAY else full
        if person in ended or not full:
            db.execute('INSERT OR IGNORE INTO person_ends(site, person, at) VALUES(?,?,?)', (frappe.local.site, person, now))
            return True
    if _once('p198:same-person-' + full, DAY if full == DAY_LIMIT else 3600):
        _tell('', full)
    return False


def _tell(user, code):
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, code=code)


def _tell_daily(user, code):
    """At most once a day for each person and code: one difference never hides another."""
    who = '' if code == NOT_COMPARABLE else user       # one line for everybody: it is the set-up, not a person
    if _once('p198:same-person:' + sso.digest(f'{who}|{code}'), DAY):
        _tell(who, code)


def ends(record):
    """Looks at this request. True: this session ends (only in the mode `on`). An error is no difference."""
    try:
        how = mode()
        if how not in (WATCH, ON):
            return False
        code = difference(record)
        if not code:
            return False
        end = how == ON and code == OTHER and _may_end(record['user'])
        _tell_daily(record['user'], code)
        return end
    except Exception:  # noqa: BLE001 - this check never stands in anybody's way
        return False


def report(user, code):
    """Background job: one line in the administrators' alert inbox, and one for `check`. No text is agreed for it yet, so the
    code stands there."""
    from erpnext_drive_integrations.custom_hr import app_settings
    _differences('INSERT INTO person_differences(site, at, code) VALUES(?,?,?)', frappe.local.site, _now(), code)
    said = f'{user or "-"}: {code}'
    app_settings.alert('signin-person-' + sso.digest(f'{user}|{code}')[:16], 'signin_person_differs', said)
    if code == DAY_LIMIT:
        from erpnext_drive_integrations.custom_hr import ownership
        ownership.tell(ownership.users(), code, line=code)
    frappe.db.commit()


def _now():
    import time
    return int(time.time())


def _differences(query, *values):
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS person_differences (site TEXT NOT NULL, at INTEGER NOT NULL, code TEXT NOT NULL)')
        return db.execute(query, values).fetchall()


def lowered(how):
    """The owner set the check to `how`: below `on` the owner and the administrators are told, and the alert stands until it is on
    again. No text is agreed for it yet, so the code and the value stand there."""
    from erpnext_drive_integrations.custom_hr import app_settings, ownership
    said = f'{LOWERED}: {how}'
    app_settings.alert('signin-person-check-lowered', said, '', 'resolved' if how == ON else 'open')
    if how != ON:
        ownership.tell(ownership.users(), LOWERED, line=said)


# ---------- an administrator acting as somebody else ----------

def _tries(query, *values):
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS acting_tries (id TEXT PRIMARY KEY, site TEXT NOT NULL, user TEXT NOT NULL, by_user TEXT NOT NULL,'
                   ' at INTEGER NOT NULL, text TEXT NOT NULL, told INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0)')
        return db.execute(query, values).fetchall()


def refuse_acting(user, claims):
    """At a sign-in, before anything of it is stored. Whatever fails around it, the sign-in is refused."""
    if (claims or {}).get(sso.ACTING_CLAIM) is not True:
        return
    from erpnext_drive_integrations.custom_hr import owner_rules, ownership
    from . import browser_block
    name = user
    try:
        name = ownership.full_name(user)
        keep_acting(user, name, claims.get(BY_CLAIM))
    except Exception:  # noqa: BLE001
        frappe.log_error(title='An administrator who acted as somebody was refused, the owner was not told', message=user)
    browser_block.answer(browser_block.page_of(owner_rules.text('acting_refused', name=name)), 403)


def keep_acting(user, name, by, at=None):
    """One refused try, for the owner. `at`: when it was refused at the sign-in service, which is read again every hour: each stands once."""
    import secrets
    import time
    from datetime import timedelta

    from frappe.utils import now_datetime
    from erpnext_drive_integrations.custom_hr import owner_rules
    by = by if isinstance(by, dict) else {}
    word = lambda key: ''.join(c for c in str(by.get(key) or '') if c.isprintable()).strip()[:80]
    username, now = word('username'), int(time.time())
    if at is not None and not now - NEWS_DAYS * DAY < at <= now + 60:
        return
    when = now if at is None else at
    here = now_datetime() - timedelta(seconds=now - when)
    if _tries('SELECT 1 FROM acting_tries WHERE site=? AND user=? AND by_user=? AND at>? AND at<?', frappe.local.site, user, username, when - REPEAT, when + REPEAT):
        return
    text = owner_rules.text('notice_acting_refused', by=word('name') or username or '?', name=name, day=f'{here.day} {here:%B}', time=f'{here:%H:%M}')
    _tries('INSERT INTO acting_tries(id,site,user,by_user,at,text) VALUES(?,?,?,?,?,?)', secrets.token_hex(16), frappe.local.site, user, username, when, text)
    try:
        frappe.enqueue(TELL_JOB, queue='short', enqueue_after_commit=False)
    except Exception:  # noqa: BLE001 - `tell` runs every minute as well
        pass


def tell():
    """Every minute, and at once by a job: what the owner has not been mailed yet, and the administrators' alert inbox. The owner's
    mail is tried for a day; the notice in the Desk does not depend on it."""
    import html
    import time
    from erpnext_drive_integrations.custom_hr import app_settings, ownership
    now = int(time.time())
    for row in _tries('SELECT * FROM acting_tries WHERE site=? AND told=0 ORDER BY at', frappe.local.site):
        with sso.registry() as db:      # the job and the minute's run at once: one of them mails
            if db.execute('UPDATE acting_tries SET told=2 WHERE id=? AND told=0', (row['id'],)).rowcount != 1:
                continue
        sent = 0
        for owner in ownership.users():
            try:
                frappe.sendmail(recipients=[owner], subject=row['text'], message=html.escape(row['text']), delayed=True)
                sent += 1
            except Exception:  # noqa: BLE001
                frappe.log_error(title='The owner could not be mailed about a refused sign-in')
        app_settings.alert('signin-acting-' + sso.digest(f"{row['user']}|{row['by_user']}")[:16], row['text'][:140], '')
        frappe.db.commit()
        _tries('UPDATE acting_tries SET told=? WHERE id=?', int(bool(sent) or now - row['at'] > DAY), row['id'])
    _tries('DELETE FROM acting_tries WHERE told!=0 AND at<?', now - NEWS_DAYS * DAY)


@frappe.whitelist(methods=['GET'])
def news():
    """What the Desk's fixed place tells the owner, until `seen`: `{ok, news: [{id, event: 'acting_refused', text}]}`; `ok: false` for
    everybody else, who need not ask again."""
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner():
        return {'ok': False, 'news': []}
    rows = _tries('SELECT id, text FROM acting_tries WHERE site=? AND seen=0 ORDER BY at DESC LIMIT 20', frappe.local.site)
    return {'ok': True, 'news': [{'id': row['id'], 'event': 'acting_refused', 'text': row['text']} for row in rows]}


@frappe.whitelist(methods=['POST'])
def seen(id=None):
    """The owner has read one of `news`. Anything else changes nothing; the answer is the same."""
    from erpnext_drive_integrations.custom_hr import access
    if access.is_owner() and isinstance(id, str):
        _tries('UPDATE acting_tries SET seen=1 WHERE site=? AND id=?', frappe.local.site, id)
    return {'ok': True}


def check():
    """From the server (`bench execute`): `clean` must be true before a release. The sign-ins of the last day, and how many came
    without the claim; it must be 0: otherwise the sign-in service's tool (login-claim) was not applied anew, and nobody acting as
    somebody else is refused. `differences`: what the comparison found in the last seven days, by code; `old_session` (signed in
    before this release) harms nothing, any other is looked at before the release. A site where it is off, or where nobody signed
    in, shows nothing, so it is not clean."""
    with sso.registry() as db:
        rows = db.execute('SELECT acting FROM sessions WHERE site=? AND created>?', (frappe.local.site, _now() - DAY)).fetchall()
    found, how, without = {}, mode(), sum(row['acting'] is None for row in rows)
    for row in _differences('SELECT code FROM person_differences WHERE site=? AND at>?', frappe.local.site, _now() - 7 * DAY):
        found[row['code']] = found.get(row['code'], 0) + 1
    return {'clean': how in (WATCH, ON) and bool(rows) and not without and not set(found) - {UNSURE}, 'setting': how, 'sign_ins': len(rows),
            'without_the_claim': without, 'differences': found}
