"""The person whose mailbox was opened in an emergency is told (owner, 27 December 2026: "build the message after the 24 hours").

* **One message,** in the Desk and to their own mailbox, when the mailbox opens, and once more only if it ended earlier than was said. An
  administrator may set `mailbox_opened_message` to `over` instead: then when the opening is over. There is no value for "never". What the
  setting was at the start counts for that opening; a change of it is a line in Monday's report.
* **Not** for a shared mailbox and not to somebody who has left (that is a line in the report).
* **Only the owner holds it back,** for an investigation: the HR Head asks, the owner signs. While nobody answered it waits no longer than the
  end of the opening. After `mailbox_hold_days` the owner is asked again, every day, and it is a line in the report; without an answer the
  person is told `no_answer_days` after that first question.
* **Sent means sent:** the notice and the mail are looked for again, and made again when they are missing or the mail failed.

It stands in the sealed state of mailbox_access.py, under `tell`. Guide: docs/guides/content-privacy.md. Written with AI assistance (Claude).
"""
import datetime
import html
import time

import frappe

from erpnext_drive_integrations.custom_hr import content_guard as guard, owner_rules as rules, ownership, request_log

WHEN = 'mailbox_opened_message'      # app_settings.py: at_once, over; an administrator's
HOLD_DAYS = 'mailbox_hold_days'      # app_settings.py: 14, 1 to 90; the owner's
AGAIN_SECONDS = 3600                 # a mail that failed is tried again so often
DAY = 86400
GONE_WAIT = 3600                     # so long at most it waits for the mail server to say that nobody reads any more
KEEP_LEFT = 400 * DAY                # somebody who has left and comes back is still told, so long


def no_answer_days():
    """Asked every day whether to hold back longer; after so many days without an answer the person is told. The one number stands in
    personal_told.py, for personal records and mailboxes; the 7 here counts only on a branch that does not have it yet."""
    from erpnext_drive_integrations.custom_hr import personal_told
    return getattr(personal_told, 'NO_ANSWER_DAYS', 7)


def _setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


def shown(seconds):
    at = datetime.datetime.fromtimestamp(seconds, ownership.zone())
    return f'{at.day} {at:%B}, {at:%H:%M}'


def _line(state, code, one, **values):
    from erpnext_drive_integrations.custom_hr import mailbox_access
    mailbox_access._line(state, code, **dict({'whose': one['whose_name'], 'name': one['name']}, **values))


def setting_seen(state, **by):
    """A changed setting is a line for Monday, also one that was changed around the page."""
    now = _setting(WHEN)
    if now != state['when']:
        from erpnext_drive_integrations.custom_hr import mailbox_access
        mailbox_access._line(state, 'line_mailbox_when', **(by or {'by': 'Somebody'}), value='at once' if now == 'at_once' else 'when it is over')
        state['when'] = now


def setting_changed(user):
    """The settings page saved another value. The save never waits for this: every five minutes it is looked at again."""
    from erpnext_drive_integrations.custom_hr import mailbox_access
    state = mailbox_access.read()
    if state is not ownership.UNREADABLE:
        setting_seen(state, by=ownership.full_name(user), role='owner' if ownership.is_owner_account(user) else 'administrator')
        try:
            mailbox_access._keep(state)
        except guard.Changed:
            pass


# ---------- an opening begins and ends ----------

def begins(state, one):
    state['tell'][one['id']] = {
        'id': one['id'], 'whose': one['whose'], 'whose_name': one['whose_name'], 'mailbox': one['mailbox'], 'mailbox_id': one['mailbox_id'],
        'login_id': one['login_id'], 'name': ownership.full_name(one['reader']), 'reason': one['reason'], 'start': one['at'], 'until': one['until'], 'end': 0,
        'when': _setting(WHEN), 'told_start': False, 'sent': {}, 'next': 0, 'late': False, 'left': False, 'hold': '', 'hold_by': '', 'hold_reason': '',
        'hold_until': 0, 'asked_at': 0}


def ends(state, mark):
    if mark in state['tell']:
        one = state['tell'][mark]
        one['end'] = min(int(time.time()), one['until'])


# ---------- the hold-back ----------

