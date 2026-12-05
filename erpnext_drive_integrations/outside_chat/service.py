"""Outside communication through the company's Telegram bot, on the site (P178). The rules are in `rules.py`, the
calls to Telegram in `telegram.py`, the outside rooms of the chat server in `rooms.py`.

What happens to one update from Telegram (`receive`, called by the bot's address in `api.py`):
1. It is saved in the log (Outside Chat Message) in the same request, whatever it is. One update is saved once.
2. Until the sender has shared their own number, nothing is passed on: the bot asks for the number.
3. A shared contact counts only when it is the sender's own. The number is then compared with the suppliers and
   customers (`match_number`, the one place that does it).
4. A message of a verified outsider lands where `rules.landing` says, in that outsider's one thread of that
   department (Outside Chat Thread).
5. Nothing is sent from the request itself. A background job (`flush`) passes waiting messages on: an outsider's
   message into the thread in the outside room, the bot's own words to Telegram. A run every minute (`heal`)
   repeats what failed, a limited number of times; then the message is marked and the admin is told.

The log is written by this file only, and even this file cannot change what a saved message says
(`check_message`): an outsider's edit is a new row that names the row it replaces.

**Site config** (names only; values are private): `cloud_outside_chat` with `bot_token_file` or `bot_token`,
`webhook_secret_file` or `webhook_secret`, and `test_recipients` on a test site; `cloud_features.outside_chat`
must be `true`. The chat server is reached through the chat rooms module's `chat_rooms` setting.

**Refusal codes:** the bot's address answers `not_available`, `not_permitted`, `too_large`, `rate_limited`,
`failed`; saving the admin's records `room_label_needed`, `room_department_needed`, `department_taken`,
`front_desk_exists`, `member_user_invalid`, `project_staff`, `member_duplicate`, `route_invalid`,
`route_duplicate`, `setting_out_of_range`; the kept records `service_only`, `log_unchangeable`, `kept_record`; a
member's message that is not sent `text_empty`, `text_too_long`; a message not passed on keeps one of
`telegram_blocked`, `telegram_unreachable`, `telegram_failed`, `not_configured`, `not_test_recipient`,
`chat_not_configured`, `room_not_made`, `room_not_ours`, `chat_failed`, `no_front_desk`.
"""
import json
import time
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.outside_chat import rules, telegram
from erpnext_drive_integrations.phone_app import crash

FEATURE = 'outside_chat'
SOURCE = 'outside-chat'   # the admin inbox's source for these alerts
FLAG = 'outside_chat_service'
FLUSH_JOB = 'erpnext_drive_integrations.outside_chat.service.flush'
SYNC_JOB = 'erpnext_drive_integrations.outside_chat.rooms.sync'
WEBHOOK = '/api/method/erpnext_drive_integrations.outside_chat.api.telegram'
REFUSED_WINDOW = 600
CHAT_NAME_FIELD = 'custom_chat_name'
ROOM_FIELDS = ['name', 'label', 'department', 'front_desk', 'enabled', 'matrix_room_id', 'pull_position']
ROOM_SERVICE_FIELDS = ('matrix_room_id', 'pull_position')
MEMBER_SERVICE_FIELDS = ('department_when_added', 'removed_reason', 'removed_at')


def feature_on():
    """The feature switch `outside_chat` in cloud_features: off unless it is set to true."""
    return (frappe.conf.get('cloud_features') or {}).get(FEATURE) is True


def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        for spec in rules.SETTINGS:
            values[spec['key']] = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, spec['key'])
    return rules.settings_from(values)


def alert(key, severity, title, detail, link='/desk/outside-chat-room', resolved=False):
    """One alert in the admin inbox. It never fails what raised it, and its text holds no message and no secret."""
    alerts = crash._alerts()
    if not alerts:
        return
    try:
        alerts.upsert(SOURCE, alerts.validate({
            'key': str(key).lower()[:80], 'severity': severity, 'state': 'resolved' if resolved else 'open',
            'title': title, 'detail': detail, 'link': link}))
    except Exception:  # noqa: BLE001 - the inbox is the admin's; it never fails the bot
        frappe.log_error(title='Outside chat: an alert was not raised')


def _cache_key(key):
    cache = frappe.cache
    return cache.make_key(key) if hasattr(cache, 'make_key') else key


