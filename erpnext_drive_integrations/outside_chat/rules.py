"""Outside communication through the company's Telegram bot (P178; owner, 3 December 2026): the rules, without
Frappe and without a network. `service.py`, `rooms.py` and `telegram.py` apply them on a site.

* **Who is writing.** An outsider is unknown until they share their own phone number with the bot's button
  (Telegram's contact share). It counts only when the shared contact's user id is the sender's own id: a forwarded
  or typed contact of someone else is refused and not kept.
* **Who they are to us.** The number is compared with the numbers of suppliers and customers in the business
  system. One party is a match; no party, two parties of the same kind, or a number another Telegram account
  already verified, is a doubt.
* **Where a message lands** (`landing`): a reply to one of our messages goes to the department that sent it; a
  doubt goes to the front desk; a match goes to the one department the admin allows for that kind of contact, or
  gets a menu of only the allowed ones. Nothing is ever guessed from a name or from the text.
* **The outside rooms.** One room per department that deals with outsiders and one front desk room. The members
  are the admin's list and nobody else; project staff are never members.
* **Settings** (`SETTINGS`): every number has a default and a range, checked when it is saved.
"""
import json
import re

SETTINGS_DOCTYPE = 'Outside Chat Settings'
ROOM = 'Outside Chat Room'
MEMBER = 'Outside Chat Member'
ROUTE = 'Outside Chat Route'
CONTACT = 'Outside Chat Contact'
THREAD = 'Outside Chat Thread'
MESSAGE = 'Outside Chat Message'

# The kinds of contact the admin routes: the business system's own party records.
SUPPLIER, CUSTOMER = 'Supplier', 'Customer'
CONTACT_TYPES = (SUPPLIER, CUSTOMER)

# An outsider's state, and what the comparison with the business system found.
UNKNOWN, VERIFIED = 'Unknown', 'Number verified'
MATCHED, NO_MATCH, DUPLICATE, OTHER_ACCOUNT = 'Matched', 'No match', 'Duplicate match', 'Number used by another account'

# A message in the log.
IN, OUT = 'In', 'Out'
KIND_MESSAGE, KIND_SHARE, KIND_CHOICE, KIND_BOT = 'Message', 'Contact share', 'Menu choice', 'Bot'
# Kept for the second part (alerts from the business system's workflows, consent by button, moving a thread).
KIND_ALERT, KIND_CONSENT_ASKED, KIND_CONSENT_ANSWER, KIND_MOVED = ('Alert', 'Consent request', 'Consent answer',
                                                                  'Thread moved')
KINDS = (KIND_MESSAGE, KIND_SHARE, KIND_CHOICE, KIND_BOT, KIND_ALERT, KIND_CONSENT_ASKED, KIND_CONSENT_ANSWER,
         KIND_MOVED)
# What happened to it after it was saved: WAITING (to be passed on), DELIVERED, HELD (the outsider is choosing a
# department), KEPT (saved only: nothing to pass on), FAILED.
WAITING, DELIVERED, HELD, KEPT, FAILED = 'Waiting', 'Delivered', 'Waiting for a choice', 'Kept only', 'Not delivered'
DELIVERIES = (WAITING, DELIVERED, HELD, KEPT, FAILED)
# What the service may still write on a saved message; everything else is fixed for good.
MESSAGE_SERVICE_FIELDS = ('delivery', 'tries', 'failure', 'delivered_at')
# What a saved message says: fixed from the moment it is saved, for the service too.
MESSAGE_FIXED_FIELDS = ('direction', 'kind', 'outsider', 'text', 'at', 'written_by', 'triggered_by',
                        'telegram_chat_id', 'telegram_update_id', 'telegram_date', 'reply_to', 'version', 'replaces',
                        'edited_at', 'reference_doctype', 'reference_name', 'markup', 'callback_id')
# Written once (from empty), never changed afterwards.
MESSAGE_ONCE_FIELDS = ('room', 'thread', 'matrix_event_id', 'telegram_message_id')

# Where a message lands.
LAND_REPLY, LAND_ONE, LAND_CHOSEN, LAND_MENU, LAND_FRONT, LAND_NOWHERE = ('reply', 'one', 'chosen', 'menu',
                                                                         'front_desk', 'nowhere')

# Why a listed member is taken out of a room by the service.
LEFT, PROJECT_STAFF, DEPARTMENT_CHANGED = 'Left or disabled', 'Project staff', 'Department changed'

