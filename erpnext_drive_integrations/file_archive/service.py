"""The archive on the site (P397): its profile, the jobs, the alerts, and what other modules call.

Deployment profile (private, site config `file_archive`)::

    {"stores": [{"type": "folder", "path": "/mnt/archive-a"},
                {"type": "s3", "url": "https://...", "bucket": "...", "access_key": "...", "secret_key": "..."}],
     "keys": ["<base64 of 32 random bytes>", "<an older one, only to open old copies>"]}

The keys and the stores' keys are never printed, logged or answered. `setup` (bench, by whoever runs the server) marks
the two stores and proves them; until then nothing moves.

Written with AI assistance (Claude Code).
"""
import contextlib
import json
import os
import secrets
import time
from io import BytesIO

import frappe
from frappe.utils import add_days, get_datetime, now_datetime

from erpnext_drive_integrations.file_archive import kinds, ledger, rules, sealing, stores
from erpnext_drive_integrations.file_archive.engine import LONG_AGO, Engine

LOCK = 'file_archive'
JOB = 'erpnext_drive_integrations.file_archive.service.work'
STEP_SECONDS = 480          # a step begins no new file after this; the job is asked for every ten minutes
JOB_SECONDS = 6 * 3600      # one file of 5 GB, read and written several times at the lowest speed, still ends
MB, GB = 1000 ** 2, 1000 ** 3
STORE_FIELDS = ('store_1', 'store_2')
LIST = '/desk/archived-file'
GONE = (rules.DELETING, rules.DELETED)
OTHER = ('in_use', 'copy_mended', 'copy_remade', 'gone_here', 'damaged_here', 'both_copies_wrong', 'original_missing',
         'key_missing')      # no reason for the first alert: nothing failed on its way into the archive, or it has its own
# While one of these stands, or a wrong copy was seen since the last check, nobody can say "nothing is lost".
DOUBT = ('original_missing', 'key_missing', 'copies_unread', 'both_copies_wrong', 'one_copy_only', 'damaged_here')
NOT_SET_UP = ('no_profile', 'stores_wrong', 'stores_not_set_up')
MOVING_PARTS = ('cut off', 'way back', *rules.KINDS)    # a step's parts that take files to the archive
MENDED_DAYS = 7             # so long the administrators see that a damaged copy was replaced
# Agreed words (owner, 26 and 27 December 2026). When each is true: docs/guides/file-archive.md, "What the administrators read".
ALERTS = {'move': 'Some files could not be moved to the archive. Nothing was lost; they are still where they were.',
          'deliver': 'A file from the archive could not be delivered in time.',
          'place': 'One of the two archive places cannot be reached. Nothing is lost.',
          'mended': 'One archive copy was damaged. It was replaced from the good one.',
          'single': 'Some archived files have only one good copy. We keep trying to make the second one.',
          'broken': 'An archived file is damaged in both places. Get it from the backup now.',
          'setup': 'The archive cannot be switched on yet: the two storage places are not set up.',
          'unread': 'Some archive copies cannot be read right now. Check both storage places today.',
          'profile': "The archive's storage places or its key are not set up correctly on the server. "
                     'Correct the set-up; until then archived files may not come back.',
          'missing': 'A file is missing, and the archive has no right copy of it. Get it from the backup now.',
          'damaged': 'A file on the server was found damaged. Check that it opens; if not, get it from the backup.',
          'unfinished': "Part of the archive's nightly work did not finish. It is tried again by itself. "
                        'If this message is still here in two days, look at the error log.'}
AT_ONCE = ('broken', 'missing')     # mailed at once; the others are in the daily mail


# ---------- settings and profile ----------

def _stored():
    return frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False) or {}


def settings():
    return rules.in_force(_stored())


def store_ids():
    stored = _stored()
    return [stored.get(field) or '' for field in STORE_FIELDS]


class NotSetUp(Exception):
    """The deployment profile has no usable stores or key; the text is a code."""


