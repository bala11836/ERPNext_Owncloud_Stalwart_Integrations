"""Full rights in the sign-in service, only when they are needed (owner, 27 December 2026; P28).

Nobody holds them in daily work. An administrator asks with a reason (`ask`); the owner answers on the key phone (`decide`, or the
app's "Confirm a change from the computer": `question`); the administrator signs in once more at the sign-in service with their own
passkey and has full rights there for `full_rights_minutes`. The end is a fixed time in that session, kept by the sign-in service
itself (integrations/authentik/full-rights), so it also comes when this system is down.

This side signs the approval (Ed25519; the key comes from the site's own encryption key and never leaves it) and, every five minutes,
* ends what is over, was opened by nobody here, or whose administrator was removed or paused, and has the rest cleaned up there;
* writes down a window that was opened with the server's command, and tells the owner;
* after each window tells the owner what was done in it, what was found and taken back, and whether the rules of the full rights
  themselves were changed. Then it asks `content_guard` for its comparison at once.

What stands on the account there can be rewritten by whoever has the rights. So this system counts itself how long full rights are open
without a break, whatever number, state or list the account shows, and ends whatever is open at the limit; a window that takes the place of
another one ends with it; and that nobody else may have full rights (after the move) is remembered here.

A window can be used once, within 30 minutes of the approval. It is never made longer: the administrator asks again.

In the Windows client it is used inside our own window (owner, 28 December 2026). The Desk there says every minute that it is still in front of
the person (`space`), and the window ends with that Desk: at its sign-out (`signed_out`), or when nothing was heard for `SILENT_MINUTES`. One that is
used in a plain browser or was opened on the server has no such Desk, and ends by its time alone.
"""
import base64
import datetime
import hashlib
import json
import re
import urllib.parse

import frappe

from erpnext_drive_integrations.custom_hr import full_rights_texts as texts
from erpnext_drive_integrations.custom_hr import owner_rules, ownership, signin_service

DOCTYPE = 'Full Rights Window'
PAGE = 'full_rights'            # what computer_changes calls such a question
APPLICATION = 'full-rights-commands'
ACCOUNT = 'full-rights'
STATE = 'unformat_full_rights'
SETTING = 'full_rights_minutes'
LEAST, MOST = 10, 60            # the sign-in service refuses anything else
START_MINUTES = 30              # as there: an approval nobody used by then is over
WAITS_HOURS = 24                # a question nobody answered ends
WAITING, OPEN, REFUSED, ENDED = 'Waiting', 'Open', 'Refused', 'Ended'
SILENT = ('login', 'logout', 'login_failed', 'authorize_application')   # signing in is no act
LINES = 200
CHANGED = 'changed'
MOVED = 'full_rights_moved'     # in the database: nobody but the account has full rights there; `forget_move` after the way back
UNTIL = 'full_rights_until'     # in the database: full rights are open without a break, and by then they are ended
KEPT = 'full_rights_kept'       # in the database: warnings the owner did not get yet, and what the others were told instead
KEEPS = 20                      # so many of each kind
LATE = 'full_rights_late'       # in the database: when the owner was last told of an end nobody saw, of a window without a record here
UNSURE = 'full_rights_unsure'   # in the cache, which a refusal does not undo: the approval whose answer was lost, while nobody knows whether it opened
TOLD = 'full_rights_others'     # in the database: whom the owner was told of (`ownership.tell_once`)
SILENT_MINUTES = 5              # a Desk that has the space open says so every minute; after this it counts as gone (a crash, sleep, a sign-in that ended).
                                # A network that stands still for 3 minutes ends nothing: a minute before it, 3, and a new try with its answer after it
JOB = 'erpnext_drive_integrations.custom_hr.full_rights.end_wanted'
LOOKED = 'full_rights_looked'   # in the database: the last five-minute look. After a longer break of ours a silent Desk gets one more look first
REST_MINUTES = 8


class StillOpen(signin_service.Unavailable):
    """The sign-in service said yes and full rights are open all the same."""


def refuse(code, exc=None, text=None):
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(text or texts.text(code), code, exc or frappe.PermissionError)


# ---------- the signature ----------

def _key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(ownership._secret('full-rights').digest())


def public_key():
    """For the profiles of integrations/authentik/full-rights and of the invitations. No secret."""
    from cryptography.hazmat.primitives import serialization
    raw = _key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def _sign(*parts):
    return base64.b64encode(_key().sign(json.dumps(list(parts), separators=(',', ':')).encode())).decode()


def site():
    """In everything that is signed: a test site made from a copy of this one holds the same key."""
    return str(frappe.local.site)


def proof(kind, case, uuid, minutes, issued):
    return _sign('unformat-full-rights-2', site(), kind, case, uuid, minutes, issued)


def texts_agreed():
    """For the profile of integrations/authentik/full-rights, which refuses the move without it. Empty while the owner has not agreed the texts."""
    return _sign('unformat-full-rights-texts-2', site()) if texts.AGREED else ''


def invitation_proof(name, user_id, email, flow, expires, attempts=1):
    """For `fixed_data.erp_proof` of an invitation this system makes itself (native_recovery.may_invite); `expires`: whole seconds since 1970.
    For somebody without the phone app: their passkey is renewed after the HR executive saw their ID and the two said yes, and nobody needs
    full rights for it. What carries that out calls this after the second yes; nothing here does."""
    return _sign('unformat-invitation-2', site(), name, str(user_id), email, flow, int(expires), int(attempts))


def outside_proof(text):
    """For one call of portal/outside_signin.py about an outside reader (integrations/authentik/outside-reader, `heard`)."""
    return _sign('unformat-outside-1', site(), text)


# ---------- the sign-in service ----------

