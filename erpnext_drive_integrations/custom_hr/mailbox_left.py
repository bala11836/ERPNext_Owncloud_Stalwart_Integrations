"""When one person follows another (owner, 27 December 2026: "build"): Priya has left, Meena takes over.

* **Meena reads Priya's mailbox** beside her own, as an opening of mailbox_access.py: decided once, with a reason, read only. It ends by itself after
  `mailbox_left_days`; the HR Head is reminded before, and may make it longer with a reason. Nothing is moved or copied.
* **Priya's address takes no mail and sends none.** As long as everything of hers says Left, the program on the mail server is told so
  (`sent_off`; integrations/mail/mailbox_left.py does it). If she comes back, it is taken back, and nothing is lost.
* **Whom to write to instead** the HR Head names (`mailbox_successor`, or while opening): always the successor's own approved mailbox, never another
  address. Nobody is named, or the successor leaves: the sender only hears that Priya no longer works here.

It stands in the sealed state of mailbox_access.py: `off` and `follow`. Guide: docs/guides/content-privacy.md. Written with AI assistance (Claude).
"""
import time

import frappe

from erpnext_drive_integrations.custom_hr import content_guard as guard, mailbox_access as boxes, owner_rules as rules, ownership, request_log

DAYS = 'mailbox_left_days'       # app_settings.py: 90, 14 to 365; the owner's
REMIND_SECONDS = 7 * 86400       # so long before the end the HR Head is reminded; the shortest opening is twice as long


def days():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(DAYS)


# ---------- longer ----------

