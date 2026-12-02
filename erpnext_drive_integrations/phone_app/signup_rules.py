"""Phone sign-up (P82; owner, 26 November and 2 December 2026): the rules, without Frappe.

A person asks for access from the phone app ("Request access"): their work mail address, mobile number, name, a face
photo and the app's install ID. Their project manager confirms the identity in person against an identity document,
then an admin (System Manager) approves, and the approval makes a single-use, expiring invitation of the sign-in
service for the ERP Mobile enrolment flow. The app fetches the invitation link once, for its own install ID only, and
creates its key in the phone's secure hardware. A replacement phone goes through both approvals again; the old key is
removed when the new one enrols.

This file holds what can be decided without a site: the settings with their defaults and ranges, the checks of what
the app sends, the sign-up ID (`signup_id`) and the check code, who may decide what, and how the sign-in service's
key list is read. `signup.py` applies them on a site; `mobile_signup.py` holds the calls.
"""
import base64
import hashlib
import hmac
import re
import secrets
import urllib.parse
import uuid

DOCTYPE = 'Phone Sign-up Request'
SETTINGS_DOCTYPE = 'Phone Sign-up Settings'
ENROLMENT_FLOW = 'erp-mobile-enrollment'  # the sign-in service's flow the invitation opens (fixed with the other half)
# The App Link the app gets (#225 L9): an https address on the ERP host, which serves the app's assetlinks.json, so
# Android opens it in ERP Mobile. The invitation's token is in the fragment, which a browser never sends to a server.
INVITE_PATH = '/erp-mobile-invite'

# ---------- the states ----------
PENDING = 'Pending identity'
CONFIRMED = 'Identity confirmed'
APPROVED = 'Approved'
ENROLLED = 'Enrolled'
REFUSED = 'Refused'
EXPIRED = 'Expired'
STATES = (PENDING, CONFIRMED, APPROVED, ENROLLED, REFUSED, EXPIRED)
OPEN = (PENDING, CONFIRMED)          # waiting for a person's decision
CLOSED = (ENROLLED, REFUSED, EXPIRED)
# What the app is told, in its own words (`status`).
APP_STATE = {PENDING: 'pending_identity', CONFIRMED: 'identity_confirmed', APPROVED: 'approved',
             ENROLLED: 'enrolled', REFUSED: 'refused', EXPIRED: 'expired'}

FIRST, REPLACEMENT = 'First phone', 'Replacement'

# The identity documents a project manager may check (the type only is recorded, never the number).
ID_DOCUMENTS = ('Aadhaar', 'PAN card', 'Driving licence', 'Voter ID', 'Passport', 'Company ID card')


class SignupError(Exception):
    """A refusal with a code the app tells apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- the admin settings: defaults and ranges, in one place ----------
# request_expiry_hours: three days covers a weekend and a project manager on another site; never above two weeks.
# invitation_valid_hours: the person opens the app within a day of the approval; the link is single-use and handed to
#   that install only, so a day is safe; never above a day, the most the sign-in service accepts (CONTRACT.md 5.4).
# requests_per_address_hour: field teams share one mobile network address (carrier NAT), so the per-address limit is
#   generous; the per-install and per-person limits do the real work.
# requests_per_install_day: an app that keeps asking is stopped.
# requests_per_person_day: one person asked for more often than this in a day is not asked for again that day (the
#   app is answered as usual, so nobody learns whether a person has an account).
# status_per_install_hour: the app polls; once every 10 seconds at most by default.
# check_code_tries: wrong check codes a project manager may enter before the request is refused.
SETTINGS = (
    {'key': 'request_expiry_hours', 'label': 'Hours a sign-up request waits for its approvals', 'default': 72,
     'low': 1, 'high': 336},
    {'key': 'invitation_valid_hours', 'label': 'Hours the approved invitation stays valid', 'default': 24,
     'low': 1, 'high': 24, 'owner_only': True},
    {'key': 'requests_per_address_hour', 'label': 'Sign-up requests from one network address in an hour',
     'default': 20, 'low': 5, 'high': 200},
    {'key': 'requests_per_install_day', 'label': 'Sign-up requests from one app install in a day', 'default': 5,
     'low': 1, 'high': 20},
    {'key': 'requests_per_person_day', 'label': 'Sign-up requests for one person in a day', 'default': 3,
     'low': 1, 'high': 10},
    {'key': 'status_per_install_hour', 'label': 'Status checks from one app install in an hour', 'default': 360,
     'low': 60, 'high': 3600},
    {'key': 'check_code_tries', 'label': 'Wrong check codes before the request is refused', 'default': 5,
     'low': 3, 'high': 10, 'owner_only': True},
)
# The security numbers (the owner's working agreements: owner-only within their ranges): how long a link may be used,
# and how many check codes may be guessed.
SETTING = {s['key']: s for s in SETTINGS}
DEFAULTS = {s['key']: s['default'] for s in SETTINGS}
OWNER_ONLY = tuple(s['key'] for s in SETTINGS if s.get('owner_only'))


def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused (ValueError)."""
    spec = SETTING[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return spec['default']
    wrong = ValueError(f"{spec['label']}: a whole number from {spec['low']} to {spec['high']}.")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise wrong
    if isinstance(value, (int, float)):
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'\d{1,6}', value.strip()):
        number = int(value.strip())
    else:
        raise wrong
    if not spec['low'] <= number <= spec['high']:
        raise wrong
    return number