def _command(kind, case, uuid='', minutes=0):
    issued = int(ownership.now().timestamp())
    query = urllib.parse.urlencode({'kind': kind, 'id': case, 'person': uuid, 'minutes': minutes, 'issued': issued,
                                    'proof': proof(kind, case, uuid, minutes, issued)})
    answer = signin_service._client_call('GET', f'core/applications/{APPLICATION}/check_access/?{query}') or {}
    if answer.get('passing') is not True:
        raise signin_service.Refused('refused')


def standing():
    """What the sign-in service says about its account: {'state', 'id', 'done', ...}; None when it is not set up there."""
    rows = (signin_service._client_call('GET', 'core/users/?' + urllib.parse.urlencode({'username': ACCOUNT})) or {}).get('results')
    if not isinstance(rows, list):
        raise signin_service.Unavailable('The full-rights account could not be read.')
    row = next((r for r in rows if r.get('username') == ACCOUNT), None)
    if row is None:
        return None
    state = _dict(row.get('attributes')).get(STATE)
    state = dict(state) if isinstance(state, dict) else {}
    done = state.get('done')
    state['done'] = [each for each in done if isinstance(each, dict)] if isinstance(done, list) else []
    return state | ({'switched_on': True} if row.get('is_active') is True else {})


def _dict(value):
    """What stands there may have any form."""
    return value if isinstance(value, dict) else {}


def _runs(kept):
    return bool(kept) and kept.get('state') in ('open', 'used')


def _on(kept):
    return _runs(kept) or bool(kept.get('switched_on'))


def _shown(kept):
    """The number of a window there, as `number_of` of its own rules makes it: an odd one must not make the end impossible."""
    value = kept.get('id')
    if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9._-]{1,64}', value):
        return value
    return 'odd-' + hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:32]


def _moment(value):
    """A moment from the account there, or None: whoever has the rights can write any text, also one that no other time zone can show or
    that this database cannot keep."""
    try:
        found = ownership.when(value)
        return found if found and 2000 <= found.astimezone(datetime.timezone.utc).year < 9000 else None
    except (AttributeError, OverflowError, TypeError, ValueError):
        return None


def _site_time(value):
    return ownership.shown(value) if _moment(value) else None


def _outside(kept):
    """Whether a running window has times that no approval and no command gives. What cannot be read is outside."""
    lasts, start, end = kept.get('minutes'), _moment(kept.get('start_by')), _moment(kept.get('until'))
    slack = ownership.now() + datetime.timedelta(minutes=1)
    if type(lasts) is not int or not LEAST <= lasts <= MOST or start is None or start > slack + datetime.timedelta(minutes=START_MINUTES):
        return True
    return kept.get('state') == 'used' and (end is None or end > slack + datetime.timedelta(minutes=lasts))


def _moved():
    return str(frappe.db.get_global(MOVED) or '') == '1'


def _others():
    """Everybody but the account who has full rights there, also through a group in a group: {account: name}."""
    return dict(sorted((str(r.get('username')), str(r.get('name') or r.get('username'))) for r in _pages('core/users/?include_groups=false&page_size=100') if r.get('is_superuser') and r.get('username') != ACCOUNT))


def _watch_the_others():
    """After the move, while no window is open: nobody else may have full rights. The owner is told once of each change."""
    found = _others()
    if not found:
        frappe.db.set_global(TOLD, None)
        return
    lists = {_digest(part): [found[who] for who in part] for part in _tens(list(found))}
    book = _stored(TOLD)
    ownership.tell_once(book, lists, lambda key, mail: _warn('notice_full_rights_others', f'others:{key}', [*found, *found.values()], mail=mail, names=lists[key]))
    frappe.db.set_global(TOLD, json.dumps(book))


def _tens(names):
    """A long list comes in several notices, so that no name is left out and none is cut off."""
    return [names[at:at + 10] for at in range(0, len(names), 10)]


def _look_for_the_move():
    """Remembered as soon as nobody but the account has full rights there. Nobody loses anything by it: there is nobody else."""
    only = lambda path: [r.get('username') for r in _pages(path) if r.get('is_superuser')] == [ACCOUNT]
    # The first question is short; the second also sees rights that come through a group in a group.
    if not _moved() and only('core/users/?is_superuser=true&page_size=100') and only('core/users/?include_groups=false&page_size=100'):
        frappe.db.set_global(MOVED, '1')
        ownership.record('Nobody holds full rights in the sign-in service in daily work any more')


def forget_move():
    """On the server, after `back(receipt)` of integrations/authentik/full-rights: until then no window opens here, and the owner is told
    who has full rights. Nobody loses rights by it: the sign-in service itself knows of the way back."""
    if _others():
        frappe.db.set_global(MOVED, None)
        ownership.record('Administrators hold full rights in the sign-in service in daily work again')
        return 'forgotten'
    return 'not forgotten: nobody else has full rights in the sign-in service; run back(receipt) there first'


def administers(account):
    """Whether this person is an administrator, once the sign-in service no longer shows it by their full rights."""
    return _moved() and owner_rules.among(account, (ownership.readable() or {}).get('admins') or ())


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _pages(path):
    """Every row of a list there. Raises Unavailable."""
    from erpnext_drive_integrations.custom_hr import content_guard
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        return content_guard._rows(signin_service.client(), path)
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None


def _rules():
    """A digest of the texts that keep the end: a person with full rights could change them."""
    rows = _pages('policies/expression/?page_size=100')
    ours = {str(r.get('name')): str(r.get('expression')) for r in rows if str(r.get('name')).startswith(ACCOUNT)}
    return _digest(ours) if ours else ''


# ---------- the administrator ----------

