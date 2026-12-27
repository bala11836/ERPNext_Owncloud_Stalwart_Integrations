"""The owner and the administrators (P398): the rules that need no database, and every text a person sees.

`TEXTS` holds the texts the owner agreed, word for word. A new situation needs an agreed text first; `NO_TEXT_YET`
holds the codes shown without one.
"""
import hashlib
import hmac
import json
import math
import re
import secrets

# ---------- the agreed texts ----------
TEXTS = {
    'make_password': 'Make your master password. You need it only if you lose your phone. Write it down and keep it in a '
                     'safe place.',
    'password_weak': 'Use at least 16 characters, with capital and small letters, a number and a sign.',
    'password_common': 'This password is easy to guess. Choose another one.',
    'password_wrong': 'This is not the master password. Nothing was changed.',
    'password_locked': 'Too many tries. Try again in 1 hour.',
    'new_phone': 'The owner now uses a new phone. If you did not expect this, call the owner.',
    'add_mail': "Add a recovery email outside this company's mail. It helps you if you lose your phone and your master "
                'password.',
    'mail_code_sent': 'We sent a code to your recovery email. Enter it here.',
    'vote': '{name} lost their phone and asks to be the owner again. Call them first to be sure. Approve?',
    'waiting': 'Your request is accepted. You are the owner again in 24 hours, unless someone stops it.',
    'asked': 'Someone asks to become the owner again. If this is not right, stop it now.',
    'stopped': 'The request was stopped. Nothing was changed.',
    'owner_is_admin': 'You are now the administrator, because the last one left.',
    'owner_phone_needed': "The owner's phone is not set up yet. Set it up first, then you can leave.",
}
# The refusals agreed on 26 December 2026: one sentence for each group of codes. Every one ends with NOTHING; the code
# itself stays in the answer and the log.
NOTHING = ' Nothing was changed.'
REFUSALS = {
    ('owner_only', 'face_owner_only', 'not_allowed'): 'Only the owner can do this.',
    ('owner_phone_only', 'leave_on_phone_only', 'phone_only'): 'Do this in the phone app, with your fingerprint.',
    ('phone_not_confirmed', 'signature_needed'): 'Your phone is not set up for this yet.',
    ('administrator_protected',): 'Only the owner can change an administrator.',
    ('admin_paused',): 'This administrator is paused. Only the owner can lift it.',
    ('admin_not_confirmed',): 'The owner has not confirmed this administrator.',
    ('already_admin', 'not_admin', 'already_paused', 'not_paused', 'owner_exists', 'area_already', 'area_not_in'): 'This is already done.',
    ('own_request', 'area_not_for_yourself'): 'Choose another person.',
    ('two_roles',): 'One person cannot be administrator and HR Head. Choose another person.',   # agreed on 27 December 2026
    ('not_found', 'person_inactive'): 'This person was not found or cannot sign in.',
    ('role_profile',): "This person's roles come from a role profile. Change the profile first.",
    ('last_admin',): 'This is the last administrator who can sign in.',
    ('no_owner', 'not_named'): 'There is no owner yet.',
    ('owner_named_already',): 'An owner has already been named.',
    ('several_owners', 'owner_record_unreadable', 'server_only'): 'This needs the person who runs the server.',
    ('mail_invalid', 'mail_not_outside'): 'Use a mail address outside this company.',
    ('mail_not_sent',): 'The code could not be sent. Try again.',
    ('code_wrong', 'code_expired'): 'This code is wrong or too old. Ask for a new one.',
    ('code_limit',): 'Too many codes today. Try again tomorrow.',
    ('face_needed',): 'Do the face check first.',
    ('face_not_usable',): 'Your face check cannot be used here. Try another way.',
    ('way_not_available', 'area_not_on'): 'This way is not set up. Try another way.',
    ('request_running',): 'A request is already running.',
    ('request_too_old',): 'This request is too old. Start again.',
    ('nothing_to_stop',): 'There is nothing to stop.',
    ('already_voted',): 'You have already answered.',
}
TEXTS.update({code: sentence + NOTHING for codes, sentence in REFUSALS.items() for code in codes})
TEXTS['password_needed'] = TEXTS['make_password']
# The messages agreed on 26 December 2026.
TEXTS.update({
    'notice_owner_named': 'You were named as the owner. Confirm it on your phone.',
    'notice_owner_named_others': 'An owner has already been named.',
    'notice_owner_changed': '{name} is now the owner.',
    'notice_owner_was': 'You are no longer the owner.',
    'notice_admin_added': '{name} is now an administrator.',
    'notice_admin_removed': '{name} is no longer an administrator.',
    'notice_admin_paused': '{name} was paused by {by}.',
    'notice_admin_lifted': '{name} is active again.',
    'notice_you_are_admin': 'You are now an administrator.',
    'notice_no_hr_head': 'There is no HR Head. Choose one.',   # agreed on 27 December 2026
    # installed.installed_list and `confirm`, to the owner (agreed on 27 December 2026); sentences, no codes of an answer
    'list_changed': 'The list has changed. Please look again.' + NOTHING,   # beside the code request_too_old
    'list_merged': '{old} is now part of {new}. Its head was taken off. Please look at the list again.',
    'list_uncounted': 'What was done during set-up could not be counted completely. Call the person who runs the server.',
    # installed.look_for_leavers, to the owner and the person (owner, 27 December 2026: "go")
    'notice_left_administrator': 'By the staff record, {name} has left and no longer counts as administrator. If this is wrong, ask HR.',
    'notice_left_hr_head': 'By the staff record, {name} has left and no longer counts as HR Head. If this is wrong, ask HR.',
    'notice_owner_tries': 'Someone tried five times to become the owner again and failed. Call the owner.',
    'notice_tampering': 'Someone tried to change the owner or an administrator outside the allowed way.',
    # Only to the owner's old phone and recovery email: administrators never learn that a master password exists.
    'notice_new_phone_reason': 'Your master password was used to ask for a new phone. If this was not you, stop it now.',
    'mail_code': 'Your code is {code}. It works for 15 minutes. Give it to nobody.',
    'mail_code_subject': 'It works for 15 minutes. Give it to nobody.',   # the code never stands in a subject line
    # A pass for normal browsers (portal/browser_block.py): the owner is told.
    'notice_browser_pass': '{by} gave {name} a pass for normal browsers until {until}. Reason: {reason}.',
    # Agreed on 27 December 2026, also for the administrators' alert inbox.
    'browser_block_off': 'Normal browsers are open again for everybody. This was done on the server. Did you know about this?',
    'notice_pass_untold': "{name}'s pass works, but the owner could not be told. Please tell them.",
    # An administrator of the sign-in service who opens the Desk as somebody else (portal/same_person.py): to them, and to the owner.
    'acting_refused': 'You cannot open the Desk as {name}. Sign in as yourself.',
    'notice_acting_refused': '{by} tried to open the Desk as {name} on {day} at {time}. It was refused.',
    'notice_time_zone': '{by} changed the time zone from {before} to {after}.',
    # Who may look into a department, a project or a high-level group (team_tasks/areas.py).
    'area_head_only': 'Only the head of {area} can do this.' + NOTHING,
    'area_manager_only': 'Only the project manager of project {area} can do this.' + NOTHING,
    'area_hr_head_only': 'Only the HR Head can do this.' + NOTHING,
    'notice_area_let_in': '{by} let you into {area}.',
    # To the person whose mailbox was opened in an emergency (mailbox_message.py): at once, or when it is over.
    'notice_mailbox_opened': 'Your mailbox was opened for {name} from {start} to {end}. Reason: {reason}. Questions? Ask HR.',
    'notice_mailbox_open_now': 'Your mailbox is open for {name} until {end}. Reason: {reason}. Questions? Ask HR.',
    # To the HR Head, a week before the mailbox of somebody who has left closes (mailbox_left.py; owner, 27 December 2026).
    'notice_mailbox_left_ends': '{name} can read the mailbox of {whose}, who has left, until {until}. Extend it if {name} still needs it.',
})
# Not sent while the site is being set up (`installed.quiet`; owner, 27 December 2026: "otherwise everybody gets too many messages").
QUIET_IN_SETUP = frozenset({'notice_you_are_admin', 'notice_admin_added', 'notice_admin_removed', 'notice_no_hr_head', 'notice_browser_pass'})
# Codes shown without a sentence; tests/test_owner_and_administrators.py names each. Those of content_guard.py wait for the owner's texts
# and those of mailbox_access.py too (proposals in docs/guides/content-privacy.md, section 8).
NO_TEXT_YET = ('notice_content_username', 'notice_content_email', 'notice_content_mailbox', 'notice_content_chat', 'notice_content_groups',
               'notice_content_drive_admin', 'notice_content_rules', 'notice_content_impersonate', 'notice_content_silent',
               'notice_content_unreadable', 'notice_content_account', 'notice_content_setup', 'notice_content_secret',
               'notice_content_recovery', 'notice_content_log', 'notice_content_more', 'notice_content_lowered',
               'notice_mailbox_waits', 'notice_mailbox_two_roles', 'notice_mailbox_shrunk', 'notice_mailbox_special',
               'notice_mailbox_hold_asked', 'notice_mailbox_hold_again',
               # mailbox_access.py: the lines of Monday's report (those for somebody who has left are agreed, 27 December 2026), then what the phone app is refused with
               'line_mailbox_title', 'line_mailbox_shared', 'line_mailbox_emergency', 'line_mailbox_ended',
               'line_mailbox_closed', 'line_mailbox_own', 'line_mailbox_unknown', 'line_mailbox_listed',
               'line_mailbox_asked', 'line_mailbox_held', 'line_mailbox_again', 'line_mailbox_released', 'line_mailbox_untold',
               'line_mailbox_gone', 'line_mailbox_when') + (MAILBOX_CODES := (
               'mailbox_hr_head_only', 'mailbox_no_hr_head', 'mailbox_two_roles', 'mailbox_owner_decides', 'mailbox_not_for_yourself',
               'mailbox_reason', 'mailbox_still_here', 'mailbox_open_already', 'mailbox_own_already', 'mailbox_reader_own',
               'mailbox_reader_admin', 'mailbox_second_only', 'mailbox_of_the_owner', 'mailbox_not_ready', 'mailbox_not_one_person', 'mailbox_name_waits',
               'mailbox_not_longer'))