def owner_only_changed(stored, previous):
    """The security numbers a save would change (an empty field stands for the default, so emptying one is a change
    only when the default differs from what was in force)."""
    changed = []
    for key in OWNER_ONLY:
        try:
            before = checked_setting(key, (previous or {}).get(key))
        except ValueError:
            before = SETTING[key]['default']
        after = checked_setting(key, (stored or {}).get(key))
        if after != before:
            changed.append(key)
    return changed


def settings_from(values):
    """Every setting from a stored record (a dict or None), each within its range; a stored value out of range (written
    around the form) falls back to the default instead of breaking sign-up."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    return out


# ---------- what the app sends ----------
EMAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+')
NAME = re.compile(r"[^\W\d_](?:[^\W\d_]|[ .'-]){0,59}", re.UNICODE)
INSTALL_ID = re.compile(r'[A-Za-z0-9_-]{32,128}')
VERSION = re.compile(r'[A-Za-z0-9._-]{1,20}')
SIGNUP_ID = re.compile(r'[A-Za-z0-9_-]{48}')
REASON_MAX = 280


def email(value):
    """The work mail address, trimmed and in lower case (the user name is the full mail address, owner 27 November)."""
    text = value.strip().lower() if isinstance(value, str) else ''
    if len(text) > 140 or not EMAIL.fullmatch(text):
        raise SignupError('Enter your work mail address.', 'email_invalid')
    return text


def mobile(value):
    """The mobile number as digits, 10 to 15 of them (a leading +, spaces and dashes are dropped)."""
    text = value.strip() if isinstance(value, str) else ''
    if not re.fullmatch(r'\+?[0-9 ()-]{10,24}', text):
        raise SignupError('Enter your mobile number.', 'mobile_invalid')
    digits = re.sub(r'\D', '', text)
    if not 10 <= len(digits) <= 15:
        raise SignupError('Enter your mobile number.', 'mobile_invalid')
    return digits


def same_mobile(a, b):
    """Two numbers are the same person's when their last ten digits agree (country code written or not)."""
    a, b = re.sub(r'\D', '', str(a or '')), re.sub(r'\D', '', str(b or ''))
    return len(a) >= 10 and len(b) >= 10 and a[-10:] == b[-10:]


def name(value, required):
    """A first name (required) or surname (optional; many people use one name, owner 27 November 2026), as on the
    identity document: letters, spaces, dots, apostrophes and hyphens, up to 60."""
    text = ' '.join(value.split()) if isinstance(value, str) else ''
    if not text:
        if required:
            raise SignupError('Enter your first name as on your identity document.', 'name_invalid')
        return ''
    if not NAME.fullmatch(text):
        raise SignupError('Enter your name as on your identity document, in letters.', 'name_invalid')
    return text