def ask(reason):
    """An administrator asks on their own computer, signed in there with the key phone, as the owner does for the yes. Nothing opens; the owner is told."""
    from erpnext_drive_integrations.custom_hr import personal_window
    user, reason = personal_window._at_the_computer(), personal_window._reason(reason)
    if any(row.state in (WAITING, OPEN) for row in _rows({'administrator': user})):
        refuse('case_waits_already', frappe.ValidationError)
    doc = frappe.get_doc({'doctype': DOCTYPE, 'state': WAITING, 'administrator': user, 'reason': reason})
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    _note('change', doc.name)
    if not _moves_data(user):
        _say(ownership.users(), 'notice_full_rights_asked', name=ownership.full_name(user), reason=reason)
    return {'code': 'done', 'case': doc.name}


def mine():
    """An administrator's own questions and windows, newest first. `line`: what the page says of one; `address`: where an approved one is opened."""
    from erpnext_drive_integrations.custom_hr import personal_window
    return {'cases': [_public(row) | _left(row) | {'line': _mine_line(row)} for row in _rows({'administrator': personal_window._administrator(frappe.session.user)})],
            'texts': dict(texts.SCREEN), 'address': _address()}


def may_open(user):
    """The page /full-rights and its entry in the Desk: an administrator who is not paused, and the owner. Every call asks again."""
    from erpnext_drive_integrations.custom_hr import access
    return {'administrator': _counts(user), 'owner': access.is_owner(user) is True}


def _address():
    """The page of the sign-in service where the administrator uses their passkey; None while its address is not set."""
    from erpnext_drive_integrations.portal import sso
    try:
        parts = urllib.parse.urlsplit(sso.issuer())
    except frappe.AuthenticationError:
        return None
    return f'{parts.scheme}://{parts.netloc}/if/flow/{ACCOUNT}/'


def _left(row):
    """The seconds left of a window that is used, so that a wrong clock on a computer counts right. The first look after its beginning may be five
    minutes late (`tick`); until then None."""
    end = _of_the_site(row.ends_at) if row.state == OPEN and row.used_at and row.ends_at else None
    return {'left_s': max(0, int((end - ownership.now()).total_seconds())) if end else None}


def _of_the_site(value):
    return frappe.utils.get_datetime(str(value)).replace(tzinfo=ownership.zone())


def _mine_line(row):
    """None where nothing is agreed: taken back, or nobody answered. An end stays on the page for a day."""
    if row.state == WAITING:
        return texts.SCREEN['asked']
    if row.state == OPEN:
        return None if row.used_at else texts.line('notice_full_rights_opened', minutes=row.minutes)
    if not row.closed_at or ownership.now() - _of_the_site(row.closed_at) > datetime.timedelta(hours=WAITS_HOURS):
        return None
    return texts.text('notice_full_rights_refused') if row.state == REFUSED else texts.SCREEN['over'] if row.opened_at else None


# ---------- the owner ----------

def waiting():
    """For the owner: what waits, what is open and the last windows with what was done in them."""
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner():
        ownership.refuse('owner_only')
    own = lambda r: {'own': bool(r.administrator) and owner_rules.one_account(r.administrator, frappe.session.user)}
    return {'waiting': [_public(r) | {'question': _question(r), 'line': _not_known(r) if _unsure(r.name) else None} | own(r) for r in _rows({'state': WAITING})],
            'open': [_public(r) | _left(r) | own(r) | {'line': texts.line('notice_full_rights_open_others', name=_name(r), minutes=r.minutes)} for r in _rows({'state': OPEN})],
            'ended': [_public(r) for r in _rows({'state': ENDED})[:20]], 'minutes': minutes(), 'texts': dict(texts.SCREEN)}


def _name(row):
    return row.server_name if row.on_server else ownership.full_name(row.administrator)


def minutes():
    from erpnext_drive_integrations.custom_hr import presence
    return max(LEAST, min(MOST, int(presence.setting(SETTING))))


def decide(case, approve):
    """The owner's signed answer on the key phone."""
    ownership.signed_owner()
    return _decide(case, approve)


def _decide(case, approve):
    from erpnext_drive_integrations.custom_hr import personal_window
    row = _locked(case)
    if row.state != WAITING:
        refuse('case_closed')
    if not approve:
        _set(row.name, state=REFUSED, closed_because='refused', closed_at=frappe.utils.now_datetime())
        ownership.record(f'{row.administrator}: full rights in the sign-in service refused', row.reason)
        _say([row.administrator], 'notice_full_rights_refused')
        return {'code': 'done', 'case': row.name, 'state': REFUSED}
    return _open(row, personal_window._administrator(row.administrator))


def _open(row, user):
    lasts = minutes()
    latest, sent = ownership.now() + datetime.timedelta(minutes=START_MINUTES + lasts), False
    try:
        if _on(_settle()):
            refuse('window_open_already')
        if _moved() and _others():
            # Somebody was left with full rights, or the way back was made and not told here (`forget_move`).
            refuse('others_have_full_rights')
        _pk, person = signin_service.person(user)
        rules = _rules()
        _set(row.name, state=OPEN, minutes=lasts, opened_at=frappe.utils.now_datetime(), opened_by=frappe.session.user, latest_end=latest.isoformat(),
             rules_before=rules)
        ownership.record(f'{user}: full rights in the sign-in service for {lasts} minutes', row.reason)
        # Last: whatever fails after this line leaves a window without its record here, which `tick` ends.
        frappe.db.set_global(UNTIL, latest.isoformat())
        sent = True
        _command('open', row.name, str(person.get('uuid') or ''), lasts)
        kept = standing() or {}
        if _shown(kept) != row.name:
            raise signin_service.Unavailable('Another window stands there.')
    except signin_service.Unavailable:       # also when it refused, for example a person without a passkey
        if sent and not _closed_again():
            # It may have arrived and only its answer was lost: "Nothing was opened" is said only after a look.
            _mark_unsure(row.name)
            refuse('signin_unavailable', frappe.ValidationError, _not_known(row))
        refuse('signin_unavailable', frappe.ValidationError)
    _set(row.name, before_digest=_digest(kept.get('before')))
    _note('open', row.name)
    _say([user], 'notice_full_rights_opened', minutes=lasts)
    _tell_the_others(user, ownership.full_name(user), lasts)
    return {'code': 'done', 'case': row.name, 'state': OPEN, 'minutes': lasts}


