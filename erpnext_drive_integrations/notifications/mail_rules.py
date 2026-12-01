"""Mail alerts without Frappe (P149; owner, 1 December 2026): what the mail server's events mean, and who is told.
Tested directly.

The mail server (Stalwart) posts its events to the ERP as a signed webhook. Only two events count:
- `message-ingest.ham`: a message from outside reached a mailbox (not spam, not a copy saved by our own clients);
  the phone gets the kind `mail`.
- `jmap.method-call` with the command `Email/set`: someone changed mail in a mailbox, for example read it in the
  webmail; the phone gets the kind `read` and quietly refreshes its count.
Nothing about the message leaves the server: no sender, no subject, no text, no address. The phone gets the kind and
the mailbox's JMAP account ID (an opaque short ID such as `c`, the same key the phone's own JMAP session uses), and it
asks the mail server itself, as the signed-in person, what is new.

Mailboxes are shared in the present setup (owner, 26 November 2026): a mailbox may be a group account that several
people reach. Every person who reaches the mailbox is told.
"""
import base64
import hashlib
import hmac

NEW_MAIL, READ = 'mail', 'read'
# The events the mail server is set to send (integrations/mail/stalwart_bootstrap.py) and the only ones read here.
EVENTS = ('message-ingest.ham', 'jmap.method-call')
CHANGES = ('Email/set',)
MAX_BODY = 512 * 1024          # a webhook batch larger than this is refused unread
READ_EVERY_SECONDS = 30        # at most one `read` alert per mailbox in this time; a new-mail alert always goes
STALWART_SYMBOLS = 'abcdefghijklmnopqrstuvwxyz792013'


class RuleError(ValueError):
    pass


def jmap_id(number):
    """The mail server's JMAP ID for a numeric account ID, as in its events (Stalwart's base32 numeral: 1 is `b`,
    4294967295 is `d333333`). Its JMAP session and its account list use this form."""
    if not isinstance(number, int) or isinstance(number, bool) or number < 0:
        raise RuleError('An account ID is a whole number.')
    out = ''
    while True:
        number, digit = divmod(number, 32)
        out = STALWART_SYMBOLS[digit] + out
        if not number:
            return out


def signed(key, body, signature):
    """True when the webhook carries the mail server's signature: base64 of HMAC-SHA256 over the raw body, with the
    shared key. No key, no signature or a wrong one is False."""
    if not key or not signature or not isinstance(body, (bytes, bytearray)):
        return False
    expected = base64.b64encode(hmac.new(key.encode() if isinstance(key, str) else key, bytes(body),
                                         hashlib.sha256).digest()).decode()
    return hmac.compare_digest(expected, signature.strip())


def changes(payload):
    """The alerts a batch of mail-server events asks for: a sorted list of (kind, mailbox JMAP ID), each once.
    A batch with new mail in a mailbox gives no `read` for it as well. Anything else in the batch is ignored."""
    if not isinstance(payload, dict) or not isinstance(payload.get('events'), list):
        raise RuleError('Not a batch of mail-server events.')
    found = {}
    for event in payload['events']:
        if not isinstance(event, dict) or event.get('type') not in EVENTS:
            continue
        data = event.get('data') if isinstance(event.get('data'), dict) else {}
        account = data.get('accountId')
        if not isinstance(account, int) or isinstance(account, bool) or account < 0:
            continue
        if event['type'] == 'jmap.method-call' and data.get('command') not in CHANGES:
            continue
        kind = NEW_MAIL if event['type'] == 'message-ingest.ham' else READ
        mailbox = jmap_id(account)
        if found.get(mailbox) != NEW_MAIL:
            found[mailbox] = kind
    return sorted((kind, mailbox) for mailbox, kind in found.items())


def owners(accounts, logins):
    """Who reaches each mailbox: {mailbox JMAP ID: sorted ERP users}.

    `accounts`: the mail server's accounts (`id`, `@type` User or Group, `name`, `emailAddress`, `memberGroupIds`).
    `logins`: {ERP user: the mail login they sign in as}, the same table the sign-in service's mail scope uses (a
    person's login may be a shared account). A person reaches the account they sign in as, and every group account
    that account is a member of."""
    by_login = {}
    for user, login in (logins or {}).items():
        if user and login:
            by_login.setdefault(str(login).strip().lower(), set()).add(user)
    reach = {}
    for row in accounts or []:
        if not isinstance(row, dict) or not row.get('id'):
            continue
        names = {str(row.get(k)).strip().lower() for k in ('name', 'emailAddress') if row.get(k)}
        people = set().union(*(by_login.get(name, set()) for name in names)) if names else set()
        if not people:
            continue
        reach.setdefault(row['id'], set()).update(people)
        for group in (row.get('memberGroupIds') or {}):
            if (row.get('memberGroupIds') or {}).get(group):
                reach.setdefault(group, set()).update(people)
    return {mailbox: sorted(people) for mailbox, people in reach.items()}


def logins_by_address(users, mapped=None):
    """The login table: the private `cloud_mail_logins` ({ERP user: login}) where given; otherwise a person's login
    is their own address. `users`: ERP users (their names are their addresses)."""
    table = {u: u for u in users or [] if u and '@' in u}
    table.update({u: login for u, login in (mapped or {}).items() if u and login})
    return table


def sound(kind, in_day, quiet_at_night=True):
    """How the phone announces it: new mail with the normal sound during the day window, silently outside it when the
    admin keeps mail quiet at night; a `read` is always silent."""
    if kind == READ:
        return 'silent'
    return 'normal' if in_day or not quiet_at_night else 'silent'