def text(code, /, **values):
    """The agreed text of a code, or the code itself while no text is agreed."""
    found = TEXTS.get(code)
    if found is None:
        if code not in NO_TEXT_YET:
            raise KeyError(code)
        return code
    return found.format(**values) if values else found


def bell(line):
    """A line for the ERP's bell, with words somebody typed in it. The Desk shows it as HTML, the phone and the lists as plain
    text, so it is not escaped (they would show the escapes): it only holds nothing that could open a tag."""
    return line.replace('<', '\u2039').replace('>', '\u203a')


# ---------- fixed numbers (security floors; no setting) ----------
PASSWORD_LEAST = 16
PASSWORD_MOST = 200          # a slow hash of a huge text would be a way to keep the server busy
PASSWORD_TRIES = 5
PASSWORD_LOCK_HOURS = 1
WAIT_HOURS = 24
NAMED_DAYS = 7               # a named owner who never confirms does not block the seat for ever
FACE_FRESH_MINUTES = 60      # a passed face check counts for the steps of the same sitting only
CODE_DIGITS = 8
CODE_MINUTES = 15
CODE_TRIES = 5
CODES_A_DAY = 5
# A message to a person that the owner held back (one record: personal_told.py; a mailbox: mailbox_message.py): when the days are over the owner is
# asked every day; so many days after the first of these questions without an answer the person is told. Our default, no setting.
NO_ANSWER_DAYS = 7
STOPS_KEPT = 10              # who stopped a request of the owner, and when: the last ones
ADMIN_ROLE = 'System Manager'
# Roles that are an administrator's by themselves: System Manager; Administrator (Frappe answers every role for it);
# Script Manager (writes the server's own code).
ADMIN_ROLES = frozenset({ADMIN_ROLE, 'Administrator', 'Script Manager'})
# Who may write one of these can make himself or anybody an administrator, sign in as somebody else or write this record.
POWER_DOCTYPES = frozenset({
    'User', 'Has Role', 'Role', 'Role Profile', 'User Role Profile', 'Custom DocPerm', 'DocPerm', 'DocType',
    'Server Script', 'System Console', 'Package Import', 'OAuth Bearer Token', 'OAuth Authorization Code',
    'OAuth Client', 'Social Login Key', 'LDAP Settings', 'User Type', 'User Invitation', 'Owner Record',
    'Field Face Enrolment', 'Phone Sign-up Request'})