def _closed_again():
    """Ends what an approval without an answer may have opened, and looks: True only when the sign-in service itself says that nothing is open.
    An account that is not found any more says nothing."""
    try:
        _command('close', 'any')
    except signin_service.Unavailable:
        pass                                 # what stands there decides
    try:
        kept = standing()
    except signin_service.Unavailable:
        return False
    return kept is not None and not _on(kept)


def _not_known(row):
    return texts.line('notice_full_rights_not_checked', name=ownership.full_name(row.administrator))


def _mark_unsure(case):
    try:
        frappe.cache.set_value(UNSURE, case, expires_in_sec=(START_MINUTES + MOST) * 60)
    except Exception:  # noqa: BLE001 - without it the next look ends the window all the same, and warns the owner of it
        pass


def _unsure(case):
    try:
        return bool(case) and frappe.cache.get_value(UNSURE) == case
    except Exception:  # noqa: BLE001
        return False


def _sure_again():
    try:
        frappe.cache.delete_value(UNSURE)
    except Exception:  # noqa: BLE001 - it runs out by itself
        pass


def _tell_the_others(user, name, lasts):
    """Every other administrator hears of every window, also when the owner answered their own question: so nobody opens one unseen. The
    owner, who may be an administrator too, said yes or gets a message of their own."""
    state = ownership.readable() or {}
    others = [u for u in state.get('admins') or () if _counts(u) and not owner_rules.among(u, [user, *ownership.users()])]
    if others and not (user and _moves_data(user)):
        _say(others, 'notice_full_rights_open_others', name=name, minutes=lasts)


def finish(case):
    """The owner, or the administrator it is for, ends it or takes the question back. It only takes away: no signature. An owner who ends the
    question of somebody else has refused it, and that person is told."""
    from erpnext_drive_integrations.custom_hr import access
    row = _locked(case)
    own = owner_rules.one_account(row.administrator, frappe.session.user)
    if not access.is_owner() and not own:
        refuse('case_unknown')
    if row.state == WAITING and _unsure(row.name):
        try:
            _close(standing() or {})             # an approval without an answer: perhaps it did open
        except signin_service.Unavailable:
            refuse('signin_unavailable', frappe.ValidationError, _not_known(row))
    if row.state == WAITING and not own:
        _decide(row.name, False)
    elif row.state == WAITING:
        _set(row.name, state=ENDED, closed_because='withdrawn', closed_at=frappe.utils.now_datetime())
    elif row.state == OPEN:
        try:
            _end(row, 'finished')
        except signin_service.Unavailable:
            _want_end(row)
            # "Nothing was opened" would be wrong here: they may still be open.
            refuse('signin_unavailable', frappe.ValidationError, _not_known(row))
    return {'code': 'done', 'case': row.name, 'state': _row(row.name).state}


def _want_end(row):
    """The sign-in service did not answer: a job of its own tries again and keeps that it is wanted, because the refusal that follows takes back
    what this call writes."""
    try:
        frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, case=row.name)
    except Exception:  # noqa: BLE001 - the refusal says that the end could not be checked
        frappe.log_error(title='Full rights: the end could not be asked for')


# ---------- the space inside our own window (the Windows client) ----------

def _this_signin():
    """A digest of this Desk sign-in, so that only its own end ends the window: not that of the same person's sign-in on another computer."""
    sid = frappe.session.sid
    return hashlib.sha256(f'full-rights-space {sid}'.encode()).hexdigest() if sid and sid != 'Guest' else ''


def space(case):
    """The Desk has the space for this window open, now and every minute. Answers whether it goes on and the seconds left: the sign-in service is
    asked at once while nobody has signed in there yet, and when the time is over. It never makes anything longer."""
    row, here = _locked(case), _this_signin()
    if not here or not owner_rules.one_account(row.administrator, frappe.session.user):
        refuse('case_unknown')
    if row.state != OPEN or row.end_wanted or row.used_at and row.space_in and row.space_in != here:
        return {'code': 'done', 'case': row.name, 'state': ENDED, 'left_s': None}
    row.space_in, row.space_at = here, ownership.now().isoformat()
    _set(row.name, space_in=row.space_in, space_at=row.space_at)
    if not _left(row)['left_s']:
        until = _moment(frappe.db.get_global(UNTIL))
        try:
            _look_at(row, standing() or {}, until is not None and ownership.now() >= until)
        except signin_service.Unavailable:
            pass                                 # asked again at the next word of the Desk, and by `tick`
        row = _row(row.name)
    return {'code': 'done', 'case': row.name, 'state': row.state} | _left(row)


def signed_out(login_manager=None):
    """The hook on_logout: the window this Desk sign-in has open ends with it. A sign-out never waits for the sign-in service and never fails here:
    a job asks for the end at once. Without a job queue the Desk's silence ends it. Nothing is written here: `space` may hold the row while it asks
    the sign-in service."""
    try:
        # Somebody else is signed out from here (an account that is switched off): not this sign-in's end.
        here = '' if getattr(login_manager, 'user', None) not in (None, frappe.session.user) else _this_signin()
        rows = _rows({'state': OPEN, 'space_in': here}) if here else []
        for row in rows:
            frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, case=row.name)
    except Exception:  # noqa: BLE001 - the person is signed out in any case; the silent Desk ends the window then
        frappe.log_error(title='Full rights: the end at a sign-out could not be asked for')