def _bump(key, seconds):
    """Add one to a count in the cache that lasts `seconds`; answers the new count (INCR and EXPIRE together)."""
    pipe = frappe.cache.pipeline()
    name = _cache_key(key)
    pipe.incrby(name, 1)
    pipe.expire(name, seconds)
    return int(pipe.execute()[0])


def _once(key, seconds):
    """True the first time within `seconds` (one atomic SET NX EX, shared by all workers)."""
    return bool(frappe.cache.set(_cache_key('outside-chat:once:' + key), 1, ex=int(seconds), nx=True))


def refused_call():
    """A call without the secret or with a wrong one: counted; the admin is told when they keep coming, at most
    once an hour."""
    count = _bump('outside-chat:refused:%d' % (int(time.time()) // REFUSED_WINDOW), REFUSED_WINDOW + 60)
    if count >= settings()['refused_calls_before_alert'] and _once('refused-told', 3600):
        alert('webhook-refused', 'warning', 'Outside chat: calls to the bot\'s address with a wrong secret',
              f'{count} or more in {REFUSED_WINDOW // 60} minutes. Someone is calling the address, or the secret '
              'given to Telegram differs from the site\'s. See the SOP "Communicating with outsiders through the '
              'company bot".')


# ---------- records: read ----------

def rooms_list():
    rows = frappe.get_all(rules.ROOM, fields=ROOM_FIELDS)
    return [dict(row, enabled=bool(row.get('enabled')), front_desk=bool(row.get('front_desk'))) for row in rows]


def routes():
    return frappe.get_all(rules.ROUTE, fields=['contact_type', 'room'])


def _room(name, rooms=None):
    return next((room for room in (rooms if rooms is not None else rooms_list()) if room['name'] == name), None)


def match_number(number, contact=None):
    """The one place an outsider's number is compared with the business system: (state, parties).

    ERPNext keeps a party's numbers in three places, all read here: the rows of a Contact (`Contact Phone`),
    the Contact's own `mobile_no` and `phone`, and the `mobile_no` copied onto the Supplier or Customer. A Contact
    belongs to a party through its `Dynamic Link` rows. Disabled parties do not count. Numbers are compared as
    full international numbers (`rules.full_number`), never by their ending."""
    code = settings()['default_country_code']
    same = lambda value: bool(value) and rules.full_number(value, code) == number  # noqa: E731
    contacts = {row['parent'] for row in frappe.get_all('Contact Phone', filters={'parenttype': 'Contact'},
                                                        fields=['parent', 'phone']) if same(row.get('phone'))}
    contacts |= {row['name'] for row in frappe.get_all('Contact', fields=['name', 'mobile_no', 'phone'])
                 if same(row.get('mobile_no')) or same(row.get('phone'))}
    parties = set()
    if contacts:
        for link in frappe.get_all('Dynamic Link', filters={'parenttype': 'Contact', 'parent': ['in', sorted(contacts)]},
                                   fields=['link_doctype', 'link_name']):
            if link.get('link_doctype') in rules.CONTACT_TYPES and link.get('link_name'):
                parties.add((link['link_doctype'], link['link_name']))
    for kind in rules.CONTACT_TYPES:
        rows = {row['name']: row for row in frappe.get_all(kind, fields=['name', 'mobile_no', 'disabled'])}
        parties |= {(kind, name) for name, row in rows.items() if same(row.get('mobile_no'))}
        parties = {(k, n) for k, n in parties if k != kind or (n in rows and not rows[n].get('disabled'))}
    others = frappe.get_all(rules.CONTACT, filters={'number': number, 'state': rules.VERIFIED}, pluck='name')
    return rules.match_state(parties, other_account=any(name != contact for name in others))


def project_staff(user, employee=None):
    """Whether this person works on a project: an enabled member of an enabled field site, or a worker of a team.
    Project staff do not communicate with outsiders."""
    if not frappe.db.exists('DocType', 'Field Site'):
        return False
    for site in frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'user': user, 'enabled': 1},
                               pluck='parent'):
        if frappe.db.get_value('Field Site', site, 'enabled'):
            return True
    return bool(employee and frappe.get_all('Field Worker Assignment', filters={'employee': employee}, pluck='name'))


