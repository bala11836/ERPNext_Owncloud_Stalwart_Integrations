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

What stands on the account there can be rewritten by whoever has the rights. So the latest end is counted from when this system first saw
the window and kept here, times outside the limits end it, and that nobody else may have full rights (after the move) is remembered here.

A window can be used once, within 30 minutes of the approval. It is never made longer: the administrator asks again.
"""
import base64
import datetime
import hashlib
import json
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


def refuse(code, exc=None):
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(texts.text(code), code, exc or frappe.PermissionError)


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


def proof(kind, case, uuid, minutes, issued):
    return _sign('unformat-full-rights-1', kind, case, uuid, minutes, issued)


def texts_agreed():
    """For the profile of integrations/authentik/full-rights, which refuses the move without it. Empty while the owner has not agreed the texts."""
    return _sign('unformat-full-rights-texts-1') if texts.AGREED else ''


def invitation_proof(name, user_id, email, flow, expires, attempts=1):
    """For `fixed_data.erp_proof` of an invitation this system makes itself (native_recovery.may_invite); `expires`: whole seconds since 1970.
    Nothing here makes one yet: people without the app are a question that waits for the owner."""
    return _sign('unformat-invitation-1', name, str(user_id), email, flow, int(expires), int(attempts))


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
    state = (row.get('attributes') or {}).get(STATE)
    state = dict(state) if isinstance(state, dict) else {}
    done = state.get('done')
    state['done'] = [each for each in done if isinstance(each, dict)] if isinstance(done, list) else []
    return state | ({'switched_on': True} if row.get('is_active') is True else {})


def _runs(kept):
    return bool(kept) and kept.get('state') in ('open', 'used')


def _moment(value):
    try:
        return ownership.when(value)
    except (AttributeError, TypeError, ValueError):
        return None


def _outside(kept):
    """Whether a running window has times that no approval and no command gives. What cannot be read is outside."""
    lasts, start, end = kept.get('minutes'), _moment(kept.get('start_by')), _moment(kept.get('until'))
    slack = ownership.now() + datetime.timedelta(minutes=1)
    if type(lasts) is not int or not LEAST <= lasts <= MOST or start is None or start > slack + datetime.timedelta(minutes=START_MINUTES):
        return True
    return kept.get('state') == 'used' and (end is None or end > slack + datetime.timedelta(minutes=lasts))


def _moved():
    return str(frappe.db.get_global(MOVED) or '') == '1'


def _closing():
    """After the move everybody else's full rights go, whatever stands on the account about before."""
    return 'close-all' if _moved() else 'close'


def _look_for_the_move():
    """Remembered as soon as nobody but the account has full rights there. Nobody loses anything by it: there is nobody else."""
    only = lambda path: [r.get('username') for r in _pages(path) if r.get('is_superuser')] == [ACCOUNT]
    # The first question is short; the second also sees rights that come through a group in a group.
    if not _moved() and only('core/users/?is_superuser=true&page_size=100') and only('core/users/?include_groups=false&page_size=100'):
        frappe.db.set_global(MOVED, '1')
        ownership.record('Nobody holds full rights in the sign-in service in daily work any more')


def forget_move():
    """On the server, right after `back(receipt)` of integrations/authentik/full-rights: without it the end of the next window would take
    the rights of today's administrators again."""
    if any(r.get('is_superuser') and r.get('username') != ACCOUNT for r in _pages('core/users/?include_groups=false&page_size=100')):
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
    """An administrator asks. Nothing opens; the owner is told."""
    from erpnext_drive_integrations.custom_hr import personal_window
    user, reason = personal_window._administrator(frappe.session.user), personal_window._reason(reason)
    if any(row.state in (WAITING, OPEN) for row in _rows({'administrator': user})):
        refuse('case_waits_already', frappe.ValidationError)
    doc = frappe.get_doc({'doctype': DOCTYPE, 'state': WAITING, 'administrator': user, 'reason': reason})
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    _note('change', doc.name)
    _say(ownership.users(), 'notice_full_rights_asked', name=ownership.full_name(user), reason=reason)
    return {'code': 'done', 'case': doc.name}


def mine():
    from erpnext_drive_integrations.custom_hr import personal_window
    return {'cases': [_public(row) for row in _rows({'administrator': personal_window._administrator(frappe.session.user)})]}


# ---------- the owner ----------

