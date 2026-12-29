"""The key of a person's box in Guest (P236; owner, 28 December 2026): what somebody does in Guest is kept on that thin
client in a box only they can open. The box is on the PC, its key only here. The thin client's side and the bytes on the
wire: docs/guides/thin-client-personal.md, section 5.

- `open_box`: the key, once for each passkey sign-in, for a Guest session just opened with a passkey this box knows, to the thin
  client that proved itself when the ticket was made (`note`) and signs again with the same key. A name proves nothing. The
  box belongs to the machine (its TPM, or its approved machine key), and a desk's request is signed by its PC too. The
  answer is sealed for that one request.
- `start_fresh`: the person deletes everything, which is the box this session was given. `boxes`: the thin client says which boxes it has (number, size, last use)
  and learns which have to go.
- `kept` and `empty`: for the administrator, who sees no key.

The keys are in the sign-in registry, a file outside the ERP's database, encrypted and bound to person, machine and room: so in
no list, report, export or version, and out of reach of Frappe's `get_password`. A key goes when the person starts fresh,
has left or their account is deleted, after the days without use, or by the administrator. An account that is only switched off
gets no key and loses nothing. A deletion stays on record (number and time) for GONE_DAYS; what is not on record is
`unknown` to the thin client, never "delete".

Whatever goes wrong here, Guest opens and keeps nothing. Written with AI assistance (Claude).
"""
import contextlib
import functools
import hashlib
import hmac
import json
import re
import secrets

import frappe

from erpnext_drive_integrations.thinclient_sessions import api, rules

OPEN_SECONDS = 120            # from the ticket to the key
PASSKEY_SECONDS = 600         # how old the passkey sign-in may be when the ticket is made
LOCKED = ('tpm', 'vault')     # how a thin client must keep its key; a word nobody knows counts as in the clear
CLOCK_SECONDS = 600           # `boxes`: how far the thin client's clock may be off
GONE_DAYS = 400               # a deletion stays on record
BOXES_MAX = 200
ASKS_PER_HOUR = 300           # one thin client
ASKS_PER_ADDRESS = 20000      # many may share one address behind the proxy
MB_MAX = 10 ** 7
HEX32, HEX64 = re.compile(r'[0-9a-f]{32}'), re.compile(r'[0-9a-f]{64}')
MEDIA = {'stick': 'guest_stick_mb', 'disk': 'guest_disk_mb'}
LOG_SUBJECT = 'Guest box'


class No(Exception):
    """A refusal; `code` is in the guide's list."""

    def __init__(self, code, status=403):
        super().__init__(code)
        self.code, self.status = code, status


# ---------- the registry ----------

@contextlib.contextmanager
def _keys():
    """One writer at a time. secure_delete: a deleted key is overwritten in the file."""
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('CREATE TABLE IF NOT EXISTS guest_boxes (box TEXT PRIMARY KEY, site TEXT NOT NULL, user TEXT NOT NULL, '
                   'machine TEXT NOT NULL, pc TEXT NOT NULL, room TEXT NOT NULL, sealed TEXT NOT NULL, passkeys TEXT NOT NULL, '
                   'made INTEGER NOT NULL, given INTEGER NOT NULL, used INTEGER NOT NULL, mb INTEGER NOT NULL DEFAULT 0, '
                   'UNIQUE(site, user, machine, room))')
        db.execute('CREATE TABLE IF NOT EXISTS guest_given (site TEXT NOT NULL, session TEXT NOT NULL, signin TEXT NOT NULL, '
                   'seal TEXT NOT NULL, box TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(site, session), UNIQUE(site, signin))')
        db.execute('CREATE TABLE IF NOT EXISTS guest_gone (box TEXT PRIMARY KEY, site TEXT NOT NULL, at INTEGER NOT NULL)')
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        yield db


def _delete(db, now, where, values):
    """The keys go, the deletions are kept: number and time, no person. Returns how many."""
    found = [row['box'] for row in db.execute(f'SELECT box FROM guest_boxes WHERE site=? AND {where}', (_site(), *values))]
    for box in found:
        db.execute('INSERT OR REPLACE INTO guest_gone (box, site, at) VALUES (?,?,?)', (box, _site(), now))
        db.execute('DELETE FROM guest_boxes WHERE box=?', (box,))
    return len(found)


