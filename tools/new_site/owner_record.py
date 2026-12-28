"""P398: the owner record, the windows for personal data and the stop of a takeover on the real MariaDB, with real connections that act at the
same moment. The unit tests have a stand-in for the database; here the locks, the snapshots and the deadlocks are its own.

Each person is a thread with a connection of its own, which ends as a request does: a commit, or a rollback after a refusal. All of it runs
twice, with the database's `innodb_snapshot_isolation` on (as MariaDB 11.8 has it) and off.

Set aside, in this process only, because a trial has no phone and no sign-in service: the phone's signature, the subject of the sign-in, and
the question of who may answer (it asks the sign-in service). The copy of the record is written to the registry's file as on a server with the
sign-in service. It is the last step of the trial: it makes an owner and leaves its people behind.
"""
import collections
import contextlib
import datetime
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import traceback
import uuid

SITE = 'new.localhost'
OWNER, HEAD = 'trial.owner@example.com', 'trial.head@example.com'
ADMINS = [f'trial.admin{n}@example.com' for n in range(4)]
MARK = 'trial_marks'                 # what "another change of the record" counts up
WAIT = 60                            # no step may take longer: then something hangs
ROUNDS, STOPS = 15, 8
TRIES, SECONDS = 1, 5                 # the owner's stop of a takeover: through within these, however busy the record is


def tried(check):
    """From trial.py: all of it in a process of its own, whose lines come back as the trial's."""
    done = subprocess.run([sys.executable, '-u', __file__, 'run'], capture_output=True, text=True, timeout=1500)
    for line in done.stdout.splitlines():
        if line.startswith('CHECK'):
            each = json.loads(line[5:])
            check(each['what'], each['good'], each['seen'])
        else:
            print(line)
    if done.returncode or 'ALL TRIED' not in done.stdout:
        print(done.stderr[-6000:])
        check('the steps with the owner record ran to their end', False, done.returncode)


def check(what, good, seen=''):
    print('CHECK' + json.dumps({'what': what, 'good': bool(good), 'seen': str(seen)[:1500]}))


# ---------- people ----------

class Person(threading.Thread):
    """One request: `call` as `user` on a connection of its own. `said`: ('ok', answer) or (code, sentence, kind of error)."""

    def __init__(self, user, call):
        super().__init__(daemon=True)
        self.user, self.call, self.said, self.took, self.trace = user, call, None, 0, ''
        self.start()

    def run(self):
        import frappe
        frappe.init(SITE)
        frappe.connect()
        frappe.flags.mute_emails = True
        began = time.monotonic()
        try:
            frappe.set_user(self.user)
            answer = self.call()
            frappe.db.commit()
            self.said = ('ok', answer)
        except Exception as error:  # noqa: BLE001 - it is looked at by who asked
            code = (frappe.local.response or {}).get('code')
            self.trace = traceback.format_exc()
            frappe.db.rollback()
            self.said = (code or 'error', str(error), type(error).__name__)
        finally:
            self.took = time.monotonic() - began
            frappe.destroy()

    def end(self):
        self.join(WAIT)
        if self.is_alive():
            return ('hangs',)
        if self.said[0] == 'error':
            print('    ' + self.trace.replace('\n', '\n    ')[-2500:])
        return self.said


def does(user, call):
    return Person(user, call).end()


def must(user, call):
    said = does(user, call)
    if said[0] != 'ok':
        raise AssertionError(said)
    return said[1]


def one_more():
    """Another call that changes the owner record."""
    from erpnext_drive_integrations.custom_hr import ownership
    with ownership.change() as state:
        state[MARK] = state.get(MARK, 0) + 1


