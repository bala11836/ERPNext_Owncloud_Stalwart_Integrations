"""Help inside the Desk: the calls of the person who asks and of the one who helps (P198, P347; owner, 26 December 2026;
integrations/desktop-client/CONTRACT.md, section 17, and docs/guides/support-help.md).

All need the signed-in session of the Desk. A refusal is `{"ok": false, "code": ...}`: `bad_request`, `not_signed_in`, `already`,
`device_unknown`, `nobody`, `too_many`, `not_allowed`, `taken_by_other`, `not_available` (the relay is not set up here); `viewer` also `waiting` and the reasons
of a request that is over.
`take` also names a `problem` when the refusal is a fault of ours. `list` names a request by a word that is good for `take` only; `take`
answers the view's id, for every other call. The texts a person sees are the Desk's. Written with AI assistance (Claude).
"""
import hashlib
import secrets
import time

import frappe

from erpnext_drive_integrations.support_help import devices, pages, people, requests

ASKS_PER_HOUR = 10
SHOWN_SECONDS = 60            # so long the other helpers read that somebody was faster
SHOWN_MINUTES = 10            # so long after the list named a request to a helper a refusal is a fault
ENDED_MINUTES = 10            # so long an ended request stays in `mine` and in its helper's list
TAKES, TAKES_SECONDS = 5, 600   # of one helper for one request
REPORTED_SECONDS = 12 * 3600  # as long as a request can wait: one report of one helper for it
FACT_SECONDS = 10             # so long the list, and only the list, keeps what the records say of a person
TICKETS = 'support-help:ticket:'
TICKET_SECONDS = 30


def _no(code):
    return {'ok': False, 'code': code}


def _user():
    user = frappe.session.user
    return people.account(user) if user and user != 'Guest' else None


def _is(row, field, user):
    return bool(row) and people.same(row[field], user)


@frappe.whitelist(methods=['POST'])
@requests.quiet
def ask(kind=None):
    """The person asks for help: `work` or `computer`. The request belongs to the device whose proof the ERP holds."""
    from erpnext_drive_integrations.portal import sso
    if kind not in (people.WORK, people.COMPUTER):
        return _no('bad_request')
    user, session = _user(), sso.computer_session()
    if not user or not session:
        return _no('not_signed_in')
    frappe.db.get_value('User', user, 'name', for_update=True)       # one ask of a person at a time
    for name in requests.current({'person': user, 'state': ['in', [*requests.OPEN]]}):
        if requests.locked(name)['state'] in requests.OPEN:
            return _no('already')
    hour = requests.now() - requests.datetime.timedelta(hours=1)
    if len(requests.current({'person': user, 'asked_at': ['>', hour]})) >= ASKS_PER_HOUR:
        return _no('too_many')
    record = sso.current_record()
    device = devices.of(session, user, record['way'] if 'way' in record.keys() else None)
    if not device:
        return _no('device_unknown')
    if next(people.helpers(user, kind), None) is None:
        return _no('nobody')
    return {'ok': True, 'id': requests.create(kind, user, session, device)}


def _own(id_, field):
    user = _user()
    row = requests.locked(id_) if user else None
    return (row, user) if _is(row, field, user) else (None, user)


@frappe.whitelist(methods=['POST'])
@requests.quiet
def cancel(id=None):  # noqa: A002 - the contract's name
    row, _ = _own(id, 'person')
    if not row:
        return _no('not_allowed')
    if row['state'] in requests.OPEN:
        requests.write(row, requests.ended('ended_person' if row['state'] == requests.ALLOWED else 'cancelled'))
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
@requests.quiet
def keep_waiting(id=None):  # noqa: A002
    row, _ = _own(id, 'person')
    if not row or row['state'] != requests.WAITING:
        return _no('not_allowed')
    requests.write(row, {'waiting_since': requests.now()})
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
@requests.quiet
def end(id=None):  # noqa: A002
    """Ends the help, by either of the two."""
    row, user = _own(id, 'person')
    reason = 'ended_person'
    if not row:
        (row, user), reason = _own(id, 'helper'), 'ended_helper'
    if not row:
        return _no('not_allowed')
    if row['state'] in requests.OPEN:
        requests.write(row, requests.ended(reason))
    return {'ok': True}