def ask(state, mark, by, reason):
    """The HR Head asks; the owner is told at once. Without an agreed text the owner would not learn of it, so nothing can be held then."""
    reason = str(reason or '').strip()[:1000]
    from erpnext_drive_integrations.custom_hr import mailbox_access as boxes
    one = state['tell'].get(mark)
    if one is None or one['hold'] == 'held':
        ownership.refuse('not_found')
    if len(reason) < 5:
        ownership.refuse('mailbox_reason')
    if not {'notice_mailbox_hold_asked', 'notice_mailbox_hold_again'} <= set(rules.TEXTS):
        ownership.refuse('mailbox_not_ready')
    one.update(hold='asked', hold_by=ownership.full_name(by), hold_reason=reason)
    _line(state, 'line_mailbox_asked', one, **boxes.doer(by), reason=reason)
    one['asked_told'] = bool(guard._say('notice_mailbox_hold_asked', by=one['hold_by'], whose=one['whose_name']))


@frappe.whitelist(methods=['POST'])
def mailbox_message_hold(id, reason, request_id=None):   # noqa: A002 - the field's name in the list
    """The HR Head asks the owner to hold the message back. Refusals: those of every signed decision, not_found, mailbox_reason, mailbox_not_ready,
    mailbox_not_for_yourself, mailbox_owner_decides, mailbox_hr_head_only, mailbox_two_roles."""
    from erpnext_drive_integrations.custom_hr import mailbox_access as boxes

    def act():
        user = ownership.signed()
        state = boxes._read()
        approved, people = boxes._now()
        one = state['tell'].get(str(id))
        boxes.decides(user, boxes._users(one['whose'], approved, people) if one else (), approved, people, state)
        ask(state, str(id), user, reason)
        boxes._save(state)
        return {'code': 'done'}
    return request_log.once('mailbox_message_hold', request_id, act, content={'id': id, 'reason': reason})


@frappe.whitelist(methods=['POST'])
def mailbox_message_decide(id, hold, request_id=None):   # noqa: A002
    """The owner alone. `hold` 1: held back for `mailbox_hold_days`, then the owner is asked again; 0: the person is told. Answers `until`.
    Refusals: those of every signed decision, owner_only, not_found, mailbox_not_ready."""
    from erpnext_drive_integrations.custom_hr import mailbox_access as boxes
    yes = str(hold).lower() in ('1', 'true')

    def act():
        user = ownership.signed_owner()
        state = boxes._read()
        one = state['tell'].get(str(id))
        if one is None:
            ownership.refuse('not_found')
        if yes and 'notice_mailbox_hold_again' not in rules.TEXTS:
            ownership.refuse('mailbox_not_ready')
        until = int(time.time()) + _setting(HOLD_DAYS) * DAY if yes else 0
        one.update(hold='held' if yes else '', hold_until=until, asked_at=0, again=0)
        _line(state, 'line_mailbox_held' if yes else 'line_mailbox_released', one, **boxes.doer(user),
              **({'value': shown(until), 'reason': one['hold_reason']} if yes else {}))
        boxes._save(state)
        return {'code': 'done', 'until': until or None}
    return request_log.once('mailbox_message_decide', request_id, act, content={'id': id, 'hold': yes})


def waiting(state, sees):
    """For the list: what is not told yet, only of people `sees` says yes to."""
    return [{'id': one['id'], 'whose': one['whose_name'], 'name': one['name'], 'start': one['start'], 'end': one['end'] or None, 'hold': one['hold'] or None,
             'hold_by': one['hold_by'] or None, 'hold_reason': one['hold_reason'] or None, 'hold_until': one['hold_until'] or None}
            for one in sorted(state['tell'].values(), key=lambda one: one['start']) if sees(one['whose'])]


# ---------- every five minutes ----------

def tidy(state, approved, people):
    """Tells who can be told now. The caller keeps the state."""
    for mark, one in list(state['tell'].items()):
        guard.apart(None, _look, state, mark, one, approved, people)      # one that is broken stops no other