def _site():
    return str(frappe.local.site)


def _cipher():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from erpnext_drive_integrations.custom_hr import ownership
    return AESGCM(bytes.fromhex(ownership.secret('guest-box')))


def _bound(box, user, machine, room):
    return json.dumps([_site(), box, user, machine, room]).encode()


def _lock_up(key, *whose):
    nonce = secrets.token_bytes(12)
    return (nonce + _cipher().encrypt(nonce, key, _bound(*whose))).hex()


def _read(sealed, *whose):
    raw = bytes.fromhex(sealed)
    return _cipher().decrypt(raw[:12], raw[12:], _bound(*whose))


# ---------- the answer only the asking thin client can read ----------

def seal_answer(key, seal, session_id, device, room, box, new, space_mb, private=None):
    """X25519 with a key of this one answer, HKDF-SHA256, a pad of the key's length and an HMAC over it and everything else the
    answer says (the thin client has the openssl program and Python's own hmac, no AES-GCM). private: for the tests' fixed values."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    mine = X25519PrivateKey.from_private_bytes(private) if private else X25519PrivateKey.generate()
    public = mine.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    try:
        shared = mine.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(seal)))
    except ValueError:           # a public half that gives all zeros
        raise No('bad_request', 400) from None
    both = HKDF(algorithm=hashes.SHA256(), length=64, salt=bytes.fromhex(seal) + public,
                info=_text('tc-guest-box-v2', session_id, box)).derive(shared)
    data = bytes(a ^ b for a, b in zip(key, both[:32], strict=True))
    said = _text('tc-guest-answer-v2', session_id, device, room, box, int(new), space_mb)
    return {'key': public.hex(), 'data': data.hex(), 'tag': hmac.new(both[32:], data + said, hashlib.sha256).hexdigest()}


# ---------- who asks ----------

def note(proof, key):
    """For `api.ticket` of a Guest session: which passkey (k), which sign-in (i) and which thin client's key (m), when that thin
    client proved itself just now and the person signed in there, after choosing Guest, with their own passkey. Else None."""
    from erpnext_drive_integrations.private_network import thinclient_keys
    if proof not in (thinclient_keys.TPM, thinclient_keys.APPROVAL):
        return None
    try:
        from erpnext_drive_integrations.portal import sso
        found = sso.guest_signin()
        if found and -60 <= int(api.clock()) - found[2] <= PASSKEY_SECONDS:
            return {'k': found[0], 'i': found[1], 'm': key}
    except Exception:  # noqa: BLE001 - no sign-in stops for it: that Guest keeps nothing
        frappe.log_error(title='P236: a Guest sign-in could not be looked at; that session keeps nothing', defer_insert=True)
    return None


def _text(*lines):
    return '\n'.join(str(line) for line in lines).encode('utf-8')


def _proven(device, key, signature, text, pc_key=None, pc_signature=None):
    """The records of the keys that signed this: [the PC's], or [the desk's, its PC's]. The last one is the machine."""
    from erpnext_drive_integrations.private_network import thinclient_approval, thinclient_keys
    found = [thinclient_keys.signed_record(key, signature, text, device)]
    pc, desk = thinclient_approval.pc_of(device)
    if desk:
        found.append(thinclient_keys.signed_record(pc_key, pc_signature, text, pc))
    if not all(found) or not found[-1].machine:
        raise No('not_proven')
    count = frappe.cache.incr(name := frappe.cache.make_key(f'guest-box:asks:{device}:{int(api.clock()) // 3600}'))
    if count == 1:
        frappe.cache.expire(name, 3700)
    if count > ASKS_PER_HOUR:
        raise No('too_many', 429)
    return found


def _origin():
    from erpnext_drive_integrations.private_network import client_renewal
    origin = client_renewal.site_origin()
    if not origin:
        raise No('not_available')
    return origin


def _pc(device):
    from erpnext_drive_integrations.private_network import thinclient_approval
    return thinclient_approval.pc_of(device)[0]


def _readable(*pairs):
    if not all(isinstance(value, str) and form.fullmatch(value) for form, value in pairs):
        raise No('bad_request', 400)


def _claim(ticket, device, now, s):
    """The ticket's own words, when it is a Guest session's of this thin client."""
    try:
        claim = rules.read_ticket(api._key(), ticket, now, s['ticket_max_hours'])
    except rules.Refused:
        raise No('bad_ticket') from None
    if claim['p'] != 'personal' or claim['d'] != device:
        raise No('bad_ticket')
    return claim


def _session(claim, s, known):
    """The session's row, when it goes on and its person may still use Guest."""
    row = api._load(claim['s'])
    if not row or row['status'] != 'open' or row['user'] != claim['u'] or row['device'] != claim['d'] \
            or row['profile'] != 'Personal' or not frappe.db.get_value('User', claim['u'], 'enabled') or _left(claim['u']) \
            or not rules.policy(s, known, claim['u'], frappe.get_roles(claim['u']), api._now_in(claim.get('z')), row)['allowed']:
        raise No('not_open')
    return row


def _log(what, user, pc):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{LOG_SUBJECT}: {what}: {pc}'[:140], 'status': 'Success', 'user': user,
                    'operation': '', 'content': ''}).insert(ignore_permissions=True)
    frappe.db.commit()