def person(user):
    """What the member rules need to know about one person."""
    row = frappe.db.get_value('User', user, ['enabled', 'user_type', CHAT_NAME_FIELD], as_dict=True)
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, ['name', 'department'],
                                   as_dict=True)
    from erpnext_drive_integrations.chat_rooms import rules as chat_rules
    name = row.get(CHAT_NAME_FIELD) if row else None
    return {'enabled': bool(row and row.get('enabled') and row.get('user_type') == 'System User'
                            and user not in ('Administrator', 'Guest')),
            'chat_name': name if chat_rules.valid_chat_name(name) else None,
            'project_staff': project_staff(user, employee and employee.get('name')),
            'department': (employee and employee.get('department')) or None}


# ---------- records: what the admin saves (the records' `validate`) ----------

def _by_hand(doc):
    flags = frappe.flags
    return not (doc.flags.get(FLAG) or flags.in_install or flags.in_migrate or flags.in_patch)


def _keep(doc, fields):
    """What the service writes cannot be changed by hand."""
    before = None if doc.is_new() else doc.get_doc_before_save()
    for field in fields:
        doc.set(field, before.get(field) if before else None)
    return before


def _changed():
    """The admin changed a room or its list: the rooms follow at once (after the save), where the feature is on."""
    if feature_on():
        frappe.enqueue(SYNC_JOB, queue='short', enqueue_after_commit=True)


def check_room(doc):
    if not _by_hand(doc):
        return
    _keep(doc, ROOM_SERVICE_FIELDS)
    try:
        doc.label = rules.label(doc.label)
    except rules.OutsideChatError as error:
        refuse(str(error), error.code)
    others = [room for room in rooms_list() if room['name'] != doc.name]
    if doc.front_desk:
        doc.department = None
        if any(room['front_desk'] for room in others):
            refuse('There is one front desk room. Change the existing one.', 'front_desk_exists')
    elif not doc.department:
        refuse('Choose the department this outside room belongs to.', 'room_department_needed')
    elif any(room.get('department') == doc.department for room in others):
        refuse('This department already has an outside room.', 'department_taken')


def check_member(doc):
    if not _by_hand(doc):
        return
    before = _keep(doc, MEMBER_SERVICE_FIELDS)
    if not doc.enabled:
        return
    who = person(doc.user) if doc.user else {}
    duplicate = any(name != doc.name for name in frappe.get_all(
        rules.MEMBER, filters={'room': doc.room, 'user': doc.user}, pluck='name'))
    problem = rules.member_problem(bool(who.get('enabled')) and bool(frappe.db.exists(rules.ROOM, doc.room)),
                                   who.get('project_staff'), duplicate)
    if problem:
        refuse(problem[0], problem[1], frappe.ValidationError)
    if not before or not before.get('enabled') or before.get('user') != doc.user:
        # Put on the list (again) by the admin: the department they are in now is the one that is watched.
        doc.department_when_added, doc.removed_reason, doc.removed_at = who.get('department'), None, None


def check_route(doc):
    if not _by_hand(doc):
        return
    room = _room(doc.room)
    if doc.contact_type not in rules.CONTACT_TYPES or not room or room['front_desk']:
        refuse('A route names a kind of contact and a department\'s outside room. The front desk is where '
               'everything else goes; it needs no route.', 'route_invalid')
    if any(name != doc.name for name in frappe.get_all(
            rules.ROUTE, filters={'contact_type': doc.contact_type, 'room': doc.room}, pluck='name')):
        refuse('This route is already on the list.', 'route_duplicate')


def check_settings(doc):
    for spec in rules.SETTINGS:
        try:
            doc.set(spec['key'], rules.checked_setting(spec['key'], doc.get(spec['key'])))
        except ValueError as error:
            refuse(str(error), 'setting_out_of_range')


def service_only(doc):
    """An outsider's record or a thread is written by the service, never by a form, an import or a direct save."""
    if _by_hand(doc):
        refuse('This record is written only by the outside chat service.', 'service_only', frappe.PermissionError)