TEXT_MAX = 4096           # Telegram's own limit for one message
BODY_MAX = 256 * 1024     # an update larger than this is refused unread (a text update is a few KB)
LABEL_MAX = 60
CHOICE = 'room:'          # the data a menu button carries: this word and the room's record name
ALIAS = 'outside-'        # the chat address of an outside room: this word and the room's record name


class OutsideChatError(ValueError):
    """A refusal with the code the caller can tell apart."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- settings: one place for every default and range ----------

SETTINGS = (
    {'key': 'webhook_calls_per_minute', 'label': 'Calls the bot\'s address accepts in a minute',
     'default': 600, 'low': 60, 'high': 6000},
    {'key': 'inbound_per_sender_minute', 'label': 'Messages one outsider may send in a minute',
     'default': 20, 'low': 5, 'high': 120},
    {'key': 'text_max_chars', 'label': 'Longest message sent to an outsider (characters)',
     'default': 3500, 'low': 200, 'high': 4000},
    {'key': 'menu_choice_hours', 'label': 'Hours a department chosen from the menu stays chosen',
     'default': 12, 'low': 1, 'high': 168},
    {'key': 'delivery_tries', 'label': 'Tries to pass a message on before it is reported as not delivered',
     'default': 5, 'low': 1, 'high': 20},
    {'key': 'refused_calls_before_alert', 'label': 'Calls with a wrong secret in ten minutes before the admin is told',
     'default': 5, 'low': 1, 'high': 100},
    {'key': 'default_country_code', 'label': 'Country code of numbers written without one',
     'default': 91, 'low': 1, 'high': 999},
    {'key': 'pull_events_per_run', 'label': 'Room messages read in one run, per room',
     'default': 200, 'low': 50, 'high': 1000},
)
SETTING = {s['key']: s for s in SETTINGS}


def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused."""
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


def settings_from(values):
    """Every setting from a stored record (a dict or None); a stored value out of range falls back to the default."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    return out


# ---------- the bot's words (the wording is agreed in the second part; one place until then) ----------

ASK_NUMBER = ('Welcome. To write to us, first share your own phone number with the button below. '
              'Then send your message.')
SHARE_BUTTON = 'Share my phone number'
SHARE_REFUSED = 'That is not your own number. Please use the button below to share the number of this Telegram account.'
SHARE_AGAIN = 'Your number is already verified. You can write your message.'
NUMBER_ON_RECORD = ('Another number is already verified for this account. Our front desk will check with you '
                    'before it is changed.')
CONNECTED = 'You are writing to {label}. Send your message here.'
FRONT_DESK = 'Thank you. {label} will answer you here.'
MENU = 'Which department do you want to write to?'
CHOICE_REFUSED = 'That choice is not available. Please choose again.'
UNAVAILABLE = 'We cannot take messages here at the moment. Please write to us by mail.'
TEXT_ONLY = '[{what}: only text is passed on for now]'
TOO_MANY = 'Too many messages in a short time. Please wait a minute and send again.'
SHARE_KEPT = '[own number shared: {number}]'
SHARE_NOT_KEPT = '[a contact that is not the sender\'s own: not kept]'
CHOSE = '[chose: {label}]'
EDITED = 'Edited: {text}'
# Said in the outside room by the bot, to the members.
NOT_IN_THREAD = ('Not sent to anyone: write inside an outsider\'s thread. Internal discussion belongs in the '
                 'internal room.')
EDIT_NOT_SENT = 'Your edit was not sent to the outsider (edits are not passed on yet). Send a correction instead.'
ONLY_TEXT_OUT = 'Not sent: only text can be sent to an outsider for now.'
TOO_LONG = 'Not sent: the message is longer than {limit} characters. Send it in parts.'
NOT_A_MEMBER = 'Not sent: the writer is not on this room\'s member list. The admin has been told.'
NOT_DELIVERED = 'Not delivered on Telegram ({reason}). The outsider has not received this message.'
REASONS = {'telegram_blocked': 'the person has blocked or not started the bot',
           'telegram_unreachable': 'Telegram could not be reached',
           'not_test_recipient': 'this test site sends only to enrolled test recipients',
           'not_configured': 'the bot is not set up'}
ROOM_TOPIC = ('OUTSIDE ROOM. Everything typed in a thread here is sent to the outsider, under the department\'s '
              'name. Discuss internally in the internal room. Messages are kept by the company.')
ROOM_NAME = '{label} (outside)'

_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def clean_text(value, limit=TEXT_MAX):
    """Text as it is kept: control characters removed (new lines stay), cut at the limit."""
    return _CONTROL.sub('', str(value or '')).replace('\r\n', '\n').replace('\r', '\n')[:limit]


def label(value):
    """A department's name as the outsider sees it: one line, 1 to 60 characters."""
    text = re.sub(r'\s+', ' ', clean_text(value)).strip()
    if not text or len(text) > LABEL_MAX:
        raise OutsideChatError(f'The name the outsider sees is 1 to {LABEL_MAX} characters.', 'room_label_needed')
    return text