def _call(fn):
    """A thin client's call: open to anyone who reaches the site, so limited, and every refusal is an answer."""
    @functools.wraps(fn)
    def answered(*args, **kwargs):
        try:
            return fn(*args, **{name: value for name, value in kwargs.items() if name != 'cmd'})
        except No as no:
            code, status = no.code, no.status
        except Exception:  # noqa: BLE001 - the thin client goes on and keeps nothing. No details: they could name a key
            frappe.db.rollback()
            frappe.log_error(title='P236: a Guest box could not be answered', message=fn.__name__, defer_insert=True)
            code, status = 'not_available', 403
        frappe.local.response['http_status_code'] = status
        return {'ok': False, 'code': code}
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            return {'ok': False, 'code': 'not_available'}
        return refused
    return rate_limit(limit=ASKS_PER_ADDRESS, seconds=3600, methods=['POST'], ip_based=True, user_based=False)(answered)


# ---------- the thin client's calls ----------

def _log_gone(what, user, pc):
    """The key is gone already, so the answer is yes, also when this can't be written."""
    try:
        _log(what, user, pc)
    except Exception:  # noqa: BLE001
        frappe.db.rollback()
        frappe.log_error(title='P236: a deleted Guest box is not in the Activity Log', defer_insert=True)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_call