def check_message(doc):
    """The log: written by the service only, and what a saved message says is fixed for good, for the service
    too. Only the delivery marks change; the room, the thread and the two message ids are written once."""
    service_only(doc)
    if doc.is_new() or not doc.flags.get(FLAG):
        return
    before = doc.get_doc_before_save()
    for field in rules.MESSAGE_FIXED_FIELDS + rules.MESSAGE_ONCE_FIELDS:
        was, now = before.get(field), doc.get(field)
        if (was or None) == (now or None) or (field in rules.MESSAGE_ONCE_FIELDS and not was):
            continue
        refuse('A saved message is never changed: a correction is a new message.', 'log_unchangeable',
               frappe.PermissionError)


def kept(doc):
    """The records of outside communication are never deleted."""
    flags = frappe.flags
    if not (flags.in_install or flags.in_migrate or flags.in_patch):
        refuse('This is kept as the record of what was said to and by an outsider.', 'kept_record',
               frappe.PermissionError)


# ---------- records: what the service writes ----------

def _insert(values):
    doc = frappe.get_doc(values)
    doc.flags.outside_chat_service = True
    return doc.insert(ignore_permissions=True)


def _save(doc):
    doc.flags.outside_chat_service = True
    doc.save(ignore_permissions=True)


def _contact(update):
    """The outsider's record, made at their first update. Telegram's name for them is kept as it is now."""
    key = str(update['user_id'])
    name = frappe.db.get_value(rules.CONTACT, {'telegram_user_id': key}, 'name')
    if not name:
        return _insert({'doctype': rules.CONTACT, 'telegram_user_id': key, 'shown_name': update['name'],
                        'username': update['username'], 'state': rules.UNKNOWN, 'first_seen_at': now_datetime()})
    doc = frappe.get_doc(rules.CONTACT, name, for_update=True)
    if (doc.shown_name or '') != update['name'] or (doc.username or '') != update['username']:
        doc.shown_name, doc.username = update['name'], update['username']
        _save(doc)
    return doc


def _thread(contact, room):
    """The outsider's one thread in this department, made the first time it is needed."""
    name = frappe.db.get_value(rules.THREAD, {'outsider': contact.name, 'room': room}, 'name')
    if name:
        return frappe.get_doc(rules.THREAD, name, for_update=True)
    return _insert({'doctype': rules.THREAD, 'outsider': contact.name, 'room': room, 'state': 'Open',
                    'opened_at': now_datetime()})


def _in(contact, update, delivery, room=None, thread=None, kind=rules.KIND_MESSAGE, text=None, version=1,
        replaces=None, failure=None):
    now = now_datetime()
    return _insert({
        'doctype': rules.MESSAGE, 'direction': rules.IN, 'kind': kind, 'outsider': contact.name, 'room': room,
        'thread': thread, 'text': update['text'] if text is None else text, 'at': now,
        'telegram_chat_id': str(update['chat_id']), 'telegram_message_id': str(update['message_id']),
        'telegram_update_id': str(update['update_id']), 'telegram_date': str(update['date'] or ''),
        'reply_to': str(update['reply_to'] or '') or None, 'version': version, 'replaces': replaces,
        'edited_at': now if version > 1 else None, 'delivery': delivery, 'failure': failure, 'tries': 0})


def send_text(contact, text, room=None, thread=None, kind=rules.KIND_BOT, written_by=None, markup=None,
              callback_id=None, matrix_event_id=None, reference_doctype=None, reference_name=None,
              triggered_by=None):
    """Save one message to an outsider in the log; the background job sends it. Every message to an outsider,
    whoever starts it, goes through here, so nothing is sent that is not in the log first."""
    return _insert({
        'doctype': rules.MESSAGE, 'direction': rules.OUT, 'kind': kind, 'outsider': contact.name, 'room': room,
        'thread': thread, 'text': rules.clean_text(text), 'at': now_datetime(), 'written_by': written_by,
        'telegram_chat_id': str(contact.telegram_user_id), 'matrix_event_id': matrix_event_id,
        'markup': json.dumps(markup, separators=(',', ':')) if markup else None, 'callback_id': callback_id,
        'reference_doctype': reference_doctype, 'reference_name': reference_name, 'triggered_by': triggered_by,
        'version': 1, 'delivery': rules.WAITING, 'tries': 0})


# ---------- an update from Telegram ----------