# Roles the system itself gives and takes with an employee's record; never an administrator's power.
SYSTEM_GIVEN = frozenset({'Employee', 'Employee Self Service', 'Request Approver', 'Leave Approver', 'Expense Approver',
                          'SMS Receiver', 'All', 'Guest', 'Desk User'})
# What makes an account usable, reachable or somebody else's. Another person never changes these on an
# administrator's, the owner's or the built-in account.
PROTECTED_FIELDS = ('enabled', 'user_type', 'email', 'username', 'api_key', 'api_secret', 'new_password',
                    'module_profile', 'role_profile_name', 'restrict_ip', 'login_after', 'login_before',
                    'simultaneous_sessions', 'bypass_restrict_ip_check_if_2fa_enabled', 'reset_password_key',
                    'logout_all_sessions')


# ---------- the vote ----------
def votes_needed(total):
    """At least three quarters of the other administrators, rounded up; None when there are none."""
    return math.ceil(total * 3 / 4) if total > 0 else None


# ---------- the master password ----------
LOOKS_LIKE = str.maketrans('@4831!05$7+2', 'aabeiiosstt' + 'z')


def _plain(value):
    return re.sub(r'[^a-z]', '', str(value or '').lower().translate(LOOKS_LIKE))


def _letters(value):
    return re.sub(r'[^a-z]', '', str(value or '').lower())


