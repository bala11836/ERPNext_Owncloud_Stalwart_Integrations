"""Reports from phones, on the site (P331; owner and the MD, 21 December 2026). The rules are in
`test_report_rules.py`; this file takes a report, keeps it for the agents' reader account, lists and serves it, wakes a
phone to send one, and deletes old ones.

Who: the phone app's own people send (`phone_app.api.upload_test_report`, the same sign-in and gateway path as
`report_crash`). Only one account reads: it holds the role `Phone Report Reader` and nothing else, is a Website User
(no desk), and is not Administrator. No admin, System Manager or desk screen reads a report. The reader's calls
(`reports`, `report_log`, `report_screen`, `send_now`) are reached over the private network only; no public gateway
route names them. Every read of a log or a screen is written to the report's read log (`read_log`, by a bench command).

Where a report lives: a folder of its own under the site's `private/test-phone-report/` (`tr-<32 hex>`, mode 0700,
files 0600). That folder is outside `/files/` and `/private/files/`, no route serves it, it is no Frappe File and no
doctype (so no desk list, form or permission can open it), and `bench backup --with-files` does not take it. It holds
`report.json` (metadata only), `log.enc` (the redacted log and exit records) and `screen.enc` (the JPEG), each part
encrypted with the site's key (Frappe's `encrypt`): a copied disk or folder alone shows nothing; a copy that also
holds the site config does.

Deletion: after 14 days. The daily job does it, and so does every upload and every reader call, so nothing older
than 14 days is kept or served even when the scheduler stops. While `phone_report_screens` is `no` (the owner's
setting), no screen is stored or served and the stored ones are deleted at the next of those.

Not in the app contract except the upload (`phone_app/api.py`): only the agents call the rest.
"""
import json
import os
import secrets
import shutil
import time
from datetime import datetime, timezone

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.phone_app import crash
from erpnext_drive_integrations.phone_app import test_report_rules as rules

FOLDER = ('private', 'test-phone-report')
META_FILE = 'report.json'
LOG_FILE = 'log.enc'
SCREEN_FILE = 'screen.enc'
READS_FILE = 'reads.log'
UNFINISHED = '.tmp-'
READER_ROLE = 'Phone Report Reader'
AUTOMATIC_ROLES = {'All', 'Guest'}
PATHS = ('erpnext_drive_integrations.phone_app.test_reports.', 'erpnext_drive_integrations.phone_app.api.upload_test_report')
SETTING_KEYS = ('test_reports_per_hour', 'test_reports_per_day', 'test_reports_kept_per_phone', 'test_report_store_mb',
                'phone_report_screens')
HOUR, DAY = 3700, 25 * 3600  # a count outlives its hour (day) a little


# ---------- who ----------

def require_reader():
    """The reader account: holds `Phone Report Reader` and no other role, is a Website User, is not Administrator. An
    admin who gives himself the role still holds his own roles, so he is refused."""
    user = crash.require_user()
    roles = set(frappe.get_roles(user))
    if (user == 'Administrator' or READER_ROLE not in roles or roles - AUTOMATIC_ROLES - {READER_ROLE}
            or frappe.db.get_value('User', user, 'user_type') != 'Website User'):
        crash.refuse('Only the report reader account can do this.', 'not_allowed', frappe.PermissionError)
    return user


