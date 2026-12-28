"""How an administrator gets to personal records for a while (owner, 27 December 2026).

* **A single case**: an administrator asks for one named record with a reason (`ask`); an HR Head answers (`decide`; owner, 27
  December 2026: "build the table with both safeguards"), or the owner where the record is about an HR Head or the owner. For
  `personal_case_minutes` that administrator reads that record through one call (`read`), and nothing else opens. Nobody answers
  their own question, also not with a second account, and no administrator answers one, also not with the role HR Head
  (`_may_answer`, `personal_who`). Without an HR Head nobody can. A record that becomes the owner's after an HR Head's yes closes
  (`read`). The owner reads each record opened in the Monday report (`admin_record`).
* **A window**, for setting a company up or moving its data in: the owner opens it (`open_window`) for one named administrator,
  chosen kinds of records and at most 14 days. While it is open the account holds one role for each kind (`ROLES`): read, write,
  create, submit and import. No export, print, share, report or mail.
* **It ends by itself**, or when the owner or that administrator ends it (`finish`). It is never made longer: the owner opens a new
  one. The roles then come off, a running import stops at its next row and the import files close. What was brought in stays, and
  the HR Head is asked to check it.
* **What counts is the sealed owner record** (`ownership`, its part `open`), not the row of Personal Data Case, which is the
  history: a changed row opens nothing. An administrator who is removed or paused has nothing open.
* **The answer** is a signed call on the key phone. The app has no screen for it yet; until then the question is started on the
  person's own computer and confirmed with the app's "Confirm a change from the computer" (`question`, `computer_changes`), which
  the app shows to administrators only: an HR Head can use it once the app shows it to them.
* It gives no other role and opens neither the records of administrators nor their guard, and nothing in Drive, mail or chat.
"""
import contextlib
import datetime

import frappe

from erpnext_drive_integrations.custom_hr import owner_rules, ownership, personal_texts
from erpnext_drive_integrations.custom_hr import personal_rules as rules

DOCTYPE = 'Personal Data Case'
PAGE = 'personal_data'   # what computer_changes calls such a question
RECORD, WINDOW = 'record', 'window'
WAITING, OPEN, REFUSED, ENDED = 'Waiting', 'Open', 'Refused', 'Ended'
MOST_DAYS = 14           # the owner's limit (27 December 2026); no setting goes past it
ANSWERED = 'personal_record_answers'   # site config, set on the server once the phone app has the page on which an HR Head answers
WAITS_DAYS = 7           # a question nobody answered ends
REMIND_DAYS = 7          # nobody has confirmed as the owner yet
NO_OWNER_ALERT = 'owner-not-confirmed'
FAILS_MINUTES = 60       # one step of the job failed at every run for so long
FAILING = 'personal_data_failing'   # cache: {step: [since when, the hour is written]}; frappe.local: the steps that failed in this run
ROLES = {kind: f'Records Window {kind.title()}' for kind in rules.KINDS}
ALLOWED = ('read', 'write', 'create', 'submit', 'import')
NOT_SHOWN = {'Password', 'Attach', 'Attach Image', 'Signature', 'Barcode', 'HTML', 'Button', 'Image', 'Geolocation',
             'Section Break', 'Column Break', 'Tab Break', 'Fold', 'Heading'}


def refuse(code, exc=None, text=None, **values):
    from erpnext_drive_integrations.custom_hr import presence
    presence.refuse(text or personal_texts.refusal(code, **values), code, exc or frappe.PermissionError)


# ---------- what is open ----------

def _counts(state, entry, now=None):
    return owner_rules.among(entry['user'], state['admins']) and not owner_rules.among(entry['user'], state['paused']) \
        and ownership.when(entry['until']) > (now or ownership.now())


def _entries(user, state=None):
    """{case: entry} of what is open for this account now; nothing while the owner record cannot be read."""
    state = state or ownership.readable()
    if not state or not user:
        return {}
    return {case: entry for case, entry in (state.get('open') or {}).items()
            if owner_rules.one_account(entry['user'], user) and _counts(state, entry)}


def live(user, kind=None):
    """Whether a window for this kind (any kind without one) is open for this account."""
    return any(entry['kind'] == WINDOW and (kind is None or kind in entry['kinds']) for entry in _entries(user).values())


def set_up():
    """Whether the first owner has not confirmed yet: the first part of `quiet`, by itself. One record that somebody approved asks only
    this: no window silences it, whoever's it is (personal_told.py)."""
    state = ownership.readable()
    return bool(state) and not ownership.confirmed(state)


def quiet(actor=None):
    """Whether people get no message about what `actor` does now (owner, 27 December 2026: "exempt all this ethic stuff from implementation
    and migration phase"). For every module that tells a person: their record was read, their mailbox opened, they were chosen or taken
    off, their access changed, they were let into an area. Ask at the moment of the act, not when a message that waited goes out.

    `actor`: whose act it is, without one the signed-in account. Of an act that somebody approved it is who approved or did it by the
    module's own rule, never who only gains by it: an HR Head who opens a mailbox in an emergency is not made quiet by a window of others.

    True: (1) for everybody during set-up, until the first owner has confirmed on their phone; an owner who only stands in the site config
    has not. It never comes back: not by a server repair, a new owner or an update. (2) for an administrator while a window the owner
    opened for this very account is open. A record that cannot be read is no: people are told.

    It only leaves out messages to people. Everything is written down and sealed as always. Never ask it for: a warning about tampering;
    the owner's own account, phone or access; full rights left behind; the start and the end of a window, to the owner."""
    return set_up() or live(actor or frappe.session.user)


def live_for(user, doctype):
    return doctype in rules.KIND_OF and live(user, rules.KIND_OF[doctype]) or doctype == 'Employee' and live(user)