def password_shape_ok(password):
    text = password if isinstance(password, str) else ''
    return (PASSWORD_LEAST <= len(text) <= PASSWORD_MOST and text.isprintable() and any(c.isupper() for c in text)
            and any(c.islower() for c in text) and any(c.isdigit() for c in text)
            and any(not c.isalnum() and not c.isspace() for c in text))


def holds_a_name(password, names):
    """Whether a name of the person or the company (a part of four letters or more) is in it, also when written with
    signs for letters."""
    seen = (_plain(password), _letters(password))
    parts = {_letters(part) for name in names for part in re.split(r'[^\w]+|_', str(name or ''))}
    return any(len(part) >= 4 and any(part in each for each in seen) for part in parts)


def is_common(password, names=()):
    """A common password or one made of common pieces: zxcvbn (MIT; its lists of leaked passwords, names and words, and
    keyboard rows, repeats and dates). It comes with Frappe. Without it nothing is accepted (fail closed)."""
    from zxcvbn import zxcvbn
    names = [str(n) for n in names if n]
    # It reads no more than 72 characters. The second look is at the letters alone, so a season and a year with a sign
    # behind them ("Summer2026Summer!") are seen for what they are.
    return int(zxcvbn(password[:72], user_inputs=names)['score']) < 4 or \
        int(zxcvbn(_letters(password)[:72] or 'a', user_inputs=names)['score']) < 2


def password_problem(password, names=(), common=is_common):
    """None, `password_weak` or `password_common`."""
    if not password_shape_ok(password):
        return 'password_weak'
    if holds_a_name(password, names) or common(password, names):
        return 'password_common'
    return None


SCRYPT = {'n': 2 ** 16, 'r': 8, 'p': 2}   # 64 MB and a good part of a second for every guess


def _scrypt(password, salt, n, r, p):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=n, r=r, p=p, maxmem=160 * n * r + 2 ** 20, dklen=32)


def password_hash(password):
    salt = secrets.token_bytes(16)
    return f"{SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${_scrypt(password, salt, **SCRYPT).hex()}"


def password_matches(password, kept):
    if not isinstance(password, str) or not password or len(password) > PASSWORD_MOST or not kept:
        return False
    n, r, p, salt, digest = str(kept).split('$')
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(digest))


# ---------- the recovery email ----------
MAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@((?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63})')


def mail_domain(address):
    found = MAIL.fullmatch(str(address or '').strip())
    return found.group(1).lower() if found else None


def outside(domain, own):
    """Whether `domain` is none of our own domains, nor above or below one of them."""
    for each in own:
        each = str(each or '').strip().strip('.').lower()
        if each and (domain == each or domain.endswith('.' + each) or each.endswith('.' + domain)):
            return False
    return True


def make_code():
    return f'{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}'


def digest(secret, *parts):
    """A keyed mark of some text, for comparing without keeping the text."""
    return hmac.new(str(secret).encode(), json.dumps([str(p) for p in parts]).encode(), hashlib.sha256).hexdigest()


def same(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


# ---------- account names ----------

def one_account(a, b):
    """Whether two names are one account: the database takes capital and small letters for the same."""
    return bool(a) and bool(b) and str(a).casefold() == str(b).casefold()


def among(user, names):
    return any(one_account(user, each) for each in names or ())


# What signs somebody in: read from these tables, it makes the reader that person. And the record of what administrators do
# (admin_record), which only the owner's report reads.
SIGN_IN_TABLES = re.compile(r'tab\W*(sessions|oauth\s+(bearer|authorization)|admin\s+record)|__auth', re.IGNORECASE)