def _profile():
    """(stores, sealer) from the site config. The text of an error never holds a value."""
    conf = frappe.conf.get('file_archive')
    if not isinstance(conf, dict):
        raise NotSetUp('no_profile')
    try:
        found = [stores.make(one) for one in conf.get('stores') or []]
        if len(found) != 2:
            raise ValueError
    except (TypeError, ValueError):
        raise NotSetUp('stores_wrong') from None
    try:
        return found, sealing.Sealer(conf.get('keys') or [])
    except (TypeError, ValueError):
        raise NotSetUp('keys_wrong') from None


def reachable():
    """Whether the server knows the archive at all; without a word to the stores, which could keep a person waiting."""
    try:
        _profile()
    except NotSetUp:
        return False
    return all(store_ids())


def why_not(kind):
    """The code of what keeps this kind from being switched on, or None."""
    if kind in kinds.NO_SAFE_WAY:
        return 'no_safe_way'
    adapter = kinds.adapters().get(kind)
    if adapter is None or not adapter.ready():
        return 'module_missing'
    try:
        _profile()
    except NotSetUp as error:
        return str(error)
    return None if all(store_ids()) else 'stores_not_set_up'


def wanted():
    """The kinds an administrator switched on."""
    now = settings()
    return [kind for kind in rules.KINDS if now[f'archive_{kind}'] and kind not in kinds.NO_SAFE_WAY]


def moving():
    """The kinds whose files go to the archive now."""
    return [kind for kind in wanted() if why_not(kind) is None]


def _anything():
    return bool(frappe.db.exists(rules.ENTRY, {'state': ['!=', rules.DELETED]}))


# ---------- the jobs ----------

@contextlib.contextmanager
def _alone():
    """One engine at a time, on however many workers. The database frees the lock when the job's connection ends."""
    name = f'{LOCK}:{frappe.conf.get("db_name") or ""}'[:64]
    got = bool(frappe.db.sql('SELECT GET_LOCK(%s, 0)', (name,))[0][0])
    try:
        yield got
    finally:
        if got:
            frappe.db.sql('SELECT RELEASE_LOCK(%s)', (name,))


def tick():
    """Every ten minutes: tell the people who have waited too long, and start a step when there is something to do."""
    _mark_late()
    now, on = now_datetime(), settings()
    quiet = rules.quiet(now, on)
    if quiet:
        needed = bool(wanted()) or _anything()
    else:
        needed = any(rules.urgent(get_datetime(asked), now) for asked in
                     frappe.get_all(rules.REQUEST, filters={'state': rules.OPEN}, pluck='asked_at'))
    if needed:
        frappe.enqueue(JOB, queue='long', timeout=JOB_SECONDS, job_id='file_archive_work', deduplicate=True)


def work():
    """One step of the engine."""
    on, now = settings(), now_datetime()
    with _alone() as got:
        if not got:
            return None
        try:
            found, sealer = _profile()
        except NotSetUp as error:
            if wanted() or _anything():
                frappe.log_error(title=f'File archive: {error}')
                _alert('profile', True)
                if frappe.db.exists(rules.ENTRY, {'state': rules.DELETING}):
                    _alert('unfinished', True)
            return None
        begun, quiet = time.monotonic(), rules.quiet(now, on)
        limits = {'after_days': on['archive_after_days'], 'back_days': on['archive_back_days'],
                  'check_days': on['archive_check_days'], 'speed': on['archive_speed_mb'] * MB,
                  'step_bytes': max(0, on['archive_night_gb'] * GB - _night_bytes(now, on))}
        engine = Engine(ledger.Ledger(), kinds.adapters(), found, store_ids(), sealer,
                        frappe.get_site_path('private', 'file_archive'), limits, now_datetime,
                        stop=lambda: time.monotonic() - begun > STEP_SECONDS)
        report = engine.report
        try:
            engine.step(moving=moving() if quiet else (), asked_only=not quiet)
        except Exception as error:  # noqa: BLE001 - the administrators hear of it in any case
            frappe.db.rollback()
            report.failed.append(('step', f'failed_{type(error).__name__}'[:40]))
            report.finished = False
        if report.bytes:
            _night_bytes(now, on, report.bytes)
        _tell_admins(report, quiet)
        return report