def receive(update):
    """One update that passed the secret check (see the top of this file). Runs inside the request: it only reads
    and writes records and queues the job; nothing is sent from here."""
    if frappe.db.exists(rules.MESSAGE, {'telegram_update_id': str(update['update_id'])}):
        return {'ok': True, 'repeated': True}
    values = settings()
    minute = int(time.time()) // 60
    count = _bump('outside-chat:in:%s:%d' % (update['user_id'], minute), 120)
    if count > values['inbound_per_sender_minute']:
        if count == values['inbound_per_sender_minute'] + 1:
            name = frappe.db.get_value(rules.CONTACT, {'telegram_user_id': str(update['user_id'])}, 'name')
            if name:
                send_text(frappe.get_doc(rules.CONTACT, name), rules.TOO_MANY)
                _queue(name)
            if _once('flood-told', 3600):
                alert('inbound-flood', 'warning', 'Outside chat: one sender is writing too fast',
                      'Messages above the limit for one sender in a minute are dropped unread and not saved. '
                      'The limit is a setting (Outside Chat Settings).', '/desk/outside-chat-settings')
        return {'ok': True, 'ignored': True}
    contact = _contact(update)
    if update['kind'] == 'choice':
        _choice(contact, update, values)
    elif update['kind'] == 'edit':
        _edit(contact, update, values)
    else:
        share = rules.contact_share(update)
        if share:
            _share(contact, update, share)
        elif contact.state != rules.VERIFIED:
            _in(contact, update, rules.KEPT)
            send_text(contact, rules.ASK_NUMBER, markup=rules.share_keyboard())
        elif rules.command(update['text']):
            _in(contact, update, rules.KEPT)
            _rematch(contact)
            _where(contact, ask=rules.command(update['text']) == 'department')
        else:
            _message(contact, update, values)
    _queue(contact.name)
    return {'ok': True}


def _queue(contact):
    frappe.enqueue(FLUSH_JOB, queue='short', enqueue_after_commit=True, contact=contact)


def _allowed(contact, rooms):
    kinds = {kind for kind, _ in rules.parties_from(contact.parties)}
    return rules.allowed_rooms(kinds, routes(), rooms)


def _land(contact, reply_room=None, ask=False):
    rooms = rooms_list()
    allowed = _allowed(contact, rooms)
    chosen = None
    if not ask and contact.current_room and contact.current_until \
            and now_datetime() <= get_datetime(contact.current_until):
        chosen = contact.current_room
    how, room = rules.landing(reply_room, contact.match_state, allowed, chosen, rules.front_desk(rooms))
    return how, room, allowed, rooms


def _reply_room(contact, reply_to):
    """The department that sent the message this one answers (an alert about a record, a member's answer)."""
    if not reply_to:
        return None
    room = frappe.db.get_value(rules.MESSAGE, {'outsider': contact.name, 'direction': rules.OUT,
                                               'telegram_message_id': str(reply_to)}, 'room')
    found = room and _room(room)
    return room if found and found['enabled'] else None


def _no_front_desk():
    alert('no-front-desk', 'critical', 'Outside chat: there is no front desk room',
          'An outsider wrote and there is no enabled front desk room to take the message. It is saved in the log '
          'but nobody was shown it. Make one room the front desk (Outside Chat Room) and give it members.')


def _rematch(contact):
    """Compare the verified number with the business system again: a doubtful contact is looked up at every
    message, so a number the admin has since put on the right supplier or customer lands there by itself."""
    state, parties = match_number(contact.number, contact.name)
    text = rules.parties_text(parties)
    if (state, text) != (contact.match_state, contact.parties):
        contact.match_state, contact.parties = state, text
        _save(contact)


def _message(contact, update, values):
    if contact.match_state != rules.MATCHED:
        _rematch(contact)
    how, room, allowed, _ = _land(contact, _reply_room(contact, update['reply_to']))
    if how == rules.LAND_MENU:
        _in(contact, update, rules.HELD)
        send_text(contact, rules.MENU, markup=rules.menu_keyboard(allowed))
        return
    if how == rules.LAND_NOWHERE:
        _in(contact, update, rules.KEPT, failure='no_front_desk')
        send_text(contact, rules.UNAVAILABLE)
        _no_front_desk()
        return
    thread = _thread(contact, room)
    _in(contact, update, rules.WAITING, room=room, thread=thread.name)
    now = now_datetime()
    thread.last_in_at = now
    thread.waiting_since = thread.waiting_since or now   # since when this thread waits for an answer from inside
    _save(thread)
    if how == rules.LAND_CHOSEN:
        contact.current_until = now + timedelta(hours=values['menu_choice_hours'])
        _save(contact)