def look(case=None):
    """As somebody who comes afterwards sees it: the record, whether the copy is the same text, and the case."""
    def reads():
        import frappe
        from erpnext_drive_integrations.custom_hr import ownership, personal_window
        sealed = frappe.db.sql(f'SELECT `{ownership.FIELD}` FROM `tab{ownership.DOCTYPE}`')[0][0]
        with ownership._registry() as db:
            copy = db.execute('SELECT sealed FROM owner_record WHERE site=?', (SITE,)).fetchone()
        state = ownership.unseal(sealed)
        row = case and frappe.db.get_value(personal_window.DOCTYPE, case, ['state', 'administrator', 'closed_because'], as_dict=True)
        user = row and row.administrator
        return {'state': state, 'open': sorted(state.get('open') or {}), 'marks': state.get(MARK, 0), 'copy': bool(copy) and copy['sealed'] == sealed,
                'case': row and row.state, 'because': row and row.closed_because,
                'type': user and frappe.db.get_value('User', user, 'user_type'),
                'window_roles': user and sorted(set(frappe.get_all('Has Role', filters={'parent': user}, pluck='role')) & set(personal_window.ROLES.values())),
                'sessions': user and frappe.db.sql('SELECT COUNT(*) FROM `tabSessions` WHERE user=%s', (user,))[0][0]}
    return must('Administrator', reads)


def ended(now, case):
    return now['case'] == 'Ended' and case not in now['open'] and not now['window_roles'] and now['copy']


# ---------- what is set aside, and what is set up ----------

def set_aside():
    import frappe
    from erpnext_drive_integrations.custom_hr import ownership, personal_window, presence
    from erpnext_drive_integrations.portal import sso
    ownership.signed = lambda: frappe.session.user
    presence.guard = lambda *a, **k: None
    sso.session_subject = lambda: f'sub-{frappe.session.user}'
    personal_window._why_not = lambda row, user: None
    enabled = sso.enabled
    sso.enabled = lambda: getattr(frappe.local, 'trial_copy', False) or enabled()
    ownership.require_app = lambda: frappe.session.user
    from erpnext_drive_integrations.custom_hr import signin_service
    signin_service.phone_public_key = lambda user: {'spki': ''}
    for name in ('_mirror', '_keep_mirror'):
        setattr(ownership, name, with_the_copy(getattr(ownership, name)))
    from frappe.core.doctype.user import user as user_module
    clear = user_module.clear_sessions

    def clears(*args, **kwargs):
        then = getattr(frappe.local, 'trial_then', None)
        if not then:
            return clear(*args, **kwargs)
        switch, held = '_disable_transaction_control', getattr(frappe.db, '_disable_transaction_control', 0)
        setattr(frappe.db, switch, 0)       # as if Frappe had no such switch: its commit gets through
        try:
            clear(*args, **kwargs)
        finally:
            setattr(frappe.db, switch, held)
        frappe.local.trial_then = None
        then()
    user_module.clear_sessions = clears


def with_the_copy(call):
    def called(*args):
        import frappe
        frappe.local.trial_copy = True
        try:
            return call(*args)
        finally:
            frappe.local.trial_copy = False
    return called


def commits_inside(call, then):
    """`call`, with Frappe's commit let through where it ends the sessions, and `then` right after it."""
    def called():
        import frappe
        frappe.local.trial_then = then
        answer = call()
        if frappe.local.trial_then:
            raise AssertionError('Frappe ended no session here: the trial proves nothing')
        return answer
    return called


def people():
    import frappe
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    with administrators._authority():
        for user in (OWNER, HEAD, *ADMINS):
            roles = ['System Manager'] if user in ADMINS else ['HR Manager'] if user == HEAD else ['Employee']
            frappe.get_doc({'doctype': 'User', 'email': user, 'first_name': user.split('@')[0], 'send_welcome_email': 0,
                            'roles': [{'role': role} for role in roles]}).insert(ignore_permissions=True)
    with ownership.change() as state:
        state['owner'] = {'user': OWNER, 'sub': f'sub-{OWNER}', 'employee': None, 'since': ownership.now().isoformat()}
        state['admins'] = sorted({*state['admins'], *ADMINS})