@frappe.whitelist(methods=['GET'])
@requests.quiet
def mine():
    """The person's request, also for a while after its end. `attempt` rises each time a helper asks the person: the Desk hands
    the id to the device once for each. `remind`: nobody answered for `support_help_wait_minutes`. `asked_at`: seconds since 1970."""
    user = _user()
    row = next(iter(requests.rows({'person': user}, limit=1)), None) if user else None
    row = requests.now_of(row)
    if not row or (row['state'] == requests.ENDED and requests.older(row, 'ended_at', minutes=ENDED_MINUTES)):
        return {'request': None}
    return {'request': {
        'id': row['name'], 'kind': row['kind'], 'state': row['state'], 'helper': people.full_name(row['helper']),
        'asked_at': int(requests.moment(row, 'asked_at') or time.time()), 'reason': row['reason'] or '', 'attempt': int(row['attempt'] or 0),
        'remind': row['state'] == requests.WAITING and requests.older(row, 'waiting_since',
                                                                      minutes=requests.setting('support_help_wait_minutes')),
        'remind_minutes': requests.setting('support_help_wait_minutes')}}


@frappe.whitelist(methods=['GET'])
@requests.quiet
def list():  # noqa: A001 - the contract's name
    """The requests this person may take, those another took a moment ago (`taken_by_other`), and their own (`mine`), these with
    `view`, the view's id, and `reason`: `no_answer` while taken means that the person did not answer the question. Nothing for a
    session that is not a computer's: it could not take any."""
    from erpnext_drive_integrations.portal import sso
    user, out = _user(), []
    if not user or not sso.computer_session():
        return {'requests': out}
    found = {row['name']: row for row in requests.rows({'state': ['in', [requests.WAITING, requests.TAKEN, requests.ALLOWED]]})}
    recent = requests.now() - requests.datetime.timedelta(minutes=ENDED_MINUTES)
    found.update({row['name']: row for row in requests.rows({'helper': user, 'state': requests.ENDED, 'ended_at': ['>', recent]})})
    for row in sorted(found.values(), key=lambda each: str(each['asked_at'])):
        if not _is(row, 'helper', user) and row['state'] != requests.WAITING and requests.older(row, 'taken_at', seconds=SHOWN_SECONDS) \
                and (row['state'] == requests.ALLOWED or not requests.older(row, 'taken_at', minutes=requests.AGAIN_MINUTES)):
            continue         # long somebody else's. Should it go back to the others, the device's next question or the job writes that
        row, before = requests.now_of(row, _kept), row
        own = _is(row, 'helper', user) or (_is(before, 'helper', user) and row['state'] == requests.ENDED)
        state = row['state']
        if not own:
            if state == requests.ENDED or not people.may_help(
                    user, row['person'], row['kind'], requests.late(row, _kept), _kept):
                continue
            if state != requests.WAITING:
                if requests.older(row, 'taken_at', seconds=SHOWN_SECONDS):
                    continue
                state = 'taken_by_other'
            else:
                frappe.cache.set_value(_shown_key(row['name'], user), 1, expires_in_sec=SHOWN_MINUTES * 60)
        out.append({'id': row['offer'], **({'view': row['name']} if own else {}), 'name': _kept('full_name', row['person']), 'kind': row['kind'], 'state': state, 'mine': own,
                    'reason': (row['reason'] or '') if own else ''})
    return {'requests': out}


def _kept(name, who):
    """`requests.live`, its answer kept for some seconds: hundreds of Desks ask the same of the same few people."""
    key = f'support-help:fact:{name}:{who}'
    kept = frappe.cache.get_value(key)
    if not kept:
        kept = (requests.live(name, who),)
        frappe.cache.set_value(key, kept, expires_in_sec=FACT_SECONDS)
    return kept[0]


def _too_often(row, user):
    key = frappe.cache.make_key(f"support-help:takes:{row['name']}:{user}")
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, TAKES_SECONDS)
    return count > TAKES


@frappe.whitelist(methods=['POST'])
@requests.quiet
def take(id=None):  # noqa: A002
    """The first helper gets it. id: the list's. The same helper may ask again after no answer or a lost connection; the person is
    asked anew."""
    from erpnext_drive_integrations.portal import sso
    user, session = _user(), sso.computer_session()
    row = requests.offered(id) if user else None
    if row and _too_often(row, user):
        return _no('too_many')
    if not row or not people.may_help(user, row['person'], row['kind'], requests.late(row)):   # a record changed meanwhile: no fault
        return _no('not_allowed')
    if not session:          # one that can end: else no view could end with it
        return _refused(row, user, 'no_session')
    own, state = _is(row, 'helper', user), row['state']
    if state in (requests.TAKEN, requests.ALLOWED) and not own:
        return _no('taken_by_other')
    again = own and (state == requests.TAKEN and row['reason'] == 'no_answer' or (
        state == requests.ENDED and row['reason'] == 'lost' and not requests.older(row, 'ended_at', minutes=requests.AGAIN_MINUTES)
        and not requests.current({'person': row['person'], 'state': ['in', [*requests.OPEN]]})
        and _still_there(row)))
    if state != requests.WAITING and not again:
        return _no('not_allowed')
    if int(row['attempt'] or 0) >= requests.ATTEMPTS:
        return _refused(row, user, 'attempts')
    requests.take(row, user, session)
    return {'ok': True, 'id': row['name']}


