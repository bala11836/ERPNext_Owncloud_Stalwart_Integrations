"""The rules of the phone app's crash reports (P150; owner, 1 December 2026: crash reports, sent only to our own
server), without Frappe.

A crash report tells us that the app failed and where in its code, never who used it or what they were doing. So the
server takes a short, fixed list of fields and refuses any other (`crash_field_not_allowed`), and it keeps of the
stack trace only the lines that name code: the exception's class, the frames (`at package.Class.method(File.kt:12)`)
and native frames. Exception messages are dropped, because a message can carry a name, a number or an address.
The person who sent the report is not stored; they are only counted for the hourly limit, by a one-way hash that
lives in the cache for an hour.

This module holds what can be decided without a site: the admin settings with their defaults and ranges (one place;
checked when **App Crash Settings** is saved), the check of a report, the cleaned stack, and the crash group (one
fingerprint per kind of failure, so a new kind raises one alert and repeats only count).
"""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

DOCTYPE = 'App Crash Report'
SETTINGS_DOCTYPE = 'App Crash Settings'


class CrashError(Exception):
    """A refusal with a code the app can tell apart without reading the sentence."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- the admin settings: defaults and ranges, in one place ----------
# How long a report is kept: a month is enough to see whether a fix worked; never under a week (a crash after a
# release must still be there when someone looks), never over half a year (nothing is kept longer than it is used).
RETENTION_DEFAULT, RETENTION_LOW, RETENTION_HIGH = 30, 7, 180
# The largest report, in kilobytes: a stack trace of a few hundred frames is under 32 KB.
SIZE_DEFAULT, SIZE_LOW, SIZE_HIGH = 64, 8, 256
# Reports one signed-in person may send in an hour: a phone that crashes in a loop must not fill the server.
PER_PERSON_DEFAULT, PER_PERSON_LOW, PER_PERSON_HIGH = 20, 1, 120
# Reports from all phones in an hour that raise the "crashes are rising" alert in the admin inbox.
RISING_DEFAULT, RISING_LOW, RISING_HIGH = 20, 5, 1000

SETTINGS = (
    {'key': 'retention_days', 'label': 'Days a crash report is kept', 'default': RETENTION_DEFAULT,
     'low': RETENTION_LOW, 'high': RETENTION_HIGH},
    {'key': 'max_report_kb', 'label': 'Largest crash report (KB)', 'default': SIZE_DEFAULT,
     'low': SIZE_LOW, 'high': SIZE_HIGH},
    {'key': 'reports_per_person_hour', 'label': 'Crash reports one person may send in an hour',
     'default': PER_PERSON_DEFAULT, 'low': PER_PERSON_LOW, 'high': PER_PERSON_HIGH},
    {'key': 'rising_per_hour', 'label': 'Crash reports in an hour that raise the "rising" alert',
     'default': RISING_DEFAULT, 'low': RISING_LOW, 'high': RISING_HIGH},
)
SETTING = {s['key']: s for s in SETTINGS}


def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused."""
    spec = SETTING[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return spec['default']
    wrong = ValueError(f"{spec['label']}: a whole number from {spec['low']} to {spec['high']}.")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise wrong
    if isinstance(value, (int, float)):
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'\d{1,6}', value.strip()):
        number = int(value.strip())
    else:
        raise wrong
    if not spec['low'] <= number <= spec['high']:
        raise wrong
    return number