def outgoing(room_label, text, limit):
    """A member's message as the outsider gets it: the department's name, then the text. No person's name is added."""
    body = clean_text(text).strip()
    if not body:
        raise OutsideChatError('An empty message is not sent.', 'text_empty')
    if len(body) > limit:
        raise OutsideChatError(TOO_LONG.format(limit=limit), 'text_too_long')
    return f'{room_label}: {body}'


# ---------- numbers ----------

def digits(value):
    return re.sub(r'\D', '', str(value or ''))


def full_number(value, country_code):
    """A phone number as its full international digits, or None when it is not one. A number written without a
    country code (ten digits or fewer, or with a leading 0) gets the site's default country code; `00` and `+` in
    front are dropped. Compared whole, never by its ending, so a number of another country does not match."""
    text = digits(value)
    code = str(country_code)
    if text.startswith('00'):
        text = text[2:]
    elif text.startswith('0'):
        text = code + text.lstrip('0')
    elif len(text) <= 10:
        text = code + text
    return text if 8 <= len(text) <= 15 else None


def shown_number(value):
    text = digits(value)
    return '+' + text if text else ''


def match_state(parties, other_account=False):
    """What the comparison found. `parties` is a list of (kind, record name) with the outsider's number.
    One party, or one supplier and one customer, is a match; two of the same kind is a duplicate; a number that
    another Telegram account verified before is a doubt whatever else was found."""
    found = sorted(set((kind, name) for kind, name in parties if kind in CONTACT_TYPES and name))
    if other_account:
        return OTHER_ACCOUNT, found
    if not found:
        return NO_MATCH, found
    kinds = [kind for kind, _ in found]
    if len(kinds) != len(set(kinds)):
        return DUPLICATE, found
    return MATCHED, found


def parties_text(parties):
    return json.dumps([list(p) for p in parties], separators=(',', ':'))


def parties_from(text):
    try:
        value = json.loads(text or '[]')
    except ValueError:
        return []
    return [(str(p[0]), str(p[1])) for p in value if isinstance(p, (list, tuple)) and len(p) == 2]


# ---------- reading what Telegram sends ----------