def _where(contact, ask=False):
    """Tell a verified outsider where they are writing to, or show the menu."""
    how, room, allowed, rooms = _land(contact, ask=ask)
    if how == rules.LAND_MENU:
        send_text(contact, rules.MENU, markup=rules.menu_keyboard(allowed))
    elif how == rules.LAND_NOWHERE:
        send_text(contact, rules.UNAVAILABLE)
        _no_front_desk()
    else:
        _thread(contact, room)
        words = rules.FRONT_DESK if how == rules.LAND_FRONT else rules.CONNECTED
        send_text(contact, words.format(label=_room(room, rooms)['label']), room=room)


def _share(contact, update, share):
    """A shared contact. Only the sender's own number is kept; anyone else's is refused and not written down."""
    how, number = share
    if how != 'own':
        _in(contact, update, rules.KEPT, kind=rules.KIND_SHARE, text=rules.SHARE_NOT_KEPT)
        send_text(contact, rules.SHARE_REFUSED, markup=rules.share_keyboard())
        return
    _in(contact, update, rules.KEPT, kind=rules.KIND_SHARE, text=rules.SHARE_KEPT.format(
        number=rules.shown_number(number)))
    if contact.state == rules.VERIFIED:
        if contact.number == number:
            send_text(contact, rules.SHARE_AGAIN)
            return
        # A person decides about a changed number (the SOP): nothing is joined or replaced by itself.
        send_text(contact, rules.NUMBER_ON_RECORD)
        alert('number-change-' + contact.name, 'warning', 'Outside chat: an outsider shared another number',
              'A verified outsider shared a number that differs from the one on their record. The record was not '
              'changed. Check who is writing before anything is joined (the SOP "Communicating with outsiders '
              'through the company bot").', '/desk/outside-chat-contact/' + contact.name)
        return
    state, parties = match_number(number, contact.name)
    contact.state, contact.number, contact.number_verified_at = rules.VERIFIED, number, now_datetime()
    contact.match_state, contact.parties = state, rules.parties_text(parties)
    _save(contact)
    _where(contact)


def _choice(contact, update, values):
    """A menu button. The room it names counts only when it is one this contact may reach now."""
    room = rules.choice(update['data'])
    rooms = rooms_list()
    allowed = _allowed(contact, rooms) if contact.state == rules.VERIFIED and contact.match_state == rules.MATCHED else []
    if room not in {r['name'] for r in allowed}:
        _in(contact, update, rules.KEPT, kind=rules.KIND_CHOICE, text='[menu choice refused]')
        send_text(contact, rules.CHOICE_REFUSED, callback_id=update['callback_id'],
                  markup=rules.menu_keyboard(allowed) if len(allowed) > 1 else None)
        return
    label = _room(room, rooms)['label']
    thread = _thread(contact, room)
    _in(contact, update, rules.KEPT, kind=rules.KIND_CHOICE, text=rules.CHOSE.format(label=label), room=room,
        thread=thread.name)
    contact.current_room = room
    contact.current_until = now_datetime() + timedelta(hours=values['menu_choice_hours'])
    _save(contact)
    held = frappe.get_all(rules.MESSAGE, filters={'outsider': contact.name, 'delivery': rules.HELD},
                          fields=['name', 'creation'])
    for row in sorted(held, key=lambda r: (r.get('creation'), r['name'])):
        doc = frappe.get_doc(rules.MESSAGE, row['name'], for_update=True)
        doc.room, doc.thread, doc.delivery = room, thread.name, rules.WAITING
        _save(doc)
    if held:
        now = now_datetime()
        thread.last_in_at, thread.waiting_since = now, thread.waiting_since or now
        _save(thread)
    send_text(contact, rules.CONNECTED.format(label=label), room=room, callback_id=update['callback_id'])