def is_administrator(user):
    """Again: the end of an earlier window here saved an account without the role, so the record took it off the list."""
    from erpnext_drive_integrations.custom_hr import administrators, ownership
    with ownership.change() as state:
        administrators._set_role(user, True)
        state['admins'] = sorted({*state['admins'], user})


def signed_in(user):
    """A session as Frappe stores it: under the hash of its ID, which is the answer."""
    import frappe
    from frappe.sessions import hash_sid
    table, sid = frappe.qb.DocType('Sessions'), uuid.uuid4().hex
    frappe.qb.into(table).columns(table.user, table.sid, table.sessiondata, table.ipaddress, table.lastupdate, table.status).insert(
        user, hash_sid(sid), '{}', '', frappe.utils.now(), 'Active').run()
    return sid


def a_window(user, over=False):
    """An open window. Without the administrator's own role the account is a desk account only by the window, so its end changes the user type,
    and it is signed in on two devices: Frappe ends both and commits."""
    def opens():
        import frappe
        from erpnext_drive_integrations.custom_hr import ownership, personal_window
        is_administrator(user)
        case = personal_window._open_window(user, ['pay'], 2, 'a trial')['case']
        kept = tuple(personal_window.ROLES.values())
        frappe.db.sql('DELETE FROM `tabHas Role` WHERE parent=%s AND role NOT IN %s', (user, kept))
        for _ in range(2):
            signed_in(user)
        if over:
            with ownership.change() as state:
                state['open'][case]['until'] = (ownership.now() - datetime.timedelta(minutes=1)).isoformat()
        frappe.clear_cache(user=user)
        return case
    case = must('Administrator', opens)
    now = look(case)
    if now['type'] != 'System User' or now['sessions'] != 2 or not now['window_roles']:
        raise AssertionError(('the window did not open as the trial needs it', now['type'], now['sessions'], now['window_roles']))
    return case


# ---------- the steps ----------

def two_at_once(way):
    """One holds the record; the other comes in the middle, waits, and loses nothing of the first."""
    before, inside, go = look()['marks'], threading.Event(), threading.Event()

    def slow():
        from erpnext_drive_integrations.custom_hr import ownership
        with ownership.change() as state:
            inside.set()
            go.wait(WAIT)
            state[MARK] = state.get(MARK, 0) + 1
    first = Person(OWNER, slow)
    inside.wait(WAIT)
    second = Person(ADMINS[0], one_more)
    time.sleep(1)
    waits = second.is_alive()
    go.set()
    said = [first.end(), second.end()]
    if said[1][0] == 'in_progress':
        said[1] = does(ADMINS[0], one_more)
    now = look()
    check(f'{way}: the second change waits for the first, and both stand', waits and [s[0] for s in said] == ['ok', 'ok'] and now['marks'] == before + 2 and now['copy'],
          (waits, said, before, now['marks'], now['copy']))


def ends_by_the_owner(way):
    """Frappe's commit waits for the end of the call; let through, the call is refused and the same request is carried out when it comes again."""
    from erpnext_drive_integrations.custom_hr import personal_api, personal_window, request_log

    def end(case, rid):
        return lambda: personal_api._once('owner_data_end', rid, lambda: personal_window.finish(case), case=case)
    case, seen = a_window(ADMINS[0]), {}

    def ends_slowly():
        answer = personal_window.finish(case)
        seen.update(look(case))
        return answer
    said, now = does(OWNER, ends_slowly), look(case)
    check(f'{way}: until the call ends nobody sees half of it', said[0] == 'ok' and seen['window_roles'] and seen['sessions'] == 2 and case in seen['open'], (said, seen))
    check(f'{way}: then the window, the role, the desk and both sessions are gone', ended(now, case) and now['type'] == 'Website User' and not now['sessions'], now)

    case, rid, before = a_window(ADMINS[1]), str(uuid.uuid4()), look()['marks']
    said, now = does(OWNER, commits_inside(end(case, rid), lambda: must(ADMINS[0], one_more))), look(case)
    check(f'{way}: changed by another call between the read and the write: refused with the agreed sentence', said[:2] == ('in_progress', request_log.IN_PROGRESS), said)
    check(f'{way}: the other change stays and the copy fits the record', now['marks'] == before + 1 and now['copy'] and case in now['open'], (before, now))
    said, now = does(OWNER, end(case, rid)), look(case)
    check(f'{way}: the same request with the same ID finishes it', said[0] == 'ok' and said[1]['state'] == 'Ended' and ended(now, case) and now['marks'] == before + 1, (said, now))
    said = does(OWNER, end(case, rid))
    check(f'{way}: and once more, it gets the kept answer', said[0] == 'ok' and said[1].get('repeated') is True, said)


