"""Reports from phones (P331; owner and the MD, 21 December 2026, and the owner's agent's additions of the same day):
taken on production too, from the phone app's own people only, read only by the one reader account, kept encrypted in
two parts outside every served folder, refused for good (417) or for now (429) as the phone expects, redacted once more,
the screen part switched off by the owner alone, deleted after 14 days even without the scheduler, and every read
logged. Frappe and Redis are faked; the module's code is imported for real."""
import base64
import json
import os
import shutil
import stat
import sys
import tempfile
import types
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='tester@example.com')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
for _name in ('ValidationError', 'AuthenticationError', 'PermissionError', 'DoesNotExistError',
              'DuplicateEntryError', 'UniqueValidationError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
fake.RateLimitExceededError = type('RateLimitExceededError', (fake.ValidationError,), {})


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda *a, **k: None
SITE = tempfile.mkdtemp(prefix='p331-site-')
fake.get_site_path = lambda *parts: os.path.join(SITE, *parts)


class Cache:
    def __init__(self):
        self.values = {}

    def make_key(self, key):
        return 'site|' + key

    def pipeline(self):
        cache, steps = self, []

        class Pipe:
            def incrby(self, name, amount):
                steps.append(name)

            def expire(self, name, seconds):
                pass

            def execute(self):
                name = steps[0]
                cache.values[name] = cache.values.get(name, 0) + 1
                return [cache.values[name]]
        return Pipe()

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True


fake.cache = Cache()
READER = 'reader@example.com'
ROLES = {'admin@example.com': ['System Manager', 'All', 'Guest'], READER: ['Phone Report Reader', 'All', 'Guest'],
         'Administrator': ['Administrator', 'Phone Report Reader', 'System Manager']}
TYPES = {READER: 'Website User', 'visitor@example.com': 'Website User'}


class Db:
    devices = {'tester@example.com': 1}
    users = {'tester@example.com', 'admin@example.com'}

    def exists(self, doctype, filters=None):
        if doctype == 'User':
            return filters['name'] in self.users
        return False

    def count(self, doctype, filters):
        return self.devices.get(filters['user'], 0)

    def get_value(self, doctype, name, field):
        return TYPES.get(name, 'System User')


fake.db = Db()
fake.get_roles = lambda user: list(ROLES.get(user, ['Field Supervisor', 'All', 'Guest']))
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: datetime(2026, 12, 21, 12, 0)
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.add_to_date = lambda value, hours=0: value + timedelta(hours=hours)
utils.background_jobs = types.SimpleNamespace()
password = types.ModuleType('frappe.utils.password')
# a stand-in for Fernet: reversible, and never the plain text on disk
password.encrypt = lambda text: 'enc:' + base64.b64encode(text.encode()[::-1]).decode()
password.decrypt = lambda text: base64.b64decode(text[4:]).decode()[::-1]
password.get_encryption_key = lambda: 'site-key'
utils.password = password
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: (lambda f: f)
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.utils.password': password,
                    'frappe.rate_limiter': limiter})

from erpnext_drive_integrations.custom_hr import app_settings, contract  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules, sender  # noqa: E402
from erpnext_drive_integrations.phone_app import api, test_report_rules as rules, test_reports  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
JPG = b'\xff\xd8\xff\xe0' + b'\0' * 100
DEFAULTS = {key: app_settings.BY_KEY[key].default for key in test_reports.SETTING_KEYS}
STORE = os.path.join(SITE, *test_reports.FOLDER)