def _edit(contact, update, values):
    """An outsider changed a message: the earlier version stays, the new one is a new row that names it."""
    rows = frappe.get_all(rules.MESSAGE, filters={'outsider': contact.name, 'direction': rules.IN,
                                                  'telegram_message_id': str(update['message_id'])},
                          fields=['name', 'version', 'room', 'thread', 'delivery', 'kind'])
    if not rows:
        if contact.state == rules.VERIFIED:
            _message(contact, update, values)
        else:
            _in(contact, update, rules.KEPT)
        return
    last = max(rows, key=lambda row: int(row.get('version') or 1))
    delivery = rules.HELD if last['delivery'] == rules.HELD else (rules.WAITING if last.get('thread') else rules.KEPT)
    _in(contact, update, delivery, room=last.get('room'), thread=last.get('thread'), kind=last.get('kind'),
        version=int(last.get('version') or 1) + 1, replaces=last['name'])


# ---------- passing messages on (background jobs) ----------

def flush(contact=None):
    """Pass on what waits: an outsider's messages into their thread, messages to an outsider to Telegram. Oldest
    first; each one is settled and saved by itself, so a failure never repeats one that went through."""
    if not feature_on():
        return 0
    filters = {'delivery': rules.WAITING}
    if contact:
        filters['outsider'] = contact
    rows = frappe.get_all(rules.MESSAGE, filters=filters, fields=['name', 'creation'])
    done = 0
    for row in sorted(rows, key=lambda r: (r.get('creation'), r['name'])):
        try:
            done += 1 if _deliver(row['name']) else 0
        except Exception as error:  # noqa: BLE001 - one message never stops the others; no message text is logged
            frappe.db.rollback()
            frappe.log_error(title='Outside chat: a message was not passed on', message=type(error).__name__)
        frappe.db.commit()
    return done


def heal():
    """Every minute: try again what is still waiting (the chat server or Telegram was away)."""
    return flush()


def _deliver(name):
    from erpnext_drive_integrations.chat_rooms.matrix import ChatError
    from erpnext_drive_integrations.outside_chat import rooms
    doc = frappe.get_doc(rules.MESSAGE, name, for_update=True)
    if doc.delivery != rules.WAITING:
        return False
    failure, permanent = None, False
    try:
        if doc.direction == rules.IN:
            doc.matrix_event_id = rooms.post_inbound(doc)
        else:
            if doc.callback_id:
                telegram.answer_callback(doc.callback_id)
            doc.telegram_message_id = str(telegram.send_message(
                int(doc.telegram_chat_id), doc.text, json.loads(doc.markup) if doc.markup else None))
    except telegram.TelegramError as error:
        failure, permanent = error.code, error.code in telegram.PERMANENT
    except rules.OutsideChatError as error:
        failure = error.code
    except ChatError:
        failure = 'chat_failed'
    doc.tries = int(doc.tries or 0) + 1
    if not failure:
        doc.delivery, doc.delivered_at, doc.failure = rules.DELIVERED, now_datetime(), None
    else:
        doc.failure = failure
        if permanent or doc.tries >= settings()['delivery_tries']:
            doc.delivery = rules.FAILED
    _save(doc)
    if doc.delivery == rules.FAILED:
        _not_delivered(doc, rooms)
    return doc.delivery == rules.DELIVERED


def _not_delivered(doc, rooms):
    """A message that could not be passed on: the members see it in the thread (a message to an outsider), the
    admin in the inbox (a message from an outsider that reached no room)."""
    if doc.direction == rules.OUT:
        if doc.thread:
            reason = rules.REASONS.get(doc.failure, 'Telegram refused it')
            rooms.notice(doc.room, rules.NOT_DELIVERED.format(reason=reason), 'oc-f-' + doc.name, doc.thread)
        return
    alert('not-shown-' + str(doc.room or 'none'), 'critical', 'Outside chat: an outsider\'s message reached no room',
          f'A message is saved in the log but could not be put into its outside room ({doc.failure}). Open the log '
          '(Outside Chat Message, "Not delivered") and answer the outsider. Check the chat server and the room.',
          '/desk/outside-chat-message?delivery=Not%20delivered')


def connect():
    """The operator's one-time step (`bench execute`), after the token and the secret are in the site config:
    give Telegram this site's address and the secret. Prints nothing private."""
    if not feature_on():
        refuse('Outside chat is switched off on this site.', 'not_available')
    from frappe.utils import get_url
    try:
        return telegram.set_webhook(get_url(WEBHOOK))
    except telegram.TelegramError as error:
        refuse(str(error), error.code)