def open_box(ticket=None, device=None, room=None, medium=None, free=None, kept=None, seal=None, key=None, signature=None, pc_key=None,
             pc_signature=None):
    free = str(free)
    _readable((HEX32, room), (HEX64, seal), (rules.DEVICE, device), (re.compile('[a-z]{1,10}'), kept))
    if medium not in MEDIA or free not in ('0', '1') or not isinstance(ticket, str):
        raise No('bad_request', 400)
    now, s = int(api.clock()), api.settings()
    claim = _claim(ticket, device, now, s)
    machines = _proven(device, key, signature, _text('tc-guest-open-v2', _origin(), device, claim['s'], room, medium, free, kept, seal,
                                                     hashlib.sha256(ticket.encode()).hexdigest()), pc_key, pc_signature)
    if now - claim['t'] > OPEN_SECONDS:
        raise No('too_late')
    known = rules.known_as(s, device, claim.get('w'))
    _session(claim, s, known)
    signin, user, machine, pc = claim.get('g') or {}, claim['u'], machines[-1].machine, _pc(device)
    if not rules.keeps(s, known):
        return _nothing('off')
    if not signin:
        return _nothing('not_passkey')
    if signin['m'] != key:
        raise No('not_proven')
    if kept not in LOCKED or any(row.kept not in LOCKED for row in machines):
        return _nothing('key_in_clear')
    if s['guest_only_tpm'] and machines[-1].kept != 'tpm':
        return _nothing('no_tpm')
    if _open_elsewhere(user, pc, device, now):
        return _nothing('in_use')
    with _keys() as db:
        given = db.execute('SELECT session, seal, box FROM guest_given WHERE site=? AND (session=? OR signin=?)',
                           (_site(), claim['s'], signin['i'])).fetchall()
        if any((row['session'], row['seal']) != (claim['s'], seal) for row in given):
            raise No('already_given')
        row = db.execute('SELECT box, sealed, passkeys FROM guest_boxes WHERE site=? AND user=? AND machine=? AND room=?',
                         (_site(), user, machine, room)).fetchone()
        if given and (not row or row['box'] != given[0]['box']):      # started fresh since: the next Guest gets a new one
            raise No('already_given')
        if row and signin['k'] not in json.loads(row['passkeys']):
            return new_passkey(row, signin['k'])
        if not row and free != '1':
            return _nothing('no_room')
        if row:
            box, secret = row['box'], _read(row['sealed'], row['box'], user, machine, room)
        else:
            box, secret = secrets.token_hex(16), secrets.token_bytes(32)
            db.execute('INSERT INTO guest_boxes (box, site, user, machine, pc, room, sealed, passkeys, made, given, used) '
                       'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (box, _site(), user, machine, pc, room, _lock_up(secret, box, user, machine, room),
                                                          json.dumps([signin['k']]), now, now, now))
        if not given:
            db.execute('INSERT INTO guest_given (site, session, signin, seal, box, at) VALUES (?,?,?,?,?,?)',
                       (_site(), claim['s'], signin['i'], seal, box, now))
        db.execute('UPDATE guest_boxes SET given=?, used=MAX(used, ?), pc=? WHERE box=?', (now, now, pc, box))
        space = s[MEDIA[medium]]
        answer = {'ok': True, 'keep': True, 'box': box, 'new': not row, 'space_mb': space,
                  'sealed': seal_answer(secret, seal, claim['s'], device, room, box, not row, space)}
    _log('key given', user, pc)       # not on record: not given; after the registry's lock, for which every sign-in waits
    return answer


def _nothing(reason):
    return {'ok': True, 'keep': False, 'reason': reason}


def new_passkey(row, passkey):
    """The one place for a passkey this box does not know: it may be the person's new phone, or somebody who had the account
    recovered. For now no key and nothing deleted; what happens later is the owner's decision."""
    return _nothing('new_passkey')


def _open_elsewhere(user, pc, device, now):
    """A box is open once: whether this person's Guest goes on at another desk of the same PC."""
    rows = frappe.get_all(api.SESSION, filters={'user': user, 'status': 'open', 'profile': 'Personal'}, fields=api.FIELDS)
    return any(row['device'] != device and _pc(row['device']) == pc for row in rules.live([api._row(r) for r in rows], now))


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_call
def start_fresh(ticket=None, device=None, room=None, key=None, signature=None, pc_key=None, pc_signature=None):
    _readable((HEX32, room), (rules.DEVICE, device))
    if not isinstance(ticket, str):
        raise No('bad_request', 400)
    now, s = int(api.clock()), api.settings()
    claim = _claim(ticket, device, now, s)
    _proven(device, key, signature, _text('tc-guest-fresh-v2', _origin(), device, claim['s'], room, hashlib.sha256(ticket.encode()).hexdigest()),
            pc_key, pc_signature)
    _session(claim, s, rules.known_as(s, device, claim.get('w')))
    if (claim.get('g') or {}).get('m') != key:
        raise No('not_proven')
    with _keys() as db:
        # The box this session was given, so a late repeat never reaches one made since.
        given = db.execute('SELECT box FROM guest_given WHERE site=? AND session=?', (_site(), claim['s'])).fetchone()
        if not given:
            raise No('not_open')
        gone = _delete(db, now, 'box=? AND user=? AND room=?', (given['box'], claim['u'], room))
        # Never a yes while the key is still there: another room's number, or a rename at this very moment.
        if db.execute('SELECT 1 FROM guest_boxes WHERE site=? AND box=?', (_site(), given['box'])).fetchone():
            raise No('not_open')
    if gone:
        _log_gone('started fresh', claim['u'], _pc(device))
    return {'ok': True}


