"""P198: many people sign in on their thin clients at the same moment, on the real MariaDB, while sessions closed for silence are heard
again. Everybody must get their ticket, no beat may end in an error, and each person has one open session, the new one.

The database chooses its own index by how many rows there are, so it is tried on a small table and again with thousands of old rows.
"""
import concurrent.futures
import os
import secrets
import statistics
import threading
import time

import MySQLdb
import requests

SITE, WEB, PEOPLE = 'new.localhost', 'http://127.0.0.1:8000', 24
CALL = '/api/method/erpnext_drive_integrations.thinclient_sessions.api.'

START = '''
import json, frappe
from frappe.utils.password import update_password
frappe.init(site=%(site)r); frappe.connect()
for n in range(%(people)d):
    user = f"tc{n}@example.com"
    frappe.get_doc({"doctype": "User", "email": user, "first_name": f"Tc{n}", "send_welcome_email": 0}).insert(ignore_permissions=True)
    update_password(user, %(password)r)
frappe.db.commit()
print("LOOK" + json.dumps(frappe.db.sql("select version(), @@transaction_isolation")[0]))
'''

# As if 40 minutes had gone by without a word, then the hourly job.
SILENCE = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
frappe.db.sql("""update `tabThin Client Session` set creation = creation - interval 40 minute, started_at = started_at - interval 40 minute,
    last_seen = last_seen - interval 40 minute, ended_at = ended_at - interval 40 minute""")
from erpnext_drive_integrations.thinclient_sessions import api
closed = api.close_stale()
frappe.db.commit()
print("LOOK" + json.dumps(closed))
'''

OLD_ROWS = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
for n in range(1, 6001):
    frappe.db.sql("""insert into `tabThin Client Session` (name, session_id, user, device, profile, status, end_reason, creation, modified, started_at, last_seen, ended_at)
        values (%%s, %%s, %%s, %%s, 'Work', 'ended', 'sign-out', now() - interval 9 day, now() - interval 9 day, now() - interval 9 day, now() - interval 9 day, now() - interval 9 day)""",
        (f"{n:032x}", f"{n:032x}", f"tc{n %% %(people)d}@example.com", f"thinclient-t{n * 7 %% %(people)d:02d}"))
frappe.db.commit()
frappe.db.sql("analyze table `tabThin Client Session`")
print("LOOK" + json.dumps(frappe.db.count("Thin Client Session")))
'''

# A replaced session that could not be closed at the sign-in and was heard from this minute.
LEFT_OPEN = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
from erpnext_drive_integrations.thinclient_sessions import api
frappe.db.sql("""insert into `tabThin Client Session` (name, session_id, user, device, profile, status, creation, modified, started_at, last_seen)
    select %%s, %%s, user, device, 'Work', 'open', creation - interval 1 hour, creation, started_at - interval 1 hour, last_seen
    from `tabThin Client Session` where status = 'open' and device = 'thinclient-t03'""", ("f" * 32, "f" * 32))
frappe.db.commit()
closed = api.close_stale()
frappe.db.commit()
print("LOOK" + json.dumps({"closed": closed, "old": frappe.db.get_value("Thin Client Session", "f" * 32, "status"), "open": frappe.db.count("Thin Client Session", {"status": "open"})}))
'''

STATE = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
print("LOOK" + json.dumps({"open": frappe.get_all("Thin Client Session", filters={"status": "open"}, fields=["user", "name"], limit=0),
  "deadlocks": int((frappe.db.sql("show global status like 'Innodb_deadlocks'") or [[0, 0]])[0][1]),
  "reasons": dict(frappe.db.sql("select name, concat(status, ' ', ifnull(end_reason, '')) from `tabThin Client Session` where status = 'open' or ended_at > now() - interval 2 day")),
  "errors": [[r.method, str(r.error).strip().splitlines()[-1][:200] if r.error else ""] for r in frappe.get_all("Error Log", fields=["method", "error"], order_by="creation asc", limit=0)]}))
'''