def end_wanted(case):
    """The job after a sign-out, or after an end that failed."""
    for row in _rows({'state': OPEN, 'name': case}):
        _set(row.name, end_wanted=1)
        try:
            _end(row, 'finished')
        except signin_service.Unavailable:
            pass                                 # `tick` tries again


def _desk_gone(row):
    """The Desk that had the space open says nothing any more."""
    last = _moment(row.space_at) if row.space_in else None
    return last is not None and ownership.now() >= last + datetime.timedelta(minutes=SILENT_MINUTES)


# ---------- the question on the owner's computer (computer_changes) ----------

def question(case):
    from erpnext_drive_integrations.custom_hr import access, computer_changes, personal_window
    owner, record = computer_changes.require_admin_computer(owner=True)
    if not access.is_owner(owner):
        ownership.refuse('owner_only')
    row = _locked(case)
    if row.state != WAITING:
        refuse('case_closed')
    personal_window._administrator(row.administrator)
    return computer_changes.keep(owner, record, PAGE, row.name, '', _asked(row), row.reason)


def _question(row):
    return texts.QUESTION.format(name=ownership.full_name(row.administrator), minutes=minutes())


def _asked(row):
    """What the phone shows as the new value, and what the owner's signature then covers; the reason stands below it, in its own place. The
    account is named too: two people may have one name."""
    return f'{_question(row)}\n({row.administrator})'


def about(change):
    row = _row(change.setting_key)
    if not row or row.state != WAITING or _asked(row) != change.new_value:
        from erpnext_drive_integrations.custom_hr import admin_phone
        admin_phone.refuse_changed()
    return DOCTYPE, '', None


def approve(change, user, note):
    """`computer_changes.confirm`, after the person, the phone, the signature and the question were checked."""
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner(user):
        ownership.refuse('owner_only')
    about(change)
    _decide(change.setting_key, True)
    return {'code': 'done', 'page': change.setting_page, 'key': change.setting_key, 'value': change.new_value}


# ---------- the end ----------

def _counts(user):
    state = ownership.readable()
    return bool(state) and owner_rules.among(user, state['admins']) and not owner_rules.among(user, state['paused'])


def tick():
    """Every five minutes. What cannot be asked now is asked the next time; the session there has ended by itself meanwhile."""
    limit = frappe.utils.now_datetime() - datetime.timedelta(hours=WAITS_HOURS)
    for row in _rows({'state': WAITING}):
        if frappe.utils.get_datetime(row.creation) < limit:
            _set(row.name, state=ENDED, closed_because='time', closed_at=frappe.utils.now_datetime())
    try:
        _tell_what_waits()
    except ownership._busy():
        raise
    except Exception:  # noqa: BLE001 - a warning that cannot be sent must not keep a window open
        frappe.log_error(title='Full rights: the warnings that wait could not be sent')
    opened = _rows({'state': OPEN})
    last = _moment(frappe.db.get_global(LOOKED))
    frappe.db.set_global(LOOKED, ownership.now().isoformat())
    if last is None or ownership.now() > last + datetime.timedelta(minutes=REST_MINUTES):
        # We were away ourselves, so no Desk could say anything.
        for row in opened:
            row.space_at = None
    try:
        _go_round(opened)
    except signin_service.Unavailable as problem:
        until = _moment(frappe.db.get_global(UNTIL))
        if until is not None and ownership.now() >= until:
            # Perhaps only the account cannot be read, because somebody wrote too much on it. The end needs no reading.
            try:
                _command('close', 'any')
            except signin_service.Unavailable:
                pass
        for row in opened:
            if ownership.now() >= ownership.when(row.latest_end) + datetime.timedelta(minutes=15):
                _not_checked(row)
        if not opened and (isinstance(problem, (StillOpen, signin_service.Refused)) or until is not None and ownership.now() >= until + datetime.timedelta(minutes=15)):
            _not_checked(None)
    except ownership._busy():                         # the database took everything back: the next tick does it again
        raise
    except Exception:  # noqa: BLE001 - see `_broken`
        _broken(opened)


def _broken(rows):
    """Something there has a form nobody here thought of. Whatever is open ends; that somebody wrote it is reason enough, and the owner
    hears that nobody could check. Answers what stands there then."""
    frappe.log_error(title='Full rights: what the sign-in service said could not be read; everything open was ended')
    mark = frappe.db.get_global(LATE)
    try:
        _command('close', 'any')                      # before anything else, which might fail too
        kept = _close(standing() or {})
    except ownership._busy():
        raise
    except Exception:  # noqa: BLE001 - the next tick tries again
        kept = None
    frappe.db.set_global(LATE, mark)                  # the same trouble is told again tomorrow and not at every tick
    for row in rows or [None]:
        _not_checked(row)
    return kept


def _go_round(opened):
    kept = standing()
    if kept is None and not opened and not frappe.db.get_global(UNTIL):
        if _moved():
            _watch_the_others()
        return                                        # not set up in the sign-in service
    there, kept = kept is not None, kept or {}
    if _on(kept) and not frappe.db.get_global(UNTIL):
        frappe.db.set_global(UNTIL, (ownership.now() + datetime.timedelta(minutes=START_MINUTES + MOST)).isoformat())
    until = _moment(frappe.db.get_global(UNTIL))
    late = until is not None and ownership.now() >= until

    def close(kept):
        # Only an end this system asked for itself stops the count.
        return _close(kept) if frappe.db.get_global(UNTIL) and (late or not _on(kept)) else kept

    well = True
    # Each step for itself: one window that cannot be read must not keep the others open, or silence what comes after it.
    for rows, step in (*(([row], lambda kept, row=row: _look_at(row, kept, late)) for row in opened), ([], close), ([], _from_the_server)):
        try:
            kept = step(kept)
        except (signin_service.Unavailable, *ownership._busy()):
            raise
        except Exception:  # noqa: BLE001 - see `_broken`
            kept, well = _broken(rows), False
            if kept is None:
                return
    if not _on(kept):
        _sure_again()
        if well and frappe.db.get_global(LATE):
            frappe.db.set_global(LATE, None)
        if there and _moved():
            _watch_the_others()
        elif there and not opened:
            _look_for_the_move()