def ensure_role():
    """The reader role exists (after every migrate). It gives nothing in the desk; the owner gives it to one account."""
    if not frappe.db.exists('Role', READER_ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': READER_ROLE, 'desk_access': 0}).insert(ignore_permissions=True)


def settings():
    from erpnext_drive_integrations.custom_hr import app_settings
    found = app_settings.values()
    return {key: found[key] for key in SETTING_KEYS}


def after_request(response=None, request=None):
    """Every answer of these calls, a refusal too: never kept by a cache (no-store), never read as anything but its
    own type (nosniff)."""
    path = getattr(request, 'path', '') or ''
    if response is not None and path.startswith('/api/') and any(p in path for p in PATHS):
        response.headers['Cache-Control'] = 'no-store, private'
        response.headers['Pragma'] = 'no-cache'
        response.headers['X-Content-Type-Options'] = 'nosniff'


# ---------- counting ----------

def _person(user):
    import hashlib
    return hashlib.sha256(str(user).encode()).hexdigest()[:24]


def _bump(key, seconds):
    cache = frappe.cache
    name = cache.make_key(key) if hasattr(cache, 'make_key') else key
    pipe = cache.pipeline()
    pipe.incrby(name, 1)
    pipe.expire(name, seconds)
    return int(pipe.execute()[0])


def count_phone(user, values):
    """Every upload of this phone counts, a refused one too, so a phone that sends in a loop is stopped. Answered 429
    (`report_rate_limited`): the phone keeps the report and tries again at its next start."""
    now = datetime.now(timezone.utc)
    who = _person(user)
    hour = _bump(f'phone_app:test_report:hour:{who}:{now:%Y-%m-%d %H}', HOUR)
    day = _bump(f'phone_app:test_report:day:{who}:{now:%Y-%m-%d}', DAY)
    if hour > values['test_reports_per_hour'] or day > values['test_reports_per_day']:
        crash.refuse('This phone has sent its reports for now. The rest wait.', 'report_rate_limited',
                     frappe.RateLimitExceededError)


# ---------- the store ----------

def folder():
    return frappe.get_site_path(*FOLDER)


def report_path(name, *parts):
    """A report's folder (or a file in it), for a name of our own form only."""
    if not isinstance(name, str) or not rules.NAME.fullmatch(name):
        return None
    return os.path.join(folder(), name, *parts)


def _write(path, raw, mode=os.O_EXCL):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | mode, 0o600)
    with os.fdopen(descriptor, 'ab' if mode == os.O_APPEND else 'wb') as out:
        out.write(raw)


def read_record(name):
    path = report_path(name, META_FILE)
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding='utf-8') as stored:
            record = json.load(stored)
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def all_records():
    base = folder()
    if not os.path.isdir(base):
        return []
    return [r for r in (read_record(n) for n in sorted(os.listdir(base)) if rules.NAME.fullmatch(n)) if r]


def remove(name):
    path = report_path(name)
    if path and os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


def store_bytes():
    total = 0
    for root, _, files in os.walk(folder()):
        total += sum(os.path.getsize(os.path.join(root, f)) for f in files)
    return total


def store(name, record, log_blob, screenshot):
    """Write one report: into an unfinished folder first, then renamed into place, so a reader never sees half a
    report. Each part is encrypted with the site's key."""
    from frappe.utils.password import encrypt
    base = folder()
    os.makedirs(base, mode=0o700, exist_ok=True)
    work = os.path.join(base, f'{UNFINISHED}{name}-{secrets.token_hex(4)}')
    os.mkdir(work, 0o700)
    try:
        _write(os.path.join(work, LOG_FILE), encrypt(log_blob).encode())
        if screenshot:
            _write(os.path.join(work, SCREEN_FILE), encrypt(screenshot).encode())
        _write(os.path.join(work, META_FILE), json.dumps(record, sort_keys=True).encode('utf-8'))
        os.rename(work, os.path.join(base, name))
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def keep_newest(user, keep):
    for name in rules.over_kept([r for r in all_records() if r.get('user') == user], keep):
        remove(name)


def expire(values=None):
    """Reports older than 14 days, unfinished writes older than an hour, and every stored screen while the screen part
    is off. Run by the daily job, every upload and every reader call. Answers how many reports went."""
    base = folder()
    if not os.path.isdir(base):
        return 0
    screens_on = (values or settings())['phone_report_screens'] == 'yes'
    now = datetime.now(timezone.utc)
    removed = 0
    for name in os.listdir(base):
        path = os.path.join(base, name)
        if name.startswith(UNFINISHED):
            if os.path.getmtime(path) < time.time() - rules.UNFINISHED_HOURS * 3600:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
            continue
        if not rules.NAME.fullmatch(name):
            continue
        record = read_record(name)
        if not record or rules.expired(record.get('received_at'), now):
            remove(name)
            removed += 1
        elif not screens_on and os.path.exists(os.path.join(path, SCREEN_FILE)):
            os.remove(os.path.join(path, SCREEN_FILE))
    return removed