def install_id(value):
    """The app's install ID: random, made by the app once, 32 to 128 of A-Z a-z 0-9 _ -. Only its hash is kept."""
    if not isinstance(value, str) or not INSTALL_ID.fullmatch(value):
        raise SignupError('The app could not identify itself. Update the app.', 'install_id_invalid')
    return value


def confirmation(value):
    """The version of the confirmation text the person confirmed in the app with their fingerprint (only their own
    fingerprints and face are on the phone; owner, 1 December 2026)."""
    text = value.strip() if isinstance(value, str) else str(value) if isinstance(value, int) and value > 0 else ''
    if not VERSION.fullmatch(text):
        raise SignupError('Confirm that only your own fingerprints and face are on this phone.',
                          'confirmation_needed')
    return text


def reason(value):
    text = ' '.join(value.split()) if isinstance(value, str) else ''
    if not text:
        raise SignupError('Say why the request is refused.', 'reason_needed')
    return text[:REASON_MAX]


def id_document(value):
    if value not in ID_DOCUMENTS:
        raise SignupError('Choose the identity document you checked.', 'id_document_needed')
    return value


def install_hash(install):
    return hashlib.sha256(str(install).encode()).hexdigest()


# ---------- the sign-up ID and the check code ----------
# The sign-up ID the app gets is the same kind of value whether or not the person was found, so the answer tells nobody
# whether an account exists. It carries its own expiry and is bound to the install ID by a keyed MAC: only the
# install that asked can read its status. Only its SHA-256 is kept on the request.

