"""The outside rooms on the chat server (P178): the Frappe side of the room rules in `rules.py`.

Built on the chat rooms module's bot (`chat_rooms.matrix.Bot`): the same bot, the same token, no admin right, and
the business system only ever calls the chat server. So a member's message is not pushed to us: a run every
minute reads what was written in each outside room since the last run (`pull`).

* `sync` (hourly, and after the admin changes a room or its list): every room on the admin's list exists, is
  named as an outside room, and holds exactly the people on its list. Only the bot can invite. Anyone found in a
  room who was never on its list is removed and reported to the admin inbox as critical. A listed person who left,
  joined a project or changed department is taken off the list and out of the room, and reported.
* `pull` (every minute): a listed member's text in an outsider's thread is saved in the log and sent to the
  outsider under the department's name. Anything else typed in the room is not sent, and the bot says so there.
* `post_inbound`: an outsider's message goes into their one thread of the room; the thread's first line says who
  Telegram says they are, the verified number and what the business system knows.

A room is found by its fixed address (`#outside-<record name>`), which the chat server reserves for the bot, and
is used only when the bot itself made it.
"""
import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.chat_rooms import rules as chat_rules
from erpnext_drive_integrations.chat_rooms import sync as chat_sync
from erpnext_drive_integrations.chat_rooms.matrix import ChatError
from erpnext_drive_integrations.outside_chat import rules, service

# Members may write; only the bot invites, removes, renames or changes the rules. No calls in an outside room.
LEVELS = dict(chat_rules.MEMBER_LEVELS, events={})
REMOVED_REASON = 'Not on the outside room\'s list'
PAGE = 100


def bot():
    """The chat rooms module's bot, or None when chat is not set up on this site."""
    return chat_sync.bot()


def _set(room, values):
    frappe.db.set_value(rules.ROOM, room, values, update_modified=False)


# ---------- the rooms follow the admin's list ----------

def sync():
    if not service.feature_on():
        return None
    chat = bot()
    if not chat:
        return None
    done = {'created': 0, 'invited': 0, 'removed': 0, 'intruders': 0, 'taken_off_list': 0, 'renamed': 0,
            'failed': 0, 'not_signed_in_yet': 0, 'without_chat_name': 0}
    for room in service.rooms_list():
        try:
            _sync_room(chat, room, done)
        except (ChatError, chat_rules.RuleError, rules.OutsideChatError) as error:
            done['failed'] += 1
            frappe.log_error(title='Outside room not updated', message='%s: %s' % (room['name'], error))
    return done


def _take_off(room, row, reason, done):
    frappe.db.set_value(rules.MEMBER, row, {'enabled': 0, 'removed_reason': reason, 'removed_at': now_datetime()})
    done['taken_off_list'] += 1
    service.alert('member-%s' % row, 'warning', 'Outside chat: a member was taken off a room\'s list',
                  f'Room "{room["label"]}": a listed member was taken off the list and out of the room '
                  f'({reason.lower()}). Add them again in the list if they should still answer outsiders.',
                  '/desk/outside-chat-member/' + row)