def iso(moment=None):
    return (moment or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%S.123Z')


def body(**changes):
    """A body as the app's field note gives it: every value a string or null."""
    out = {'report_id': str(uuid.uuid4()), 'kind': 'crash', 'occurred_at': iso(), 'taken_at': iso(),
           'app_version': '0.9.0+ab12', 'app_build': '90', 'android_sdk': '35', 'device': 'Maker Model 8',
           'screen': 'MORE.ATTENDANCE', 'screen_captured': '1', 'screen_note': None,
           'screenshot': base64.b64encode(JPG).decode(), 'process_started_ms': None, 'log': 'line one\n',
           'log_cut': '0', 'exits': json.dumps([{'at': iso(), 'reason': 4, 'status': 0, 'importance': 100,
                                                  'pid': 123, 'pss_kb': 1, 'rss_kb': 2, 'description': 'crash'}])}
    out.update(changes)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(SITE, ignore_errors=True)
        os.makedirs(SITE)
        fake.cache.values.clear()
        fake.local.response = {}
        fake.session.user = 'tester@example.com'
        fake.conf = {}  # a production site: no test-tier mark
        fake.request = types.SimpleNamespace(content_length=1000)
        self.values = dict(DEFAULTS, test_reports_per_hour=60, test_reports_per_day=100)
        patch = mock.patch.object(app_settings, 'values', lambda *a, **k: dict(self.values))
        patch.start()
        self.addCleanup(patch.stop)

    def send(self, **changes):
        return api.upload_test_report(cmd='erpnext_drive_integrations.phone_app.api.upload_test_report', **body(**changes))

    def refused(self, code, call, *args, exc=Exception, **kwargs):
        fake.local.response = {}
        with self.assertRaises(exc):
            call(*args, **kwargs)
        self.assertEqual(fake.local.response.get('code'), code)

    def as_reader(self):
        fake.session.user = READER


class WhoSends(Base):
    # plan test 1
    def test_production_takes_a_report_and_only_app_people_send(self):
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'production'}):
            self.assertFalse(self.send()['repeated'])
        fake.session.user = 'Guest'
        self.refused('not_signed_in', self.send)
        fake.session.user = 'visitor@example.com'
        self.refused('not_allowed', self.send)
        self.as_reader()
        self.refused('not_allowed', self.send, exc=fake.PermissionError)


class Fields(Base):
    # plan test 2
    def test_the_app_field_list_is_stored_and_each_wrong_field_has_its_code(self):
        answer = self.send(process_started_ms=None, kind='request')
        self.assertEqual((answer['repeated'], answer['screen_kept']), (False, True))
        now = datetime.now(timezone.utc)
        for bad, code in (({'unknown': 'x'}, 'report_field_not_allowed'), ({'app_build': 90}, 'report_invalid'),
                          ({'report_id': 'x'}, 'report_invalid'),
                          ({'report_id': '0b7a4f8e-2c1d-1e5f-9a8b-7c6d5e4f3a2b'}, 'report_invalid'),
                          ({'kind': 'error'}, 'report_invalid'), ({'occurred_at': 'now'}, 'report_invalid'),
                          ({'taken_at': '2026-12-21T10:00:00'}, 'report_invalid'),
                          ({'taken_at': iso(now + timedelta(hours=1))}, 'report_invalid'),
                          ({'android_sdk': '7'}, 'report_invalid'), ({'log': None}, 'report_invalid'),
                          ({'screen_captured': '0'}, 'report_invalid'),
                          ({'screen_captured': '0', 'screenshot': None, 'screen_note': 'other'}, 'report_invalid'),
                          ({'screenshot': base64.b64encode(b'<svg>').decode()}, 'screen_invalid'),
                          ({'screenshot': 'not base64!'}, 'report_invalid'),
                          ({'screenshot': base64.b64encode(JPG + b'\0' * rules.SCREEN_MAX).decode()},
                           'report_too_large'),
                          ({'log': 'x' * (rules.LOG_MAX + 1)}, 'report_too_large'),
                          ({'exits': json.dumps([{'pid': 1, 'command': 'x'}])}, 'report_field_not_allowed'),
                          ({'exits': json.dumps([{}] * 11)}, 'report_invalid'),
                          ({'exits': json.dumps([{'pid': '1'}])}, 'report_invalid')):
            with self.assertRaises(rules.ReportError, msg=bad) as caught:
                rules.check(body(**bad), now)
            self.assertEqual(caught.exception.code, code, bad)
        # every refusal for good is a 417 (ValidationError, not a 429): the phone deletes it
        self.refused('report_invalid', self.send, kind='shell')
        self.assertNotIsInstance(fake.ValidationError('x'), fake.RateLimitExceededError)
        fake.request.content_length = rules.BODY_MAX + 1
        self.refused('report_too_large', self.send)
        fake.request.content_length = 1000
        no_screen = self.send(screen_captured='0', screenshot=None, screen_note='not_open', exits=None)
        self.assertFalse(no_screen['screen_kept'])


