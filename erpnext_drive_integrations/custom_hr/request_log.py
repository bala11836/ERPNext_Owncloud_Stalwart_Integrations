"""Request IDs on the app's saves (P103; owner, 27 November 2026).

The app gives every save one request ID, which is also its tracking number. The calls that make a record already
keep it on the record (`request_id` and `capture_id` on Field Attendance Entry). The calls that only change one
(`submit`, `self_check_out`, `verify`, `review`, `review_many`) had none and were repeat-safe only through the
record's state. `once` gives them the same promise: a call sent twice with the same ID is carried out once, and
the second answer is the first one.

`status` is "what happened to my request ID": for the signed-in person's own IDs only.

A call without an ID works as before, so an older app is not turned away.

P157 (owner, 1 December 2026, "all as recommended"; the developer's S-I1 to S-I9): every write the phone app makes
takes the ID, as the argument `request_id` or, when that is not sent, the `X-Request-ID` header; a fingerprint of
what was sent is kept beside the first answer, and the same ID with other content is refused
(`request_id_mismatch`); `status` answers for every write, and says plainly when an ID never arrived.
"""
import hashlib
import json
import re

import frappe

LOG = 'App Request'
ENTRY = 'Field Attendance Entry'
ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
KEEP_DAYS = 90  # the default; the admin setting `request_keep_days` (Field Face Settings, 90 to 365) decides
USED = 'This request identifier is already used.'
MISMATCH = 'This request identifier was already used for a different request. Make a new one for this request.'
HEADER = 'X-Request-ID'
IN_PROGRESS = 'This request is still being carried out. Wait a moment and send it again.'


def clean(request_id):
    """The ID as text; None when the caller sent none; refused when it is not an ID."""
    if request_id is None or request_id == '':
        return None
    if not isinstance(request_id, str) or not ID.fullmatch(request_id):
        refuse('The request identifier is not valid.', 'request_id_invalid')
    return request_id


def given(request_id=None):
    """The ID of this call: the argument when sent, else the `X-Request-ID` header (P157, S-I1). A header that is not
    an ID (some other tool's tracing value) is ignored rather than refused, so it never turns a call away."""
    if request_id not in (None, ''):
        return request_id
    try:
        header = frappe.get_request_header(HEADER)
    except Exception:  # no request (a job, a test without one)
        header = None
    return header if isinstance(header, str) and ID.fullmatch(header) else None


def fingerprint(content):
    """A fingerprint of what the call was sent (P157, S-I2): only the hash is kept, never the content itself."""
    if content is None:
        return None
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def keep_days():
    """How long an ID is kept: the admin setting, never below 90 days (a phone may stay offline that long)."""
    try:
        from erpnext_drive_integrations.custom_hr import face_settings
        return max(KEEP_DAYS, int(face_settings.value('request_keep_days')))
    except Exception:
        return KEEP_DAYS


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


def _same_content(row, method, digest):
    """False when the row was made by this call with other content. Rows kept before P157 have no fingerprint and
    are not compared; Tasks kept theirs, shortened, in the call's name (`team_tasks.add:<20 characters>`)."""
    if not digest:
        return True
    if row.get('content_digest'):
        return row.content_digest == digest
    if row.method != method and ':' in row.method:
        return row.method.split(':', 1)[1] == digest[:20]
    return True


def _earlier(method, request_id, user, current=False, digest=None):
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
            rows = frappe.db.sql(f'SELECT `user`, `method`, `outcome`, `content_digest` FROM `tab{LOG}` '
                                 'WHERE `request_id` = %s LOCK IN SHARE MODE', (request_id,), as_dict=True)
            row = rows[0] if rows else None
        else:
            row = frappe.db.get_value(LOG, {'request_id': request_id},
                                      ['user', 'method', 'outcome', 'content_digest'], as_dict=True)
    except _busy():
        in_progress()
    if not row:
        return None
    if row.user != user or row.method.split(':', 1)[0] != method:
        refuse(USED, 'request_id_used')
    if not _same_content(row, method, digest):
        refuse(MISMATCH, 'request_id_mismatch')
    if not row.outcome:
        # Written down, but its answer is not (yet) there: the first call is still running. A locking read waits for
        # it; when even that finds no answer, the app is told to wait.
        return in_progress() if current else _earlier(method, request_id, user, current=True, digest=digest)
    return answer(json.loads(row.outcome), request_id, repeated=True)


