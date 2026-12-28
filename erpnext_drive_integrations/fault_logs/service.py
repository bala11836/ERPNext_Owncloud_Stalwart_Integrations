"""Fault reports of our thin clients and Windows clients: who sent it, the store, and the numbered problem of each kind of fault
(P198; docs/guides/fault-logs.md).

Who may send: an approved PC, proven by the key the ERP already knows it by (`Windows Client`, `Thin Client Key`), or a thin client
with the ticket of a session that it opened. The key works before anybody signs in. Anybody else gets `not_known`, and nothing of it is kept.
No answer holds anything that was reported. Written with AI assistance (Claude).
"""
import datetime
import hashlib
import json

import frappe

from erpnext_drive_integrations.fault_logs import rules, words

RECORD = 'PC Fault Report'
APPLICATION = {'thin': 'THIN', 'windows': 'WINDOWS'}
PAGE = '/pc-faults?problem='
COUNT = 'fault-logs:'


def _now():
    from frappe.utils import now_datetime
    return now_datetime().replace(microsecond=0)


def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value(key))


# ---------- which PC ----------

def _utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _by_key(found, report, key, signature):
    from erpnext_drive_integrations.private_network import client_renewal, thinclient_approval, thinclient_keys
    origin = client_renewal.site_origin()
    if not origin:
        return None
    text = rules.signed_text(origin, report)
    if found.get('client') == 'thin':
        name = found.get('name')
        return name if isinstance(name, str) and rules.NAME.fullmatch(name) and thinclient_keys.signer(key, signature, text, name) else None
    machine = found.get('machine_key')
    if found.get('client') != 'windows' or not isinstance(machine, str) or not thinclient_approval.MACHINE_KEY.fullmatch(machine):
        return None
    row = frappe.db.get_value(client_renewal.RECORD, machine, ['node_name', 'renew_key', 'until'], as_dict=True)
    if not row or (row['until'] and str(row['until'])[:10] < f'{_utc():%Y-%m-%d}'):       # its approval ran out: a stranger until it is approved again
        return None
    return row['node_name'] if client_renewal.signed(row['renew_key'], signature, text) else None


def _by_ticket(found, ticket):
    """(name, person) of a ticket. The person asks for it and names the thin client, so it proves the person only. It counts when the session was opened
    with the thin client's own proof (P394), or when a thin client of that name is approved now."""
    import time

    from erpnext_drive_integrations.private_network import thinclient_keys
    from erpnext_drive_integrations.thinclient_sessions import api
    from erpnext_drive_integrations.thinclient_sessions import rules as sessions
    if found.get('client') != 'thin':
        return None, None
    try:
        claim = sessions.read_ticket(api._key(), ticket, int(time.time()), api.settings()['ticket_max_hours'])
    except sessions.Refused:
        return None, None
    name = claim['d']
    if name != found.get('name'):
        return None, None
    session = frappe.db.get_value('Thin Client Session', claim['s'], ['user', 'device', 'proof'], as_dict=True)
    proven = bool(session) and (session['user'], session['device']) == (claim['u'], name) and session['proof'] in (thinclient_keys.TPM, thinclient_keys.APPROVAL)
    if not proven and not frappe.db.exists(thinclient_keys.RECORD, {'node_name': name, 'valid_until': ['>', _utc()]}):
        return None, None
    return name, claim['u']


def sender(found, report, key=None, signature=None, ticket=None):
    """(the PC's name as we know it, never as it says; the person of a ticket, or None). `not_known` for everything else."""
    name, person = _by_ticket(found, ticket) if ticket is not None else (_by_key(found, report, key, signature), None)
    if not name:
        raise rules.Refused('not_known')
    return name, person


# ---------- how much ----------