def at_once(first, check, in_the_site, browser):
    who = first.who()
    password = secrets.token_hex(12) + 'Aa!'
    fill = {'site': SITE, 'people': PEOPLE, 'password': password}
    print('    the database:', in_the_site(START % fill))
    people = [browser(f'tc{n}@example.com', password) for n in range(PEOPLE)]
    pcs, tickets, sids = list(range(PEOPLE)), {}, {}

    def ticket(n, sid, pc):
        answer = people[n].post(CALL + 'ticket', profile='work', session_id=sid, device=f'thinclient-t{pc:02d}', tz='UTC')
        said = answer.json().get('message') if answer.status_code == 200 else None
        return 'ticket', n, answer.status_code, (said or {}).get('ticket'), answer.text[-300:]

    def beat(n, word, **more):
        began = time.monotonic()
        answer = requests.post(WEB + CALL + 'event', data={'ticket': word, 'kind': 'beat', 'at': int(time.time()), **more}, headers={'Host': SITE}, timeout=300)
        return more.get('kind', 'beat'), n, answer.status_code, None, answer.text[-300:], time.monotonic() - began

    def sign_out(n, word):
        return beat(n, word, kind='end', reason='sign-out')

    def beats_took(name, answers):
        took = sorted(a[5] * 1000 for a in answers if a[0] == 'beat')
        if took:
            print(f'    TIME {name}: a beat took {statistics.median(took):.0f} ms in the middle, {took[-1]:.0f} ms at most, of {len(took)}')

    def together(calls):
        gate = threading.Barrier(len(calls))

        def one(call):
            gate.wait()
            return call[0](*call[1:])
        with concurrent.futures.ThreadPoolExecutor(len(calls)) as pool:
            return list(pool.map(one, calls))

    def turn(name, sign_in, beats, move=0):
        """sign_in: everybody gets a new session, `move` PCs further on; meanwhile every closed session is heard from `beats` times."""
        nonlocal pcs
        if tickets:
            closed = in_the_site(SILENCE % fill)
            check(f'{name}: the hourly job closed the silent ones', closed == PEOPLE, closed)
        before = in_the_site(STATE % fill)
        old, new = dict(tickets), {n: secrets.token_hex(16) for n in range(PEOPLE)} if sign_in else {}
        pcs = [(pc + move) % PEOPLE for pc in pcs]
        calls = [(ticket, n, sid, pcs[n]) for n, sid in new.items()] + [(beat, n, word) for n, word in old.items() for _ in range(beats)]
        secrets.SystemRandom().shuffle(calls)
        began = time.monotonic()
        answers = together(calls)
        took = time.monotonic() - began
        beats_took(name, answers)
        bad = [(a[0], a[2], a[4]) for a in answers if a[2] != 200 or a[0] == 'ticket' and not a[3]]
        check(f'{name}: {len(new)} tickets and {len(calls) - len(new)} beats at once, all answered', not bad, (len(bad), bad[:4]))
        sids.update(new)
        tickets.update({a[1]: a[3] for a in answers if a[0] == 'ticket' and a[3]})
        after = in_the_site(STATE % fill)
        if not sign_in:         # a beat the database stopped leaves its session closed; the next one, 5 minutes later, opens it
            print(f'    opened by the beats at once: {len(after["open"])} of {PEOPLE}')
            for n, word in old.items():
                beat(n, word)
            after = in_the_site(STATE % fill)
        found = {}
        for row in after['open']:
            found.setdefault(row['user'], []).append(row['name'])
        wrong = [(n, found.get(f'tc{n}@example.com'), sids[n]) for n in range(PEOPLE) if found.get(f'tc{n}@example.com') != [sids[n]]]
        check(f'{name}: each person has one open session, the newest', not wrong, (len(wrong), wrong[:4]))
        errors = after['errors'][len(before['errors']):]
        check(f'{name}: no error was written', not errors, errors[:4])
        print(f'    {took:.1f} s; deadlocks the database solved: {after["deadlocks"] - before["deadlocks"]}')

    def signing_out(name):
        """Everybody gets a session, then signs out while their beats are on the way, some before and some after: the sign-out stays."""
        turn(name + ', the sign-ins', True, 0)
        calls = [(sign_out, n, word) for n, word in tickets.items()] + [(beat, n, word) for n, word in tickets.items() for _ in range(4)]
        secrets.SystemRandom().shuffle(calls)
        answers = together(calls)
        beats_took(name, answers)
        # what the server could not take is sent again, as the thin client does
        again = [a for a in answers if a[2] >= 500]
        print(f'    {name}: {len(again)} of {len(answers)} had to be sent again')
        for a in again:
            (sign_out if a[0] == 'end' else beat)(a[1], tickets[a[1]])
        reasons = in_the_site(STATE % fill)['reasons']
        wrong = [(n, reasons.get(sids[n])) for n in range(PEOPLE) if reasons.get(sids[n]) != 'ended sign-out']
        check(f'{name}: every sign-out stands, no beat wrote over it', not wrong, (len(wrong), wrong[:4]))
        tickets.clear()

    def ordinary(name):
        """Beats of open sessions, one after another and all at once: how long they take."""
        beats_took(name + ', one after another', [beat(n, word) for n, word in tickets.items() for _ in range(5)])
        answers = together([(beat, n, word) for n, word in tickets.items()])
        beats_took(name + ', all at once', answers)
        check(f'{name}: all answered', not [a for a in answers if a[2] != 200])

    turn('the first sign-ins', True, 0)
    ordinary('ordinary beats, a small table')
    for size in ('a small table', 'thousands of old rows'):
        if size != 'a small table':
            print('    rows:', in_the_site(OLD_ROWS % fill))
        for again in range(1, 4):
            turn(f'{size}, the same PCs, {again}', True, 2)
            turn(f'{size}, everybody one PC further, {again}', True, 2, move=1)
        turn(f'{size}, only beats after a break', False, 3)
    ordinary('ordinary beats, thousands of old rows')
    # MariaDB refuses a write to a row changed since it was read only while this is on (its default from 11.6 on): both ways are tried.
    for isolation in ('ON', 'OFF'):
        MySQLdb.connect(host='db', user='root', password=os.environ.get('DB_ROOT', 'throwaway')).cursor().execute(f'set global innodb_snapshot_isolation={isolation}')
        for again in range(1, 6):
            tickets.clear()
            signing_out(f'signing out, snapshot isolation {isolation}, {again}')

    turn('sign-ins before a replaced session', True, 0)
    left = in_the_site(LEFT_OPEN % fill)
    check('the hourly job closes a session that was replaced and is still heard from, and no other', left == {'closed': 1, 'old': 'ended', 'open': PEOPLE}, left)
    check('the administrator was signed in all along', who and first.who() == who, (who, first.who()))