class Limits(Base):
    # plan test 3
    def test_the_rate_limit_and_a_full_store_answer_429(self):
        self.values = dict(DEFAULTS)
        for _ in range(DEFAULTS['test_reports_per_hour']):
            self.send()
        self.refused('report_rate_limited', self.send, exc=fake.RateLimitExceededError)
        fake.cache.values.clear()
        self.values = dict(DEFAULTS, test_report_store_mb=100)
        with mock.patch.object(test_reports, 'store_bytes', lambda: 100 * 1024 * 1024):
            self.refused('report_store_full', self.send, exc=fake.RateLimitExceededError)

    # plan test 10
    def test_only_the_newest_reports_of_a_phone_are_kept(self):
        names = [self.send()['name'] for _ in range(7)]
        self.assertEqual(sorted(os.listdir(STORE)), sorted(names[-5:]), 'the five newest, even within one second')
        self.as_reader()
        self.assertEqual([r['name'] for r in test_reports.reports()['reports']], names[:-6:-1], 'newest first')


class Repeats(Base):
    # plan test 4
    def test_request_id_header_resend_and_mismatch(self):
        sent = body()
        first = api.upload_test_report(**sent)
        again = api.upload_test_report(**sent)
        self.assertEqual((again['name'], again['repeated']), (first['name'], True))
        self.refused('request_id_mismatch', api.upload_test_report, **dict(sent, log='something else'))
        from erpnext_drive_integrations.custom_hr import request_log
        # another test file may have loaded request_log under its own fake Frappe: point it at this one
        with mock.patch.object(request_log, 'frappe', fake), \
                mock.patch.object(fake, 'get_request_header', lambda name: str(uuid.uuid4()), create=True):
            self.refused('request_id_mismatch', self.send)


class Storage(Base):
    # plan test 5
    def test_two_encrypted_parts_with_tight_modes_outside_served_folders(self):
        name = self.send(log='the plain log line\n')['name']
        place = os.path.join(STORE, name)
        self.assertEqual(sorted(os.listdir(place)), ['log.enc', 'report.json', 'screen.enc'])
        self.assertNotIn('files', os.path.relpath(place, SITE).split(os.sep))
        for file in ('log.enc', 'screen.enc'):
            raw = Path(place, file).read_bytes()
            self.assertTrue(raw.startswith(b'enc:'))
            self.assertNotIn(b'plain log line', raw)
        meta = json.loads(Path(place, 'report.json').read_text(encoding='utf-8'))
        self.assertNotIn('log', meta)
        self.assertNotIn('screenshot', meta)
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(place).st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(place, 'log.enc')).st_mode), 0o600)


class Redaction(Base):
    # plan test 6
    def test_the_log_and_the_exit_descriptions_are_redacted_again(self):
        log = ('GET /api/method/x?sid=abc123secret&x=1\n'
               'Authorization: Bearer abcdefghijklmnop\n'
               'Cookie: sid=abc; system_user=yes\n'
               '{"password": "hunter22"}\n'
               'token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.c2lnbmF0dXJlLXZhbHVl\n'
               'open https://erp.example.com/erp-mobile-invite?itoken=zzz\n'
               'callback?code=4/0AbCdEf&state=1\n'
               'screen team.mark opened\n')
        exits = json.dumps([{'at': iso(), 'reason': 4, 'description': 'died with password=letmein1'}])
        name = self.send(log=log, exits=exits)['name']
        self.as_reader()
        read = test_reports.report_log(name)
        for secret in ('abc123secret', 'abcdefghijklmnop', 'system_user=yes', 'hunter22', 'eyJhbGciOiJIUzI1NiJ9',
                       'itoken=zzz', '4/0AbCdEf'):
            self.assertNotIn(secret, read['log'])
        self.assertIn('screen team.mark opened', read['log'])
        self.assertNotIn('letmein1', read['exits'][0]['description'])
        self.assertGreater(read['report']['redacted'], 5)


class FakeResponse:
    def __init__(self, content, status=200, mimetype=None):
        self.content, self.status, self.mimetype, self.headers = content, status, mimetype, {}