def ends_by_time(way):
    """The ten-minute job, also when Frappe's commit gets through and the step fails right after it."""
    from erpnext_drive_integrations.custom_hr import personal_window
    case = a_window(ADMINS[2], over=True)
    said, now = does('Administrator', personal_window.tick), look(case)
    check(f'{way}: a window whose time is up ends, although the user type changes', said[0] == 'ok' and ended(now, case) and now['type'] == 'Website User', (said, now))

    def fails():
        raise ValueError('a step that fails')

    def errors():
        import frappe
        return frappe.db.count('Error Log', {'method': 'A step of the ten-minute job for personal data failed'})
    two, lines = [a_window(user, over=True) for user in ADMINS[:2]], must('Administrator', errors)
    said, now = does('Administrator', commits_inside(personal_window.tick, fails)), [look(case) for case in two]
    left = [case for case, each in zip(two, now) if not ended(each, case)]
    check(f'{way}: a step that fails after that commit stops no other window', said[0] == 'ok' and len(left) <= 1 and all(each['copy'] for each in now), (said, now))
    check(f'{way}: and it left a line in the error log', must('Administrator', errors) > lines, lines)
    said, now = does('Administrator', personal_window.tick), [look(case) for case in two]
    check(f'{way}: the next run finishes what was left', said[0] == 'ok' and all(ended(each, case) for each, case in zip(now, two)), (said, now))


def a_question():
    """An old question about somebody's record: the job is about to close it."""
    def asks():
        import frappe
        from erpnext_drive_integrations.custom_hr import personal_window
        is_administrator(ADMINS[3])
        about = frappe.get_all('Employee', pluck='name', limit=1)[0]
        case = personal_window._write(kind=personal_window.RECORD, state=personal_window.WAITING, administrator=ADMINS[3], reason='a trial',
                                      record_type='Employee', record_name=about)
        frappe.db.sql(f'UPDATE `tab{personal_window.DOCTYPE}` SET creation = creation - INTERVAL 8 DAY WHERE name=%s', (case,))
        return case
    return must('Administrator', asks)


