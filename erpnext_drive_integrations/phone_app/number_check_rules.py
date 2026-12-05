"""The mobile number check by reverse SMS (P184; owner, 4 December 2026): the rules, without Frappe.

The person's own phone sends an SMS with a one-time code to the company's receiving number; the server matches the
code and the sender's number with the number on the person's record. It proves control of the number, not identity
or authority. `number_check.py` applies these rules on a site.

* **The code** is 8 characters from an alphabet without 0, 1, I and O (40 bits), so it survives being read and typed.
  It is derived from a random seed with the site's key; the record keeps the seed and a keyed hash of the code, never
  the code. The server can show the same code again while the check waits; a reader of the record cannot.
* **States:** `Waiting`, `Matched`, `Expired`, `Wrong number` (the code came from another number than the one on
  record) and `Verified in person` (the project manager's fallback). The app sees `waiting`, `matched`, `expired`,
  `wrong_number`, and `none` when the person has no check yet.
* **Settings** (defaults and ranges) are in `signup_rules.SETTINGS` with the other phone sign-up settings:
  `number_check_code_minutes`, `number_check_tries_day`, `number_check_inbound_per_sender_hour`.
"""
import hashlib
import hmac
import re

from erpnext_drive_integrations.phone_app import signup_rules

RECEIVER_ROLE = 'SMS Receiver'   # the account signed in on the receiver phone (owner, 5 December 2026)
LATE_HOURS = 24                  # a message the receiver phone hands over late is still matched this long
MISSED_BEATS = 3                 # check-ins the receiver phone may miss before the admin is alerted (fixed in code)
NO_RECEIVER, NEVER_HEARD, SILENT = 'no_receiver', 'never_heard', 'silent'
RECEIVER_PROBLEMS = {
    NO_RECEIVER: 'No enabled account holds the role "SMS Receiver", so no verification message can arrive. '
                 'See the SOP "The number check\'s receiver phone".',
    NEVER_HEARD: 'The receiver phone has not checked in yet. Sign the app in on it as the receiver account. '
                 'See the SOP "The number check\'s receiver phone".',
    SILENT: 'The receiver phone has not checked in for more than {minutes} minutes. People verifying their number '
            'are waiting. Check its power, signal, SIM and that the app is open. See the SOP "The number check\'s '
            'receiver phone".',
}
DOCTYPE = 'Phone Number Check'
WAITING, MATCHED, EXPIRED, WRONG_NUMBER, IN_PERSON = ('Waiting', 'Matched', 'Expired', 'Wrong number',
                                                     'Verified in person')
STATES = (WAITING, MATCHED, EXPIRED, WRONG_NUMBER, IN_PERSON)
VERIFIED = (MATCHED, IN_PERSON)
NONE = 'none'
APP_STATE = {WAITING: 'waiting', MATCHED: 'matched', EXPIRED: 'expired', WRONG_NUMBER: 'wrong_number',
             IN_PERSON: 'matched'}
SMS, PERSON = 'sms', 'in_person'   # how a number was verified (`how` in the app's answer)

ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'   # 32 symbols: no 0, 1, I or O
CODE_LENGTH = 8
CODE = re.compile(f'[{ALPHABET}]{{{CODE_LENGTH}}}')
TEXT_MAX = 500          # an SMS body longer than this is not read
CANDIDATES_MAX = 5      # codes looked up from one message, at most
REASON_MIN, REASON_MAX = 5, 280


class NumberCheckError(Exception):
    """A refusal with a code the app tells apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def _key(secret, purpose):
    return hmac.new(str(secret or '').encode(), purpose.encode(), hashlib.sha256).digest()


def code(secret, seed):
    """The one-time code of a check, from its random seed and the site's key: 5 bits per character."""
    if not secret or not seed:
        raise NumberCheckError('A code needs the site\'s key and a seed.', 'number_check_error')
    number = int.from_bytes(hmac.new(_key(secret, 'number-check-code'), str(seed).encode(),
                                     hashlib.sha256).digest()[:5], 'big')
    return ''.join(ALPHABET[(number >> (5 * i)) & 31] for i in range(CODE_LENGTH))


def code_digest(secret, value):
    """What the record keeps of the code: a keyed hash, also what an inbound message's code is looked up by."""
    return hmac.new(_key(secret, 'number-check-kept'), str(value).encode(), hashlib.sha256).hexdigest()