def _night_bytes(now, on, more=0):
    key = f'file_archive:night:{rules.night(now, on)}'
    done = int(frappe.cache.get_value(key) or 0) + more
    if more:
        frappe.cache.set_value(key, done, expires_in_sec=2 * 86400)
    return done


def _tell_admins(report, quiet):
    """One alert for each kind of trouble; which file and why is in the list and the log."""
    found = {'not_moved': report.unmoved[:50], 'not_delivered': report.undelivered[:50], 'stores': report.stores,
             'copies_mended': report.mended[:50], 'one_copy_only': report.single[:50], 'damaged': report.damaged[:50],
             'copies_unread': report.unread[:50], 'gone_here': report.gone[:50],
             'not_deleted': report.undeleted[:50], 'failed': report.failed}
    if any(found.values()):
        frappe.log_error(title='File archive: a step had problems', message=json.dumps(found))
    _alert('deliver', _waiting_late())
    _alert('broken', _problem('both_copies_wrong'))     # set only while the file is not here
    _alert('single', _problem('one_copy_only'))
    _alert('mended', _problem('copy_mended', modified=['>', add_days(now_datetime(), -MENDED_DAYS)]))
    _alert('missing', _problem('original_missing'))
    trouble = _place(report.stores)
    _alert('place', trouble == 'place')
    _alert('unread', trouble == 'unread' or _problem('copies_unread'))
    _alert('profile', trouble == 'profile' or _problem('key_missing'))
    _alert('damaged', bool(report.damaged) or _problem('damaged_here'))
    _alert('unfinished', bool(report.undeleted) or _problem('not_deleted')
           or any(part not in MOVING_PARTS for part, _ in report.failed))
    if report.unmoved or any(part in MOVING_PARTS for part, _ in report.failed):
        _alert('move', True)
    elif quiet and report.finished and not report.stores and not frappe.db.exists(rules.ENTRY, {
            'state': ['in', (rules.COPYING, rules.LEAVING, rules.HERE)], 'problem': ['not in', ('', *OTHER)]}):
        _alert('move', False)


def _place(found):
    """Which alert stores that do not serve need, or None. "Nothing is lost" only when the other place answers and no copy there is
    known to be wrong, missing or still to be proven."""
    codes, places = {code for _, code in found}, {index for index, _ in found}
    if not codes:
        return None
    if 'same_place' in codes:
        return 'profile'
    doubt = len(places) > 1 or frappe.db.exists(rules.ENTRY, {'problem': ['in', DOUBT], 'state': ['not in', GONE]}) \
        or frappe.db.exists(rules.ENTRY, {'checked_at': ['<=', LONG_AGO], 'state': ['not in', GONE]})
    return 'unread' if doubt else 'place'


def _problem(code, **more):
    return bool(frappe.db.exists(rules.ENTRY, {'problem': code, 'state': ['!=', rules.DELETED], **more}))


def cannot_switch_on(why):
    """An administrator tried to switch a kind on: the words for it, also in the alert inbox until the set-up has run."""
    which = 'setup' if why in NOT_SET_UP else 'profile' if why == 'keys_wrong' else None
    if which is None:
        return f'This kind cannot be switched on here ({why}).'
    _alert(which, True)
    return ALERTS[which]


def _alert(which, opened):
    from erpnext_drive_integrations.admin_alerts import api as alerts
    if not alerts.enabled():
        return
    alerts.upsert('erp', {'key': f'file-archive-{which}', 'severity': 'critical' if which in AT_ONCE else 'warning',
                          'state': 'open' if opened else 'resolved', 'title': ALERTS[which],
                          'detail': '', 'host': '', 'link': LIST})
    frappe.db.commit()