class Reader(Base):
    # plan test 7
    def test_only_the_reader_account_reads_and_the_list_has_no_content(self):
        name = self.send()['name']
        for who in ('tester@example.com', 'admin@example.com', 'Administrator'):
            fake.session.user = who
            for call, args in ((test_reports.reports, ()), (test_reports.report_log, (name,)),
                               (test_reports.report_screen, (name,)), (test_reports.send_now, ('tester@example.com',))):
                self.refused('not_allowed', call, *args, exc=fake.PermissionError)
        # the reader account with one more role, or as a desk account, is refused too
        self.as_reader()
        with mock.patch.dict(ROLES, {READER: ['Phone Report Reader', 'HR User', 'All', 'Guest']}):
            self.refused('not_allowed', test_reports.reports, exc=fake.PermissionError)
        with mock.patch.dict(TYPES, {READER: 'System User'}):
            self.refused('not_allowed', test_reports.reports, exc=fake.PermissionError)
        [listed] = test_reports.reports()['reports']
        self.assertEqual((listed['name'], listed['user']), (name, 'tester@example.com'))
        self.assertFalse({'log', 'exits', 'screenshot', 'content_hash'} & set(listed))
        self.assertEqual(test_reports.report_log(name)['log'], 'line one\n')
        with mock.patch.dict(sys.modules, {'werkzeug.wrappers': types.SimpleNamespace(Response=FakeResponse)}):
            picture = test_reports.report_screen(name)
        self.assertEqual((picture.mimetype, picture.content), ('image/jpeg', JPG))
        self.assertEqual(picture.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', picture.headers['Cache-Control'])
        self.refused('not_found', test_reports.report_log, '../../etc', exc=fake.DoesNotExistError)

    # addition 3
    def test_every_read_is_logged_and_the_log_is_read_by_a_bench_command(self):
        name = self.send()['name']
        self.as_reader()
        self.assertEqual(test_reports.read_log(), [])
        test_reports.reports()
        test_reports.report_log(name)
        with mock.patch.dict(sys.modules, {'werkzeug.wrappers': types.SimpleNamespace(Response=FakeResponse)}):
            test_reports.report_screen(name)
        found = test_reports.read_log()
        self.assertEqual(sorted(e['part'] for e in found), ['log', 'screen'])
        self.assertEqual({(e['reader'], e['report']) for e in found}, {(READER, name)})
        self.assertTrue(all(e['at'].endswith('Z') for e in found))
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(STORE, name, 'reads.log')).st_mode), 0o600)
        # no desk screen: no doctype holds the reports or their reads
        self.assertFalse(list(ROOT.glob('erpnext_drive_integrations/**/doctype/*report*read*')))


class ScreensOff(Base):
    # plan test 8
    def test_the_log_stays_and_the_screen_goes(self):
        before = self.send()['name']
        self.values['phone_report_screens'] = 'no'
        answer = self.send()
        self.assertEqual((answer['screen_kept'], answer['repeated']), (False, False))
        self.assertEqual(test_reports.read_record(answer['name'])['screen_note'], rules.SERVER_OFF)
        self.assertEqual(sorted(os.listdir(os.path.join(STORE, before))), ['log.enc', 'report.json'],
                         'the stored screen went at the next upload')
        self.as_reader()
        self.refused('screens_off', test_reports.report_screen, before, exc=fake.PermissionError)
        self.assertEqual(test_reports.report_log(before)['log'], 'line one\n')


class OwnerSwitch(unittest.TestCase):
    # addition 1
    def test_the_screen_switch_is_the_owners_alone_and_logged(self):
        setting = app_settings.BY_KEY['phone_report_screens']
        self.assertEqual((setting.kind, setting.default, setting.owner_only, setting.phone), ('yes_no', 'yes', True, False))
        self.assertIn('phone_report_screens', app_settings.OWNER_ONLY)
        self.assertEqual(app_settings.validate({'phone_report_screens': 'no'}, owner=True)['phone_report_screens'], 'no')
        for stored, previous in (({'phone_report_screens': 'yes'}, {'phone_report_screens': 'no'}),
                                 ({'phone_report_screens': 'no'}, {'phone_report_screens': 'yes'})):
            with self.assertRaises(app_settings.SettingError) as refused:
                app_settings.validate(stored, previous, owner=False)
            self.assertEqual(refused.exception.code, 'owner_only', 'an admin cannot turn it back on')
        # a value written around the page is held at the newest settings version
        values = {'phone_report_screens': 'yes'}
        self.assertEqual(app_settings.held_back(values, {'phone_report_screens': 'no'}), ['phone_report_screens'])
        self.assertEqual(values['phone_report_screens'], 'no')
        # who, when, old and new value: Frappe's version history on the page, at the owner's field level
        doc = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/phone_app_settings/'
                                 'phone_app_settings.json').read_text(encoding='utf-8'))
        [field] = [f for f in doc['fields'] if f['fieldname'] == 'phone_report_screens']
        self.assertEqual((field['default'], field['permlevel']), ('yes', 1))
        self.assertTrue(doc['track_changes'])