def _whole(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def read_update(payload):
    """One update as the service uses it, or None when it is nothing for us: not a private chat, written by a
    bot, or a kind we do not take (channel posts, group messages, polls). Nothing of the payload is kept beyond
    the fields named here."""
    if not isinstance(payload, dict) or _whole(payload.get('update_id')) is None:
        return None
    kind, message, sender, data, callback_id = None, None, None, None, None
    if isinstance(payload.get('message'), dict):
        kind, message = 'message', payload['message']
    elif isinstance(payload.get('edited_message'), dict):
        kind, message = 'edit', payload['edited_message']
    elif isinstance(payload.get('callback_query'), dict):
        query = payload['callback_query']
        kind, message, sender = 'choice', query.get('message'), query.get('from')
        data, callback_id = clean_text(query.get('data'), 64), clean_text(query.get('id'), 64)
    if not kind or not isinstance(message, dict):
        return None
    chat = message.get('chat') if isinstance(message.get('chat'), dict) else {}
    if sender is None:
        sender = message.get('from')
    if not isinstance(sender, dict) or sender.get('is_bot') is True or chat.get('type') != 'private':
        return None
    user_id, chat_id, message_id = _whole(sender.get('id')), _whole(chat.get('id')), _whole(message.get('message_id'))
    if user_id is None or chat_id is None or message_id is None or user_id != chat_id:
        return None
    contact = message.get('contact') if isinstance(message.get('contact'), dict) else None
    text, content = message.get('text'), 'text'
    if kind != 'choice' and contact:
        content, text = 'contact', ''
    elif kind != 'choice' and not isinstance(text, str):
        content = next((name for name in ('photo', 'document', 'voice', 'video', 'audio', 'sticker', 'location',
                                          'video_note', 'animation') if name in message), 'other')
        caption = clean_text(message.get('caption')).strip()
        text = TEXT_ONLY.format(what=content) + (' ' + caption if caption else '')
    reply = message.get('reply_to_message') if isinstance(message.get('reply_to_message'), dict) else {}
    name = ' '.join(clean_text(sender.get(key), 64).strip() for key in ('first_name', 'last_name')
                    if sender.get(key)).strip()
    return {
        'update_id': payload['update_id'], 'kind': kind, 'user_id': user_id, 'chat_id': chat_id,
        'message_id': message_id, 'date': _whole(message.get('edit_date') if kind == 'edit' else message.get('date')),
        'text': clean_text(text) if kind != 'choice' else '', 'content': content,
        'contact': ({'number': contact.get('phone_number'), 'user_id': _whole(contact.get('user_id'))}
                    if contact and kind == 'message' else None),
        'reply_to': _whole(reply.get('message_id')), 'name': name[:120],
        'username': clean_text(sender.get('username'), 64).strip(), 'data': data, 'callback_id': callback_id,
    }


def contact_share(update):
    """None when the message shares no contact; ('own', number) when the shared contact is the sender's own
    (Telegram puts the account's user id on a contact shared with the bot's button); ('other', None) for anyone
    else's, or one without a user id or a usable number."""
    contact = update.get('contact')
    if not contact:
        return None
    # A number shared with the button is the account's full number, with its country code: nothing is added.
    number = digits(contact.get('number'))
    if number.startswith('00'):
        number = number[2:]
    if contact.get('user_id') is None or contact['user_id'] != update['user_id'] or not 8 <= len(number) <= 15:
        return 'other', None
    return 'own', number


def command(text):
    """`start` or `department` when the text is that command (with or without the bot's name), else None."""
    found = re.fullmatch(r'/(start|department)(?:@\w+)?(?:\s.*)?', str(text or '').strip(), re.S)
    return found.group(1) if found else None


def choice(data):
    """The room a menu button names, or None."""
    text = str(data or '')
    return text[len(CHOICE):] if text.startswith(CHOICE) and len(text) > len(CHOICE) else None


def share_keyboard():
    return {'keyboard': [[{'text': SHARE_BUTTON, 'request_contact': True}]], 'resize_keyboard': True,
            'one_time_keyboard': True}


def menu_keyboard(rooms):
    """One button per allowed department, by the name the outsider sees."""
    return {'inline_keyboard': [[{'text': room['label'], 'callback_data': CHOICE + room['name']}] for room in rooms]}


# ---------- where a message lands ----------

def allowed_rooms(kinds, routes, rooms):
    """The departments this contact may reach: the admin's routes for their kinds of contact, enabled rooms only,
    never the front desk. `routes`: [{'contact_type', 'room'}]; `rooms`: [{'name', 'label', 'enabled',
    'front_desk'}]. In the order of the names the outsider sees."""
    wanted = {route['room'] for route in routes if route.get('contact_type') in set(kinds)}
    return sorted((room for room in rooms if room['name'] in wanted and room.get('enabled')
                   and not room.get('front_desk')), key=lambda room: (room['label'].lower(), room['name']))


def front_desk(rooms):
    found = [room for room in rooms if room.get('front_desk') and room.get('enabled')]
    return found[0] if len(found) == 1 else None


def landing(reply_room, state, allowed, chosen, desk):
    """Where one message of a verified outsider goes: (how, room record name or None).

    1. A reply to one of our messages (an alert about a record, a department's answer) goes to the department
       that sent it, when that room is still on.
    2. Anything but a clean match (no match, a duplicate, a number another account verified) goes to the front
       desk.
    3. A match with one allowed department goes there; with several, to the one chosen from the menu while that
       choice lasts, else the menu is shown; with none, to the front desk.
    4. Without a front desk room the message lands nowhere and the admin is told."""
    if reply_room:
        return LAND_REPLY, reply_room
    fallback = (LAND_FRONT, desk['name']) if desk else (LAND_NOWHERE, None)
    if state != MATCHED or not allowed:
        return fallback
    if len(allowed) == 1:
        return LAND_ONE, allowed[0]['name']
    if chosen and chosen in {room['name'] for room in allowed}:
        return LAND_CHOSEN, chosen
    return LAND_MENU, None


def thread_title(name, number, state, parties, username=''):
    """The first line of an outsider's thread in the room: who Telegram says they are, the verified number, and
    what the business system knows. The members see it; the outsider never does."""
    who = name or 'No name on Telegram'
    if username:
        who += f' (@{username})'
    known = {MATCHED: ', '.join(f'{kind} {record}' for kind, record in parties),
             NO_MATCH: 'no supplier or customer has this number',
             DUPLICATE: 'several records have this number: ' + ', '.join(f'{kind} {record}' for kind, record in parties),
             OTHER_ACCOUNT: 'another Telegram account verified this number before: check who is writing'}
    return f'{who} · {shown_number(number)} · {known.get(state, state)}'


# ---------- the outside rooms ----------

def alias(room_name):
    """The room's fixed chat address, from its record name."""
    value = re.sub(r'[^a-z0-9]+', '-', str(room_name or '').lower()).strip('-')
    if not value:
        raise OutsideChatError('A room needs a record name with a letter or digit.', 'room_label_needed')
    return ALIAS + value[:40]


def member_problem(user_ok, project_staff, duplicate):
    """Why this person cannot be put on a room's list, as (sentence, code), or None."""
    if not user_ok:
        return 'Choose an enabled person with a login.', 'member_user_invalid'
    if project_staff:
        return ('Project staff do not communicate with outsiders: this person is on a project site or team.',
                'project_staff')
    if duplicate:
        return 'This person is already on this room\'s list.', 'member_duplicate'
    return None


def wanted_members(rows, people):
    """Who belongs in a room now, from the admin's list: (chat names, [(row name, reason)] to take off the list,
    users without a chat name yet). `rows`: the room's enabled list rows [{'name', 'user',
    'department_when_added'}]; `people`: {user: {'enabled', 'chat_name', 'project_staff', 'department'}}.
    A person who left, joined a project, or changed department is taken off; the admin adds them again if wanted."""
    names, dropped, waiting = set(), [], []
    for row in rows:
        person = people.get(row['user']) or {}
        if not person.get('enabled'):
            dropped.append((row['name'], LEFT))
        elif person.get('project_staff'):
            dropped.append((row['name'], PROJECT_STAFF))
        elif (person.get('department') or '') != (row.get('department_when_added') or ''):
            dropped.append((row['name'], DEPARTMENT_CHANGED))
        elif not person.get('chat_name'):
            waiting.append(row['user'])
        else:
            names.add(person['chat_name'])
    return sorted(names), dropped, sorted(waiting)


def room_event(event, bot_user):
    """One room message as the service uses it, or None for what is not a person's message. `how`: 'thread' (a
    message in a thread), 'edit', 'loose' (outside any thread)."""
    if not isinstance(event, dict) or event.get('type') != 'm.room.message' or event.get('sender') == bot_user:
        return None
    content = event.get('content') if isinstance(event.get('content'), dict) else {}
    if not content or not event.get('event_id') or not event.get('sender'):
        return None   # a removed message has no content left
    relation = content.get('m.relates_to') if isinstance(content.get('m.relates_to'), dict) else {}
    how, root = 'loose', None
    if relation.get('rel_type') == 'm.replace' or 'm.new_content' in content:
        how = 'edit'
        root = relation.get('event_id')
    elif relation.get('rel_type') == 'm.thread' and relation.get('event_id'):
        how, root = 'thread', relation['event_id']
    return {'event_id': str(event['event_id']), 'sender': str(event['sender']), 'how': how, 'root': root,
            'text_message': content.get('msgtype') in ('m.text', 'm.emote', 'm.notice'),
            'text': clean_text(content.get('body'))}


def thread_content(text, root):
    """A message inside a thread, as the chat server takes it."""
    return {'msgtype': 'm.text', 'body': text,
            'm.relates_to': {'rel_type': 'm.thread', 'event_id': root, 'is_falling_back': True,
                             'm.in_reply_to': {'event_id': root}}}


def chat_name_of(user_id, server):
    """The chat name of a person of our own chat server, from their chat address; None for anyone else."""
    found = re.fullmatch(r'@([^:]+):(.+)', str(user_id or ''))
    return found.group(1) if found and found.group(2) == server else None