def _said(text):
    """[(box, mb, used)] of the thin client's list; a line with anything else in it refuses the whole list."""
    try:
        rows = json.loads(text)
        if not isinstance(rows, list) or len(rows) > BOXES_MAX:
            raise ValueError
        out = []
        for row in rows:
            box, mb, used = row['box'], row['mb'], row['used']
            if set(row) != {'box', 'mb', 'used'} or not HEX32.fullmatch(box) or type(mb) is not int or type(used) is not int \
                    or not 0 <= mb <= MB_MAX or used < 0:
                raise ValueError
            out.append((box, mb, used))
        return out
    except (ValueError, TypeError, KeyError):
        raise No('bad_request', 400) from None


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_call
def boxes(device=None, room=None, at=None, boxes=None, key=None, signature=None):
    _readable((HEX32, room), (rules.DEVICE, device), (re.compile(r'\d{1,12}'), str(at)))
    if not isinstance(boxes, str) or _pc(device) != device:       # a PC speaks for its desks
        raise No('bad_request', 400)
    now, s = int(api.clock()), api.settings()
    machine = _proven(device, key, signature, _text('tc-guest-boxes-v2', _origin(), device, room, at,
                                                    hashlib.sha256(boxes.encode()).hexdigest()))[0].machine
    if abs(now - int(at)) > CLOCK_SECONDS:
        return {'ok': False, 'code': 'clock', 'now': now}
    said, gone, unknown = _said(boxes), [], []
    with _keys() as db:
        for box, mb, used in said:
            if db.execute('UPDATE guest_boxes SET mb=?, used=MAX(used, ?) WHERE site=? AND box=? AND machine=? AND room=?',
                          (mb, min(used, now), _site(), box, machine, room)).rowcount:
                continue
            on_record = db.execute('SELECT 1 FROM guest_gone WHERE site=? AND box=?', (_site(), box)).fetchone()
            (gone if on_record else unknown).append(box)
    return {'ok': True, 'delete': gone, 'unknown': unknown, 'days': s['guest_keep_days'], 'now': now}


# ---------- what ends a box here ----------

def _registry_here():
    """A site without our single sign-on has no registry, and so no boxes."""
    from erpnext_drive_integrations.portal import sso
    return sso.enabled()


def _once_saved(what, fn, *args):
    """The registry can't be undone with the ERP's database, so it is written when the change there is saved for good: an account Frappe
    refuses to delete keeps its boxes. The change goes on whatever happens here."""
    def run():
        try:
            fn(*args)
        except Exception:  # noqa: BLE001
            frappe.log_error(title=f'P236: the Guest boxes after {what} were not looked at', defer_insert=True)
    if _registry_here():
        frappe.db.after_commit.add(run)


def forget(user):
    """This person's keys go, on every PC."""
    with _keys() as db:
        return _delete(db, int(api.clock()), 'user=?', (user,))


def user_deleted(doc, method=None):
    """User after_delete. Two accounts made into one delete the old one too: there the rename decides."""
    name = doc.name
    if name in (frappe.flags.get('guest_box_renames') or ()):
        return
    _once_saved('a deleted account', lambda: None if frappe.db.exists('User', name) else forget(name))


def user_renames(doc, method=None, old=None, new=None, merge=False):
    """User before_rename: noted, so that `user_deleted` leaves it to `user_renamed`, whichever Frappe calls first."""
    frappe.flags.guest_box_renames = {*(frappe.flags.get('guest_box_renames') or ()), old}


def user_renamed(doc, method=None, old=None, new=None, merge=False):
    """User after_rename."""
    if old and new and old != new:
        _once_saved('a renamed account', _follow, old, new)


