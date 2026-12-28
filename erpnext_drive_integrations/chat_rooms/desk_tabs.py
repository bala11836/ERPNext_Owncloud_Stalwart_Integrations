"""The tabs under Chat in the Desk (P369; owner, 28 December 2026): what a person chose, kept for them on the server.

A person sees a tab for each of their projects from the start, or for rooms they picked. The choice, the picked rooms, their order and
the answer to the suggestion are one value of the person signed in (Frappe's defaults, as portal/colours.py keeps the colour), so they are the
same on every computer. Kept are the rooms' addresses at the chat server, never a name; a room opens only for whom the chat server lets in, so
an address written here opens nothing. A room somebody is taken out of leaves the value by itself (`forget`, called by sync.py).

`one_project`: somebody has exactly one project, so the Desk suggests rooms as tabs. The office is not counted. It is worked out from the
records that put people into rooms, and the chat server is asked whether the person is in that project's space.
"""
import json
import re

import frappe

KEY = 'cloud_desk_chat_tabs'
PROJECTS, ROOMS = 'projects', 'rooms'
MOST = 50                    # picked rooms
ROOM = re.compile(r'![A-Za-z0-9._~=/+:\-]{1,254}')
START = {'view': PROJECTS, 'rooms': [], 'answered': False}
JUDGED = 'chat_rooms:one_project:'      # kept for a while: a suggestion, not a right
KEEP_SECONDS, UNSURE_SECONDS = 900, 120
WAIT_SECONDS = 3             # the Desk does not wait longer for the chat server


def _person():
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw('Sign in first', frappe.PermissionError)
    return user


def _refuse(code):
    frappe.throw(code, frappe.ValidationError)


def _kept(user):
    """What this person chose. Anything damaged is the start: it never stops the Desk."""
    try:
        value = json.loads(frappe.defaults.get_user_default(KEY, user) or '{}')
        rooms = [room for room in value.get('rooms') or [] if isinstance(room, str) and ROOM.fullmatch(room)]
        return {'view': ROOMS if value.get('view') == ROOMS else PROJECTS, 'rooms': list(dict.fromkeys(rooms))[:MOST],
                'answered': value.get('answered') is True}
    except Exception:  # noqa: BLE001
        return dict(START, rooms=[])


def _keep(user, value):
    if _kept(user) != value:
        frappe.defaults.set_user_default(KEY, json.dumps(value, separators=(',', ':')), user)


def _judge(user):
    """(exactly one project, whether that is known)"""
    from erpnext_drive_integrations.chat_rooms import rules, sync
    from erpnext_drive_integrations.chat_rooms.matrix import Bot
    projects = sync.projects_of(user)
    if projects is None:
        return False, False
    if len(projects) != 1:
        return False, True
    conf = sync.settings()
    chat = Bot(conf['url'], conf['server_name'], conf['token'], timeout=WAIT_SECONDS)
    space = chat.room_id(projects[0])
    name = frappe.db.get_value('User', user, sync.CHAT_NAME_FIELD)
    return bool(space) and chat.membership(space, rules.user_id(name, chat.server)) == 'join', True


def one_project(user):
    kept = frappe.cache.get_value(JUDGED + user)
    if kept is not None:
        return bool(int(kept))
    try:
        one, known = _judge(user)
    except Exception:  # noqa: BLE001 - without an answer nothing is suggested, and the Desk goes on
        one, known = False, False
    frappe.cache.set_value(JUDGED + user, int(one), expires_in_sec=KEEP_SECONDS if known else UNSURE_SECONDS)
    return one


def _answer(user):
    chosen = _kept(user)
    return {'chat': dict(chosen, one_project=not chosen['answered'] and one_project(user))}


@frappe.whitelist(methods=['GET'])
def get():
    """What the person signed in chose for the tabs under Chat."""
    return _answer(_person())


@frappe.whitelist(methods=['POST'])
def save_chat(view=None, rooms=None, answered=None, **more):
    """The person signed in chooses; the whole choice each time. Refused: CHAT_TABS_FIELD, CHAT_TABS_VIEW, CHAT_TABS_ROOMS, CHAT_TABS_MANY,
    CHAT_TABS_ANSWERED."""
    user = _person()
    if set(more) - {'cmd', 'csrf_token'}:
        _refuse('CHAT_TABS_FIELD')
    if view not in (PROJECTS, ROOMS):
        _refuse('CHAT_TABS_VIEW')
    if isinstance(rooms, str) and len(rooms) <= MOST * 300:
        try:
            rooms = json.loads(rooms)
        except ValueError:
            rooms = None
    if not isinstance(rooms, list) or not all(isinstance(room, str) and ROOM.fullmatch(room) for room in rooms) or len(set(rooms)) != len(rooms):
        _refuse('CHAT_TABS_ROOMS')
    if len(rooms) > MOST:
        _refuse('CHAT_TABS_MANY')
    answered = {'true': True, '1': True, 'false': False, '0': False}.get(str(answered).lower())
    if answered is None:
        _refuse('CHAT_TABS_ANSWERED')
    _keep(user, {'view': view, 'rooms': rooms, 'answered': answered})
    return _answer(user)


def forget(person, room_id):
    """A chat address (`@name:server`) was taken out of a room: its tab goes. It never stops the run that keeps the rooms."""
    from erpnext_drive_integrations.chat_rooms.sync import CHAT_NAME_FIELD
    try:
        user = frappe.db.get_value('User', {CHAT_NAME_FIELD: person[1:].split(':', 1)[0]})
        chosen = _kept(user) if user else START
        if room_id in chosen['rooms']:
            _keep(user, dict(chosen, rooms=[room for room in chosen['rooms'] if room != room_id]))
    except Exception:  # noqa: BLE001
        frappe.log_error(title='A chat tab was not taken away', message='The chat page leaves it out all the same.')