def message(value):
    """The SMS the app fills in for the person to send. It says whose step this is, so nobody sends it for another."""
    return f'VERIFY {value} Send this only to verify your own number in the company app.'


def codes_in(text):
    """The codes an SMS body may carry: every run of letters and digits of the code's length and alphabet, upper or
    lower case, the first few only. Anything that is not text, or too long, carries none."""
    if not isinstance(text, str) or len(text) > TEXT_MAX:
        return []
    found = []
    for token in re.findall(r'[A-Za-z0-9]+', text):
        token = token.upper()
        if CODE.fullmatch(token) and token not in found:
            found.append(token)
    return found[:CANDIDATES_MAX]


def number(value):
    """A mobile number as digits (10 to 15), or None when it is not one (an alphanumeric sender, a short code)."""
    try:
        return signup_rules.mobile(str(value or ''))
    except signup_rules.SignupError:
        return None


def same_number(a, b):
    """The same number when the last ten digits agree (country code written or not), as phone sign-up compares."""
    return signup_rules.same_mobile(a, b)


def mask(value):
    """A number as the record shows a sender that is not the person's: only its last four digits."""
    digits = re.sub(r'\D', '', str(value or ''))
    return ('x' * max(len(digits) - 4, 0) + digits[-4:]) if digits else ''


def inbound_outcome(state, expires_at, at, sender, on_record):
    """What a message carrying a check's code does to it: None when the check no longer waits (a second message, a
    code already used: nothing changes), `Expired` after its time, `Wrong number` when the sender is not the number
    on the person's record, else `Matched`."""
    if state != WAITING:
        return None
    if at > expires_at:
        return EXPIRED
    if not number(sender) or not same_number(sender, on_record):
        return WRONG_NUMBER
    return MATCHED


def shown_state(state, expires_at, now):
    """The state the app is told: a check still `Waiting` after its time reads as expired."""
    if state == WAITING and expires_at is not None and now > expires_at:
        return APP_STATE[EXPIRED]
    return APP_STATE.get(state, NONE)


def received_time(received_at, requested_at, now):
    """When the message counts as received: the gateway's time when it lies between the check's start and now (an
    SMS may wait in the receiving device), else now. A time in the future or before the code existed is not believed."""
    if received_at is not None and requested_at is not None and requested_at <= received_at <= now:
        return received_at
    return now


def tries_left(used, limit):
    return max(int(limit) - int(used or 0), 0)


def reason(value):
    """Why a number was verified in person: one line, 5 to 280 characters after trimming, with something visible."""
    text = ' '.join(str(value or '').split())
    if len(re.sub(r'[\W_]', '', text, flags=re.UNICODE)) < REASON_MIN or len(text) > REASON_MAX:
        raise NumberCheckError(f'Say why, in {REASON_MIN} to {REASON_MAX} characters.', 'reason_needed')
    return text


def may_verify_in_person(actor, is_admin, checkers, same_human):
    """Who records the in-person check: the person's project manager (their site's, else the HR Head, as for the
    identity check) or the admin; never the person, under any of their accounts. Answers None or (sentence, code)."""
    if same_human:
        return ('Nobody verifies their own number.', 'own_request')
    if not is_admin and actor not in (checkers or ()):
        return ('Only the person\'s project manager or the admin records this.', 'not_allowed')
    return None


def count_key(secret, what, value, bucket):
    """A cache key that counts one thing in one hour or day without the value itself (as phone sign-up's)."""
    digest = hmac.new(_key(secret, 'number-check-count'), f'{what}\0{value}\0{bucket}'.encode(),
                      hashlib.sha256).hexdigest()
    return f'phone_app:number_check:{what}:' + digest[:24]


# ---------- the receiver phone ----------

def silent_after(beat_minutes):
    """Minutes of silence after which the admin is alerted: three missed check-ins."""
    return int(beat_minutes) * MISSED_BEATS


def receiver_problem(has_receiver, last_heard, now, beat_minutes):
    """None while the receiver phone is fine; else why the admin is alerted."""
    if not has_receiver:
        return NO_RECEIVER
    if last_heard is None:
        return NEVER_HEARD
    return SILENT if (now - last_heard).total_seconds() > silent_after(beat_minutes) * 60 else None