def clean_up():
    """Daily, also while the feature is switched off (registered in the app's hooks.py)."""
    return expire()


# ---------- the phone's upload ----------

def _repeat(name, digest):
    record = read_record(name)
    if not record:
        return None
    if record.get('content_hash') != digest:
        crash.refuse('This report ID was already used for another report.', 'request_id_mismatch')
    return {'ok': True, 'name': name, 'repeated': True, 'screen_kept': bool(record.get('screen_kept'))}


def receive(fields):
    """One report from a signed-in phone (the fields in `test_report_rules.FIELDS`, every value text or null). Answers
    {ok, name, repeated, screen_kept}. Refused for good (417): report_invalid, report_field_not_allowed,
    report_too_large, screen_invalid, request_id_mismatch. Refused for now (429, the phone keeps it):
    report_rate_limited, report_store_full. Also not_signed_in (401), not_allowed and not_available (403)."""
    crash.require_feature()
    user = crash.require_user()
    crash.require_app_user(user)
    size = getattr(getattr(frappe, 'request', None), 'content_length', None) or 0
    if size > rules.BODY_MAX:
        crash.refuse('A report may be at most 2.5 MB.', 'report_too_large')
    values = settings()
    count_phone(user, values)
    fields = {k: v for k, v in (fields or {}).items() if k != 'cmd'}
    now = datetime.now(timezone.utc)
    try:
        record, log, exits, screenshot = rules.check(fields, now)
    except rules.ReportError as error:
        crash.refuse(str(error), error.code)
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.given(fields['report_id'])  # the X-Request-ID header, when sent, must be the report ID
    expire(values)
    digest = rules.content_hash(fields)
    name = rules.name_for(crash.secret(), user, record['report_id'])
    repeated = _repeat(name, digest)
    if repeated:
        return repeated
    cap = min(values['test_report_store_mb'], rules.STORE_CEILING_MB) * 1024 * 1024
    if store_bytes() + (len(log) + len(screenshot or '')) * 4 // 3 > cap:
        crash.refuse('The report store is full for now. The report waits on the phone.', 'report_store_full',
                     frappe.RateLimitExceededError)
    screens_on = values['phone_report_screens'] == 'yes'
    keep_screen = screenshot if screens_on else None
    log, redacted = rules.redact(log)
    exits, more = rules.redact_exits(exits)
    record.update(user=user, name=name, received_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), received_ns=time.time_ns(),
                  log_bytes=len(log.encode('utf-8', errors='surrogatepass')), redacted=redacted + more,
                  screen_kept=bool(keep_screen), content_hash=digest)
    if screenshot and not screens_on:
        record['screen_note'] = rules.SERVER_OFF
    try:
        store(name, record, json.dumps({'log': log, 'exits': exits}), keep_screen)
    except OSError:
        # The same report at the same moment: the first one is kept, and this one is its repeat (or a mismatch).
        repeated = _repeat(name, digest)
        if repeated:
            return repeated
        raise
    keep_newest(user, values['test_reports_kept_per_phone'])
    return {'ok': True, 'name': name, 'repeated': False, 'screen_kept': bool(keep_screen)}


# ---------- the reader's calls ----------

def _note_read(reader, name, part):
    line = json.dumps({'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'reader': reader,
                       'report': name, 'part': part}, sort_keys=True) + '\n'
    _write(report_path(name, READS_FILE), line.encode('utf-8'), os.O_APPEND)