def answered_as_it_closes(way):
    from erpnext_drive_integrations.custom_hr import personal_window

    def yes(case):
        return lambda: personal_window._decide(case, True)

    def closes(case, between=None, inside=None):
        """The job's step for this question. `between`: after it read the list; `inside`: while it holds the question."""
        def step():
            row = next((each for each in personal_window._rows({'state': personal_window.WAITING}) if each.name == case), None)
            if not row:
                return      # answered before the job looked
            if between:
                between()
            personal_window._alone('a question', lambda: personal_window._still_waits(row))
            if inside:
                inside()
        return step

    def fits(now, case, state):
        return now['case'] == state and (case in now['open']) == (state == 'Open') and now['copy']

    case, answers = a_question(), []
    said = does('Administrator', closes(case, between=lambda: answers.append(does(OWNER, yes(case)))))
    now = look(case)
    check(f'{way}: answered after the job read its list: the yes stays', answers[0][0] == 'ok' and fits(now, case, 'Open') and said[0] in ('ok', 'in_progress'), (said, answers, now))

    case, late = a_question(), []

    def answers_now():
        late.append(Person(OWNER, yes(case)))
        time.sleep(1)
    said = does('Administrator', closes(case, inside=answers_now))
    answer, now = late[0].end(), look(case)
    check(f'{way}: answered while the job closes it: it is closed, and who answered is told so', said[0] == 'ok' and answer[0] in ('case_closed', 'in_progress')
          and fits(now, case, 'Ended'), (said, answer, now))
    again = does(OWNER, yes(case))
    check(f'{way}: and asked again, that it is closed', again[0] == 'case_closed', again)

    case, held, go = a_question(), threading.Event(), threading.Event()

    def answers_slowly():
        personal_window._decide(case, True)
        held.set()
        go.wait(WAIT)
    first = Person(OWNER, answers_slowly)
    held.wait(WAIT)
    job = Person('Administrator', closes(case))
    time.sleep(1)
    go.set()
    said, now = [first.end(), job.end()], look(case)
    check(f'{way}: the job comes while the yes is being written: the yes stays', said[0][0] == 'ok' and said[1][0] in ('ok', 'in_progress') and fits(now, case, 'Open'), (said, now))

    outcomes = collections.Counter()
    for _ in range(ROUNDS):
        case, gate = a_question(), threading.Barrier(2)

        def at_the_gate(call):
            def called():
                gate.wait(WAIT)
                return call()
            return called
        both = [Person(OWNER, at_the_gate(yes(case))), Person('Administrator', at_the_gate(closes(case)))]
        said, now = [each.end()[0] for each in both], look(case)
        good = fits(now, case, 'Open' if said[0] == 'ok' else 'Ended') if said[0] in ('ok', 'case_closed') else \
            said[0] == 'in_progress' and fits(now, case, now['case'])
        outcomes[(*said, now['case'], 'fits' if good and said[1] in ('ok', 'in_progress') else 'WRONG')] += 1
    check(f'{way}: {ROUNDS} times at the same moment, never half', not any('WRONG' in key for key in outcomes), dict(outcomes))
    print('    the answer, the job, the case:', dict(outcomes))


def ends_while_they_click(way):
    """Two windows are over at once. The owner ends one, both administrators click, and the job comes by, all at the same moment."""
    from erpnext_drive_integrations.custom_hr import personal_window
    before, outcomes, times, bad = deadlocks(), collections.Counter(), [], []
    for turn in range(ROUNDS):
        users = [ADMINS[turn % 4], ADMINS[(turn + 1) % 4]]
        cases, gate = [a_window(user, over=True) for user in users], threading.Barrier(4)

        def at_the_gate(call):
            def called():
                gate.wait(WAIT)
                return call()
            return called
        # The last of the two in the job's order: the job has just ended the first one when it comes to this.
        everybody = [Person(who, at_the_gate(call)) for who, call in (
            (OWNER, lambda: personal_window.finish(max(cases))), (users[0], personal_window.before_work), (users[1], personal_window.before_work),
            ('Administrator', personal_window.tick))]
        said, now = [each.end() for each in everybody], [look(case) for case in cases]
        outcomes[tuple(each[0] for each in said)] += 1
        times += [each.took for each in everybody]
        if not all(ended(each, case) for each, case in zip(now, cases)) or [each[0] for each in said[1:]] != ['ok'] * 3 or said[0][0] not in ('ok', 'in_progress'):
            bad.append((said, now))
    print(f'    the owner, the two clicks, the job: {dict(outcomes)}; {max(times):.2f} s at most; deadlocks: {deadlocks() - before}')
    check(f'{way}: the owner, two clicks and the job end two windows at the same moment, {ROUNDS} times', not bad, bad[:3])
    check(f'{way}: nobody waited long', max(times) < 20, max(times))
    check(f'{way}: and no two of them waited for each other', deadlocks() == before, deadlocks() - before)


def a_new_request():
    """What Frappe has at the start of a request: nothing read yet."""
    import frappe
    from erpnext_drive_integrations.custom_hr import ownership
    frappe.db.rollback()
    ownership.forget()
    frappe.local.cache, frappe.local.role_permissions, frappe.local.user_perms = {}, {}, None