def settings_from(values):
    """Every setting from a stored record (a dict or None), each within its range; a stored value out of range
    (for example set before a range was narrowed) falls back to the default instead of breaking the reports."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    return out


# ---------- the report ----------
FIELDS = ('report_id', 'kind', 'app_version', 'app_build', 'android_sdk', 'device', 'occurred_at', 'screen', 'stack')
REQUIRED = ('report_id', 'app_version', 'android_sdk', 'occurred_at', 'stack')
KINDS = ('crash', 'anr', 'native')
REPORT_ID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
APP_VERSION = re.compile(r'[0-9A-Za-z.+_-]{1,40}')
SCREEN = re.compile(r'[A-Za-z0-9_.-]{1,60}')
DEVICE = re.compile(r'[A-Za-z0-9 ._()+-]{1,60}')
SDK_LOW, SDK_HIGH = 21, 60
FUTURE = timedelta(minutes=10)  # a phone's clock may run a little ahead
MAX_LINES = 400

_CLASS = r'[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+'
FRAME = re.compile(r'\s*at\s+(' + _CLASS + r'(?:\.<init>|\.<clinit>)?)\((.*)\)\s*')
LOCATION = re.compile(r'[\w$-]+\.(?:kt|java|kts)(?::\d{1,6})?|Native Method|Unknown Source(?::\d{1,6})?|[\w$-]+')
HEADER = re.compile(r'\s*(Caused by: |Suppressed: )?(' + _CLASS + r')(?::.*)?')
MORE = re.compile(r'\s*\.\.\. \d{1,6} more\s*')
NATIVE = re.compile(r'\s*#\d{1,3} pc [0-9a-fA-F]{1,16}\s+(/[\w./~=+-]{1,200})(?:\s+\(([\w:~.+-]{1,200})\+\d{1,8}\))?.*')


def _text(value):
    return value if isinstance(value, str) else None


def clean_stack(stack):
    """The stack trace with only the lines that name code, and how many lines were dropped. Exception messages are
    cut after the class name; any other line (a message over several lines, a log line, a value) is dropped."""
    kept, dropped = [], 0
    for line in stack.replace('\r\n', '\n').replace('\r', '\n').split('\n')[:MAX_LINES]:
        if not line.strip():
            continue
        frame = FRAME.fullmatch(line)
        if frame:
            where = frame.group(2)
            where = where if LOCATION.fullmatch(where) else '?'
            kept.append(f'\tat {frame.group(1)}({where})')
            continue
        if MORE.fullmatch(line):
            kept.append('\t' + line.strip())
            continue
        native = NATIVE.fullmatch(line)
        if native:
            symbol = f' ({native.group(2)})' if native.group(2) else ''
            kept.append(f'{line.strip().split(" pc ")[0]} pc {native.group(1)}{symbol}')
            continue
        header = HEADER.fullmatch(line)
        if header:
            kept.append((header.group(1) or '') + header.group(2))
            continue
        dropped += 1
    return '\n'.join(kept), dropped


def exception_class(cleaned):
    """The first exception class named in the cleaned stack, or '' (a native crash may name none)."""
    for line in cleaned.split('\n'):
        if not line.startswith(('\t', '#')):
            return line.replace('Caused by: ', '').replace('Suppressed: ', '')[:140]
    return ''


def top_frame(cleaned):
    for line in cleaned.split('\n'):
        if line.startswith(('\tat ', '#')):
            return line.strip()[:200]
    return ''


def group_key(kind, cleaned):
    """One fingerprint per kind of failure: the kind, the exception class and the first six frames without their
    line numbers, so the same failure in the next build (where the lines move) stays in its group."""
    frames = [re.sub(r':\d+\)$', ')', line.strip()) for line in cleaned.split('\n')
              if line.startswith(('\tat ', '#'))][:6]
    text = '\n'.join([kind, exception_class(cleaned)] + frames)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def parse_time(value, now):
    """The moment of the crash in UTC, as `YYYY-MM-DDTHH:MM:SSZ`: an ISO 8601 time with a zone, not in the future
    (beyond the phone clock's slack) and not older than a year."""
    text = _text(value)
    if not text or len(text) > 40:
        raise CrashError('occurred_at must be an ISO 8601 time with a zone, for example 2026-12-01T10:15:00Z.',
                         'crash_invalid')
    try:
        moment = datetime.fromisoformat(text.replace('Z', '+00:00').replace('z', '+00:00'))
    except ValueError:
        raise CrashError('occurred_at must be an ISO 8601 time with a zone, for example 2026-12-01T10:15:00Z.',
                         'crash_invalid') from None
    if moment.tzinfo is None:
        raise CrashError('occurred_at needs its time zone (Z for UTC).', 'crash_invalid')
    moment = moment.astimezone(timezone.utc)
    if moment > now + FUTURE or moment < now - timedelta(days=366):
        raise CrashError('occurred_at is not a time this report can have.', 'crash_invalid')
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def content_hash(report):
    """The fingerprint of what the app sent, so a repeat of the same report is answered once and the same report ID
    with other content is refused (P157)."""
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check(report, max_kb, now):
    """The record to store from what the app sent, or a refusal (`CrashError`). `now` is an aware UTC time."""
    if isinstance(report, str):
        if len(report.encode()) > max_kb * 1024:
            raise CrashError(f'A crash report may be at most {max_kb} KB.', 'crash_too_large')
        try:
            report = json.loads(report)
        except ValueError:
            raise CrashError('The crash report must be a JSON object.', 'crash_invalid') from None
    if not isinstance(report, dict):
        raise CrashError('The crash report must be a JSON object.', 'crash_invalid')
    if len(json.dumps(report, ensure_ascii=False).encode()) > max_kb * 1024:
        raise CrashError(f'A crash report may be at most {max_kb} KB.', 'crash_too_large')
    extra = sorted(set(report) - set(FIELDS))
    if extra:
        raise CrashError('A crash report carries only ' + ', '.join(FIELDS) + '. Not allowed: ' + ', '.join(extra)
                         + '.', 'crash_field_not_allowed')
    for field in REQUIRED:
        if report.get(field) in (None, ''):
            raise CrashError(f'{field} is needed.', 'crash_invalid')
    report_id = _text(report['report_id'])
    if not report_id or not REPORT_ID.fullmatch(report_id):
        raise CrashError('report_id must be a UUID made by the app for this report.', 'crash_invalid')
    kind = report.get('kind') or 'crash'
    if kind not in KINDS:
        raise CrashError('kind must be crash, anr or native.', 'crash_invalid')
    version = _text(report['app_version'])
    if not version or not APP_VERSION.fullmatch(version):
        raise CrashError('app_version must be 1 to 40 of letters, digits and . + _ -.', 'crash_invalid')
    build = report.get('app_build')
    if build is not None and (isinstance(build, bool) or not isinstance(build, int) or not 0 < build < 10 ** 10):
        raise CrashError('app_build must be a whole number.', 'crash_invalid')
    sdk = report['android_sdk']
    if isinstance(sdk, bool) or not isinstance(sdk, int) or not SDK_LOW <= sdk <= SDK_HIGH:
        raise CrashError(f'android_sdk must be the Android API level, {SDK_LOW} to {SDK_HIGH}.', 'crash_invalid')
    device = report.get('device')
    if device not in (None, '') and (not isinstance(device, str) or not DEVICE.fullmatch(device)):
        raise CrashError('device must be the maker and model only, 1 to 60 of letters, digits, spaces and . _ ( ) + -.',
                         'crash_invalid')
    screen = report.get('screen')
    if screen not in (None, '') and (not isinstance(screen, str) or not SCREEN.fullmatch(screen)):
        raise CrashError("screen must be the screen's code name, 1 to 60 of letters, digits and . _ -.",
                         'crash_invalid')
    stack = _text(report['stack'])
    if stack is None:
        raise CrashError('stack must be text.', 'crash_invalid')
    cleaned, dropped = clean_stack(stack)
    if not cleaned:
        raise CrashError('The stack names no code: nothing could be kept.', 'crash_invalid')
    return {
        'report_id': report_id.lower(), 'kind': kind, 'app_version': version, 'app_build': build or 0,
        'android_sdk': sdk, 'device': device or '', 'occurred_at': parse_time(report['occurred_at'], now),
        'screen': screen or '', 'stack': cleaned, 'lines_removed': dropped,
        'exception_class': exception_class(cleaned), 'top_frame': top_frame(cleaned),
        'group_key': group_key(kind, cleaned), 'content_hash': content_hash(report),
    }


def person_key(user, hour):
    """The cache key that counts one person's reports in one hour, without their name: a one-way hash."""
    return 'phone_app:crash:' + hashlib.sha256(f'{user}\0{hour}'.encode()).hexdigest()[:24]


def alert_for_group(record):
    """The admin inbox alert for a new kind of crash. It names code and versions only, never a person."""
    detail = [f"{record['exception_class'] or 'A native crash'}", f"at {record['top_frame'] or 'an unknown place'}",
              f"App {record['app_version']}, Android API {record['android_sdk']}"]
    return {'key': f"crash.{record['group_key']}", 'severity': 'warning', 'state': 'open',
            'title': 'A new kind of crash in the phone app', 'detail': '\n'.join(detail), 'host': '',
            'link': f"/desk/app-crash-report?group_key={record['group_key']}"}


def alert_rising(count, threshold, open_it=True):
    return {'key': 'crashes.rising', 'severity': 'warning', 'state': 'open' if open_it else 'resolved',
            'title': 'Phone app crashes are rising',
            'detail': f'{count} crash reports in the last hour (the alert opens at {threshold}).', 'host': '',
            'link': '/desk/app-crash-report'}