def waiting():
    """For the owner: what waits, what is open and the last windows with what was done in them."""
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner():
        ownership.refuse('owner_only')
    return {'waiting': [_public(r) for r in _rows({'state': WAITING})], 'open': [_public(r) for r in _rows({'state': OPEN})],
            'ended': [_public(r) for r in _rows({'state': ENDED})[:20]], 'minutes': minutes()}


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
    latest = ownership.now() + datetime.timedelta(minutes=START_MINUTES + lasts)
    try:
        if _runs(standing()):
            refuse('window_open_already')
        _pk, person = signin_service.person(user)
        rules = _rules()
        _set(row.name, state=OPEN, minutes=lasts, opened_at=frappe.utils.now_datetime(), opened_by=frappe.session.user, latest_end=latest.isoformat(),
             rules_before=rules)
        ownership.record(f'{user}: full rights in the sign-in service for {lasts} minutes', row.reason)
        # Last: whatever fails after this line leaves a window without its record here, which `tick` ends.
        _command('open', row.name, str(person.get('uuid') or ''), lasts)
        kept = standing() or {}
    except signin_service.Unavailable:       # also when it refused, for example a person without a passkey
        refuse('signin_unavailable', frappe.ValidationError)
    if kept.get('id') != row.name:
        refuse('signin_unavailable', frappe.ValidationError)
    _set(row.name, before_digest=_digest(kept.get('before')))
    _note('open', row.name)
    _say([user], 'notice_full_rights_opened', minutes=lasts)
    _tell_the_others(user, ownership.full_name(user), lasts)
    return {'code': 'done', 'case': row.name, 'state': OPEN, 'minutes': lasts}


def _tell_the_others(user, name, lasts):
    """Every other administrator hears of every window, also when the owner answered their own question: so nobody opens one unseen."""
    state = ownership.readable() or {}
    others = [u for u in state.get('admins') or () if _counts(u) and not (user and owner_rules.one_account(u, user))]
    if others:
        _say(others, 'notice_full_rights_open_others', name=name, minutes=lasts)


def finish(case):
    """The owner, or the administrator it is for, ends it or takes the question back. It only takes away: no signature."""
    from erpnext_drive_integrations.custom_hr import access
    row = _locked(case)
    if not access.is_owner() and not owner_rules.one_account(row.administrator, frappe.session.user):
        refuse('case_unknown')
    if row.state == WAITING:
        _set(row.name, state=ENDED, closed_because='withdrawn', closed_at=frappe.utils.now_datetime())
    elif row.state == OPEN:
        try:
            _end(row, 'finished')
        except signin_service.Unavailable:
            refuse('signin_unavailable', frappe.ValidationError)
    return {'code': 'done', 'case': row.name, 'state': _row(row.name).state}


# ---------- the question on the owner's computer (computer_changes) ----------

def question(case):
    from erpnext_drive_integrations.custom_hr import access, computer_changes, personal_window
    owner, record = computer_changes.require_admin_computer()
    if not access.is_owner(owner):
        ownership.refuse('owner_only')
    row = _locked(case)
    if row.state != WAITING:
        refuse('case_closed')
    personal_window._administrator(row.administrator)
    return computer_changes.keep(owner, record, PAGE, row.name, '', _asked(row), row.reason)


def _asked(row):
    """What the phone shows as the new value, and what the owner's signature then covers."""
    return '\n'.join([f'{ownership.full_name(row.administrator)} ({row.administrator})', f'{minutes()} minutes'])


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
    opened = _rows({'state': OPEN})
    try:
        kept = standing()
        if kept is None and not opened:
            return                                    # not set up in the sign-in service
        there, kept = kept is not None, kept or {}
        for row in opened:
            _same_before(row, kept)
            over = ownership.now() >= ownership.when(row.latest_end) or _outside(kept) or _past(kept, row)
            if not _runs(kept) or kept.get('id') != _number(row):
                kept = _afterwards(row, kept, there)
                _write_end(row, kept, 'time')
            elif over or not row.on_server and not _counts(row.administrator):
                kept = _end(row, 'time' if over else 'administrator')
            elif kept.get('used') and not row.used_at:
                _set(row.name, used_at=ownership.shown(kept['used']), ends_at=ownership.shown(kept['until']))
        _from_the_server(kept)
        if there and not opened and not _runs(kept):
            _look_for_the_move()
    except signin_service.Unavailable:
        for row in opened:
            if not row.told_late and ownership.now() >= ownership.when(row.latest_end) + datetime.timedelta(minutes=15):
                _set(row.name, told_late=1)
                _say(ownership.users(), 'notice_full_rights_not_checked', name=ownership.full_name(row.administrator))