def _look(state, mark, one, approved, people):
    from erpnext_drive_integrations.custom_hr import mailbox_access as boxes
    now = int(time.time())
    if one['hold'] == 'asked' and not one.get('asked_told', True):      # nobody got the question: again
        one['asked_told'] = bool(guard._say('notice_mailbox_hold_asked', by=one['hold_by'], whose=one['whose_name']))
    if one['hold'] == 'held' and one.get('again') and now - one['again'] >= no_answer_days() * DAY:
        one.update(hold='', hold_until=0, asked_at=0, again=0)      # nobody is left untold for ever
        guard.unsaid('line_mailbox_no_answer', {})
    if one['hold'] == 'held':
        if now >= one['hold_until'] and now - one['asked_at'] >= DAY:
            if not one.get('again'):
                one['again'] = now
                _line(state, 'line_mailbox_again', one)
            if guard._say('notice_mailbox_hold_again', whose=one['whose_name']):
                one['asked_at'] = now
        return
    if not one['end']:
        if one['when'] == 'at_once' and not one['told_start'] and one['hold'] != 'asked':
            one['told_start'] = _tell(state, one, approved, people, 'notice_mailbox_open_now', name=one['name'], end=shown(one['until']), reason=one['reason'])
        return
    if one['told_start'] and one['end'] >= one['until'] - 60:
        del state['tell'][mark]
        return
    if boxes._left({'uuid': one['whose'], 'users': boxes._users(one['whose'], approved, people)}, state):
        if not one['left']:
            one['left'] = True
            _line(state, 'line_mailbox_gone', one)
        elif now - one['end'] > KEEP_LEFT:
            del state['tell'][mark]
        return
    # Nobody hears it while the mailbox is still read: until the mail server has taken it away, or while a second emergency runs.
    if now - one['end'] < GONE_WAIT and any((t['login_id'], t['mailbox_id']) == (one['login_id'], one['mailbox_id']) for t in state['taken']):
        return
    if one['when'] == 'over' and now - one['end'] < _setting(HOLD_DAYS) * DAY and any(
            o['kind'] == 'emergency' and o['whose'] == one['whose'] for o in state['open'].values()):
        return
    if _tell(state, one, approved, people, 'notice_mailbox_opened', name=one['name'], start=shown(one['start']), end=shown(one['end']), reason=one['reason']):
        del state['tell'][mark]


def _tell(state, one, approved, people, code, **values):
    """True when both the notice and the mail are out. What was made is looked for at the next comparison: a database that went back lost it."""
    now, sent = int(time.time()), one['sent']
    if sent.get('code') != code:
        sent = one['sent'] = {'code': code, 'desk': [], 'mail': '', 'since': now}
        one['next'] = 0
    notice = bool(sent['desk']) and all(frappe.db.exists('Notification Log', name) for name in sent['desk'])
    status = frappe.db.get_value('Email Queue', sent['mail'], 'status') if sent['mail'] else None
    if status == 'Sent' and (notice or sent['desk'] == []):
        return True
    if not one['late'] and now - sent['since'] > DAY:
        one['late'] = True
        _line(state, 'line_mailbox_untold', one)
    if now < one['next']:
        return False
    from erpnext_drive_integrations.custom_hr import mailbox_access as boxes
    text = rules.text(code, **values)
    try:
        if not notice:
            users = [u for u in sorted(boxes._users(one['whose'], approved, people)) if frappe.db.get_value('User', u, 'enabled')]
            sent['desk'] = [frappe.get_doc({'doctype': 'Notification Log', 'subject': rules.bell(text), 'email_content': html.escape(text), 'for_user': user,
                                            'type': 'Alert'}).insert(ignore_permissions=True).name for user in users]
        if status in (None, 'Error'):
            # Without the reason in the subject line; to the mailbox itself, whatever address the account here has now.
            queued = frappe.sendmail(recipients=[one['mailbox']], subject=rules.bell(text.split(' Reason:')[0]), message=html.escape(text), delayed=True)
            sent['mail'] = getattr(queued, 'name', None) or ''
    except Exception as error:  # noqa: BLE001 - tried again; it never stops the others
        if isinstance(error, ownership._busy()):
            raise
        frappe.log_error(title='A message about an opened mailbox was not sent')
    one['next'] = now + AGAIN_SECONDS
    return False
