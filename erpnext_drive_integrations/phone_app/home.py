"""The phone app's home in one answer (P297; the "front counter" inside the business system, 19 December 2026).

`app_home` (phone_app/api.py) answers, for the signed-in person, what the phone otherwise asks in several calls when
it opens: Cockpit's cards with their counts, the Inbox (`notifications.api.waiting`) and the number of unread notices
in the bell. Every part comes from the call the phone already uses, run as the person, so the business system's
permissions apply unchanged and nothing is shown that those calls do not already show to that person. A card with
an amount (`money`) carries no figure here: the phone reads it itself, as before, so no amount is kept in the cache.

Each part carries a `version` (a digest of the part as answered). The phone sends the versions it holds; a part that
has not changed comes back as {unchanged: true, version}, a changed one in full.

The whole answer is kept per person in the system's own cache for at most `TTL` seconds. A change that feeds a home
drops it at once (`changed`): the notification service's records for the people they belong to, a bell notice for
its person, and any change to a document type Cockpit's default cards count for everyone (who sees which count
depends on each person's permissions, so every home is dropped; that is only slower, never wrong). A dropped home is
never read again: the cache key carries a generation that `changed` renews, now and again after the commit, so an
answer computed from the data before the change cannot be kept under the new generation. A cache miss computes the
answer fresh. Cards the admin adds for other document types are at most `TTL` seconds old.

When a change drops a person's home, their phone gets a data message `home_changed` with nothing else in it (no
mark, no content; normal priority, as it shows nothing), at most one per person every `TICKLE_S` seconds, so the app refreshes in the background. A change
that drops every home sends none: it would wake every phone at every check-in.
"""
import hashlib
import json
import secrets

import frappe

from erpnext_drive_integrations.mobile_push.rules import HOME_CHANGED
from erpnext_drive_integrations.phone_app import cockpit, cockpit_rules

TTL = 60
TICKLE_S = 10
KIND = HOME_CHANGED
PARTS = ('cockpit', 'inbox', 'alerts')
EVERYONE = '*'
# The document types Cockpit's default cards count: a change to one may move anyone's figures.
COUNTED = tuple(sorted({card['document_type'] for card in cockpit_rules.DEFAULT_CARDS}))
BELL = 'Notification Log'


def _generation(name):
    return frappe.cache.get_value(f'app_home_gen:{name}') or '0'


def _key(user):
    return f'app_home:{user}:{_generation(EVERYONE)}:{_generation(user)}'


def _version(part):
    return hashlib.sha256(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _cockpit(user):
    listing = cockpit.cards(user)
    for card in listing['cards']:
        if card['call'] == cockpit_rules.GET_RESULT and not card['money']:
            card['value'] = _figure(card)
    return listing


def _figure(card):
    """The card's count from the same call the phone makes, as the person; None when it cannot be read (the phone
    shows that card as unreadable, never 0)."""
    try:
        return frappe.get_attr(cockpit_rules.GET_RESULT)(doc=json.dumps(card['args']['doc']),
                                                         filters=json.dumps(card['args']['filters']))
    except Exception:
        frappe.log_error(title=f"App home: card not counted: {card['name']}")
        return None


def compute(user):
    from erpnext_drive_integrations.notifications import api as notifications
    parts = {'cockpit': _cockpit(user), 'inbox': notifications.waiting(),
             'alerts': {'unread': frappe.db.count(BELL, {'for_user': user, 'read': 0})}}
    return {name: dict(part, version=_version(part)) for name, part in parts.items()}


def _seen(versions):
    if isinstance(versions, str):
        try:
            versions = json.loads(versions)
        except ValueError:
            versions = None
    return versions if isinstance(versions, dict) else {}


def answer(user, versions=None):
    """The person's home; parts whose version the phone holds already come back as {unchanged: true, version}."""
    key = _key(user)  # the generation is read before the data, so a change after this point is never kept under it
    full = frappe.cache.get_value(key)
    if full is None:
        full = compute(user)
        frappe.cache.set_value(key, full, expires_in_sec=TTL)
    seen = _seen(versions)
    out = {name: ({'unchanged': True, 'version': full[name]['version']} if seen.get(name) == full[name]['version']
                  else full[name]) for name in PARTS}
    out['ttl_s'] = TTL
    return out


def changed(users=None):
    """Drop these people's homes (None: everyone's), now and again after the commit, and tickle their phones."""
    names = [EVERYONE] if users is None else sorted({u for u in users if u})
    if not names:
        return

    def drop():
        token = secrets.token_hex(5)
        for name in names:
            frappe.cache.set_value(f'app_home_gen:{name}', token)
    drop()
    after_commit = getattr(frappe.db, 'after_commit', None)
    if after_commit is not None and hasattr(after_commit, 'add'):
        after_commit.add(drop)
    if users is not None:
        _tickle(names)


def _tickle(users):
    from erpnext_drive_integrations.notifications import service
    if service._sender():
        frappe.enqueue(__name__ + '.tickle', queue='short', enqueue_after_commit=True, users=users)


def tickle(users):
    """Background job: `home_changed`, data only, to each person's phone, at most once every TICKLE_S seconds."""
    from erpnext_drive_integrations.mobile_push import rules, sender
    # ponytail: first change wins; a change inside the next TICKLE_S seconds waits for the phone's own refresh (on
    # opening, the 15-minute check, or that change's own alert). Add a trailing message if that proves too late.
    due = [user for user in rules.recipients(users, None)
           if frappe.cache.set(frappe.cache.make_key(f'app_home_tickle:{user}'), 1, ex=TICKLE_S, nx=True)]
    if due:
        sender.deliver(due, KIND)


def requesters(doctype, name):
    """Who asked for a decided document: its maker, and the person of its `employee` (leave entered by HR for an
    employee) when the document type has that field. Gone documents and empty fields give nobody."""
    people = [frappe.db.get_value(doctype, name, 'owner')]
    if frappe.get_meta(doctype).has_field('employee'):
        employee = frappe.db.get_value(doctype, name, 'employee')
        if employee:
            people.append(frappe.db.get_value('Employee', employee, 'user_id'))
    return [person for person in people if person]


# doc_events (phone_app/hooks.py)
def on_bell(doc, method=None):
    changed([doc.get('for_user')])


def on_counted(doc, method=None):
    changed()