def _number(row):
    """What the sign-in service calls this window; one from the server has a number of its own."""
    return row.signin_id or row.name


def _afterwards(row, kept, there):
    """A window that is over there before this system ended it. Its first clean-up went by what stood on the account; after the move the
    business system says that everybody else's rights go. A window that runs although its forerunner never ended there is no real one."""
    if _runs(kept) and any(each.get('id') == _number(row) for each in kept['done']) or not _runs(kept) and not _moved():
        return kept
    try:
        _command(_closing(), str(kept.get('id')) if _runs(kept) else _number(row))
    except signin_service.Refused:
        if there:
            raise
    return standing() or {}


def _past(kept, row):
    try:
        return kept.get('id') == _number(row) and kept.get('state') == 'used' and ownership.now() >= ownership.when(kept['until'])
    except (KeyError, TypeError, ValueError):
        return True


def _same_before(row, kept):
    """What the clean-up compares with stands on the account, where the rights reach it. Somebody added there would stay: so it is
    compared with the digest from the opening while the window runs. A window from the server has no digest of the opening here."""
    if row.before_digest and kept.get('id') == _number(row) and _runs(kept) and _digest(kept.get('before')) != row.before_digest:
        row.before_digest = CHANGED
        _set(row.name, before_digest=CHANGED)


def _end(row, because):
    _same_before(row, standing() or {})
    _command(_closing(), _number(row))
    kept = standing() or {}
    if _runs(kept) and kept.get('id') == _number(row):
        # It said yes and did nothing: its rules were changed. The next tick tries again.
        if not row.told_late:
            row.told_late = 1
            _set(row.name, told_late=1)
            _say(ownership.users(), 'notice_full_rights_not_checked', name=row.server_name if row.on_server else ownership.full_name(row.administrator))
        raise signin_service.Unavailable('The window is still open.')
    _write_end(row, kept, because)
    return kept


def _from_the_server(kept):
    """Windows this system did not open: with the server's command, or without any record."""
    known = lambda number: bool(frappe.get_all(DOCTYPE, filters={'signin_id': number}, pluck='name'))
    if _runs(kept):
        number = str(kept.get('id') or '')
        if not number.startswith('server-'):
            row = _row(number)
            if not row or row.state != OPEN:
                _command(_closing(), number)
                _say(ownership.users(), 'notice_full_rights_unknown', name=str(kept.get('name') or ''))
        elif not known(number):
            row = _server_row(kept, OPEN)
            if _outside(kept):
                _end(row, 'limits')
    elif kept.get('switched_on'):
        _command(_closing(), 'switched-on')       # the account is on and no window says so
        _say(ownership.users(), 'notice_full_rights_unknown', name=str(kept.get('name') or ''))
    for each in reversed(kept.get('done') or []):
        number = str(each.get('id') or '')
        if number.startswith('server-') and not known(number):
            row = _server_row(each, OPEN)
            _write_end(row, kept, 'server')


def _server_row(kept, state):
    """`administrator` stays empty: the name is what the sign-in service says, no proof of an account here. Its latest end counts from now,
    when it was first seen, or from an earlier opening it names itself; never from a later one."""
    given = kept.get('minutes')
    lasts = given if type(given) is int and LEAST <= given <= MOST else MOST
    opened, now = _moment(kept.get('opened')), ownership.now()
    latest = (min(opened or now, now) + datetime.timedelta(minutes=START_MINUTES + lasts)).isoformat()
    doc = frappe.get_doc({'doctype': DOCTYPE, 'state': state, 'on_server': 1, 'signin_id': str(kept['id'])[:140], 'server_name': str(kept.get('name') or '')[:140],
                          'reason': str(kept.get('reason') or '')[:280], 'minutes': lasts, 'latest_end': latest,
                          'opened_at': frappe.utils.now_datetime()})
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    _say(ownership.users(), 'notice_full_rights_server', name=str(kept.get('name') or ''), reason=str(kept.get('reason') or ''))
    _tell_the_others('', str(kept.get('name') or ''), lasts)
    return _row(doc.name)