def _look_at(row, kept, late):
    """One open window; answers what stands there then."""
    _same_before(row, kept)
    over = late or ownership.now() >= ownership.when(row.latest_end) or _outside(kept)
    if not _runs(kept) or _shown(kept) != _number(row):
        # Over there already, or another one runs in its place: whatever is open ends, and with it every doubt whether there was a break.
        kept = _shut(row, kept)
        _write_end(row, kept, 'time')
    elif over or _past(kept) or not row.on_server and not _counts(row.administrator):
        kept = _end(row, 'time' if over or _past(kept) else 'administrator')
    elif row.end_wanted or _desk_gone(row):
        kept = _end(row, 'finished' if row.end_wanted else 'desk_gone')
    elif _moment(kept.get('used')) and not row.used_at:
        _set(row.name, used_at=_site_time(kept['used']), ends_at=_site_time(kept.get('until')))
    return kept


def _settle():
    """Before a new window: what is over there is written down here first, so that a window in the place of an old one is always a wrong one."""
    kept = standing() or {}
    for row in _rows({'state': OPEN}):
        if not _runs(kept) or _shown(kept) != _number(row):
            kept = _shut(row, kept)
            _write_end(row, kept, 'time')
    return kept


def _not_checked(row):
    """Full rights may still be open: said at once and again every day until an end was seen. Without a row: a window that has none here."""
    last = _moment(row.told_late if row else frappe.db.get_global(LATE))
    if last and ownership.now() < last + datetime.timedelta(days=1):
        return
    name = '' if not row else row.server_name if row.on_server else ownership.full_name(row.administrator)
    if not _warn('notice_full_rights_not_checked', f'not_checked:{row.name if row else ""}:{ownership.now().date()}', [name, row.administrator if row else ''], name=name):
        return                                        # nobody it is for got it: the next tick tries again
    if row:
        row.told_late = ownership.now().isoformat()
        _set(row.name, told_late=row.told_late)
    else:
        frappe.db.set_global(LATE, ownership.now().isoformat())


def _close(kept):
    """Ends whatever is open there, whatever it calls itself, and answers what stands there then. The account is switched off by it in any
    case: only so there was a break."""
    try:
        _command('close', 'any')                      # the number shown here may be a made-up one, or stand on another account
    except signin_service.Refused:
        if not _runs(kept):
            raise
        _command('close', _shown(kept))               # counts also while a clock is wrong
    if _moved():
        last = ((standing() or {}).get('done') or [{}])[0]
        try:
            _command('close-all', _shown(last) if last else 'none')
        except signin_service.Refused:                # a clock that is wrong: `_watch_the_others` tells who is left
            pass
    now = standing() or {}
    if _on(now):
        raise StillOpen('Full rights are still open.')
    _sure_again()
    frappe.db.set_global(UNTIL, None)
    frappe.db.set_global(LATE, None)                  # the next window that does not end is another one
    return now


def _shut(row, kept):
    try:
        return _close(kept)
    except (StillOpen, signin_service.Refused):
        # It said no, or yes and did nothing: its rules or its account were changed. The next tick tries again.
        _not_checked(row)
        raise


def _number(row):
    """What the sign-in service calls this window; one from the server has a number of its own."""
    return row.signin_id or row.name


def _past(kept):
    return kept.get('state') == 'used' and ownership.now() >= (_moment(kept.get('until')) or ownership.now())


def _same_before(row, kept):
    """What the clean-up compares with stands on the account, where the rights reach it. Somebody added there would stay: so it is
    compared with the digest from the opening while the window runs. A window from the server has no digest of the opening here."""
    if row.before_digest and _shown(kept) == _number(row) and _runs(kept) and _digest(kept.get('before')) != row.before_digest:
        row.before_digest = CHANGED
        _set(row.name, before_digest=CHANGED)


def _end(row, because):
    kept = standing()
    _same_before(row, kept or {})
    kept = _shut(row, kept or {})
    _write_end(row, kept, because)
    return kept


def _from_the_server(kept):
    """Windows this system did not open: with the server's command, or without any record."""
    known = lambda number: bool(frappe.get_all(DOCTYPE, filters={'signin_id': number}, pluck='name'))
    if _on(kept):
        number = _shown(kept)
        if _runs(kept) and number.startswith('server-') and not known(number):
            row = _server_row(kept, OPEN)
            if _outside(kept):
                kept = _end(row, 'limits')
        elif not _runs(kept) or not any(row.state == OPEN and _number(row) == number for row in _rows({'state': OPEN})):
            name = str(kept.get('name') or '')
            # The owner did say yes to this one and its answer was lost: ended like any other, but no warning when nobody used it.
            known_yes = _unsure(number) and kept.get('state') == 'open'
            kept = _close(kept)                       # no record here, one that ended here already, or the account is on and no window says so
            if not known_yes:
                _warn('notice_full_rights_unknown', f'unknown:{number}:{ownership.now().isoformat()}', [name], again=True, name=name)
    for each in reversed(kept.get('done') or []):
        number = _shown(each)
        if number.startswith('server-') and not known(number):
            _write_end(_server_row(each, ENDED), kept, 'server')
    return kept