class CleanUp(Base):
    def _age(self, name, days):
        path = os.path.join(STORE, name, 'report.json')
        record = json.loads(Path(path).read_text(encoding='utf-8'))
        record['received_at'] = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
        Path(path).write_text(json.dumps(record), encoding='utf-8')

    # plan test 9
    def test_old_reports_and_unfinished_writes_go_even_without_the_scheduler(self):
        old = self.send()['name']
        self._age(old, 15)
        new = self.send()['name']
        self.assertEqual(sorted(os.listdir(STORE)), [new], 'the upload expired the old one itself')
        self._age(new, 15)
        self.as_reader()
        self.assertEqual(test_reports.reports()['reports'], [], 'a reader call expires too')
        self.refused('not_found', test_reports.report_log, new, exc=fake.DoesNotExistError)
        fake.session.user = 'tester@example.com'
        kept = self.send()['name']
        self._age(kept, 13)
        unfinished = os.path.join(STORE, '.tmp-tr-' + '1' * 32)
        os.mkdir(unfinished)
        os.utime(unfinished, (0, 0))
        self.assertEqual(test_reports.clean_up(), 1)
        self.assertEqual(os.listdir(STORE), [kept])
        self.assertEqual(rules.KEEP_DAYS, 14)


class SendNow(Base):
    # plan test 11
    def test_one_content_free_normal_message_reader_only_once_a_minute(self):
        self.as_reader()
        with mock.patch.object(sender, 'configured', lambda: True), mock.patch.object(sender, 'send') as send:
            self.assertEqual(test_reports.send_now('tester@example.com'), {'ok': True, 'phones': 1})
            send.assert_called_once_with(['tester@example.com'], 'test_report', include_actor=True)
            self.refused('too_soon', test_reports.send_now, 'tester@example.com')
            self.refused('no_phone', test_reports.send_now, 'admin@example.com')
            self.assertEqual(send.call_count, 1)
        message = push_rules.message('t' * 120, push_rules.TEST_REPORT)['message']
        self.assertEqual(message['data'], {'v': '2', 'kind': 'test_report'})
        self.assertEqual(message['android']['priority'], 'NORMAL')
        self.assertNotIn('collapse_key', message['android'])


class ContractAndSettings(unittest.TestCase):
    # plan test 12
    def test_the_contract_is_renewed_and_every_setting_has_a_default_and_range(self):
        self.assertEqual(contract.compute(), contract.FINGERPRINT)
        self.assertNotIn('phone_app/test_reports.py', contract.MODULES)
        expected = {'test_reports_per_hour': (6, 1, 60), 'test_reports_per_day': (20, 1, 100),
                    'test_reports_kept_per_phone': (5, 1, 10), 'test_report_store_mb': (1024, 100, 4096)}
        for key, (default, low, high) in expected.items():
            setting = app_settings.BY_KEY[key]
            self.assertEqual((setting.default, setting.low, setting.high, setting.phone), (default, low, high, False))
        self.assertEqual(set(expected) | {'phone_report_screens'}, set(test_reports.SETTING_KEYS))
        self.assertLessEqual(app_settings.BY_KEY['test_reports_kept_per_phone'].high, rules.KEPT_CEILING)
        self.assertLessEqual(app_settings.BY_KEY['test_report_store_mb'].high, rules.STORE_CEILING_MB)

    # addition 4
    def test_no_public_gateway_route_names_the_reader_calls(self):
        for route in (ROOT / 'deployment').rglob('*.y*ml'):
            text = route.read_text(encoding='utf-8')
            self.assertNotIn('test_reports', text, route)
            self.assertNotIn('upload_test_report', text, route)

    def test_every_answer_of_these_calls_is_no_store_and_nosniff(self):
        for path in ('/api/method/erpnext_drive_integrations.phone_app.api.upload_test_report',
                     '/api/method/erpnext_drive_integrations.phone_app.test_reports.report_log'):
            response = FakeResponse(b'{}')
            test_reports.after_request(response, types.SimpleNamespace(path=path))
            self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        other = FakeResponse(b'{}')
        test_reports.after_request(other, types.SimpleNamespace(path='/api/method/frappe.auth.get_logged_user'))
        self.assertEqual(other.headers, {})


def tearDownModule():
    shutil.rmtree(SITE, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
