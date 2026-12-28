"""Fault reports of our thin clients and Windows clients: who sent it, the store, and the numbered problem of each kind of fault
(P198; docs/guides/fault-logs.md).

Who may send: an approved PC, proven by the key the ERP already knows it by (`Windows Client`, `Thin Client Key`), or a thin client
with its session's ticket. That works before anybody signs in. Anybody else gets `not_known`, and nothing of it is kept.
No answer holds anything that was reported. Written with AI assistance (Claude).
"""
import datetime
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
    row = frappe.db.get_value(client_renewal.RECORD, machine, ['node_name', 'renew_key'], as_dict=True)
    return row['node_name'] if row and client_renewal.signed(row['renew_key'], signature, text) else None


def _by_ticket(found, ticket):
    import time

    from erpnext_drive_integrations.thinclient_sessions import api
    from erpnext_drive_integrations.thinclient_sessions import rules as sessions
    if found.get('client') != 'thin':
        return None
    try:
        claim = sessions.read_ticket(api._key(), ticket, int(time.time()), api.settings()['ticket_max_hours'])
    except sessions.Refused:
        return None
    return claim['d'] if claim['d'] == found.get('name') else None


def sender(found, report, key=None, signature=None, ticket=None):
    """The PC's name as we know it, never as it says; `not_known` for everything else."""
    name = _by_ticket(found, ticket) if ticket is not None else _by_key(found, report, key, signature)
    if not name:
        raise rules.Refused('not_known')
    return name


def _over(what, span, seconds, most):
    key = frappe.cache.make_key(f'{COUNT}{what}:{_now():{span}}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, seconds)
    return count > most


def _too_many(client, name):
    return _over(f'{client}:{name}', '%Y%m%d%H', 3700, rules.PER_HOUR) or _over(f'{client}:{name}', '%Y%m%d', 90000, rules.PER_DAY)


def _may_open(client, name):
    return not (_over(f'new:{client}:{name}', '%Y%m%d', 90000, rules.NEW_OF_PC) or _over(f'new:{client}', '%Y%m%d', 90000, rules.NEW_OF_ALL))


# ---------- keeping one ----------

def receive(report, key=None, signature=None, ticket=None):
    found = rules.read(report)
    name = sender(found, report, key, signature, ticket)
    if isinstance(found.get('id'), str) and rules.ID.fullmatch(found['id']) and frappe.db.exists(RECORD, found['id']):
        return {'ok': True}                          # it came before: the PC did not hear our answer
    if _too_many(found['client'], name):
        raise rules.Refused('too_many')
    kept = rules.check(found)
    from erpnext_drive_integrations.admin_alerts import problems
    frappe.db.commit()      # nothing is written yet: what follows is read anew, under the problems' lock
    now = _now()
    row = {'doctype': RECORD, 'report_id': kept['report_id'], 'client': kept['client'], 'pc': name, 'version': kept['version'],
           'fault_kind': kept['kind'], 'part': kept['part'], 'mode': kept['mode'], 'again': kept['again'], 'up_s': kept['up_s'],
           'memory': json.dumps(kept['memory']) if kept['memory'] else None, 'log': json.dumps(kept['log'], separators=(',', ':')),
           'tech': json.dumps(kept['tech'], separators=(',', ':')), 'fault_at': now - datetime.timedelta(seconds=kept['ago']), 'received_at': now}

    def tell(number):
        frappe.get_doc({**row, 'problem': number}).insert(ignore_permissions=True)
        return told(number, now)
    number = problems.raise_fault(APPLICATION[kept['client']], kept['kind'], f"{kept['part']}:{kept['version']}", tell, PAGE,
                                  lambda: _may_open(kept['client'], name))
    if not number:
        raise rules.Refused('not_available' if number is None else 'too_many')
    return {'ok': True}


def told(number, now):
    """The title, the text and the weight of a problem, from the reports that are kept of it."""
    rows = frappe.get_all(RECORD, filters={'problem': number}, fields=['client', 'pc', 'version', 'fault_kind', 'part', 'mode', 'log', 'fault_at'],
                          order_by='fault_at asc', limit_page_length=0)
    one, times = rows[0], [frappe.utils.get_datetime(r['fault_at']) for r in rows]
    logs = [json.loads(r['log'] or '[]') for r in rows if r['mode'] != 'personal']
    return {'title': words.title(one['fault_kind'], one['part'], one['client'], len({r['pc'] for r in rows})),
            'detail': words.detail(times[0], times[-1], one['version'], rules.just_before(logs)),
            'severity': 'critical' if serious(one['fault_kind'], one['client'], now) else 'warning'}


def serious(kind, client, now):
    """Enough PCs met this kind in a short time, or one PC's screen froze often in a day, whatever their version: worth a mail at once."""
    if kind not in rules.SERIOUS:
        return False
    hours = max(rules.SERIOUS[kind], rules.ONE_PC_HOURS if kind == rules.SERIOUS_ONE_PC else 0)
    rows = frappe.get_all(RECORD, filters={'fault_kind': kind, 'client': client, 'fault_at': ['>=', now - datetime.timedelta(hours=hours)]},
                          fields=['pc', 'again', 'fault_at'], limit_page_length=0)
    since = now - datetime.timedelta(hours=rules.SERIOUS[kind])
    if len({r['pc'] for r in rows if frappe.utils.get_datetime(r['fault_at']) >= since}) >= setting('fault_serious_pcs'):
        return True
    if kind != rules.SERIOUS_ONE_PC:
        return False
    times = {}
    for r in rows:
        times[r['pc']] = times.get(r['pc'], 0) + 1 + (r['again'] or 0)
    return max(times.values(), default=0) >= setting('fault_serious_times')


# ---------- the administrators' page ----------

def shown(number):
    """The kept reports of one problem, the newest first."""
    out = []
    for r in frappe.get_all(RECORD, filters={'problem': number}, fields=['pc', 'mode', 'again', 'memory', 'log', 'tech', 'fault_at'],
                            order_by='fault_at desc', limit_page_length=200):
        at, memory = frappe.utils.get_datetime(r['fault_at']), json.loads(r['memory'] or '{}')
        facts = [words.MODES[r['mode']]] + ([words.AGAIN.format(count=r['again'])] if r['again'] else [])
        if 'free_mb' in memory and 'total_mb' in memory:
            facts.append(words.MEMORY.format(free=memory['free_mb'], total=memory['total_mb']))
        lines = [(e['s'], words.event(e)) for e in json.loads(r['log'] or '[]')] + [(e['s'], f"{e['f']}: {e['t']}") for e in json.loads(r['tech'] or '[]')]
        out.append({'pc': r['pc'], 'at': f'{at:%Y-%m-%d %H:%M:%S}', 'facts': ' · '.join(facts),
                    'only': words.ONLY if r['mode'] == 'personal' else '',
                    'log': [(f'{at - datetime.timedelta(seconds=s):%H:%M:%S}', text) for s, text in sorted(lines, key=lambda e: -e[0])]})
    return out


def clean_up():
    """Daily, also while the feature is switched off (it is in the app's own hooks): the logs go after the setting's days."""
    if frappe.db.exists('DocType', RECORD):
        frappe.db.delete(RECORD, {'received_at': ['<', _now() - datetime.timedelta(days=setting('fault_keep_days'))]})
