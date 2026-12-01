"""Request IDs on the app's saves (P103; owner, 27 November 2026).

The app gives every save one request ID, which is also its tracking number. The calls that make a record already
keep it on the record (`request_id` and `capture_id` on Field Attendance Entry). The calls that only change one
(`submit`, `self_check_out`, `verify`, `review`, `review_many`) had none and were repeat-safe only through the
record's state. `once` gives them the same promise: a call sent twice with the same ID is carried out once, and
the second answer is the first one.

`status` is "what happened to my request ID": for the signed-in person's own IDs only.

A call without an ID works as before, so an older app is not turned away.
"""
import json
import re

import frappe

LOG = 'App Request'
ENTRY = 'Field Attendance Entry'
ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
KEEP_DAYS = 90
USED = 'This request identifier is already used.'
IN_PROGRESS = 'This request is still being carried out. Wait a moment and send it again.'


def clean(request_id):
    """The ID as text; None when the caller sent none; refused when it is not an ID."""
    if request_id is None or request_id == '':
        return None
    if not isinstance(request_id, str) or not ID.fullmatch(request_id):
        refuse('The request identifier is not valid.', 'request_id_invalid')
    return request_id


def answer(result, request_id, repeated=False):
    """The call's own answer with the ID in it. A list (`review_many`) is wrapped, since a list has no place for it."""
    out = dict(result) if isinstance(result, dict) else {'results': result}
    out['request_id'] = request_id
    if repeated:
        out['repeated'] = True
    return out


def refuse(message, code, exc=None):
    """Refuse with the sentence and, beside it in the answer, a `code` the app can tell apart without reading the
    sentence (P157; the same as attendance's `service.stop` and the face calls' `face_service.refuse`)."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    if exc:
        frappe.throw(message, exc)
    frappe.throw(message)


def in_progress():
    """The first call with this ID has not finished: the app waits a moment and sends the same call again (409, like
    a conflict; nothing was done by this call)."""
    refuse(IN_PROGRESS, 'in_progress', frappe.DuplicateEntryError)


def _busy():
    """The database's "another call holds this row" errors: the wait for the first call's lock ran out
    (`innodb_lock_wait_timeout`), or the database broke a lock cycle among several repeats. Looked up when needed, so
    a test's small fake Frappe without them still works."""
    return tuple(error for error in (getattr(frappe, 'QueryTimeoutError', None),
                                     getattr(frappe, 'QueryDeadlockError', None)) if error)


def _earlier(method, request_id, user, current=False):
    """The answer the first call with this ID got, or None when there was none. An ID belongs to the person and
    the call that used it first: nobody learns from an ID what someone else did.

    `current` (P157) is a locking read. Under MariaDB's InnoDB, at REPEATABLE READ, a plain read answers from the
    snapshot the transaction took at its first read, early in the request: a row another call committed after that
    is not seen by it, however often it is read again. A locking read is the exception InnoDB makes: it reads the
    newest committed row, and waits while another transaction still holds that row. It is a shared lock
    (`LOCK IN SHARE MODE`), not `FOR UPDATE`: InnoDB's duplicate-key error has already left this call holding a
    shared lock on the row, and several repeats each upgrading theirs to an exclusive lock would deadlock one another;
    shared locks do not conflict among themselves. (READ COMMITTED would see the row too, but a running transaction
    cannot change its isolation, and a second connection would not wait for the first call's lock.) The plain read
    stays first, because a locking read of an ID nobody used yet locks the gap in the index, and two first calls
    holding the same gap deadlock on their inserts.

    MariaDB 11.6 and later (we run 11.8) switch `innodb_snapshot_isolation` on by default: a locking read (and a
    write) that meets a row changed after the snapshot is then refused ("Record has changed since last read", which
    Frappe raises as QueryDeadlockError) instead of reading the newest row. The resend is
    then answered `in_progress`, having done nothing, and the request is rolled back; the app's next resend
    is a new transaction whose snapshot already holds the first call's row, and its plain read gives the first
    answer. Either way a resend is never carried out twice and never refused as "already used"."""
    try:
        if current:
            rows = frappe.db.sql(f'SELECT `user`, `method`, `outcome` FROM `tab{LOG}` WHERE `request_id` = %s '
                                 'LOCK IN SHARE MODE', (request_id,), as_dict=True)
            row = rows[0] if rows else None
        else:
            row = frappe.db.get_value(LOG, {'request_id': request_id}, ['user', 'method', 'outcome'], as_dict=True)
    except _busy():
        in_progress()
    if not row:
        return None
    if row.user != user or row.method != method:
        refuse(USED, 'request_id_used')
    if not row.outcome:
        # Written down, but its answer is not (yet) there: the first call is still running. A locking read waits for
        # it; when even that finds no answer, the app is told to wait.
        return in_progress() if current else _earlier(method, request_id, user, current=True)
    return answer(json.loads(row.outcome), request_id, repeated=True)