def read_log():
    """Who read which report's which part, and when, newest first: for the owner's admin, by
    `bench --site <site> execute erpnext_drive_integrations.phone_app.test_reports.read_log`. Kept as long as the
    report."""
    lines = []
    for record in all_records():
        path = report_path(record['name'], READS_FILE)
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as stored:
                lines += [json.loads(line) for line in stored if line.strip()]
    return sorted(lines, key=lambda e: e['at'], reverse=True)


def _found(name):
    record = read_record(name)
    if not record:
        crash.refuse('There is no such report (it may have been deleted).', 'not_found', frappe.DoesNotExistError)
    return record


@frappe.whitelist(methods=['GET'])
def reports(user=None):
    """The kept reports, newest first, metadata only (no log, no picture); `user` narrows them to one person."""
    require_reader()
    expire()
    found = sorted((r for r in all_records() if not user or r.get('user') == user), key=rules.newest_first_key,
                   reverse=True)
    return {'reports': [rules.summary(r) for r in found]}


@frappe.whitelist(methods=['GET'])
def report_log(name=None):
    """One report's metadata, its redacted log as text and its exit records. The read is logged."""
    from frappe.utils.password import decrypt
    reader = require_reader()
    expire()
    record = _found(name)
    with open(report_path(name, LOG_FILE), encoding='utf-8') as stored:
        part = json.loads(decrypt(stored.read()))
    _note_read(reader, name, 'log')
    return {'report': rules.summary(record), 'log': part['log'], 'exits': part['exits']}


@frappe.whitelist(methods=['GET'])
def report_screen(name=None):
    """One report's screen picture (image/jpeg), never stored by a cache, never sniffed. Refused while the owner has
    the screen part off (`screens_off`). The read is logged."""
    import base64

    from frappe.utils.password import decrypt
    reader = require_reader()
    values = settings()
    if values['phone_report_screens'] != 'yes':
        crash.refuse('Screens are no longer taken; only the log is kept.', 'screens_off', frappe.PermissionError)
    expire(values)
    _found(name)
    path = report_path(name, SCREEN_FILE)
    if not os.path.isfile(path):
        crash.refuse('This report has no screen picture.', 'not_found', frappe.DoesNotExistError)
    with open(path, encoding='utf-8') as stored:
        content = base64.b64decode(decrypt(stored.read()))
    _note_read(reader, name, 'screen')
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype='image/jpeg')
    response.headers['Content-Disposition'] = 'inline; filename="screen.jpg"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@frappe.whitelist(methods=['POST'])
@rate_limit(limit=30, seconds=60 * 60, methods=['POST'], ip_based=False, user_based=True)
def send_now(user=None):
    """"Send a report now" to a person's phone: one data message of the kind `test_report` and nothing else, at normal
    priority (it shows nothing). The phone answers with one read-only report through `upload_test_report` (kind
    `request`). No other command exists. At most one a minute per phone (`too_soon`). Refusals: not_allowed,
    not_found (no such person), no_phone (no phone registered for alerts), push_off, too_soon."""
    require_reader()
    from erpnext_drive_integrations.mobile_push import rules as push_rules, sender
    if not isinstance(user, str) or not user or not frappe.db.exists('User', {'name': user, 'enabled': 1}):
        crash.refuse('There is no such person.', 'not_found', frappe.DoesNotExistError)
    if (frappe.conf.get('cloud_features') or {}).get('mobile_push') is False or not sender.configured():
        crash.refuse('Phone alerts are not set up on this site.', 'push_off')
    phones = frappe.db.count('Mobile Device', {'user': user, 'enabled': 1})
    if not phones:
        crash.refuse('This person has no phone registered.', 'no_phone')
    key = frappe.cache.make_key(f'phone_app:test_report:ask:{_person(user)}')
    if not frappe.cache.set(key, 1, ex=rules.ASK_GAP_SECONDS, nx=True):
        crash.refuse('A report was asked for less than a minute ago. Wait a minute.', 'too_soon')
    sender.send([user], push_rules.TEST_REPORT, include_actor=True)
    return {'ok': True, 'phones': phones}