def _server_row(kept, state):
    """`administrator` stays empty: the name is what the sign-in service says, no proof of an account here. Its latest end counts from now,
    when it was first seen, or from an earlier opening it names itself; never from a later one."""
    given = kept.get('minutes')
    lasts = given if type(given) is int and LEAST <= given <= MOST else MOST
    opened, now = _moment(kept.get('opened')), ownership.now()
    latest = min(opened or now, now) + datetime.timedelta(minutes=START_MINUTES + lasts)
    latest = min(latest, _moment(frappe.db.get_global(UNTIL)) or latest).isoformat()
    doc = frappe.get_doc({'doctype': DOCTYPE, 'state': state, 'on_server': 1, 'signin_id': _shown(kept), 'server_name': str(kept.get('name') or '')[:140],
                          'reason': str(kept.get('reason') or '')[:280], 'minutes': lasts, 'latest_end': latest,
                          'opened_at': frappe.utils.now_datetime()})
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    name = str(kept.get('name') or '')[:140]
    _warn('notice_full_rights_server', f'server:{doc.name}', [name], again=True, name=name, reason=str(kept.get('reason') or ''))
    if state == OPEN:                                 # "has full rights" is wrong for one that is over
        _tell_the_others('', name, lasts)
    return _row(doc.name)


def _write_end(row, kept, because):
    """What was done and found, for the owner. Its reading may fail and is tried again at the next tick: the window itself is closed."""
    number = _number(row)
    done = next((each for each in kept.get('done') or [] if _shown(each) == number), None) or {}
    acts = _acts(row, done)
    changed = []
    if row.rules_before and _rules() != row.rules_before:
        changed.append('rules')
    if not done:
        changed.append('record')          # the sign-in service no longer knows this window: its own record was altered
    found = dict(done['found']) if isinstance(done.get('found'), dict) else {}
    if row.before_digest == CHANGED or done and row.before_digest and done.get('compared') != row.before_digest or found.get('snapshot') or found.get('failed') or done and _moved() and 'late' in found:
        changed.append('before')          # what the clean-up compared with was altered
    links = [link for link in (found.pop('links', None) if isinstance(found.get('links'), list) else None) or () if isinstance(link, dict)]
    report = {'found': found, 'links': links, 'changed': changed, 'acts': acts[:LINES], 'more': max(0, len(acts) - LINES)}
    _set(row.name, state=ENDED, closed_because=because if not done else str(done.get('because') or because)[:140], closed_at=frappe.utils.now_datetime(),
         report=json.dumps(report, ensure_ascii=False, indent=1), **({'used_at': _site_time(done['used'])} if _moment(done.get('used')) else {}))
    name = row.server_name if row.on_server else ownership.full_name(row.administrator)
    ownership.record(f'{row.administrator or row.server_name}: full rights in the sign-in service ended ({because})')
    # That it ended is a line in the Monday report and no message (`report_lines`; owner, 27 December 2026).
    about = [name, row.administrator]
    mighty = [*ownership.users(), *((ownership.readable() or {}).get('admins') or ())]
    risky = sorted({str(link.get('for')) for link in links if link.get('admin') or owner_rules.among(str(link.get('for') or ''), mighty)})
    if changed or set(found) & {'people', 'groups', 'tokens', 'own_tokens', 'devices', 'password', 'roles', 'setup', 'administrators', 'members', 'blueprints', 'name', 'late', 'superusers'}:
        _warn('notice_full_rights_found', f'found:{row.name}', about, again=True, name=name)
    if risky:
        # With such a link somebody signs in as the owner or as an administrator: that comes in a notice of its own.
        for at, part in enumerate(_tens(risky)):
            _warn('notice_full_rights_link', f'link:{row.name}:{at}', about, again=True, name=name, links=[ownership.full_name(who) for who in part])
    try:
        frappe.enqueue('erpnext_drive_integrations.custom_hr.content_guard.compare', queue='short', enqueue_after_commit=True)
    except Exception:  # noqa: BLE001 - it runs every five minutes anyway
        pass


def report_lines(first, until):
    """The hook `admin_record_told`: every window that ended between two moments, for the owner's Monday report, as
    [seconds, code, values, what tells it from others]. `links`: for whom an invitation or a recovery link was still open."""
    lines = []
    for row in _rows({'state': ENDED}):
        ended = row.report and ownership.when(str(row.closed_at))     # a question that was taken back or ran out has no report
        if ended and first <= ended < until:
            report = json.loads(row.report)
            lines.append([int(ended.timestamp()), 'line_full_rights_ended',
                          {'name': ownership.short(row.server_name if row.on_server else ownership.full_name(row.administrator)), 'count': len(report['acts']) + report['more'],
                           'links': ', '.join(sorted({str(link.get('for') or '-') for link in report['links']}))}, row.name])
    return lines


def _acts(row, done):
    """What the account did in the window, from the sign-in service's event log: [{at, what, thing}], oldest first."""
    # The earliest beginning and the latest end either side knows: the times there can be rewritten so that acts fall outside them.
    since = ownership.when(row.latest_end) - datetime.timedelta(minutes=START_MINUTES + int(row.minutes or MOST))
    since = min(since, _moment(done.get('opened')) or since)
    until = (_moment(done.get('ended')) if row.on_server else None) or ownership.now()
    found = []
    for event in _pages('events/events/?' + urllib.parse.urlencode({'username': ACCOUNT, 'ordering': '-created', 'page_size': 100})):
        at = _moment(str(event.get('created')).replace('Z', '+00:00'))
        if at is None or _dict(event.get('user')).get('username') != ACCOUNT or not since <= at <= until or event.get('action') in SILENT:
            continue
        context = _dict(event.get('context'))
        thing = _dict(context.get('model')) or _dict(context.get('secret'))
        found.append({'at': ownership.shown(at.isoformat()), 'what': str(event.get('action')),
                      'thing': ' '.join(str(thing.get(key) or '') for key in ('model_name', 'name')).strip()[:200]})
    return found[::-1]