def hidden_field(employee):
    """What this person gets of somebody's pay through Frappe's own call: the figure, or None when it is left out or refused."""
    import frappe
    from frappe import client
    try:
        return client.get('Employee', employee).get('ctc')
    except frappe.PermissionError:
        return None


def roles_after_the_end(way):
    """The window's role is gone for its administrator from the end on, also when requests of theirs from before the end write the old roles
    back into the cache afterwards."""
    from erpnext_drive_integrations.custom_hr import personal_window
    user, role = ADMINS[0], personal_window.ROLES['pay']

    def prepares():
        import frappe
        name = frappe.get_all('Employee', pluck='name', limit=1)[0]
        frappe.db.set_value('Employee', name, 'ctc', 4321)
        return name
    employee, case = must('Administrator', prepares), a_window(user)
    began, ended_now, over, seen = threading.Barrier(3), threading.Event(), threading.Event(), []
    one_at_a_time = threading.Lock()   # no click between the emptying and the reading below: it would put the new roles there first

    def from_before():
        """A long request: its snapshot is older than the end, and it asks for the roles only after it."""
        import frappe
        frappe.get_all('Has Role', filters={'parent': user}, pluck='role')
        began.wait(WAIT)
        ended_now.wait(WAIT)
        with one_at_a_time:
            frappe.clear_cache(user=user)
            return role in frappe.get_roles(user)

    def clicks():
        """One request after the other, as the browser of the same person sends them."""
        began.wait(WAIT)
        while not over.is_set():
            with one_at_a_time:
                finished = ended_now.is_set()
                a_new_request()
                personal_window.before_work()
                import frappe
                seen.append((finished, role in frappe.get_roles(user), hidden_field(employee)))
                frappe.db.commit()
            time.sleep(0.002)   # or the other one waits for the lock for ever
    old, browser = Person(user, from_before), Person(user, clicks)
    began.wait(WAIT)
    time.sleep(0.5)
    said = does(OWNER, lambda: personal_window.finish(case))
    ended_now.set()
    wrote = old.end()

    def in_the_cache():
        import frappe
        return role in frappe.get_roles(user)
    time.sleep(1)
    over.set()
    clicked = browser.end()

    def once_more():
        """Nobody clicked in between: the old roles lie in the cache, and this is the next request."""
        import frappe
        a_new_request()
        frappe.cache.hset('roles', user, [role, 'System Manager', 'All', 'Guest'])
        frappe.local.cache = {}
        there = role in frappe.get_roles(user)
        a_new_request()
        personal_window.before_work()
        return there, role in frappe.get_roles(user), hidden_field(employee)
    later = does(user, once_more)
    before, after = [each[1:] for each in seen if not each[0]], [each[1:] for each in seen if each[0]]
    check(f'{way}: during the window its administrator has the role and sees the pay', (True, 4321.0) in before, (said, before[:3], len(before)))
    check(f'{way}: a request from before the end does write the old roles into the cache after it', wrote == ('ok', True), wrote)
    check(f'{way}: and no request after the end has the role or sees the field', clicked[0] == 'ok' and len(after) > 3 and set(after) == {(False, None)},
          (clicked, len(after), collections.Counter(after)))
    check(f'{way}: also the first one that comes later', later == ('ok', (True, False, None)), later)
    check(f'{way}: then the cache is right', does('Administrator', in_the_cache) == ('ok', False))
    print(f'    {len(before)} requests before the end, {len(after)} after it')