def once(method, request_id, action, reference=None, content=None):
    """Carry `action` out once for this request ID and answer the same on every repeat.

    The ID is written down first, inside the same transaction as the action: a second call that arrives while the
    first still runs waits for it at the unique index (InnoDB holds the insert until the first call's transaction
    ends) and then gets the first answer, read with a lock, since its own snapshot is older than the first call's
    row (P157). When the wait runs out it is answered `in_progress`. If the action is refused, nothing is kept,
    so the same ID can be sent again after the person corrected what was wrong.

    `content` is what the call was sent (P157): its fingerprint is kept, and a repeat with other content is refused
    (`request_id_mismatch`) instead of answering the first answer for something else. Without an argument the ID
    comes from the `X-Request-ID` header (`given`)."""
    request_id = clean(given(request_id))
    if not request_id:
        return action()
    user = frappe.session.user
    digest = fingerprint(content)
    earlier = _earlier(method, request_id, user, digest=digest)
    if earlier:
        return earlier
    from erpnext_drive_integrations.custom_hr import handshake
    # P158: the app version that sent it (X-App-Version), so a fault can be traced to the app that made it.
    row = frappe.get_doc(dict(doctype=LOG, request_id=request_id, user=user, method=method,
                              app_version=handshake.app_version(), content_digest=digest))
    row.flags.field_service = True
    try:
        row.insert(ignore_permissions=True)
    except frappe.UniqueValidationError:
        # The first call's transaction has ended (InnoDB waited for it): its row is there, but only a locking read
        # sees it.
        frappe.clear_messages()
        return _earlier(method, request_id, user, current=True, digest=digest) or in_progress()
    except _busy():
        in_progress()
    result = action()
    values = {'outcome': json.dumps(result, default=str)}
    if reference:
        values.update(reference_doctype=ENTRY, reference_name=reference)
    frappe.db.set_value(LOG, row.name, values, update_modified=False)
    return answer(result, request_id)


def status(request_id):
    """What happened to one of the signed-in person's own request IDs (P103, P157): the call made with it and its
    answer, and the attendance entry it made, with its state now and how many notices were written about it.

    Every write the app makes is covered: each keeps its ID here. `save_capture`, `face_capture` and `upload_photo`
    keep theirs under the attempt's own ID (`capture_id`, `client_id`), which is what a resend sends again.

    `received` says whether the server has the ID. An ID never received, one refused (a refusal keeps nothing, so the
    same ID can be sent again) and one of someone else all answer `received: false` with `state: "not_received"`:
    the app sends the call again with the same ID, and gets the first answer, the refusal, or the work done once.
    A call still running answers the same, since its row is not yet visible to another request; a resend then waits
    for it (`in_progress` at worst)."""
    user = frappe.session.user
    request_id = clean(request_id)
    if not request_id:
        refuse('Give the request identifier.', 'request_id_needed')
    found = []
    row = frappe.db.get_value(LOG, {'request_id': request_id, 'user': user},
                              ['method', 'creation', 'reference_name', 'outcome'], as_dict=True)
    if row:
        found.append({'what': 'call', 'method': row.method.split(':', 1)[0], 'at': str(row.creation),
                      'entry': row.reference_name,
                      'answer': json.loads(row.outcome) if row.outcome else None,
                      'state_now': row.reference_name and frappe.db.get_value(ENTRY, row.reference_name, 'state')})
    entry = None
    for field in ('request_id', 'last_capture_id'):
        entry = frappe.db.get_value(ENTRY, {field: request_id, 'captured_by': user},
                                    ['name', 'state', 'revision', 'creation'], as_dict=True)
        if entry:
            break
    if entry:
        found.append({'what': 'record', 'entry': entry.name, 'at': str(entry.creation), 'state_now': entry.state,
                      'revision': entry.revision,
                      'notices': frappe.db.count('Notification Log', {'document_type': ENTRY,
                                                                      'document_name': entry.name})})
    received = bool(found)
    return {'request_id': request_id, 'received': received, 'state': 'done' if received else 'not_received',
            'keep_days': keep_days(), 'found': found}


def purge():
    """Daily: an ID is kept `request_keep_days` (default 90, never less). After that a repeat would be carried out
    again, and its record's state decides."""
    frappe.db.delete(LOG, {'creation': ['<', frappe.utils.add_days(frappe.utils.now_datetime(), -keep_days())]})