def _follow(old, new):
    """The boxes go with the person. A key is locked up for one name, so each is locked up again; where the new name has a box on that PC
    already (two accounts made into one) the old one opens no more, and the daily job deletes it."""
    frappe.flags.guest_box_renames = {*(frappe.flags.get('guest_box_renames') or ())} - {old}
    if frappe.db.exists('User', old) or not frappe.db.exists('User', new):
        return
    with _keys() as db:
        for row in db.execute('SELECT box, machine, room, sealed FROM guest_boxes WHERE site=? AND user=?', (_site(), old)).fetchall():
            if db.execute('SELECT 1 FROM guest_boxes WHERE site=? AND user=? AND machine=? AND room=?',
                          (_site(), new, row['machine'], row['room'])).fetchone():
                continue
            whose = row['machine'], row['room']
            db.execute('UPDATE guest_boxes SET user=?, sealed=? WHERE box=?',
                       (new, _lock_up(_read(row['sealed'], row['box'], old, *whose), row['box'], new, *whose), row['box']))


def employee_saved(doc, method=None):
    """Employee on_update: whoever has left; an account that is only switched off keeps its boxes."""
    user = doc.get('user_id')
    if user and doc.get('status') == 'Left':
        _once_saved('a staff record', lambda: forget(user) if _has_left(user) else None)


def _left(user):
    """For giving a key: the staff record's state, or the leaving date alone."""
    from erpnext_drive_integrations.custom_hr import access
    return access.gone_by_record(user)


def _has_left(user):
    """For deleting: only the state says so, in every staff record they have. A leaving date may be out of date, and nothing brings a key back."""
    return _left(user) and not frappe.get_all('Employee', filters={'user_id': user, 'status': ['!=', 'Left']}, limit=1)


def _account_deleted(user, since):
    """Gone, and by a deletion on record that is newer than their newest box. A name that is only missing may have been renamed: those
    boxes wait for the days without use."""
    if frappe.db.exists('User', user):
        return False
    found = frappe.get_all('Deleted Document', filters={'deleted_doctype': 'User', 'deleted_name': user}, pluck='creation',
                           order_by='creation desc', limit=1)
    return bool(found) and (frappe.utils.now_datetime() - found[0]).total_seconds() <= int(api.clock()) - since + 1


def purge():
    """Daily: boxes unused for the days of the setting, of people who left and of deleted accounts; old marks."""
    if not _registry_here():
        return 0
    now, days = int(api.clock()), api.settings()['guest_keep_days']
    with _keys() as db:
        users = [tuple(row) for row in db.execute('SELECT user, MAX(made) FROM guest_boxes WHERE site=? GROUP BY user', (_site(),))]
    gone = [user for user, newest in users if _account_deleted(user, newest) or _has_left(user)]
    with _keys() as db:
        count = _delete(db, now, 'MAX(given, used)<?', (now - days * 86400,))
        count += sum(_delete(db, now, 'user=?', (user,)) for user in gone)
        db.execute('DELETE FROM guest_given WHERE site=? AND at<?', (_site(), now - 2 * 86400))
        db.execute('DELETE FROM guest_gone WHERE site=? AND at<?', (_site(), now - GONE_DAYS * 86400))
    return count


# ---------- the administrator ----------

def _administrator():
    if 'System Manager' not in frappe.get_roles(frappe.session.user):
        raise frappe.PermissionError('tc_not_allowed')


@frappe.whitelist(methods=['GET'])
def kept():
    """Whose boxes there are, where, how big and last used when. No key, and nothing of what is in them."""
    _administrator()
    with _keys() as db:
        rows = db.execute('SELECT box, user, pc, mb, MAX(given, used) AS used FROM guest_boxes WHERE site=? ORDER BY used DESC',
                          (_site(),)).fetchall()
    return {'boxes': [{**{name: row[name] for name in ('box', 'user', 'pc', 'mb', 'used')}, 'full_name': api._full_name(row['user'])}
                      for row in rows]}


@frappe.whitelist(methods=['POST'])
def empty(box=None):
    """The administrator deletes one box: its key now, its file when the thin client asks next."""
    _administrator()
    if not isinstance(box, str) or not HEX32.fullmatch(box):
        frappe.throw('tc_bad_request')
    with _keys() as db:
        row = db.execute('SELECT user, pc FROM guest_boxes WHERE site=? AND box=?', (_site(), box)).fetchone()
        gone = row and _delete(db, int(api.clock()), 'box=?', (box,))
    if gone:
        _log_gone(f'emptied by {frappe.session.user}', row['user'], row['pc'])
    return {'ok': True}