def a_session_that_ended(way):
    """A request that found the session before the end, and is done after it, writes the session back into Frappe's cache."""
    from erpnext_drive_integrations.custom_hr import personal_window
    user = ADMINS[1]
    case, sid = a_window(user), must('Administrator', lambda: signed_in(user))
    found, go = threading.Event(), threading.Event()

    def comes_with_it():
        import frappe
        from frappe.auth import CookieManager
        from frappe.sessions import Session
        frappe.local.request_ip, frappe.local.cookie_manager = '127.0.0.1', CookieManager()
        frappe.form_dict.sid = sid
        frappe.local.session_obj = Session(user=None, resume=True)
        return frappe.local.session_obj

    def held():
        import frappe
        session = comes_with_it()
        found.set()
        go.wait(WAIT)
        frappe.db.commit()
        session.update(force=True)      # what Frappe does after the answer
        return session.user
    slow = Person('Guest', held)
    found.wait(WAIT)
    said = does(OWNER, lambda: personal_window.finish(case))
    go.set()
    wrote = slow.end()

    def next_request():
        import frappe
        who = comes_with_it().user
        try:
            personal_window.before_work()
        except frappe.AuthenticationError:
            return who, 'refused', frappe.local.response.get('session_expired')
        return who, 'let in', None
    seen = [does('Guest', next_request) for _ in range(2)]
    check(f'{way}: a request held over the end does write the ended session back into the cache', said[0] == wrote[0] == 'ok' and seen[0][1][0] == user, (said, wrote, seen))
    check(f'{way}: and the session is refused all the same', seen[0][1][1:] == ('refused', 1), seen)
    check(f'{way}: and is gone from the cache then', seen[1][1][0] == 'Guest', seen)

    def good():
        kept = signed_in(user)
        import frappe
        frappe.db.commit()
        return kept
    sid = must('Administrator', good)
    check(f'{way}: a session that nobody ended goes on', does('Guest', next_request) == ('ok', (user, 'let in', None)))


def stops_a_takeover(way, others, pause):
    """The owner stops it while others change the record all the time, one of them as the new phone does: it holds the request first. The app's
    resend: the same ID, a second later. RED when the stop is not through within TRIES and SECONDS, whatever the others do."""
    from erpnext_drive_integrations.custom_hr import owner_api, owner_recovery
    from erpnext_drive_integrations.phone_app import signup_rules

    def begins():
        import frappe
        from erpnext_drive_integrations.custom_hr import ownership
        doc = frappe.get_doc({'doctype': owner_recovery.REQUEST, 'kind': signup_rules.REKEY, 'state': signup_rules.FACE_MATCHED, 'account': OWNER,
                              'user': OWNER, 'person_name': 'Trial Owner', 'first_name': 'Trial', 'email': OWNER, 'signup_hash': uuid.uuid4().hex,
                              'install_hash': uuid.uuid4().hex, 'requested_at': frappe.utils.now_datetime(),
                              'expires_at': frappe.utils.add_days(frappe.utils.now_datetime(), 3)})
        doc.flags.signup_service = True
        doc.insert(ignore_permissions=True)
        with ownership.change() as state:
            state['recovery'] = owner_recovery._asked(doc, owner_recovery.BY_MAIL, start=owner_recovery._in_a_day(doc))
        return doc.name
    over, made, waited, traces = threading.Event(), [], [], []

    def goes_on(request=None):
        def called():
            import frappe
            from erpnext_drive_integrations.custom_hr import ownership
            while not over.is_set():
                try:
                    if request:
                        frappe.db.sql(f'SELECT name FROM `tab{owner_recovery.REQUEST}` WHERE name=%s FOR UPDATE', (request,))
                    one_more()
                    frappe.db.commit()
                    made.append(1)
                except (frappe.DuplicateEntryError, frappe.QueryDeadlockError):
                    frappe.db.rollback()
                    ownership.forget()
                time.sleep(pause)
        return called

    def stops(rid):
        def called():
            from erpnext_drive_integrations.custom_hr import administrators, personal_window
            began = time.monotonic()
            administrators.check_request()       # the whole request, with what looks at the record before the call
            personal_window.before_work()
            owner_recovery.hold_for_stop()
            waited.append(time.monotonic() - began)
            return owner_api._once('owner_recovery_stop', rid, owner_recovery.stop)
        return called
    before, tries, times, bad, flood = look()['marks'], [], [], [], 0
    for _ in range(STOPS):
        request = must('Administrator', begins)
        over.clear()
        busy = [Person(ADMINS[n % 4], goes_on(None if n else request)) for n in range(others)]
        time.sleep(0.3)      # the flood is under way
        rid, began, count, said, had = str(uuid.uuid4()), time.monotonic(), 0, None, len(made)
        while count < TRIES:
            count += 1
            person = Person(OWNER, stops(rid))
            said = person.end()
            traces.append(person.trace)
            if said[0] != 'in_progress':
                break
            time.sleep(1)
        times.append(time.monotonic() - began)
        flood += len(made) - had
        tries.append(count)
        over.set()
        ends = [each.end() for each in busy]
        now = look()
        if said[0] != 'ok' or now['state']['recovery'] or not now['copy'] or times[-1] > SECONDS or any(each[0] != 'ok' for each in ends):
            bad.append((said, times[-1], now['state']['recovery'], now['copy'], ends))
            print('    ' + traces[-1].replace('\n', '\n    ')[-2500:])
            must('Administrator', clears_the_takeover)
    print(f'    {way}, {others} others pause {pause * 1000:.0f} ms: tries {tries}; seconds in the middle {statistics.median(times):.2f}, at most {max(times):.2f}; '
          f'the wait for the locks at most {max(waited, default=0):.3f} s; {flood} other changes meanwhile ({flood / max(sum(times), 0.01):.0f} in a second)')
    check(f'{way}: the owner stops a takeover while {others} others change the record ({pause * 1000:.0f} ms apart), at the first try and within {SECONDS} s',
          not bad, bad[:3])
    now = look()
    check(f'{way}: no change of the others is lost', now['marks'] == before + len(made), (before, len(made), now['marks']))

    def again():
        """The app did not get the answer and sends it once more: nothing to stop, and the kept answer."""
        return owner_api.owner_recovery_stop(request_id=rid)
    said = does(OWNER, again)
    check(f'{way}: sent again after that, it gets the kept answer', said[0] == 'ok' and said[1].get('repeated') is True, said)