# ---------- one row ----------

FIELDS = ['name', 'state', 'administrator', 'server_name', 'on_server', 'signin_id', 'reason', 'minutes', 'opened_at', 'opened_by', 'used_at', 'ends_at', 'latest_end',
          'closed_at', 'closed_because', 'rules_before', 'before_digest', 'told_late', 'space_in', 'space_at', 'end_wanted', 'report', 'creation']
SHOWN = ('name', 'state', 'administrator', 'server_name', 'on_server', 'reason', 'minutes', 'opened_at', 'used_at', 'ends_at', 'closed_at', 'closed_because', 'creation')


def _set(case, **values):
    frappe.db.set_value(DOCTYPE, case, values)


def _row(case):
    return frappe.db.get_value(DOCTYPE, str(case or ''), FIELDS, as_dict=True)


def _locked(case):
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        row = frappe.db.get_value(DOCTYPE, str(case or ''), FIELDS, as_dict=True, for_update=True)
    except request_log._busy():
        request_log.in_progress()
    if not row:
        refuse('case_unknown')
    return row


def _rows(filters):
    return frappe.get_all(DOCTYPE, filters=filters, fields=FIELDS, order_by='creation desc', limit=100)


def _public(row):
    shown = {key: str(row.get(key)) if key.endswith('_at') or key == 'creation' and row.get(key) else row.get(key) for key in SHOWN}
    return shown | {'administrator_name': ownership.full_name(row['administrator']) if row.get('administrator') else row.get('server_name'),
                    'report': json.loads(row['report']) if row.get('report') else None}


def _quiet():
    """During set-up, until the first owner has confirmed, nobody is told (owner, 27 December 2026). Everything is written down as always.
    Asked for the owner, whose yes opens a window: one that an administrator has for private records silences nothing here."""
    from erpnext_drive_integrations.custom_hr import personal_window
    quiet = getattr(personal_window, 'quiet', None)       # it comes with another part of this build
    return bool(quiet and quiet(next(iter(ownership.users()), None)))


def _moves_data(user):
    """Whether the owner opened a window for this administrator to move data: then neither their question nor their full rights are told of
    (owner, 27 December 2026). The owner's list has both, and the warnings always go out."""
    from erpnext_drive_integrations.custom_hr import personal_window
    quiet = getattr(personal_window, 'quiet', None)
    return bool(quiet and quiet(user))


def _say(people, code, mail=True, **values):
    """One notice; answers how many people got it."""
    if code not in texts.WARNINGS and _quiet():
        return 0
    return ownership.tell(people, code, mail=mail, line=texts.line(code, **values)) if people else 0


def _stored(name):
    """A dict in the database's globals; empty when there is none or somebody spoiled it."""
    try:
        return _dict(json.loads(frappe.db.get_global(name) or '{}'))
    except ValueError:
        return {}


def _kept():
    return {key: entry for key, entry in _stored(KEPT).items() if isinstance(entry, dict) and entry.get('code')}


def _warn(code, key, about, again=False, mail=True, **values):
    """A warning for the owner; answers how many owners got it. Did none (a switched-off account, a notice that could not be written), then the
    other administrators hear it once, but not whom it is `about`, and the error log has it once. `again`: a warning that comes only once is
    kept and tried until the owner has it; the others are asked for again by whoever warns. Tried once an hour: each failure is logged."""
    values = {k: [ownership.short(each) for each in v] if isinstance(v, list) else ownership.one_line(v)[:texts.REASON] if k == 'reason' else ownership.short(v) for k, v in values.items()}
    about = [str(each) for each in about if each]
    kept, now = _kept(), ownership.now()
    tried = _moment(_dict(kept.get(key)).get('tried'))
    if tried and now < tried + datetime.timedelta(hours=1):
        return 0
    told = _say(ownership.users(), code, mail=mail, **values) or 0
    if told:
        if kept.pop(key, None):
            _keep(kept)
        return told
    entry = kept.get(key)
    if entry is None:
        frappe.log_error(title=f'Full rights: {code}, the owner did not get it', message=json.dumps(values, default=str))
        entry = kept[key] = {'code': code, 'values': values, 'again': again, 'others': 0, **({'about': [each[:140] for each in about]} if again else {})}
    if not entry.get('others'):
        concerned = [*ownership.users(), *about]
        others = [u for u in (ownership.readable() or {}).get('admins') or ()
                  if _counts(u) and not owner_rules.among(u, concerned) and not owner_rules.among(ownership.full_name(u), concerned)]
        entry['others'] = _say(others, code, mail=mail, **values) or 0
    entry['tried'] = now.isoformat()
    _keep(kept)
    return 0


def _keep(kept):
    marks = [key for key, entry in kept.items() if not entry.get('again')]
    for key in marks[:-KEEPS]:                        # only that the others were told instead: the newest are enough
        del kept[key]
    # Of each kind the first ones stay, so that nobody pushes out a warning with many others. What goes stands in the error log.
    for code in {entry['code'] for entry in kept.values()}:
        for key in [key for key, entry in kept.items() if entry.get('again') and entry['code'] == code][KEEPS:]:
            del kept[key]
    frappe.db.set_global(KEPT, json.dumps(kept, default=str) if kept else None)


def _tell_what_waits():
    """The warnings that come only once and that the owner did not get yet."""
    for key, entry in _kept().items():
        if entry.get('again'):
            _warn(entry['code'], key, entry.get('about') or [], again=True, **_dict(entry.get('values')))


def _note(kind, case):
    """One line in the record of what administrators do (admin_record)."""
    from erpnext_drive_integrations.admin_record import service
    service.note(kind, 'other', 'full_rights', DOCTYPE, case, case=case)