def _sync_room(chat, room, done):
    rows = frappe.get_all(rules.MEMBER, filters={'room': room['name']},
                          fields=['name', 'user', 'enabled', 'department_when_added'])
    people = {row['user']: service.person(row['user']) for row in rows}
    listed = [row for row in rows if row.get('enabled')] if room['enabled'] else []
    names, dropped, waiting = rules.wanted_members(listed, people)
    for row, reason in dropped:
        _take_off(room, row, reason, done)
    done['without_chat_name'] += len(waiting)
    members = []
    for name in names:
        if chat.exists(chat_rules.user_id(name, chat.server)):
            members.append(name)
        else:
            done['not_signed_in_yet'] += 1
    title = rules.ROOM_NAME.format(label=room['label'])
    room_id = room.get('matrix_room_id')
    if not room_id:
        alias = rules.alias(room['name'])
        room_id = chat.room_id(alias)
        if room_id and chat.creator(room_id) != chat.user_id:
            service.alert('room-not-ours-%s' % room['name'], 'critical',
                          'Outside chat: a room address is held by a room the bot did not make',
                          f'The address for the outside room "{room["label"]}" points to a room someone else made. '
                          'Nothing is posted there. Remove that address on the chat server, then save the room again.')
            raise rules.OutsideChatError('The room address is taken by a room the bot did not make.', 'room_not_ours')
        made = not room_id
        if made:
            if not room['enabled']:
                return
            room_id = chat.create_room(alias, title, rules.ROOM_TOPIC, LEVELS,
                                       [chat_rules.user_id(name, chat.server) for name in members])
            done['created'] += 1
            done['invited'] += len(members)
        _set(room['name'], {'matrix_room_id': room_id, 'pull_position': chat.position(room_id)})
        if made:
            return
    elif not room.get('pull_position'):
        _set(room['name'], {'pull_position': chat.position(room_id)})
    states = chat.states(room_id)
    invite, remove = chat_rules.membership_changes(members, sorted(states), chat.user_id)
    # Someone still only invited although their account exists: make the invitation again, so it is accepted.
    again = [who for who, state in sorted(states.items()) if state == 'invite' and who not in remove]
    ever = {people[row['user']].get('chat_name') for row in rows}
    intruders = [who for who in remove if rules.chat_name_of(who, chat.server) not in ever]
    for who in remove + again:
        chat.remove(room_id, who, REMOVED_REASON)
    for who in invite + again:
        chat.invite(room_id, who)
    done['invited'] += len(invite) + len(again)
    done['removed'] += len(remove)
    if intruders:
        done['intruders'] += len(intruders)
        _intruder(room, len(intruders), 'was in the room and has been removed')
    if chat.name(room_id) != title:
        chat.rename(room_id, title)
        done['renamed'] += 1


def _intruder(room, count, what):
    service.alert('intruder-%s' % room['name'], 'critical', 'Outside chat: someone not on the list in an outside room',
                  f'Room "{room["label"]}": {count} chat account(s) not on the room\'s member list {what}. Members '
                  'come only from the list in the business system. Find out how they got in (the chat server\'s own '
                  'admin tools) and what they saw. See the SOP "Communicating with outsiders through the company bot".')


# ---------- an outsider's message into the room ----------

def _room_id(room):
    row = service._room(room)
    if not row or not row.get('matrix_room_id'):
        raise rules.OutsideChatError('The outside room is not made on the chat server yet.', 'room_not_made')
    return row['matrix_room_id']


def post_inbound(doc):
    """Put one saved message of an outsider into their thread; answers the chat server's ID of it. The thread's
    first line is posted the first time. A repeat posts nothing twice (the chat server keeps one per key)."""
    chat = bot()
    if not chat:
        raise rules.OutsideChatError('Chat is not set up on this site.', 'chat_not_configured')
    if not doc.thread or not doc.room:
        raise rules.OutsideChatError('The message has no thread.', 'room_not_made')
    room_id = _room_id(doc.room)
    thread = frappe.get_doc(rules.THREAD, doc.thread, for_update=True)
    if not thread.root_event:
        who = frappe.db.get_value(rules.CONTACT, thread.outsider,
                                  ['shown_name', 'username', 'number', 'match_state', 'parties'], as_dict=True)
        title = rules.thread_title(who.get('shown_name'), who.get('number'), who.get('match_state'),
                                   rules.parties_from(who.get('parties')), who.get('username'))
        thread.root_event = chat.send(room_id, 'oc-root-' + thread.name, {'msgtype': 'm.text', 'body': title})
        if not thread.root_event:
            raise rules.OutsideChatError('The chat server gave no ID for the thread.', 'chat_failed')
        service._save(thread)
    text = doc.text if int(doc.version or 1) == 1 else rules.EDITED.format(text=doc.text)
    event = chat.send(room_id, 'oc-' + doc.name, rules.thread_content(text, thread.root_event))
    if not event:
        raise rules.OutsideChatError('The chat server gave no ID for the message.', 'chat_failed')
    return event