def _over(what, span, seconds, most):
    key = frappe.cache.make_key(f'{COUNT}{what}:{_now():{span}}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, seconds)
    return count > most


def _who(client, name, person):
    """Whose allowance a report uses: the PC's. With a ticket the person's, whatever PCs they name, and that of the PC's tickets: never the PC's own, so
    nobody can use up what it says with its key. The person is counted, never kept."""
    if not person:
        return [f'{client}:{name}']
    return [f'ticket:{client}:{name}', f'person:{hashlib.sha256(person.lower().encode("utf-8")).hexdigest()[:32]}']


def _too_many(client, name, person, of):
    hour, day = rules.ALLOWED[of][:2]
    return any([_over(f'{of}:{who}', '%Y%m%d%H', 3700, hour) or _over(f'{of}:{who}', '%Y%m%d', 90000, day) for who in _who(client, name, person)])


def _new(client, name, person, of):
    """The counts of new problems today that one more would use, each with its most. The tickets together have one of their own too."""
    one, together = rules.ALLOWED[of][2:]
    return [(f'new:{of}:{who}', one) for who in _who(client, name, person)] + [(f'new:{of}:{"tickets:" if person else ""}{client}', together)]


def _full(client, name, person, of):
    """Looks only: is one of them used up? So what is refused here costs the PC nothing."""
    return any(int(frappe.cache.get(frappe.cache.make_key(f'{COUNT}{what}:{_now():%Y%m%d}')) or 0) >= most for what, most in _new(client, name, person, of))


def _may_open(client, name, person, of):
    """Behind the problems' lock, so nobody counts in between."""
    if _full(client, name, person, of):
        return False
    return not any([_over(what, '%Y%m%d', 90000, most) for what, most in _new(client, name, person, of)])


def _capped(client, name):
    """A limit was reached, so something is not seen: the administrators get one problem for it, written once an hour at most."""
    from erpnext_drive_integrations.admin_alerts import problems
    if not _over(f'capped:{client}', '%Y%m%d%H', 3700, 1):
        problems.raise_fault(APPLICATION[client], 'reports', 'too_many', lambda number: words.capped(client, name, _now()), '')
        frappe.db.commit()       # the PC is refused, but this stays
    raise rules.Refused('too_many')


# ---------- keeping one ----------

def receive(report, key=None, signature=None, ticket=None):
    found = rules.read(report)
    name, person = sender(found, report, key, signature, ticket)
    if isinstance(found.get('id'), str) and rules.ID.fullmatch(found['id']) and frappe.db.exists(RECORD, found['id']):
        return {'ok': True}                          # it came before: the PC did not hear our answer
    kept = rules.check(found)
    client, of = kept['client'], rules.kind_class(kept['kind'], kept['part'])
    from erpnext_drive_integrations.admin_alerts import problems
    code = f"{kept['part']}:{kept['version']}"
    if _full(client, name, person, of) and not problems.fault_is_open(APPLICATION[client], kept['kind'], code):
        _capped(client, name)       # before it is counted: a refused new problem leaves the PC its reports of the open ones
    if _too_many(client, name, person, of):
        _capped(client, name)
    frappe.db.commit()      # nothing is written yet: what follows is read anew, under the problems' lock
    now = _now()
    row = {'doctype': RECORD, 'report_id': kept['report_id'], 'client': client, 'pc': name, 'version': kept['version'],
           'fault_kind': kept['kind'], 'part': kept['part'], 'mode': kept['mode'], 'again': kept['again'], 'up_s': kept['up_s'],
           'memory': json.dumps(kept['memory']) if kept['memory'] else None, 'log': json.dumps(kept['log'], separators=(',', ':')),
           # With a ticket the lines would be a person's word, not the PC's.
           'tech': json.dumps([] if person else kept['tech'], separators=(',', ':')),
           'fault_at': now - datetime.timedelta(seconds=kept['ago']), 'received_at': now}

    def tell(number):
        frappe.get_doc({**row, 'problem': number}).insert(ignore_permissions=True)
        return told(number, row, now)
    number = problems.raise_fault(APPLICATION[client], kept['kind'], code, tell, PAGE,
                                  lambda: _may_open(client, name, person, of))
    if number == '':
        _capped(client, name)
    if not number:
        raise rules.Refused('not_available')
    return {'ok': True}


def told(number, one, now):
    """The title, the text and the weight of a problem. It runs behind the problems' lock, so the database counts, and only the last logs are read."""
    pcs, first, last = frappe.db.sql(f'SELECT COUNT(DISTINCT `pc`), MIN(`fault_at`), MAX(`fault_at`) FROM `tab{RECORD}` WHERE `problem` = %s', (number,))[0]
    logs = frappe.get_all(RECORD, filters={'problem': number, 'mode': ['!=', 'personal']}, pluck='log', order_by='fault_at desc',
                          limit_page_length=rules.LOGS_READ)
    return {'title': words.title(one['fault_kind'], one['part'], one['client'], pcs),
            'detail': words.detail(frappe.utils.get_datetime(first), frappe.utils.get_datetime(last), one['version'],
                                   rules.just_before([json.loads(log) for log in logs if log])),
            'severity': 'critical' if serious(one, now) else 'warning'}


def serious(one, now):
    """Enough PCs met this kind in a short time, or this PC's screen froze often in a day, whatever their version: worth a mail at once."""
    kind = one['fault_kind']
    if kind not in rules.SERIOUS:
        return False
    since = now - datetime.timedelta(hours=rules.SERIOUS[kind])
    pcs = frappe.db.sql(f'SELECT COUNT(DISTINCT `pc`) FROM `tab{RECORD}` WHERE `fault_kind` = %s AND `client` = %s AND `fault_at` >= %s',
                        (kind, one['client'], since))[0][0]
    if pcs >= setting('fault_serious_pcs'):
        return True
    if kind != rules.SERIOUS_ONE_PC:
        return False
    since = now - datetime.timedelta(hours=rules.ONE_PC_HOURS)
    times = frappe.db.sql(f'SELECT SUM(1 + `again`) FROM `tab{RECORD}` WHERE `fault_kind` = %s AND `client` = %s AND `pc` = %s AND `fault_at` >= %s',
                          (kind, one['client'], one['pc'], since))[0][0]
    return int(times or 0) >= setting('fault_serious_times')


# ---------- the administrators' page ----------

def shown(number):
    """The kept reports of one problem, the newest first."""
    out = []
    for r in frappe.get_all(RECORD, filters={'problem': number, 'log': ['is', 'set']}, fields=['pc', 'mode', 'again', 'memory', 'log', 'tech', 'fault_at'],
                            order_by='fault_at desc', limit_page_length=200):
        at, memory = frappe.utils.get_datetime(r['fault_at']), json.loads(r['memory'] or '{}')
        facts = [words.MODES[r['mode']]] + ([words.AGAIN.format(count=r['again'])] if r['again'] else [])
        if 'free_mb' in memory and 'total_mb' in memory:
            facts.append(words.MEMORY.format(free=memory['free_mb'], total=memory['total_mb']))
        lines = [(e['s'], words.event(e)) for e in json.loads(r['log'] or '[]')] + [(e['s'], f"{words.BY_PC}: {e['t']}") for e in json.loads(r['tech'] or '[]')]
        out.append({'pc': r['pc'], 'at': f'{at:%Y-%m-%d %H:%M:%S}', 'facts': ' · '.join(facts),
                    'only': words.ONLY if r['mode'] == 'personal' else '',
                    'log': [(f'{at - datetime.timedelta(seconds=s):%H:%M:%S}', text) for s, text in sorted(lines, key=lambda e: -e[0])]})
    return out


def clean_up():
    """Daily, also while the feature is switched off (it is in the app's own hooks): the logs go after the setting's days. The report's number, kind, PC
    and time stay longer, so the same report sent once more is not a new fault."""
    if not frappe.db.exists('DocType', RECORD):
        return
    now = _now()
    frappe.db.set_value(RECORD, {'received_at': ['<', now - datetime.timedelta(days=setting('fault_keep_days'))], 'log': ['is', 'set']},
                        {'log': None, 'tech': None, 'memory': None}, update_modified=False)
    frappe.db.delete(RECORD, {'received_at': ['<', now - datetime.timedelta(days=rules.IDS_KEPT)]})