def _shown_key(id_, user):
    return f'support-help:shown:{id_}:{user}'


def _refused(row, user, why):
    """Refused although the request still waits, and this helper was shown it and may help: a fault, reported as a numbered problem (owner,
    27 December 2026), once for each helper and request. The number is in the answer only when it was written; somebody who was never
    shown the request learns nothing."""
    answer = _no('not_allowed')
    if row and row['state'] == requests.WAITING and frappe.cache.get_value(_shown_key(row['name'], user)):
        place = f"support-help:reported:{row['name']}:{user}"
        try:
            from erpnext_drive_integrations.admin_alerts import problems
            number = frappe.cache.get_value(place)
            if not number:
                number = problems.raise_problem('HELP', 'take', why, user,
                                                f"{problems.full_name(user)} could not help {problems.full_name(row['person'])}.", about=row['person'])
                frappe.cache.set_value(place, number, expires_in_sec=REPORTED_SECONDS)
        except Exception as error:  # noqa: BLE001 - the refusal stands as it was before
            frappe.log_error(title='Help: a refusal could not be reported', message=type(error).__name__)
            number = None
        if number:
            answer['problem'] = number
    return answer


def _still_there(row):
    from erpnext_drive_integrations.portal import sso
    return sso.computer_session_live(row['session'], row['person'])


@frappe.whitelist(methods=['POST'])
@requests.quiet
def drop(id=None):  # noqa: A002
    """The helper lets go before anything was shown: the request goes back to everyone who may help."""
    row, _ = _own(id, 'helper')
    if not row:
        return _no('not_allowed')
    if row['state'] == requests.TAKEN:
        requests.write(row, requests.back('ended_helper'))
    elif row['state'] == requests.ALLOWED:
        requests.write(row, requests.ended('ended_helper'))
    return {'ok': True}


def ticket_key(ticket):
    return TICKETS + hashlib.sha256(ticket.encode('ascii')).hexdigest()


@frappe.whitelist(methods=['POST'])
@requests.quiet
def viewer(id=None):  # noqa: A002
    """After Allow: the relay's address and a ticket, good once and for 30 seconds. Before that `waiting`; when the
    question or the view is over, its reason as the code."""
    from erpnext_drive_integrations.private_network import client_renewal
    from erpnext_drive_integrations.support_help import relay_api
    row, user = _own(id, 'helper')
    if not row:
        return _no('not_allowed')
    if row['state'] == requests.TAKEN:
        return _no(row['reason'] or 'waiting')
    if row['state'] == requests.ENDED:
        return _no(row['reason'] or 'not_allowed')
    if row['redeemed']:
        return _no('not_allowed')
    origin = client_renewal.site_origin()
    if not origin or not relay_api.key() or not relay_api.node():
        return _no('not_available')
    ticket = secrets.token_hex(32)
    url = relay_api.address(origin, row['name'], row['attempt'], ticket)
    if not url:
        return _no('not_available')
    frappe.cache.set_value(ticket_key(ticket), {'view': row['name'], 'helper': user, 'attempt': int(row['attempt']), 'at': time.time()},
                           expires_in_sec=TICKET_SECONDS)
    return {'ok': True, 'url': url, 'ticket': ticket}


@frappe.whitelist(methods=['POST'])
def may_show(id=None, app=None, route=None):  # noqa: A002
    """Whether the helper may see the page the person's Desk is about to draw, by the helper's own rights. Anything unsure is
    a no, and no reason is given. Neither the page nor the answer is kept."""
    user = _user()
    try:
        row = requests.rows({'name': id}, limit=1) if user and requests.readable(id) else []
        row = requests.now_of(row[0]) if row else None
        show = _is(row, 'person', user) and row['state'] in (requests.TAKEN, requests.ALLOWED) and pages.may_show(
            row['helper'], user, app, route) is True
    except Exception as error:  # noqa: BLE001 - what cannot be told is covered; the page is not named in the log
        frappe.log_error(title='Help: whether a page may be shown could not be told', message=type(error).__name__)
        show = False
    return {'ok': True, 'show': show}