@frappe.whitelist(methods=['POST'])
def mailbox_extend(id, reason, request_id=None):   # noqa: A002 - the field's name in the list
    """"Extend" for the mailbox of somebody who has left: from now again `mailbox_left_days`, signed on the key phone by whoever decides about it. Answers
    `until`. Refusals: those of every signed decision, not_found (also when it is over: then it is opened anew), mailbox_not_longer (an emergency, a
    shared one), mailbox_reason, mailbox_name_waits, mailbox_not_for_yourself, mailbox_owner_decides, mailbox_hr_head_only, mailbox_two_roles, ..."""
    def act():
        user, state = ownership.signed(), boxes._read()
        approved, people = boxes._now()
        one = state['open'].get(str(id))
        boxes.decides(user, boxes._users(one['whose'], approved, people) if one and one['whose'] else (), approved, people, one['reader'] if one else None)
        if not one or boxes._over(one, state, boxes._administrators(approved, people), approved, people):
            ownership.refuse('not_found')
        if one['kind'] != 'left':
            ownership.refuse('mailbox_not_longer')
        why = str(reason or '').strip()[:1000]
        if len(why) < 5:
            ownership.refuse('mailbox_reason')
        if any(boxes._name_waits(each, approved, people) for each in (one['person'], one['whose'])):
            ownership.refuse('mailbox_name_waits')
        one['until'], one['told'] = max(one['until'], int(time.time()) + days() * 86400), 0
        boxes._line(state, 'line_mailbox_extended', **boxes.doer(user), name=ownership.full_name(one['reader']), mailbox=one['mailbox'],
                    whose=one['whose_name'], hours=(one['until'] - int(time.time())) // 3600, reason=why)
        boxes._save(state)
        ownership.record('a personal mailbox stays open longer')
        return {'code': 'done', 'until': one['until']}
    return request_log.once('mailbox_extend', request_id, act, content={'id': id, 'reason': reason})


def remind(state, approved, people):
    """Every five minutes, from tidy: once for each opening, to those who may make it longer."""
    code = 'notice_mailbox_left_ends'
    if boxes.quiet():
        return
    for one in state['open'].values():
        if one['kind'] != 'left' or one.get('told') or one['until'] - time.time() > REMIND_SECONDS:
            continue
        values = {'name': ownership.full_name(one['reader']), 'whose': one['whose_name'], 'until': day(one['until'])}
        if code not in rules.TEXTS:
            if not frappe.cache.get_value('mailbox:ends:' + one['id']):
                frappe.cache.set_value('mailbox:ends:' + one['id'], 1, expires_in_sec=86400)
                guard.unsaid(code, {})
            continue
        whose = boxes._users(one['whose'], approved, people)
        may = [u for u in boxes.heads(approved, people)[0] if not any(boxes.same(u, each, approved, people) for each in [one['reader'], *whose])]
        of_a_head = any(boxes.same(u, each, approved, people) for u in boxes.access_holders() for each in whose)
        ownership.tell(may if may and not of_a_head else ownership.users(), code, **values)
        one['told'] = int(time.time())


def day(seconds):
    from erpnext_drive_integrations.custom_hr import mailbox_message
    return mailbox_message.shown(seconds)


# ---------- whom to write to instead ----------

def follow(state, uuid, successor, by, approved, people):
    """`successor`: a user, or nothing. Only somebody with an approved mailbox of their own is named."""
    if not successor:
        if state['follow'].pop(uuid, None):
            boxes._line(state, 'line_mailbox_nobody', **boxes.doer(by), whose=_name(uuid, approved, people))
        return
    if not address(successor, state, approved, people):
        ownership.refuse('mailbox_reader_own')
    if (state['follow'].get(uuid) or {}).get('user') != successor:
        state['follow'][uuid] = {'user': successor}
        boxes._line(state, 'line_mailbox_successor', **boxes.doer(by), name=ownership.full_name(successor), whose=_name(uuid, approved, people))


def address(user, state, approved, people):
    """Their own approved mailbox while they work here, else ''."""
    if not user or not frappe.db.get_value('User', user, 'enabled'):
        return ''
    uuid = boxes._person(user, approved, people)
    login = boxes._login(people[uuid]['mailbox']) if uuid else ''
    if not uuid or uuid in state['off'] or boxes._name_waits(uuid, approved, people) or not boxes._own(uuid, login, state, approved, people):
        return ''
    return login


@frappe.whitelist(methods=['POST'])
def mailbox_successor(mailbox, successor=None, request_id=None):
    """Whose address the senders of new mail are told, once the owner of `mailbox` has left; without `successor` nobody's. It opens nothing. Refusals:
    those of every signed decision, not_found, mailbox_not_one_person, mailbox_still_here, mailbox_reader_own, mailbox_not_for_yourself, ..."""
    def act():
        user, box, state = ownership.signed(), boxes._login(mailbox), boxes._read()
        approved, people = boxes._now()
        boxes._ready(state)
        named = frappe.db.get_value('User', {'name': str(successor)}, 'name') if successor else None
        whose = boxes._whose(box, state, approved, people)
        boxes.decides(user, whose['users'], approved, people, named)
        if box not in state['mail'] or successor and not named:
            ownership.refuse('not_found')
        if whose['kind'] != 'personal':
            ownership.refuse('mailbox_not_one_person')
        if not boxes._left(whose, state):
            ownership.refuse('mailbox_still_here')
        follow(state, whose['uuid'], named, user, approved, people)
        boxes._save(state)
        ownership.record('whom to write to instead of somebody who has left')
        return {'code': 'done'}
    return request_log.once('mailbox_successor', request_id, act, content={'mailbox': mailbox, 'successor': successor})


# ---------- the program on the mail server ----------

def _name(uuid, approved, people):
    person = people.get(uuid) or approved['people'].get(uuid) or {}
    return person.get('name') or person.get('username') or ''


def _back(uuid, state, approved, people):
    """Works here again: an account is switched on, or a staff record of theirs no longer says Left. Nothing else switches a mailbox on again: not a
    changed name, not a record that somebody links."""
    known = state['staff'].get(uuid) or []
    return any(frappe.db.get_value('User', user, 'enabled') for user in boxes._users(uuid, approved, people)) \
        or any(frappe.db.get_value('Employee', name, 'status') not in ('Left', None) for name in known)


def sent_off(state, approved, people):
    """[{mailbox, mailbox_id, name, successor}] of everybody who has left; None while the comparison is not `on`: then the mail server stays as it is."""
    if not state['adopted'] or guard.mode() != 'on':
        return None
    for uuid in list(state['off']):
        if _back(uuid, state, approved, people):
            one = state['off'].pop(uuid)
            state['follow'].pop(uuid, None)
            boxes._line(state, 'line_mailbox_back', whose=one['name'], mailbox=one['mailbox'])
    for uuid, person in approved['people'].items():
        box, users = boxes._login(person['mailbox']), boxes._users(uuid, approved, people)
        if not box or uuid in state['off'] or not users or any(frappe.db.get_value('User', user, 'enabled') or ownership.is_owner_account(user) for user in users):
            continue
        whose = boxes._whose(box, state, approved, people)
        if whose['kind'] == 'personal' and whose['uuid'] == uuid and boxes._left(whose, state):
            state['off'][uuid] = {'mailbox': box, 'name': whose['name']}
            boxes._line(state, 'line_mailbox_off', whose=whose['name'], mailbox=box)
    return [{'mailbox': one['mailbox'], 'mailbox_id': state['mail'][one['mailbox']]['id'], 'name': one['name'],
             'successor': address((state['follow'].get(uuid) or {}).get('user'), state, approved, people)}
            for uuid, one in sorted(state['off'].items()) if one['mailbox'] in state['mail']]