def live_roles(user, state=None):
    return {ROLES[kind] for entry in _entries(user, state).values() if entry['kind'] == WINDOW for kind in entry['kinds']}


def window_of(user):
    """Hook `admin_record_window`: the case that every line of the record carries while this account's window is open."""
    return next((case for case, entry in _entries(user).items() if entry['kind'] == WINDOW), None)


# ---------- the administrator asks and reads ----------

def _administrator(user):
    state = ownership.current()
    found = next((each for each in (state or {}).get('admins', ()) if owner_rules.one_account(each, user)), None)
    if not found or owner_rules.among(found, state['paused']) or user in ownership.SERVER:
        # Themselves: no administrator. Somebody they chose: no longer one.
        refuse('administrator_unknown', text=personal_texts.ONLY_ADMIN if user == frappe.session.user else None if user else personal_texts.GENERAL,
               name=ownership.full_name(user) if user else '')
    return found


def _at_the_computer():
    """An administrator on their own computer, signed in there with the key phone, as for `question`: never an app token, an API key, a session
    without that sign-in or a phone's browser. A session that somebody else got hold of asks for and reads nothing."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user = _administrator(frappe.session.user)   # first: who is none reads that, whatever they sit at
    computer_changes.require_admin_computer()
    return user


def _reason(reason):
    from erpnext_drive_integrations.custom_hr import computer_changes
    if not str(reason or '').strip():
        refuse('reason_needed', frappe.ValidationError)
    return computer_changes.typed_reason(reason)


def ask(record_type, record_name, reason):
    """An administrator asks to read one record. Nothing opens; who can answer is told."""
    from erpnext_drive_integrations.custom_hr import access, personal_who
    user = _at_the_computer()
    if not frappe.conf.get(ANSWERED):
        refuse('answers_not_ready')   # nobody could answer: no question that waits, and nobody is told
    reason = _reason(reason)
    record_type, record_name = str(record_type or '').strip(), str(record_name or '').strip()
    if record_type != 'Employee' and record_type not in rules.KIND_OF:
        refuse('record_type_not_personal', frappe.ValidationError)
    if not frappe.db.exists(record_type, record_name):
        _note('refused', record_type, record_name, None, code='record_not_found')   # whoever tries numbers learns which records there are
        refuse('record_not_found', frappe.ValidationError)
    if any(entry['kind'] == RECORD and (entry['type'], entry['name']) == (record_type, record_name) for entry in _entries(user).values()):
        refuse('case_waits_already', frappe.ValidationError)   # it is open for them already: nobody is asked twice
    if frappe.get_all(DOCTYPE, filters={'administrator': user, 'state': WAITING, 'record_type': record_type,
                                        'record_name': record_name}, pluck='name'):
        refuse('case_waits_already', frappe.ValidationError)
    if _is_the_owners(frappe.get_doc(record_type, record_name)):
        people = ownership.users()
        if not people:
            ownership.refuse('no_owner')
        if any(personal_who.same_person(each, user) for each in people):
            refuse('own_request')   # the owner asks for what only the owner answers: nobody else steps in
    else:
        people = [each for each in _heads() if access.works_here(each) and not personal_who.is_administrator(each)]
        if not people:
            refuse('no_hr_head', frappe.ValidationError)   # never the owner or an administrator in their place
    case = _write(kind=RECORD, state=WAITING, administrator=user, reason=reason, record_type=record_type, record_name=record_name)
    _step('asked', _row(case))
    _tell(people, 'notice_case_asked', name=ownership.full_name(user))
    _ring(case, people)
    return {'code': 'done', 'case': case}


def _ring(case, people, state=WAITING):
    """The alert on the phone of who answers, with its reminders, as for every other approval (notifications/service.py): it carries no name and
    says not what waits. Set-up does not silence it: it is the question itself. It never stops the question."""
    try:
        from erpnext_drive_integrations.notifications import rules as theirs
        from erpnext_drive_integrations.notifications import service
        service.notify(people, theirs.DECIDE, DOCTYPE, case, reason='approval', state=state)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The phones were not told of a question about a personal record')


def _ring_no_more(case, keep=None):
    """Nobody has to answer it any more, or only those in `keep`: the alert leaves the other phones."""
    try:
        from erpnext_drive_integrations.notifications import service
        service.resolve(DOCTYPE, case) if keep is None else service.close_others(DOCTYPE, case, keep)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='The alert of a question about a personal record was not taken away')


def _ring_who_answers(row):
    """Who may answer can change while a question waits: another HR Head, another owner."""
    from erpnext_drive_integrations.custom_hr import access
    try:
        people = [each for each in {*_heads(), *ownership.users()} if access.works_here(each) and not _why_not(row, each)]
    except (frappe.PermissionError, frappe.ValidationError):   # the sign-in service does not answer: all stays as it is
        return
    _ring_no_more(row.name, people)
    _ring(row.name, people)


def read(case):
    """The one record of an open case, as values: no files, pictures or passwords. Every read is written down, and at the first one the person is told."""
    from erpnext_drive_integrations.custom_hr import personal_told, personal_who
    user = _at_the_computer()
    entry = _entries(user).get(str(case or ''))
    if not entry or entry['kind'] != RECORD:
        _note('refused', None, None, case, code='case_closed')
        refuse('case_closed')
    if not frappe.db.exists(entry['type'], entry['name']):
        refuse('record_not_found', frappe.ValidationError)
    doc = frappe.get_doc(entry['type'], entry['name'])
    if entry.get('by') != 'owner' and _is_the_owners(doc):   # it changed, or somebody became an HR Head: this yes was not the owner's
        _hold(case)
        _end(case, 'changed')
        _note('refused', entry['type'], entry['name'], case, code='case_closed')
        frappe.db.commit()   # the refusal undoes the request, and nothing else was written in it
        refuse('case_closed')
    whose = personal_who.whose(doc)
    _note('open', entry['type'], entry['name'], case, whose=whose, by=ownership.full_name(entry['approver']))
    personal_told.first_read(case, _row(case), doc)
    return {'code': 'done', 'case': case, 'record_type': entry['type'], 'record_name': entry['name'], 'whose': whose,
            **_ends(ownership.when(entry['until'])), 'fields': _values(doc)}


def _ends(until):
    """When it ends, for a computer: the moment with its zone, and the seconds left, so that a wrong clock there counts right."""
    return {'until': until.astimezone(ownership.zone()).isoformat(timespec='seconds'),
            'left_s': max(0, int((until - ownership.now()).total_seconds()))}


def _values(doc, inside=True):
    shown = []
    for field in frappe.get_meta(doc.doctype).fields:
        value = doc.get(field.fieldname)
        if field.fieldtype in NOT_SHOWN or value in (None, '', []) or field.fieldname in ('amended_from', 'naming_series'):
            continue
        if field.fieldtype in ('Table', 'Table MultiSelect'):
            if inside:
                shown.append({'label': field.label or field.fieldname, 'rows': [_values(row, False) for row in value]})
            continue
        shown.append({'label': field.label or field.fieldname, 'value': str(value)})
    return shown


def mine():
    """An administrator's own questions and windows, newest first. `until` and `left_s` for what is open now, else null; `closed_by`: `you`,
    `other` (with `closed_by_name`: who refused or ended it) or `system` (its time was over, or it became the owner's to answer)."""
    user = _at_the_computer()
    entries, found = _entries(user), []
    for row in _rows({'administrator': user}, [*FIELDS, 'closed_by']):
        ends = _ends(ownership.when(entries[row.name]['until'])) if row.name in entries else {'until': None, 'left_s': None}
        found.append(_public(row) | ends | _closed_by(row, user))
    return {'cases': found}


def _closed_by(row, user):
    if row.state not in (REFUSED, ENDED):
        return {'closed_by': None, 'closed_by_name': None}
    if row.closed_because not in ('refused', 'withdrawn', 'finished') or not row.closed_by or row.closed_by in ownership.SERVER:
        # Whose request or job came upon it first is written there: nobody's act.
        return {'closed_by': 'system', 'closed_by_name': None}
    if owner_rules.one_account(row.closed_by, user):
        return {'closed_by': 'you', 'closed_by_name': None}
    return {'closed_by': 'other', 'closed_by_name': ownership.full_name(row.closed_by)}


# ---------- who answers for one record ----------

def _is_the_owners(doc):
    """Whether the owner alone answers for this record: it is about the owner, or about somebody with the role HR Head."""
    from erpnext_drive_integrations.custom_hr import personal_who
    return personal_who.is_about(doc, [*ownership.users(), *_heads()])


def _why_not(row, user):
    """The code of why this person does not answer this question, or None when they do. Asked anew at every step: roles and records
    change while it waits."""
    from erpnext_drive_integrations.custom_hr import access, personal_who
    if row.kind != RECORD:
        return 'case_closed'   # a window is never opened by an answer
    if not frappe.db.exists(row.record_type, row.record_name):
        return 'record_not_found'
    by_owner = _is_the_owners(frappe.get_doc(row.record_type, row.record_name))
    if by_owner and not access.is_owner(user):
        return 'owner_only'
    if not by_owner and not (access.is_hr_head(user) and access.works_here(user)):
        return 'hr_head_only'
    if personal_who.same_person(user, row.administrator):
        return 'own_request'
    if not by_owner and personal_who.is_administrator(user):
        return 'administrator_no_approval'
    return None


def _may_answer(row, user):
    code = _why_not(row, user)
    if code:
        (ownership.refuse if code == 'owner_only' else refuse)(code)


def waiting():
    """For the owner: the questions they answer, all that is open, and which roles of administrators wait (personal_roles). For an
    HR Head: the questions they answer and the single cases that are open. `whose`: the person's name, only for who answers that row. `messages`: who was not told yet that their record was opened."""
    from erpnext_drive_integrations.custom_hr import access, personal_told, personal_who
    state, user = ownership.current() or {}, frappe.session.user
    owner = access.is_owner()
    if not owner and not access.is_hr_head(user):
        ownership.refuse('owner_only')
    if not owner and personal_who.is_administrator(user):
        refuse('administrator_no_approval')
    # What is open is what the sealed record says now: a row whose time is over leaves the list here, and `tick` closes it.
    counts = {case for case, entry in (state.get('open') or {}).items() if _counts(state, entry)}
    opened = [row for row in _rows({'state': OPEN}) if row.name in counts and (owner or row.kind == RECORD)]
    found = {'messages': personal_told.waiting(user, owner), 'waiting': [_named(row) | {'person_is': personal_told.person_is(row)} for row in _rows({'state': WAITING}) if not _why_not(row, user)],
             'open': [(_public(row) | {'whose': None} if _why_not(row, user) else _named(row)) | {'may_end': _may_end(row, user)} for row in opened], 'minutes': _minutes(),
             'roles': {}, 'kinds': [], 'days': None, 'most_days': None}
    if owner:
        found.update(roles={each: list(roles) for each, roles in (state.get('waiting') or {}).items()}, kinds=list(rules.KINDS),
                     days=_days(None), most_days=_most())
    return found


def decide(case, approve, hold_back=None):
    """The signed answer to a question for one record. `hold_back`: why the person should not be told yet (personal_told)."""
    ownership.signed()
    ownership.current()   # a record that cannot be read is its own refusal
    return _decide(case, approve, hold_back)


def _decide(case, approve, hold_back=None):
    from erpnext_drive_integrations.custom_hr import access
    row = _locked(case)
    if row.state != WAITING:
        refuse('case_closed')
    _may_answer(row, frappe.session.user)
    if not approve:
        _close(row, REFUSED, 'refused')
        _step('refused', row)
        if not set_up():
            _tell([row.administrator], 'notice_case_refused')
        return {'code': 'done', 'case': row.name, 'state': REFUSED}
    return _open(row, {'user': _administrator(row.administrator), 'kind': RECORD, 'type': row.record_type, 'name': row.record_name,
                       'by': 'owner' if access.is_owner() else 'hr_head', 'approver': frappe.session.user},
                 datetime.timedelta(minutes=_minutes()), 'notice_case_opened', hold_back)


def open_window(user, kinds, days, reason):
    """The owner's signed call on the phone."""
    ownership.signed_owner()
    return _open_window(*_window(user, kinds, days), _reason(reason))


def _minutes():
    """How long an approved record stays open."""
    from erpnext_drive_integrations.custom_hr import presence
    return min(60, int(presence.setting('personal_case_minutes')))


def _most():
    from erpnext_drive_integrations.custom_hr import presence
    return min(MOST_DAYS, int(presence.setting('personal_window_most_days')))


def _days(days):
    """The days asked for; without a number the standard ones."""
    from erpnext_drive_integrations.custom_hr import presence
    if days in (None, ''):
        return min(_most(), int(presence.setting('personal_window_days')))
    if not str(days).isdigit() or not 1 <= int(days) <= _most():
        refuse('days_not_allowed', frappe.ValidationError, most=_most())
    return int(days)


def _chosen(kinds):
    """The kinds of a window, in their own order: the one way to read them, so that the phone shows exactly what is opened. An empty or
    unknown one is refused."""
    kinds = [each.strip() for each in (kinds.split(',') if isinstance(kinds, str) else kinds or [])]
    if not kinds or set(kinds) - set(rules.KINDS):
        refuse('kinds_needed', frappe.ValidationError)
    return [kind for kind in rules.KINDS if kind in kinds]


def _window(user, kinds, days):
    kinds = _chosen(kinds)
    user = _administrator(user)
    if live(user):
        refuse('window_open_already', name=ownership.full_name(user))   # it never extends: the owner ends it first
    return user, kinds, _days(days)


def _open_window(user, kinds, days, reason):
    case = _write(kind=WINDOW, state=WAITING, administrator=user, reason=reason, data_kinds=', '.join(kinds), days=days)
    return _open(_locked(case), {'user': user, 'kind': WINDOW, 'kinds': kinds}, datetime.timedelta(days=days), 'notice_window_opened')


def _open(row, entry, lasts, notice, hold_back=None):
    from erpnext_drive_integrations.custom_hr import personal_told, personal_who
    until = ownership.now() + lasts
    with ownership.change() as state:
        if entry['kind'] == WINDOW and any(each['kind'] == WINDOW for each in _entries(entry['user'], state).values()):
            refuse('window_open_already', name=ownership.full_name(entry['user']))
        state.setdefault('open', {})[row.name] = dict(entry, until=until.isoformat())
        if entry['kind'] == WINDOW:
            _put_roles(entry['user'], live_roles(entry['user'], state))
        else:
            personal_told.begins(state, row, until.isoformat(), personal_who.whose(frappe.get_doc(row.record_type, row.record_name)))
            if hold_back:
                personal_told.hold_back(state, row, hold_back)
    frappe.db.set_value(DOCTYPE, row.name, {'state': OPEN, 'opened_at': frappe.utils.now_datetime(), 'opened_by': frappe.session.user,
                                            'ends_at': ownership.shown(until.isoformat())})
    if row.kind == RECORD:
        _ring_no_more(row.name)
    _step('opened', row, ownership.shown(until.isoformat()))
    if hold_back:
        personal_told.ring(row.name)
    if row.kind == WINDOW:
        _tell([entry['user']], notice, **_window_words(row, until, entry['kinds']))
    elif not set_up():
        _tell([entry['user']], notice, minutes=int(lasts.total_seconds() // 60))
    return {'code': 'done', 'case': row.name, 'state': OPEN, 'until': ownership.shown(until.isoformat())}


def _window_words(row, until, kinds):
    """For the agreed sentences about a window: whose, until which day, and which kinds."""
    until = until.astimezone(ownership.zone())
    return {'name': ownership.full_name(row.administrator), 'day': f'{until.day} {until:%B}', 'kinds': _named_kinds(kinds)}


def _what(row):
    return f'{row.record_type} {row.record_name}' if row.kind == RECORD else f'the records {row.data_kinds}'


def _step(step, row, more='', reason=None):
    """Each step of a question, with its reason: asked, refused, opened, ended; hold_asked, held, released, told (personal_told). A line in the owner's log and a sealed one in the
    record of what administrators do, under the administrator it is about; `by`: who did it. No sentence of the weekly report."""
    actor = frappe.session.user
    ownership.record(f'{row.administrator}: {step} {_what(row)}' + (f' ({more})' if more else ''), reason or row.reason)
    _note('case', row.record_type, row.record_name, row.name, code=step, user=row.administrator, reason=reason or row.reason, more=more or None,
          by=None if actor in ownership.SERVER else ownership.full_name(actor))


# ---------- the end ----------

def _may_end(row, user):
    """The one answer for `finish` and for `may_end` of the list."""
    from erpnext_drive_integrations.custom_hr import access
    if access.is_owner(user):
        return True
    if owner_rules.one_account(row.administrator, user):
        state = ownership.current() or {}
        return owner_rules.among(user, state.get('admins') or ()) and not owner_rules.among(user, state.get('paused') or ())
    return not _why_not(row, user)


def finish(case):
    """The owner, who answers for this record, or the administrator it was opened for, ends it. It only takes something away: no
    signature."""
    row = _locked(case)
    if not _may_end(row, frappe.session.user):
        refuse('case_unknown')
    if row.state == WAITING:
        _close(row, ENDED, 'withdrawn')
        _step('ended', row, 'withdrawn')
    elif row.state == OPEN:
        _end(row.name, 'finished')
    return {'code': 'done', 'case': row.name, 'state': _row(row.name).state}


def _end(case, because):
    from erpnext_drive_integrations.custom_hr import personal_told
    with ownership.change() as state:
        personal_told.ends(state, case)
        entry = (state.get('open') or {}).pop(case, None)
        if entry and entry['kind'] == WINDOW:
            _put_roles(entry['user'], live_roles(entry['user'], state))
    row = _row(case)
    if entry and entry['kind'] == RECORD:
        personal_told.ring(case)
    if row and row.state == OPEN:
        _close(row, ENDED, because)
    if entry:
        if row:
            _step('ended', row, because)
        else:
            ownership.record(f'{entry["user"]}: ended a case whose row is gone ({because})')
        if entry['kind'] == WINDOW:
            # Once: only who took the entry out of the record, under its lock, comes here.
            _tell([entry['user']], 'notice_window_ended')
            _tell(_heads(), 'notice_window_check', name=ownership.full_name(entry['user']))


def _heads():
    """Every HR Head who still works here."""
    return [user for user in frappe.get_all('Has Role', filters={'role': rules.HEAD, 'parenttype': 'User'}, pluck='parent') or [] if _works_here(user)]


def _works_here(user):
    """It never stops the end of a window: whoever cannot be looked up is told."""
    from erpnext_drive_integrations.custom_hr import access, request_log
    try:
        return access.works_here(user)
    except Exception as error:  # noqa: BLE001
        if request_log.undone(error):
            raise
        frappe.log_error(title='Whether an HR Head still works here could not be read')
        return True


def over(user=None):
    """The cases whose time is up, or whose person is no administrator any more or paused."""
    state = ownership.readable()
    return [] if not state else [case for case, entry in (state.get('open') or {}).items()
                                 if (user is None or owner_rules.one_account(entry['user'], user)) and not _counts(state, entry)]


def tick():
    """Every ten minutes: what is over ends. Also a window role that no open window explains, and a question nobody answered. Each case, account and
    question is a step by itself (`_alone`): one that fails stops no other."""
    from erpnext_drive_integrations.custom_hr import personal_told
    setattr(frappe.local, FAILING, [])
    for case in _alone('the windows that are over', over) or ():
        _alone(f'the end of case {case}', lambda: _end_when_over(case))
    for user in _alone('the accounts with a window role', _with_window_roles) or ():
        _alone('the window roles of one account', lambda: _right_roles(user))
    for row in _alone('the questions that wait', lambda: _rows({'state': WAITING})) or ():
        _alone(f'the question of case {row.name}', lambda: _still_waits(row))
    personal_told.tidy()
    _alone('the reminder to confirm as the owner', _remind_to_confirm)
    _alone('the look at what failed', _tell_what_keeps_failing)


def _tell_what_keeps_failing():
    """One line in the Error Log when a step has failed at every run for an hour; a run in which it works starts the hour anew. The cache forgets
    after three runs that did not come, and when it is emptied: then the hour starts again too. The alert for the operator (`app_settings.alert`)
    waits for its words: the owner has not seen them yet."""
    now, before = frappe.utils.now_datetime(), frappe.cache.get_value(FAILING) or {}
    failing = {}
    for what in getattr(frappe.local, FAILING):
        since, written = before.get(what) or (now.isoformat(), False)
        if not written and now - frappe.utils.get_datetime(since) >= datetime.timedelta(minutes=FAILS_MINUTES):
            written = True
            frappe.log_error(title='A step of the ten-minute job for personal data has failed for an hour', message=f'{what}: at every run since {since}')
        failing[what] = [since, written]
    frappe.cache.set_value(FAILING, failing, expires_in_sec=1800)


def _end_when_over(case):
    _hold(case)   # the first statement of its transaction (`_alone`): it waits its turn, and what is read after it is the newest
    if case not in over():
        return
    entry = ownership.readable()['open'][case]
    if entry['kind'] == WINDOW:
        # First, while nothing of the record is changed yet (see `ownership.change`: should something commit inside, nothing is written over).
        _right_roles(entry['user'])
    with ownership.change():   # around all of it: one change
        _end(case, 'time')


def _with_window_roles():
    return sorted({row['parent'] for row in frappe.get_all(
        'Has Role', filters={'role': ['in', sorted(ROLES.values())], 'parenttype': 'User'}, fields=['parent', 'role']) or [] if row['role'] in ROLES.values()})


def _right_roles(user):
    held = {row['role'] for row in frappe.get_all('Has Role', filters={'parent': user, 'parenttype': 'User'}, fields=['parent', 'role']) or []}
    if held & set(ROLES.values()) != live_roles(user):
        # Saving the account can change the record too: one change. A record that cannot be read keeps no role alive.
        with ownership.change() if ownership.readable() else contextlib.nullcontext():
            _put_roles(user, live_roles(user))


def _still_waits(row):
    if frappe.utils.get_datetime(row.creation) < frappe.utils.now_datetime() - datetime.timedelta(days=WAITS_DAYS):
        row = _locked(row.name)
        if row.state == WAITING:   # else somebody has just answered
            _close(row, ENDED, 'time')
            _step('ended', row, 'time')
    elif row.kind == RECORD:
        _ring_who_answers(row)


def _alone(what, step):
    """One step of the ten-minute job by itself, in a transaction of its own: its locks go before the next one takes its first, or the job would
    hold the record while it waits for the next case, and whoever ends that case holds it and waits for the record. When it fails, also because
    the database gave it up, what it wrote is undone, a line says so without any name, and the next one runs. It answers what the step answers."""
    frappe.db.commit()
    ownership.forget()
    try:
        answer = step()
        frappe.db.commit()
        return answer
    except Exception as error:  # noqa: BLE001 - tried again in ten minutes
        frappe.db.rollback()   # a copy of the record that waits for the commit goes with it
        ownership.forget()
        getattr(frappe.local, FAILING, []).append(what)
        frappe.log_error(title='A step of the ten-minute job for personal data failed', message=f'{what}: {type(error).__name__}')
        frappe.db.commit()
        return None


def _remind_to_confirm():
    """While nobody has confirmed as the owner, set-up has no end (`quiet`): every REMIND_DAYS the person named to be the owner, or who stands in
    the site config, hears of it, and the operator in the inbox of alerts."""
    from erpnext_drive_integrations.custom_hr import app_settings
    codes, state = ('notice_owner_confirm', 'alert_no_owner', 'alert_no_owner_detail'), ownership.readable()
    if not state or not personal_texts.agreed(*codes):
        return
    title, detail = (personal_texts.text(code) for code in codes[1:])
    if state['owner']:
        if state.get('reminded'):
            app_settings.alert(NO_OWNER_ALERT, title, detail, state='resolved')
            with ownership.change() as kept:
                kept['reminded'] = None
        return
    since = state.get('reminded') or state.get('made')
    if since and ownership.now() - ownership.when(since) < datetime.timedelta(days=REMIND_DAYS):
        return
    with ownership.change() as kept:
        if kept.get('reminded') != state.get('reminded') or kept['owner']:
            return   # another run of this job was first, or the owner has just confirmed
        kept['reminded'] = ownership.now().isoformat()
        if since:   # else the weeks are counted from now
            named = ownership._named(state)
            ownership.tell([named['user']] if named else ownership.users(), codes[0], line=personal_texts.text(codes[0]))
            app_settings.alert(NO_OWNER_ALERT, title, detail)


def before_work():
    """auth_hooks and before_job: a window that is over ends before anything else of this person runs. Nothing of the request has
    been written yet, so this is saved on its own; if it cannot be, nothing runs."""
    _session_stands()
    from erpnext_drive_integrations.custom_hr import request_log
    user = frappe.session.user
    if user in (None, '', *ownership.SERVER):
        return
    for tries_left in (2, 1, 0):
        try:
            ownership.at_the_start()
            if _end_what_is_over(user):
                frappe.db.commit()
                ownership.right_cache(user, set(ROLES.values()) - live_roles(user))   # after it: the commit has the cache cleared once more
            return
        except Exception as error:  # noqa: BLE001
            meanwhile = getattr(frappe, 'TimestampMismatchError', None)   # the account was saved by who ends it, after this call's first look
            if not tries_left or not (request_log.undone(error) or meanwhile and isinstance(error, meanwhile)):
                raise
            # Somebody else ends it at this moment. Nothing of the request is lost: look again, from the start.
            frappe.db.rollback()
            ownership.forget()
            frappe.clear_messages()
            frappe.local.response.pop('code', None)


def _end_what_is_over(user):
    ended = sorted(over(user))
    # A role that no open window explains, also because the owner record cannot be read: it comes off all the same.
    left = set(frappe.get_roles(user)) & set(ROLES.values()) - live_roles(user)
    for case in ended:
        _hold(case)
    if left:
        _right_roles(user)
    for case in ended:
        _end(case, 'time')
    return bool(ended or left)


def _session_row(kept):
    """`kept`: the hash under which Frappe stores the session."""
    table = frappe.qb.DocType('Sessions')
    return frappe.qb.from_(table).select(table.user).where(table.sid == kept).limit(1).run()


def _session_stands():
    """A session that was ended stays ended. Frappe asks the table only when its cache does not know a session, and a request that was under way
    while the session was ended writes it back into the cache when it is done (`Session.update`), minutes later perhaps. So the row is asked for
    at every request that came with a session cookie: no list of ended sessions, and nothing that depends on the moment."""
    session = getattr(frappe.local, 'session_obj', None)
    sid = getattr(session, 'sid', None)
    if not sid or sid == 'Guest' or getattr(frappe.session, 'sid', None) != sid:   # a token or a key signed this call: no session of Frappe's
        return
    from frappe.sessions import hash_sid
    kept = hash_sid(sid)
    if _session_row(kept):
        return
    frappe.cache.hdel('session', kept)
    frappe.local.response['session_expired'] = 1
    raise frappe.AuthenticationError('Your SSO session has ended. Sign in again.')   # the sentence of portal/sso.py for the same


def _hold(case):
    """Everybody who ends a window locks in this order: the case, the owner record, the account. Else two of them wait for each other."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        frappe.db.get_value(DOCTYPE, case, 'name', for_update=True)
    except request_log._busy():
        request_log.in_progress()


def before_job(method=None, kwargs=None, transaction_type=None, **_more):
    before_work()


def guard_import(doc, method=None):
    """validate of every personal type: an import started in a window writes nothing more once it is over. The owner record is read
    anew at every row, because the import runs for a long time in one job."""
    if not frappe.flags.get('in_import'):
        return
    user = frappe.session.user
    if set(frappe.get_roles(user)) & set(ROLES.values()):
        ownership.forget()
        if not live_for(user, doc.get('doctype')):
            refuse('window_closed')


def _put_roles(user, roles):
    """Exactly these window roles on the account."""
    from erpnext_drive_integrations.custom_hr import administrators
    if not frappe.db.exists('User', user):
        return
    doc = frappe.get_doc('User', user)
    doc.set('roles', [row for row in doc.get('roles') or [] if row.get('role') not in ROLES.values()])
    for role in sorted(roles):
        doc.append('roles', {'role': role})
    ownership.sessions_end(user)
    with administrators._authority():
        doc.save(ignore_permissions=True)


# ---------- the question on a computer ----------

def question(case=None, user=None, kinds=None, days=None, reason=None):
    """The answer starts on the person's own computer: the QR code of a change that the app confirms. For a case by who answers it, for
    a new window by the owner."""
    from erpnext_drive_integrations.custom_hr import access, computer_changes
    person, record = computer_changes.require_admin_computer(heads=bool(case), owner=True)
    ownership.current()
    if not case and not access.is_owner(person):
        ownership.refuse('owner_only')
    if case:
        row = _locked(case)
        if row.state != WAITING:
            refuse('case_closed')
        _may_answer(row, person)
        _administrator(row.administrator)
        reason = row.reason
    else:
        reason = _reason(reason)
        user, kinds, days = _window(user, kinds, days)
        row = _locked(_write(kind=WINDOW, state=WAITING, administrator=user, reason=reason, data_kinds=', '.join(kinds), days=days))
    return computer_changes.keep(person, record, PAGE, row.name, '', _asked(row), reason)


def _asked(row):
    """What the phone shows as the new value, and what the signature then covers."""
    who = f'{ownership.full_name(row.administrator)} ({row.administrator})'
    if row.kind == RECORD:
        person = None
        if frappe.get_meta(row.record_type).has_field('employee_name'):
            person = frappe.db.get_value(row.record_type, row.record_name, 'employee_name')
        return '\n'.join([who, f'{row.record_type}: {row.record_name}' + (f' ({person})' if person else '')])
    return '\n'.join([who, _named_kinds(_chosen(row.data_kinds)), f'{row.days} day' + 's' * (int(row.days) != 1)])


def _named_kinds(kinds):
    return ', '.join(personal_texts.KINDS[kind] for kind in kinds)


def about(change):
    """`computer_changes.show`: (label, default, range)."""
    row = _row(change.setting_key)
    if not row or row.state != WAITING or _asked(row) != change.new_value:
        from erpnext_drive_integrations.custom_hr import admin_phone
        admin_phone.refuse_changed()
    # Agreed words only: the title of the owner's page, or the first sentence of the message about the question.
    return personal_texts.WINDOW_TITLE if row.kind == WINDOW else personal_texts.text(
        'notice_case_asked', name=ownership.full_name(row.administrator)).split('. ')[0] + '.', '', None


def heading(change):
    """`computer_changes.show`: what stands above the question; None until its text is agreed."""
    row = _row(change.setting_key)
    code = None if not row else 'heading_case_read' if row.kind == RECORD else 'heading_window_open'
    return personal_texts.text(code) if code and personal_texts.agreed(code) else None


def line(change):
    """`computer_changes.show`: a window in one sentence ("Ravi may ..."), its reason beside it; None for a record and until it is agreed."""
    row = _row(change.setting_key)
    if not row or row.kind != WINDOW or not personal_texts.agreed('line_window_open'):
        return None
    return personal_texts.text('line_window_open', **_window_words(row, ownership.now() + datetime.timedelta(days=int(row.days)), _chosen(row.data_kinds)))


def choices():
    """The page "Open a window for data moving" (www/data-window.html), for the owner alone on their own computer: whom and what they
    can choose, and which windows are open."""
    from erpnext_drive_integrations.custom_hr import access, administrators, computer_changes
    person, _record = computer_changes.require_admin_computer(owner=True)
    if not access.is_owner(person):
        ownership.refuse('owner_only')
    state = ownership.current()
    return {'administrators': sorted(({'user': user, 'full_name': ownership.full_name(user)} for user in administrators.active(state)),
                                     key=lambda each: (each['full_name'].lower(), each['user'])),
            'kinds': list(rules.KINDS), 'days': _days(None), 'most_days': _most(),
            'open': [{'case': case, 'user': entry['user'], 'until': ownership.shown(entry['until'])}
                     for case, entry in (state.get('open') or {}).items() if entry['kind'] == WINDOW and _counts(state, entry)]}


def may_answer(user):
    """`bootstrap`: whether the app shows this person the entry for these questions: the owner, and an HR Head who is no administrator
    under any account. A hint: every call asks again. The start waits for no other service, so an administrator of the sign-in service
    is known here by what the owner approved. Anything not known is a no."""
    from erpnext_drive_integrations.custom_hr import access, personal_who
    try:
        return access.is_owner(user) or access.is_hr_head(user) and access.works_here(user) and not personal_who.is_administrator(
            user, live=False)
    except (frappe.PermissionError, ValueError):
        return False


def approve(change, user, note):
    """`computer_changes.confirm`, after the person, the phone, the signature and the question were checked."""
    from erpnext_drive_integrations.custom_hr import access
    ownership.current()
    row = _locked(change.setting_key)
    if row.kind != RECORD and not access.is_owner(user):
        ownership.refuse('owner_only')
    about(change)
    if row.kind == RECORD:
        _decide(row.name, True)
    else:
        user, kinds, days = _window(row.administrator, row.data_kinds, row.days)
        _open(row, {'user': user, 'kind': WINDOW, 'kinds': kinds}, datetime.timedelta(days=days), 'notice_window_opened')
    return {'code': 'done', 'page': change.setting_page, 'key': change.setting_key, 'value': change.new_value}


# ---------- a site without an owner ----------

def guard_new_site(doc, method=None):
    """before_insert of every personal type and of an import of one: until the owner is confirmed, no administrator brings personal
    records in, and neither does the built-in account. An HR Head does, also one who is an administrator (that role stays until the owner
    has confirmed: personal_roles.affected), and so do commands on the server."""
    from erpnext_drive_integrations.custom_hr import access, administrators
    user = frappe.session.user
    if administrators._may() or getattr(frappe.local, 'request', None) is None and not frappe.flags.get('in_import'):
        return
    about = doc.get('reference_doctype') if doc.get('doctype') == 'Data Import' else doc.get('doctype')
    if about not in rules.RIGHTS or (doc.get('flags') or {}).get('ignore_permissions') or administrators.built_in_closed():
        return   # not personal; our own code, which has its own rules; or a site with an owner
    if user == 'Administrator' or access.ADMIN_ROLE in set(frappe.get_roles(user)) and not access.is_hr_head(user):
        if doc.get('doctype') != 'Data Import' and doc.get('employee') and user != 'Administrator':
            from erpnext_drive_integrations.custom_hr import personal_data
            if doc.get('employee') in personal_data.own_employees(user):
                return   # their own leave
        refuse('owner_needed')


# ---------- Frappe's template with records in it ----------

@frappe.whitelist()
def download_template(doctype, export_fields=None, export_records=None, export_filters=None, file_type='CSV'):
    """Frappe's import template can carry every record of the type and asks only for the right to read it: here also for the
    right to export, where the type is personal."""
    from frappe.core.doctype.data_import.data_import import download_template as original
    if doctype in rules.RIGHTS and export_records != 'blank_template' and not frappe.has_permission(doctype, 'export'):
        refuse('export_not_allowed')
    return original(doctype, export_fields, export_records, export_filters, file_type)


# ---------- rights of the window's roles ----------

def setup():
    """After every migrate, after `personal_data.setup`."""
    from erpnext_drive_integrations.custom_hr import personal_data
    for role in ROLES.values():
        if not frappe.db.exists('Role', role):
            frappe.get_doc({'doctype': 'Role', 'role_name': role, 'desk_access': 1}).insert(ignore_permissions=True)
    for kind, types in {**rules.KINDS, 'employees': rules.KINDS['employees'] + rules.WORK}.items():
        for doctype in types:
            if frappe.db.exists('DocType', doctype):
                meta = frappe.get_meta(doctype)
                allowed = [right for right in ALLOWED if (right != 'submit' or meta.is_submittable) and (right != 'import' or meta.allow_import)]
                personal_data._only(doctype, ROLES[kind], 0, allowed)
    personal_data._only('Employee', ROLES['employees'], 0, ('read', 'write', 'create', 'import'))
    personal_data._only('Employee', ROLES['employees'], rules.PERSONAL_LEVEL, ('read', 'write'))
    personal_data._only('Employee', ROLES['leave'], 0, ('read',))
    personal_data._only('Employee', ROLES['pay'], 0, ('read', 'write', 'import'))
    personal_data._only('Employee', ROLES['pay'], rules.PAY_LEVEL, ('read', 'write'))


# ---------- one row ----------

FIELDS = ['name', 'kind', 'state', 'administrator', 'reason', 'record_type', 'record_name', 'data_kinds', 'days', 'opened_at', 'ends_at',
          'closed_because', 'closed_at', 'creation']


def _write(**values):
    doc = frappe.get_doc(dict(values, doctype=DOCTYPE))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    return doc.name


def _row(case):
    return frappe.db.get_value(DOCTYPE, str(case or ''), FIELDS, as_dict=True)


def _locked(case):
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        row = frappe.db.get_value(DOCTYPE, str(case or ''), FIELDS, as_dict=True, for_update=True)
    except request_log._busy():
        request_log.in_progress()
    if not row:
        refuse('case_unknown')
    return row


def _rows(filters, fields=None):
    return frappe.get_all(DOCTYPE, filters=filters, fields=fields or FIELDS, order_by='creation desc', limit=100)


def _public(row):
    return {key: str(row.get(key)) if key in ('opened_at', 'ends_at', 'closed_at', 'creation') and row.get(key) else row.get(key)
            for key in FIELDS} | {'administrator_name': ownership.full_name(row.get('administrator'))}


def _named(row):
    from erpnext_drive_integrations.custom_hr import personal_who
    return _public(row) | {'whose': personal_who.whose(frappe.get_doc(row.record_type, row.record_name))}


def _close(row, state, because):
    frappe.db.set_value(DOCTYPE, row.name, {'state': state, 'closed_because': because, 'closed_at': frappe.utils.now_datetime(),
                                            'closed_by': frappe.session.user})
    if row.kind == RECORD and row.state == WAITING:
        _ring_no_more(row.name)


def say(people, code, **values):
    """`_tell`, for other modules."""
    _tell(people, code, **values)


def _tell(people, code, **values):
    """The bell of the ERP; the notice names no record and nobody whose data it is. It never stops what it tells of. Nothing is sent while
    its text is not agreed: a person never reads a code."""
    if not personal_texts.agreed(code):
        return
    from erpnext_drive_integrations.custom_hr import request_log
    for user in sorted({str(each) for each in people if each and each not in ownership.SERVER}):
        try:
            if frappe.db.get_value('User', user, 'enabled'):
                frappe.get_doc({'doctype': 'Notification Log', 'subject': owner_rules.bell(personal_texts.text(code, **values)), 'for_user': user,
                                'type': 'Alert'}).insert(ignore_permissions=True)
        except Exception as error:  # noqa: BLE001
            if request_log.undone(error):
                raise
            frappe.log_error(title='A notice about a personal data case was not sent')


def _note(kind, doctype, name, case, code=None, **more):
    """One line in the record of what administrators do (admin_record)."""
    try:
        from erpnext_drive_integrations.admin_record import rules as theirs
        from erpnext_drive_integrations.admin_record import service
    except ImportError:
        return
    service.note(kind, theirs.PRIVATE.get(doctype) or ('personnel' if doctype else 'other'), 
                 'personal_data_case' if kind == 'case' else 'personal_data_read', doctype, name, code=code, case=case, **more)
