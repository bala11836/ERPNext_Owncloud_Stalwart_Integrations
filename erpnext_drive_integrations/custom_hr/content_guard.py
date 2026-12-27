"""Nobody opens another person's mail, files or chat by a change in the sign-in service.

The mailbox a person opens, the names Drive and chat know them by, and the groups that open content are fields on the person in the
sign-in service, and whoever administers it can write them. This module keeps what the owner approved, outside the database and
sealed, and
* **signs** each approved mailbox for that one person (Ed25519; the key comes from the site's own encryption key and never leaves the
  business system). The sign-in service gives mail only with such a signature (integrations/authentik/content-guard), so a
  field typed there opens nothing: that is the prevention. Several people may share one mailbox; each has a signature of their own;
* **compares** every five minutes and tells the owner of each difference once. A change that only takes away is accepted at once.

Cost of one comparison: one request for each 100 people, one for the claims' rules and one for "impersonate"; nothing else.
Calls (the owner, in the phone app): `content_changes`, `content_change_decide`. On the server: `start`, `public_key`,
`drive_admin`, `decide_on_server`, `stop`. Guide: docs/guides/content-privacy.md. Written with AI assistance (Claude).
"""
import base64
import contextlib
import hashlib
import json
import time
import urllib.parse

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules as rules, ownership, request_log, signin_service

CONFIG_KEY = 'cloud_content_guard'     # {"groups": [names]}: the groups that open content
GROUPS = ('Mail Archive Readers', 'authentik Admins')
APPLICATION = 'content-guard-commands'
STARTED = 'content_guard_started'      # in the database, so a registry that was taken away is noticed
FIELDS = ('username', 'email', 'mailbox', 'chat', 'groups')
UNIQUE = ('username', 'email', 'mailbox', 'chat')
SILENT_SECONDS = 3600                  # a sign-in service that cannot be read for so long is told, once
NOTICES = 10                           # at most so many notices at one comparison; all of them stand in the list


class Changed(Exception):
    """Another comparison or decision was faster: this one is thrown away."""


# ---------- the signature ----------

def _key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(ownership._secret('content-guard').digest())


def public_key():
    """For the profile of integrations/authentik/content-guard. No secret."""
    from cryptography.hazmat.primitives import serialization
    raw = _key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def proof(kind, uuid, value):
    text = json.dumps(['unformat-content-1', kind, str(uuid), value], separators=(',', ':')).encode()
    return base64.b64encode(_key().sign(text)).decode()


# ---------- what was approved ----------

@contextlib.contextmanager
def _registry():
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS content_guard (site TEXT PRIMARY KEY, v INTEGER NOT NULL, sealed TEXT NOT NULL)')
        yield db


def read():
    """The approved state; None when the guard was never started; ownership.UNREADABLE when it is gone or not ours."""
    with _registry() as db:
        row = db.execute('SELECT v, sealed FROM content_guard WHERE site=?', (frappe.local.site,)).fetchone()
    if row is None:
        return ownership.UNREADABLE if frappe.db.get_global(STARTED) else None
    state = ownership.unseal(row['sealed'])
    if state is ownership.UNREADABLE or not isinstance(state.get('people'), dict):
        return ownership.UNREADABLE
    return dict(state, v=row['v'])


def _keep(state):
    """Written only over the version it was made from."""
    was = state['v']
    sealed = ownership.seal(dict(state, v=was + 1))
    with _registry() as db:
        if was == 0:
            db.execute('INSERT OR REPLACE INTO content_guard (site, v, sealed) VALUES (?, 1, ?)', (frappe.local.site, sealed))
        elif db.execute('UPDATE content_guard SET v=?, sealed=? WHERE site=? AND v=?', (was + 1, sealed, frappe.local.site, was)).rowcount != 1:
            raise Changed()
    state['v'] = was + 1


# ---------- what the sign-in service says now ----------

def _groups():
    given = frappe.conf.get(CONFIG_KEY) or {}
    named = given.get('groups') if isinstance(given, dict) else None
    return set(GROUPS) | {str(g) for g in named or ()}