def notice(room, text, key, thread=None, chat=None):
    """The bot's own word to the members, in a thread or in the room. Never important enough to fail anything."""
    try:
        chat = chat or bot()
        root = thread and frappe.db.get_value(rules.THREAD, thread, 'root_event')
        content = rules.thread_content(text, root) if root else {'body': text}
        chat.send(_room_id(room), key, dict(content, msgtype='m.notice'))
    except (ChatError, rules.OutsideChatError, AttributeError):
        pass


# ---------- what members wrote ----------

def pull():
    """Every minute: read what was written in each outside room since the last run, save a member's message to an
    outsider in the log, then send what waits. A room's place is saved with its messages, so nothing is read twice;
    a message already in the log (by the chat server's ID) is never taken again."""
    if not service.feature_on():
        return None
    chat = bot()
    if not chat:
        return None
    values = service.settings()
    done = {'taken': 0, 'refused': 0, 'failed': 0}
    for room in service.rooms_list():
        if not (room['enabled'] and room.get('matrix_room_id') and room.get('pull_position')):
            continue
        try:
            _pull_room(chat, room, values, done)
        except ChatError as error:
            frappe.db.rollback()
            done['failed'] += 1
            frappe.log_error(title='Outside room not read', message='%s: %s' % (room['name'], error))
        frappe.db.commit()
    done['sent'] = service.flush()
    return done


def _members(room):
    """The room's listed members now, as {chat name: user}."""
    out = {}
    for user in frappe.get_all(rules.MEMBER, filters={'room': room, 'enabled': 1}, pluck='user'):
        who = service.person(user)
        if who['enabled'] and who['chat_name'] and not who['project_staff']:
            out[who['chat_name']] = user
    return out


def _pull_room(chat, room, values, done):
    position, left = room['pull_position'], values['pull_events_per_run']
    members = _members(room['name'])
    while left > 0:
        events, after = chat.messages(room['matrix_room_id'], position, min(PAGE, left))
        for event in events:
            _member_event(chat, room, members, event, values, done)
        left -= len(events)
        if after == position:
            break
        position = after
        if not events:
            break
    if position != room['pull_position']:
        _set(room['name'], {'pull_position': position})


def _member_event(chat, room, members, event, values, done):
    found = rules.room_event(event, chat.user_id)
    if not found or frappe.db.exists(rules.MESSAGE, {'matrix_event_id': found['event_id']}):
        return
    key = 'oc-n-' + found['event_id']
    thread = None
    if found['how'] == 'thread':
        thread = frappe.db.get_value(rules.THREAD, {'room': room['name'], 'root_event': found['root']},
                                     ['name', 'outsider'], as_dict=True)

    def say(text):
        done['refused'] += 1
        notice(room['name'], text, key, thread and thread.get('name'), chat)

    user = members.get(rules.chat_name_of(found['sender'], chat.server))
    if not user:
        _intruder(room, 1, 'wrote in the room; the message was not sent to anyone')
        return say(rules.NOT_A_MEMBER)
    if found['how'] == 'edit':
        return say(rules.EDIT_NOT_SENT)
    if not thread:
        return say(rules.NOT_IN_THREAD)
    if not found['text_message']:
        return say(rules.ONLY_TEXT_OUT)
    try:
        text = rules.outgoing(room['label'], found['text'], values['text_max_chars'])
    except rules.OutsideChatError as error:
        return say(str(error) if error.code == 'text_too_long' else rules.ONLY_TEXT_OUT)
    contact = frappe.get_doc(rules.CONTACT, thread.get('name') and thread.get('outsider'))
    service.send_text(contact, text, room=room['name'], thread=thread.get('name'), kind=rules.KIND_MESSAGE,
                      written_by=user, matrix_event_id=found['event_id'])
    doc = frappe.get_doc(rules.THREAD, thread.get('name'), for_update=True)
    doc.last_out_at, doc.waiting_since = now_datetime(), None
    service._save(doc)
    done['taken'] += 1