def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def _unb64(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _key(secret, purpose):
    return hmac.new(str(secret or '').encode(), purpose.encode(), hashlib.sha256).digest()


def make_signup_id(secret, install_digest, expires_epoch, rand=None):
    """48 characters: 16 random bytes, the expiry (5 bytes, epoch seconds) and a 15-byte MAC over both and the
    install's hash."""
    if not secret:
        raise SignupError('Sign-up is not available at the moment.', 'not_available')
    rand = rand if rand is not None else secrets.token_bytes(16)
    body = rand + int(expires_epoch).to_bytes(5, 'big')
    mac = hmac.new(_key(secret, 'signup-id'), body + install_digest.encode(), hashlib.sha256).digest()[:15]
    return _b64(body + mac)


def read_signup_id(secret, signup_id, install_digest):
    """The expiry (epoch seconds) of a sign-up ID made for this install, or None for anything else: another install's
    ID, a changed one or rubbish all answer None alike."""
    if not secret or not isinstance(signup_id, str) or not SIGNUP_ID.fullmatch(signup_id):
        return None
    try:
        raw = _unb64(signup_id)
    except (ValueError, TypeError):
        return None
    if len(raw) != 36:
        return None
    body, mac = raw[:21], raw[21:]
    expected = hmac.new(_key(secret, 'signup-id'), body + install_digest.encode(), hashlib.sha256).digest()[:15]
    if not hmac.compare_digest(mac, expected):
        return None
    return int.from_bytes(body[16:], 'big')


def signup_hash(signup_id):
    return hashlib.sha256(str(signup_id).encode()).hexdigest()


def check_code(secret, signup_id):
    """Six digits the app shows on the person's phone. The project manager types them in when confirming, which proves
    the phone in front of them is the one that asked. Not shown to the project manager by the server."""
    digest = hmac.new(_key(secret, 'signup-code'), str(signup_id).encode(), hashlib.sha256).digest()
    return f'{int.from_bytes(digest[:8], "big") % 1_000_000:06d}'


def code_digest(secret, code):
    """What the request keeps of the check code: a keyed hash, so nobody who can read the request (an admin in the
    Desk) learns the code and could confirm without the phone in front of them."""
    return hmac.new(_key(secret, 'signup-code-kept'), str(code).encode(), hashlib.sha256).hexdigest()


def same_code(secret, sent, kept_digest):
    text = re.sub(r'\D', '', str(sent or ''))
    return len(text) == 6 and hmac.compare_digest(code_digest(secret, text), str(kept_digest or ''))


def repeat_key(secret, install_digest, request_id):
    """The cache key under which a resend of the same request (same install, same request ID) finds its first
    answer, for a found person and an unknown one alike."""
    digest = hmac.new(_key(secret, 'signup-repeat'), f'{install_digest}\0{request_id}'.encode(),
                      hashlib.sha256).hexdigest()
    return 'phone_app:signup:repeat:' + digest[:32]


def count_key(secret, what, value, bucket):
    """A cache key that counts one thing (`address`, `install`, `person`, `status`) in one hour or day, without the
    value itself: an HMAC keyed with the site's own key."""
    digest = hmac.new(_key(secret, 'signup-count'), f'{what}\0{value}\0{bucket}'.encode(), hashlib.sha256).hexdigest()
    return f'phone_app:signup:{what}:' + digest[:24]


def content_digest(fields):
    """A fingerprint of a request's content, the photo by its hash only: a resend with other content under the same
    request ID is refused (`request_id_mismatch`)."""
    text = '\0'.join(str(fields.get(k) or '') for k in sorted(fields))
    return hashlib.sha256(text.encode()).hexdigest()


# ---------- who the person is ----------

def match(people):
    """The one person a request names, from the candidates found by mail address and by mobile number: a list of
    {'key', 'user', 'employee'} (one entry per record found; `key` names the person, so a User and their Employee
    are one). None unless exactly one person is found. Two people behind one address or number is not a match: the
    request is answered as usual and nothing is made, so it cannot reach the wrong person."""
    keys = {p['key'] for p in people if p and p.get('key')}
    if len(keys) != 1:
        return None
    key = keys.pop()
    found = [p for p in people if p and p.get('key') == key]
    return {'key': key, 'user': next((p['user'] for p in found if p.get('user')), None),
            'employee': next((p['employee'] for p in found if p.get('employee')), None)}


def person_key(user, employee):
    return ('user:' + user) if user else ('employee:' + str(employee))


# ---------- who decides ----------

def marks(employees=(), mails=(), mobiles=()):
    """What makes a human the same human across accounts: their employee records, mail addresses and mobile numbers
    (the last ten digits)."""
    out = {'employee:' + str(e) for e in employees if e}
    out |= {'mail:' + str(m).strip().lower() for m in mails if m and str(m).strip()}
    for number in mobiles:
        digits = re.sub(r'\D', '', str(number or ''))
        if len(digits) >= 10:
            out.add('mobile:' + digits[-10:])
    return out


def own(actor, person_users, actor_marks=(), person_marks=()):
    """Whether the actor is the person the request is for: their user, or the same human by any employee record,
    mail address or mobile number on record (a second account of the same person counts)."""
    if actor and actor in {u for u in person_users if u}:
        return True
    return bool(set(actor_marks) & set(person_marks))


def identity_checkers(project_managers, hr_heads, person_users):
    """Who confirms the person's identity: the project managers of the person's sites, never the person. When the
    person has none (office staff; the only project manager of their own site), the HR Head does, never the person."""
    people = {u for u in person_users if u}
    managers = sorted({u for u in project_managers if u and u not in people})
    if managers:
        return managers, 'project_manager'
    return sorted({u for u in hr_heads if u and u not in people}), 'hr_head'


def may_approve(actor, is_admin, person_users, identity_by, actor_marks=(), person_marks=(), checker_marks=()):
    """The admin's approval: a System Manager (a real person, never the user Administrator), never the person, and
    never the one who confirmed the identity, under any of their accounts (two different people decide). Answers
    None or (sentence, code)."""
    if not is_admin:
        return 'Only an admin approves a phone sign-up.', 'not_allowed'
    if own(actor, person_users, actor_marks, person_marks):
        return 'Nobody approves their own sign-up.', 'own_request'
    if actor == identity_by or set(actor_marks) & set(checker_marks):
        return 'A second person approves: you confirmed this identity.', 'second_approver_needed'
    return None


def stamp(moment):
    """A record's `modified` as the app gets it and sends it back (the text Frappe stores, to the microsecond)."""
    if moment is None:
        return None
    if hasattr(moment, 'isoformat'):
        return moment.isoformat(sep=' ', timespec='microseconds')
    return str(moment)


def stale(seen_version, seen_state, version_now, state_now):
    """None when the decision is made on what the person saw; `decided` when the state moved on; `changed` when the
    request changed in the same state."""
    if seen_state not in (None, '') and str(seen_state) != str(state_now or ''):
        return 'decided'
    if str(seen_version) != str(version_now):
        return 'changed'
    return None


# ---------- the sign-in service ----------

def aaguid(value):
    """An AAGUID in its usual text form, lower case; None when it is not one."""
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def key_aaguid(row):
    """The AAGUID of one key as the sign-in service lists it: its own field, or its device type's."""
    found = row.get('aaguid') if isinstance(row, dict) else None
    if not found and isinstance(row, dict) and isinstance(row.get('device_type'), dict):
        found = row['device_type'].get('aaguid')
    return aaguid(found) if found else None


def mobile_keys(rows, app_aaguid):
    """The person's keys made with ERP Mobile's AAGUID, among the sign-in service's answers ({pk, aaguid}). A key
    whose record gives no AAGUID makes the answer unknown (SignupError): the old key could not be told apart, so the
    approval stops instead of leaving it."""
    keys = []
    for row in rows:
        found = key_aaguid(row)
        if found is None:
            raise SignupError('The sign-in service did not say which app made a key. Nothing was changed.',
                              'signin_service_error')
        if found == app_aaguid:
            keys.append(str(row.get('pk')))
    return sorted(keys)


def new_keys(current, before, accepted=None):
    """Keys of the app that were not there at the approval: the phone enrolled. With `accepted` (the person's
    `attributes.app_keys`), only keys the sign-in service's rule accepted count; a key of the app without its record
    was made in a step the app did not finish (CONTRACT.md 5.8) and is not an enrolment."""
    found = set(current) - set(before)
    if accepted is not None:
        found &= set(accepted)
    return sorted(found)


def invitation_link(base_url, invitation_pk, flow=ENROLMENT_FLOW):
    """The sign-in service's own invitation address (for the record; the app gets `app_link`)."""
    return f'{base_url.rstrip("/")}/if/flow/{flow}/?itoken={invitation_pk}'


def app_link(erp_url, invitation_pk, flow=ENROLMENT_FLOW):
    """The verified App Link the app gets: `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=<slug>`. The
    app reads the fragment and runs the enrolment flow with its own HTTP client, against the sign-in service it
    already knows (never an address taken from the link)."""
    return f'{erp_url.rstrip("/")}{INVITE_PATH}#' + urllib.parse.urlencode({'itoken': invitation_pk, 'flow': flow})


def shown_state(state, identity_confirmed, now_epoch, expires_epoch):
    """What `status` tells the app. Until the identity was confirmed in person, a refused or early-closed request reads
    as waiting until its signed expiry, exactly like a request for nobody: otherwise a stranger who asks with someone's
    mail address would learn that the address has an account when a project manager refuses. The real person hears
    a refusal from the project manager in person."""
    if not identity_confirmed and state in (REFUSED, EXPIRED):
        return PENDING if now_epoch <= expires_epoch else EXPIRED
    return state


def alert_key(key):
    """The admin inbox's key form: a-z 0-9 . _ : -, up to 80."""
    return re.sub(r'[^a-z0-9._:-]', '-', ('signup-' + str(key)).lower())[:80]


def invitation_name(request_name, rand=None):
    """The invitation's name in the sign-in service (letters, digits, - and _ only)."""
    tail = rand if rand is not None else secrets.token_hex(3)
    return re.sub(r'[^a-z0-9_-]', '-', f'erp-mobile-{request_name}-{tail}'.lower())[:100]


def fixed_data(username, mail, request_name):
    """What the invitation fixes for the enrolment flow (the interface with the sign-in service's half, fixed on
    2 December 2026): the user name is the full mail address."""
    return {'username': username, 'email': mail, 'erp_signup_request': request_name}