def _text(value):
    """What a claim would hand on. Another form than text is shown as it is, so it never looks like nothing."""
    return '' if value is None else value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)


def person(row, watched):
    attributes = row.get('attributes') or {}
    groups = {str(g.get('name')) for g in row.get('groups_obj') or ()} & watched
    if row.get('is_superuser'):
        groups.add('*')     # administrator of the sign-in service, by whatever group
    return {'pk': row['pk'], 'name': str(row.get('name') or ''), 'username': _text(row.get('username')), 'email': _text(row.get('email')).lower(),
            'mailbox': _text(attributes.get('office_mailbox')), 'chat': _text(attributes.get('chat_name')), 'groups': sorted(groups),
            'drive': (attributes.get('unformat_content_proof') or {}).get('drive_admin') == proof('drive_admin', row['uuid'], 'yes')
            if isinstance(attributes.get('unformat_content_proof'), dict) else False}


def look():
    """({uuid: person}, {rule: digest}, whether "impersonate" is on). Unavailable when any of it cannot be read."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    client, watched = signin_service.client(), _groups()
    try:
        people = client.pages('core/users/?include_groups=true&page_size=100')
        mappings = client.pages('propertymappings/provider/scope/?page_size=100')
        able = (client.call('GET', 'root/config/') or {}).get('capabilities')
    except signup_authentik.SigninServiceError as error:
        raise signin_service.Unavailable(str(error)) from None
    if not people or not mappings or not isinstance(able, list) or not all(r.get('uuid') and r.get('pk') is not None and 'groups_obj' in r for r in people):
        raise signin_service.Unavailable('The sign-in service gave no complete list.')
    digest = {str(m['name']): hashlib.sha256(json.dumps([m.get('scope_name'), m.get('expression')]).encode()).hexdigest() for m in mappings}
    return {str(r['uuid']): person(r, watched) for r in people}, digest, 'can_impersonate' in able


# ---------- the comparison (no Frappe, no network) ----------

def _change(kind, who, before, after, **more):
    mark = hashlib.sha256(json.dumps([kind, who, after], sort_keys=True).encode()).hexdigest()[:16]
    return dict(more, id=mark, kind=kind, person=who, before=before, after=after)


def differences(state, people, digests, impersonate):
    """What the owner must decide, and the people as they may be kept without asking."""
    found, kept = [], {uuid: dict(p) for uuid, p in state['people'].items()}
    for uuid, now in people.items():
        old = kept.get(uuid)
        known = old or dict(now, mailbox='', groups=[], username='', email='', chat='')
        next_one = dict(known, pk=now['pk'], name=now['name'], drive=now['drive'])
        if now['drive'] and uuid != state['drive_admin']:     # an old approval that somebody put back
            found.append(_change('drive_admin', uuid, False, True, name=now['name'] or now['username'], others=[]))
        for field in FIELDS:
            before, after = known[field], now[field]
            if before == after:
                continue
            # The others who have it or had it: people who are gone still keep their names and mailbox.
            others = sorted({p['name'] or p['username'] for u, p in state['people'].items() if u != uuid and p[field] == after}
                            | {p['name'] or p['username'] for u, p in people.items() if u != uuid and p[field] == after}) if field in UNIQUE and after else []
            takes_away = set(after) <= set(before) if field == 'groups' else not after
            # A new person's own names open nothing, unless somebody else has or had them.
            harmless = takes_away or (old is None and field in ('username', 'email', 'chat') and not others)
            if harmless:
                next_one[field] = after
            else:
                found.append(_change(field, uuid, before, after, name=now['name'] or now['username'], others=others))
        kept[uuid] = next_one
    for name in sorted(set(digests) | set(state['rules'])):
        if digests.get(name) != state['rules'].get(name):
            found.append(_change('rules', name, state['rules'].get(name), digests.get(name), name=name, others=[]))
    if impersonate:
        found.append(_change('impersonate', '', False, True, name='', others=[]))
    return found, kept


# ---------- every five minutes ----------

def _told(state, found):
    """Tell the owner of what is new, once for each difference as long as it is there."""
    new = [c for c in found if c['id'] not in state['told']]
    for change in new[:NOTICES]:
        ownership.tell(ownership.users(), 'notice_content_' + change['kind'], name=change['name'], value=shown(change['after']),
                       others=', '.join(change['others']))
    state['told'] = [c['id'] for c in found]
    return len(new)


def shown(value):
    return ', '.join('administrator' if v == '*' else str(v) for v in value) if isinstance(value, list) else str(value or '')


def compare():
    """The job. {'code', 'open', 'told'}; `not_started` until the server command `start` ran."""
    state = read()
    if state is None:
        return {'code': 'not_started'}
    if state is ownership.UNREADABLE:
        from erpnext_drive_integrations.custom_hr import app_settings
        app_settings.alert('content-guard-unreadable', rules.text('notice_content_unreadable'), 'The approved state is gone or was changed.',
                           severity='critical')
        if not frappe.cache.get_value('content-guard:unreadable'):
            frappe.cache.set_value('content-guard:unreadable', 1, expires_in_sec=86400)
            ownership.tell(ownership.users(), 'notice_content_unreadable')
        return {'code': 'unreadable'}
    before = json.dumps(state, sort_keys=True)
    try:
        people, digests, impersonate = look()
    except signin_service.Unavailable:
        state['silent'] = state['silent'] or int(time.time())
        told = 0
        if time.time() - state['silent'] >= SILENT_SECONDS and not state['silent_told']:
            told = ownership.tell(ownership.users(), 'notice_content_silent')
            state['silent_told'] = True
        return _done(state, before, {'code': 'not_read', 'told': told})
    found, state['people'] = differences(state, people, digests, impersonate)
    state['silent'], state['silent_told'] = 0, False
    told = _told(state, found)
    return _done(state, before, {'code': 'compared', 'open': len(found), 'told': told})


def _done(state, before, answer):
    if json.dumps(state, sort_keys=True) != before:
        try:
            _keep(state)
        except Changed:      # the notices go back with it: the next comparison tells them
            frappe.db.rollback()
            return {'code': 'again'}
    return answer


# ---------- the owner decides ----------

def _open():
    state = read()
    if state is None or state is ownership.UNREADABLE:
        ownership.refuse('server_only')
    try:
        people, digests, impersonate = look()
    except signin_service.Unavailable:
        ownership.refuse('content_not_read')
    found, state['people'] = differences(state, people, digests, impersonate)
    return state, people, found


def _store(pk, uuid, kind, value):
    query = urllib.parse.urlencode({'person': pk, 'kind': kind, 'value': value, 'proof': proof(kind, uuid, value)})
    answer = signin_service._client_call('GET', f'core/applications/{APPLICATION}/check_access/?{query}') or {}
    if answer.get('passing') is not True:
        raise signin_service.Refused('refused')


def _decide(ids, approve):
    """Every named difference, or none: one that is no longer there is refused, because the owner decided about something else."""
    ids = json.loads(ids) if isinstance(ids, str) else ids
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        ownership.refuse('not_found')
    state, people, found = _open()
    chosen = [c for c in found if c['id'] in ids]
    if len(chosen) != len(set(ids)):
        ownership.refuse('not_found')
    stays = []
    for change in chosen:
        who, kind = change['person'], change['kind']
        value = change['after'] if approve else change['before']
        if kind == 'mailbox' or (kind == 'drive_admin' and not approve):
            try:
                _store(people[who]['pk'], who, kind, value or '' if kind == 'mailbox' else 'no')
            except signin_service.Unavailable:
                ownership.refuse('content_not_read')
        elif not approve or kind in ('impersonate', 'drive_admin'):
            stays.append(change['id'])     # only the sign-in service can put it back: it stays in the list
            continue
        if kind == 'rules':
            state['rules'] = {k: v for k, v in dict(state['rules'], **{who: value}).items() if v is not None}
        elif kind != 'drive_admin':
            state['people'][who][kind] = value
        ownership.record(f'{"approved" if approve else "refused"}: {kind} of {change["name"]}: {shown(change["after"])}')
    state['told'] = [i for i in state['told'] if i not in ids or i in stays]
    try:
        _keep(state)
    except Changed:
        ownership.refuse('content_not_read')
    return {'code': 'done', 'stays': stays}


@frappe.whitelist(methods=['GET'])
def content_changes():
    """`items`: `id`, `kind` (username, email, mailbox, chat, groups, drive_admin, rules, impersonate), `name`, `before`, `after`, `others` (who
    has or had the same); `started`. Refusals: phone_only, owner_only, server_only, content_not_read."""
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner(ownership.require_app()):
        ownership.refuse('owner_only')
    if read() is None:
        return {'code': 'done', 'started': False, 'items': []}
    _, _, found = _open()
    return {'code': 'done', 'started': True, 'items': [
        {'id': c['id'], 'kind': c['kind'], 'name': c['name'], 'others': c['others'],
         'before': '' if c['kind'] == 'rules' else shown(c['before']), 'after': '' if c['kind'] == 'rules' else shown(c['after'])} for c in found]}


@frappe.whitelist(methods=['POST'])
def content_change_decide(ids, approve, request_id=None):
    """The owner accepts or refuses differences by their `id`. `stays`: those only the sign-in service can put back.
    Refusals: those of every owner decision, not_found, server_only, content_not_read."""
    yes = str(approve).lower() in ('1', 'true')

    def decide():
        ownership.signed_owner()
        return _decide(ids, yes)
    return request_log.once('content_change_decide', request_id, decide, content={'ids': ids, 'approve': yes})


# ---------- on the server ----------

def _server():
    if not ownership.console():
        ownership.refuse('server_only')


def start():
    """What is there now becomes the approved state, and every mailbox gets its signature. Answers who has what, for the owner
    to read. Again: only what is not approved yet is left out, nothing is forgotten; `stop` first for a new beginning."""
    _server()
    state = read()
    if isinstance(state, dict):
        return {'code': 'already_started', 'open': len(_open()[2])}
    people, digests, impersonate = look()
    unsigned = []
    for uuid, one in people.items():
        if one['mailbox']:
            try:
                _store(one['pk'], uuid, 'mailbox', one['mailbox'])
            except signin_service.Unavailable:
                unsigned.append(one['username'])
    _keep({'v': 0, 'people': people, 'rules': digests, 'told': [], 'silent': 0, 'silent_told': False, 'drive_admin': ''})
    frappe.db.set_global(STARTED, '1')     # `bench execute` commits
    return {'code': 'started', 'impersonate': impersonate, 'without_signature': unsigned,
            'mailboxes': sorted([p['username'], p['mailbox']] for p in people.values() if p['mailbox']),
            'groups': sorted([p['username'], shown(p['groups'])] for p in people.values() if p['groups'])}


def drive_admin(user):
    """The one person Drive's Admin role goes to: the owner. The one before loses it."""
    _server()
    if user not in ownership.users():
        ownership.refuse('owner_only')
    state, people, _ = _open()
    name = signin_service.username(user)
    found = [uuid for uuid, p in people.items() if name in (p['username'].lower(), p['email'])]
    if len(found) != 1:
        ownership.refuse('not_found')
    before = state['drive_admin']
    if before and before != found[0] and before in people:
        _store(people[before]['pk'], before, 'drive_admin', 'no')
    _store(people[found[0]]['pk'], found[0], 'drive_admin', 'yes')
    state['drive_admin'] = found[0]
    _keep(state)
    return {'code': 'done', 'before': before != found[0] and people.get(before, {}).get('username') or None}


def decide_on_server(ids, approve):
    """The way when the owner's phone cannot: the person with access to the server, on the owner's word."""
    _server()
    return _decide(ids, str(approve).lower() in ('1', 'true'))


def changes_on_server():
    _server()
    return _open()[2]


def stop():
    """The way back: nothing is compared any more. First take the key out of the sign-in service's profile, or mail stops for new people."""
    _server()
    with _registry() as db:
        db.execute('DELETE FROM content_guard WHERE site=?', (frappe.local.site,))
    frappe.db.set_global(STARTED, None)
    return {'code': 'stopped'}