def clears_the_takeover():
    from erpnext_drive_integrations.custom_hr import ownership
    with ownership.change() as state:
        state['recovery'] = None


# ---------- all of it ----------

def root(sql):
    import MySQLdb
    with contextlib.closing(MySQLdb.connect(host='db', user='root', password=os.environ.get('DB_ROOT', 'throwaway'))) as db:
        cursor = db.cursor()
        cursor.execute(sql)
        return cursor.fetchall()


def deadlocks():
    return int(root("SHOW GLOBAL STATUS LIKE 'Innodb_deadlocks'")[0][1])


def run():
    import frappe
    os.makedirs('/var/lib/cloud-integration', exist_ok=True)
    frappe.init(SITE)
    frappe.connect()
    set_aside()
    frappe.db.rollback()
    must('Administrator', people)
    print('    the database:', root('SELECT VERSION(), @@global.innodb_snapshot_isolation, @@global.innodb_lock_wait_timeout')[0])
    for way in ('ON', 'OFF'):
        root(f'SET GLOBAL innodb_snapshot_isolation={way}')
        name = f'snapshot isolation {way.lower()}'
        for step in (two_at_once, ends_by_the_owner, ends_by_time, answered_as_it_closes, ends_while_they_click, roles_after_the_end,
                     a_session_that_ended, lambda way: stops_a_takeover(way, 3, 0.05), lambda way: stops_a_takeover(way, 3, 0),
                     lambda way: stops_a_takeover(way, 12, 0)):
            began = time.monotonic()
            try:
                step(name)
            except Exception as error:  # noqa: BLE001 - one step that breaks hides no other
                traceback.print_exc(file=sys.stdout)
                check(f'{name}: {getattr(step, "__name__", "a step")} ran to its end', False, repr(error))
            print(f'    ({time.monotonic() - began:.0f} s)')
    root('SET GLOBAL innodb_snapshot_isolation=ON')
    print('ALL TRIED')


if __name__ == '__main__' and sys.argv[1:] == ['run']:
    run()