def once(method, request_id, action, reference=None, reference_doctype=None):
    """Carry `action` out once for this request ID and answer the same on every repeat.

    The ID is written down first, inside the same transaction as the action: a second call that arrives while the
    first still runs waits for it at the unique index (InnoDB holds the insert until the first call's transaction
    ends) and then gets the first answer, read with a lock, since its own snapshot is older than the first call's
    row (P157). When the wait runs out it is answered `in_progress`. If the action is refused, nothing is kept,
    so the same ID can be sent again after the person corrected what was wrong."""
    request_id = clean(request_id)
    if not request_id:
        return action()
    user = frappe.session.user
    earlier = _earlier(method, request_id, user)
    if earlier:
        return earlier
    from erpnext_drive_integrations.custom_hr import handshake
    # P158: the app version that sent it (X-App-Version), so a fault can be traced to the app that made it.
    row = frappe.get_doc(dict(doctype=LOG, request_id=request_id, user=user, method=method,
                              app_version=handshake.app_version()))
    row.flags.field_service = True
    try:
        row.insert(ignore_permissions=True)
    except frappe.UniqueValidationError:
        # The first call's transaction has ended (InnoDB waited for it): its row is there, but only a locking read
        # sees it.
        frappe.clear_messages()
        return _earlier(method, request_id, user, current=True) or in_progress()
    except _busy():
        in_progress()
    result = action()
    values = {'outcome': json.dumps(result, default=str)}
    if reference:
        # The record the call was about: an attendance entry, or what the caller names (P159: a team request).
        values.update(reference_doctype=reference_doctype or ENTRY, reference_name=reference)
    frappe.db.set_value(LOG, row.name, values, update_modified=False)
    return answer(result, request_id)


def status(request_id):
    """What happened to one of the signed-in person's own request IDs: the calls made with it and their answers, and
    the attendance entry it made, with its state now and how many notices were written about it. An ID of someone
    else, or one that never arrived, answers an empty list: the two cannot be told apart."""
    user = frappe.session.user
    request_id = clean(request_id)
    if not request_id:
        frappe.throw('Give the request identifier.')
    found = []
    row = frappe.db.get_value(LOG, {'request_id': request_id, 'user': user},
                              ['method', 'creation', 'reference_name', 'outcome'], as_dict=True)
    if row:
        found.append({'what': 'call', 'method': row.method, 'at': str(row.creation), 'entry': row.reference_name,
                      'answer': json.loads(row.outcome) if row.outcome else None,
                      'state_now': row.reference_name and frappe.db.get_value(ENTRY, row.reference_name, 'state')})
    entry = frappe.db.get_value(ENTRY, {'request_id': request_id, 'captured_by': user},
                                ['name', 'state', 'revision', 'creation'], as_dict=True)
    if entry:
        found.append({'what': 'record', 'entry': entry.name, 'at': str(entry.creation), 'state_now': entry.state,
                      'revision': entry.revision,
                      'notices': frappe.db.count('Notification Log', {'document_type': ENTRY,
                                                                      'document_name': entry.name})})
    return {'request_id': request_id, 'found': found}


def purge():
    """Daily: an ID is kept 90 days. After that a repeat would be carried out again, and its record's state decides."""
    frappe.db.delete(LOG, {'creation': ['<', frappe.utils.add_days(frappe.utils.now_datetime(), -KEEP_DAYS)]})