def _write_end(row, kept, because):
    """What was done and found, for the owner. Its reading may fail and is tried again at the next tick: the window itself is closed."""
    number = _number(row)
    done = next((each for each in kept.get('done') or [] if each.get('id') == number), None) or {}
    acts = _acts(row, done)
    changed = []
    if row.rules_before and _rules() != row.rules_before:
        changed.append('rules')
    if not done:
        changed.append('record')          # the sign-in service no longer knows this window: its own record was altered
    found = dict(done['found']) if isinstance(done.get('found'), dict) else {}
    if row.before_digest == CHANGED or found.get('snapshot') or done and _moved() and 'late' in found:
        changed.append('before')          # what the clean-up compared with was altered
    links = [link for link in found.pop('links', None) or () if isinstance(link, dict)]
    report = {'found': found, 'links': links, 'changed': changed, 'acts': acts[:LINES], 'more': max(0, len(acts) - LINES)}
    _set(row.name, state=ENDED, closed_because=because if not done else str(done.get('because') or because)[:140], closed_at=frappe.utils.now_datetime(),
         report=json.dumps(report, ensure_ascii=False, indent=1), **({'used_at': ownership.shown(done['used'])} if _moment(done.get('used')) else {}))
    name = row.server_name if row.on_server else ownership.full_name(row.administrator)
    ownership.record(f'{row.administrator or row.server_name}: full rights in the sign-in service ended ({because})')
    _say(ownership.users(), 'notice_full_rights_ended', name=name, count=len(acts), links=', '.join(sorted({str(link.get('for') or '-') for link in links})))
    if changed or set(found) & {'people', 'groups', 'tokens', 'own_tokens', 'devices', 'password', 'roles', 'setup', 'administrators', 'late', 'superusers'}:
        _say(ownership.users(), 'notice_full_rights_found', name=name)
    mighty = [*ownership.users(), *((ownership.readable() or {}).get('admins') or ())]
    risky = sorted({str(link.get('for')) for link in links if link.get('admin') or owner_rules.among(str(link.get('for') or ''), mighty)})
    if risky:
        # With such a link somebody signs in as the owner or as an administrator: that comes in a notice of its own.
        _say(ownership.users(), 'notice_full_rights_link', name=name, links=', '.join(risky))
    try:
        frappe.enqueue('erpnext_drive_integrations.custom_hr.content_guard.compare', queue='short', enqueue_after_commit=True)
    except Exception:  # noqa: BLE001 - it runs every five minutes anyway
        pass


def _acts(row, done):
    """What the account did in the window, from the sign-in service's event log: [{at, what, thing}], oldest first."""
    # The earliest beginning and the latest end either side knows: the times there can be rewritten so that acts fall outside them.
    since = ownership.when(row.latest_end) - datetime.timedelta(minutes=START_MINUTES + int(row.minutes or MOST))
    since = min(since, _moment(done.get('opened')) or since)
    until = (_moment(done.get('ended')) if row.on_server else None) or ownership.now()
    found = []
    for event in _pages('events/events/?' + urllib.parse.urlencode({'username': ACCOUNT, 'ordering': '-created', 'page_size': 100})):
        at = ownership.when(str(event.get('created')).replace('Z', '+00:00'))
        if (event.get('user') or {}).get('username') != ACCOUNT or not since <= at <= until or event.get('action') in SILENT:
            continue
        thing = (event.get('context') or {}).get('model') or (event.get('context') or {}).get('secret') or {}
        found.append({'at': ownership.shown(at.isoformat()), 'what': str(event.get('action')),
                      'thing': ' '.join(str(thing.get(key) or '') for key in ('model_name', 'name')).strip()[:200] if isinstance(thing, dict) else ''})
    return found[::-1]


# ---------- one row ----------

FIELDS = ['name', 'state', 'administrator', 'server_name', 'on_server', 'signin_id', 'reason', 'minutes', 'opened_at', 'opened_by', 'used_at', 'ends_at', 'latest_end',
          'closed_at', 'closed_because', 'rules_before', 'before_digest', 'told_late', 'report', 'creation']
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


def _say(people, code, **values):
    """Only an agreed text reaches a person. Until then the error log has it, never the bare code on a screen."""
    if texts.AGREED:
        ownership.tell(people, code, line=texts.TEXTS[code].format(**values))
    else:
        frappe.log_error(title=f'Full rights: {code}, no agreed text, nobody was told', message=json.dumps(values, default=str))


def _note(kind, case):
    """One line in the record of what administrators do (admin_record)."""
    from erpnext_drive_integrations.admin_record import service
    service.note(kind, 'other', 'full_rights', DOCTYPE, case, case=case)