def _waiting_late():
    return bool(frappe.db.exists(rules.REQUEST, {'state': rules.OPEN, 'late': 1}))


def _mark_late():
    """More than 24 hours: the person and the administrators are told, and it is still tried."""
    now, found = now_datetime(), False
    for row in frappe.get_all(rules.REQUEST, filters={'state': rules.OPEN, 'late': 0}, fields=['name', 'asked_at']):
        if rules.late(get_datetime(row['asked_at']), now):
            frappe.db.set_value(rules.REQUEST, row['name'], {'late': 1, 'told': 0})
            found = True
    if found:
        frappe.db.commit()
        _alert('deliver', True)


# ---------- what other modules call ----------

def forget(kind, item):
    """A kind's own rule deletes this file now: call it in the same transaction. Harmless for a file that was never in
    the archive. Both copies go in the next quiet hours."""
    ledger.forget(kind, item)


def is_out(kind, item):
    """Whether the file's bytes are in the archive at this moment (its entry is here, its bytes are not)."""
    entry = ledger.find(kind, item, ['state'])
    return bool(entry and entry['state'] in rules.OUT)


# ---------- the set-up, by whoever runs the server (bench execute) ----------

def _probe(store, sealer):
    """A generated copy goes there, comes back, opens and is the same, and goes away."""
    name, text = secrets.token_hex(16), secrets.token_bytes(3 * 1024 * 1024 + 7)
    sealed = b''.join(sealer.seal(name, [text]))
    try:
        store.put(name, BytesIO(sealed), len(sealed))
        same = b''.join(sealer.open(name, store.get(name))) == text
    finally:
        store.delete(name)
    if not same:
        raise stores.StoreError('the test copy came back different')


def _mark(store):
    text = secrets.token_hex(16)
    store.put(stores.MARK, BytesIO(text.encode()), len(text))
    return store.mark()


def setup(replace=None):
    """Mark both stores as ours and prove them. Answers what was found, never a key.

    `replace`: 1 or 2, after that store was lost and an empty one stands in its place. Every file then gets its second
    copy again from the other store, in the quiet hours."""
    both, sealer = _profile()
    stores.apart(*both)
    own = os.stat(frappe.get_site_path()).st_dev
    if any(isinstance(store, stores.FolderStore) and store.device() == own for store in both):
        raise stores.SamePlace('a store is on this server\'s own disk (is the share mounted?)')
    ids = store_ids()
    if replace is not None and replace not in (1, 2):
        raise ValueError('replace: 1 or 2')
    for index, store in enumerate(both):
        try:
            found = store.mark()
        except stores.StoreMissing:
            found = None
        if index + 1 == replace:
            if found and found in ids:
                raise ValueError('this store is not a new one')
            ids[index] = None
        if found is None and ids[index]:
            raise stores.StoreMissing(f'store {index + 1} is not the one that was set up')
        if found and ids[index] and found != ids[index]:
            raise stores.StoreMissing(f'store {index + 1} is not the one that was set up')
        if found is None:
            found = _mark(store)
        if found in ids[:index]:
            raise stores.SamePlace('one place under two names')
        ids[index] = found
    stores.ready(both, ids)
    for store in both:
        _probe(store, sealer)
    frappe.db.set_single_value(rules.SETTINGS_DOCTYPE, dict(zip(STORE_FIELDS, ids)))
    if replace:
        for name in frappe.get_all(rules.ENTRY, filters={'state': rules.AWAY}, pluck='name'):
            frappe.db.set_value(rules.ENTRY, name, {'checked_at': LONG_AGO, 'next_try': None})
    frappe.db.commit()
    _alert('setup', False)
    _alert('profile', _problem('key_missing'))      # stores and key were just proven; an older key may be missing
    return {'ok': True, 'keeps_deleted': [store.keeps_deleted() for store in both],
            'kinds': {kind: why_not(kind) or 'ready' for kind in rules.KINDS}}
