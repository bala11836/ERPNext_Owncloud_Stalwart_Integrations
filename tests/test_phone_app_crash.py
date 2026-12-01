"""Crash reports from the phone app (P150): nothing personal is kept, the limits hold, a report is saved once, and a
new kind of crash raises one alert. Frappe is faked; the module's own code is imported for real."""
import json
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='asha@example.com')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.ValidationError = type('ValidationError', (Exception,), {})
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.DuplicateEntryError = type('DuplicateEntryError', (Exception,), {})


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda **_: None
utils = types.ModuleType('frappe.utils')
NOW = datetime(2026, 12, 1, 12, 0, 0)
utils.now_datetime = lambda: NOW
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.add_to_date = lambda value, hours=0: value + timedelta(hours=hours)
fake.utils = utils
model = types.ModuleType('frappe.model')
document = types.ModuleType('frappe.model.document')
document.Document = object
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.model': model, 'frappe.model.document': document})

from erpnext_drive_integrations.phone_app import api, crash, crash_rules as rules  # noqa: E402

UTC_NOW = datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc)
STACK = '\n'.join([
    'java.lang.IllegalStateException: Employee Ravi Kumar (ravi@example.com) has no site 98765 43210',
    '\tat com.example.erp.app.TeamScreen.mark(TeamScreen.kt:120)',
    '\tat com.example.erp.app.TeamScreen$onClick$1.invoke(TeamScreen.kt:88)',
    '\tat androidx.compose.ui.Foo.bar(Unknown Source:4)',
    'the worker said: please call me on 98765 43210',
    'Caused by: java.lang.NullPointerException: Attempt to read site of Ravi',
    '\tat com.example.erp.app.Sites.find(Sites.kt:12)',
    '\t... 14 more',
])


def report(**changes):
    out = {'report_id': '0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a2b', 'kind': 'crash', 'app_version': '0.4.1+ab12cd',
           'app_build': 41, 'android_sdk': 34, 'device': 'Samsung SM-A155F', 'occurred_at': '2026-12-01T06:15:00Z',
           'screen': 'team.mark', 'stack': STACK}
    out.update(changes)
    return out


class RulesTests(unittest.TestCase):
    def test_nothing_but_code_is_kept_from_the_stack(self):
        record = rules.check(report(), 64, UTC_NOW)
        for personal in ('Ravi', 'ravi@example.com', '98765', 'please call', 'Attempt to read'):
            self.assertNotIn(personal, record['stack'])
        self.assertIn('java.lang.IllegalStateException', record['stack'])
        self.assertIn('\tat com.example.erp.app.TeamScreen.mark(TeamScreen.kt:120)', record['stack'])
        self.assertIn('Caused by: java.lang.NullPointerException', record['stack'])
        self.assertIn('\t... 14 more', record['stack'])
        self.assertEqual(record['lines_removed'], 1)
        self.assertEqual(record['exception_class'], 'java.lang.IllegalStateException')
        self.assertEqual(record['top_frame'], 'at com.example.erp.app.TeamScreen.mark(TeamScreen.kt:120)')
        self.assertEqual(record['occurred_at'], '2026-12-01T06:15:00Z')

    def test_a_frame_location_that_is_not_a_file_name_is_replaced(self):
        record = rules.check(report(stack='java.lang.Error\n\tat a.b.C.d(asha@example.com)'), 64, UTC_NOW)
        self.assertIn('\tat a.b.C.d(?)', record['stack'])
        self.assertNotIn('asha', record['stack'])

    def test_native_frames_are_kept_without_their_offsets_text(self):
        native = '#00 pc 000000000004f3a8  /apex/com.android.runtime/lib64/bionic/libc.so (abort+164) (BuildId: 1a2b)'
        record = rules.check(report(kind='native', stack=native), 64, UTC_NOW)
        self.assertEqual(record['stack'], '#00 pc /apex/com.android.runtime/lib64/bionic/libc.so (abort)')

    def test_any_other_field_is_refused(self):
        for extra in ('user', 'email', 'logcat', 'employee'):
            with self.assertRaises(rules.CrashError) as caught:
                rules.check(report(**{extra: 'x'}), 64, UTC_NOW)
            self.assertEqual(caught.exception.code, 'crash_field_not_allowed')

    def test_fields_are_checked(self):
        bad = ({'report_id': 'one'}, {'kind': 'oops'}, {'app_version': 'a b'}, {'android_sdk': '34'},
               {'android_sdk': 99}, {'device': 'Asha\'s phone'}, {'screen': 'team mark'}, {'occurred_at': 'yesterday'},
               {'occurred_at': '2026-12-01T06:15:00'}, {'occurred_at': '2026-12-02T06:15:00Z'},
               {'stack': 'only words here'}, {'app_build': True}, {'stack': None})
        for change in bad:
            with self.assertRaises(rules.CrashError, msg=change) as caught:
                rules.check(report(**change), 64, UTC_NOW)
            self.assertEqual(caught.exception.code, 'crash_invalid', change)

    def test_size_is_limited(self):
        with self.assertRaises(rules.CrashError) as caught:
            rules.check(report(stack=STACK + '\n' + '\tat a.b.C.d(C.kt:1)\n' * 4000), 64, UTC_NOW)
        self.assertEqual(caught.exception.code, 'crash_too_large')
        with self.assertRaises(rules.CrashError) as caught:
            rules.check(json.dumps(report(stack='x' * 70000)), 64, UTC_NOW)
        self.assertEqual(caught.exception.code, 'crash_too_large')

    def test_the_group_survives_moved_lines_and_differs_by_failure(self):
        first = rules.check(report(), 64, UTC_NOW)['group_key']
        moved = rules.check(report(stack=STACK.replace('TeamScreen.kt:120', 'TeamScreen.kt:131')), 64, UTC_NOW)
        other = rules.check(report(stack=STACK.replace('IllegalStateException', 'IllegalArgumentException')), 64,
                            UTC_NOW)
        self.assertEqual(first, moved['group_key'])
        self.assertNotEqual(first, other['group_key'])
        self.assertRegex(first, r'^[0-9a-f]{16}$')

    def test_settings_have_defaults_and_ranges(self):
        self.assertEqual(rules.settings_from({}), {'retention_days': 30, 'max_report_kb': 64,
                                                  'reports_per_person_hour': 20, 'rising_per_hour': 20})
        self.assertEqual(rules.checked_setting('retention_days', '90'), 90)
        for wrong in (6, 181, '3.5', 'ten', True, 30.5):
            with self.assertRaises(ValueError):
                rules.checked_setting('retention_days', wrong)
        self.assertEqual(rules.settings_from({'retention_days': 999})['retention_days'], 30)

    def test_the_person_is_counted_by_a_hash_only(self):
        key = rules.person_key('asha@example.com', '2026-12-01 12')
        self.assertNotIn('asha', key)
        self.assertNotEqual(key, rules.person_key('ravi@example.com', '2026-12-01 12'))

    def test_alerts_name_no_person(self):
        record = rules.check(report(), 64, UTC_NOW)
        alert = rules.alert_for_group(record)
        self.assertRegex(alert['key'], r'^[a-z0-9._:-]{1,80}$')
        self.assertNotIn('Ravi', json.dumps(alert))
        self.assertEqual(rules.alert_rising(25, 20, open_it=False)['state'], 'resolved')


class Site:
    def __init__(self):
        self.rows, self.cache, self.alerts = {}, {}, []

    # frappe.db
    def exists(self, doctype, filters=None):
        if doctype == 'DocType':
            return False  # no settings record: the defaults
        return any(all(row.get(k) == v for k, v in filters.items()) for row in self.rows.values())

    def get_value(self, doctype, filters, fields, as_dict=False):
        for row in self.rows.values():
            if all(row.get(k) == v for k, v in filters.items()):
                return types.SimpleNamespace(**{f: row.get(f) for f in fields})
        return None

    def count(self, doctype, filters):
        return len(self.rows)

    def rollback(self):
        pass

    # frappe.cache
    def get_value_cache(self, key):
        return self.cache.get(key)

    def set_value_cache(self, key, value, expires_in_sec=None):
        self.cache[key] = value

    def get_doc(self, values):
        site = self

        class Doc(dict):
            def insert(self, ignore_permissions=False):
                site.rows[self['report_id']] = dict(self)
        return Doc(values)


class ReceiveTests(unittest.TestCase):
    def setUp(self):
        self.site = site = Site()
        fake.db = types.SimpleNamespace(exists=site.exists, get_value=site.get_value, count=site.count,
                                        rollback=site.rollback)
        fake.cache = types.SimpleNamespace(get_value=site.get_value_cache, set_value=site.set_value_cache)
        fake.get_doc = site.get_doc
        fake.session.user = 'asha@example.com'
        fake.local.response = {}
        self.raised = []
        self._raise = crash.raise_alert
        crash.raise_alert = self.raised.append
        crash.datetime = types.SimpleNamespace(now=lambda tz=None: UTC_NOW)

    def tearDown(self):
        crash.raise_alert = self._raise
        crash.datetime = datetime

    def test_a_report_is_stored_once_without_the_sender(self):
        first = api.report_crash(report())
        self.assertEqual((first['ok'], first['repeated']), (True, False))
        stored = self.site.rows[report()['report_id']]
        self.assertNotIn('asha@example.com', json.dumps(stored, default=str))
        again = api.report_crash(report())
        self.assertTrue(again['repeated'])
        self.assertEqual(len(self.site.rows), 1)
        self.assertEqual([a['key'] for a in self.raised], [f"crash.{first['group']}"])

    def test_the_same_id_with_other_content_is_refused(self):
        api.report_crash(report())
        with self.assertRaises(fake.ValidationError):
            api.report_crash(report(app_version='0.4.2'))
        self.assertEqual(fake.local.response['code'], 'request_id_mismatch')

    def test_the_hourly_limit_per_person(self):
        for number in range(20):
            api.report_crash(report(report_id=f'0b7a4f8e-2c1d-4e5f-9a8b-{number:012d}'))
        with self.assertRaises(fake.ValidationError):
            api.report_crash(report(report_id='0b7a4f8e-2c1d-4e5f-9a8b-999999999999'))
        self.assertEqual(fake.local.response['code'], 'crash_rate_limited')
        self.assertIn('crashes.rising', [a['key'] for a in self.raised])

    def test_only_signed_in_people(self):
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.report_crash(report())
        self.assertEqual(fake.local.response['code'], 'not_signed_in')

    def test_a_refusal_carries_its_code(self):
        with self.assertRaises(fake.ValidationError):
            api.report_crash(report(email='asha@example.com'))
        self.assertEqual(fake.local.response['code'], 'crash_field_not_allowed')
        self.assertEqual(self.site.rows, {})


class RecordTests(unittest.TestCase):
    def test_the_stored_fields_are_the_record_s_fields(self):
        import pathlib
        folder = pathlib.Path(rules.__file__).parent / 'doctype' / 'app_crash_report' / 'app_crash_report.json'
        fields = {f['fieldname'] for f in json.loads(folder.read_text(encoding='utf-8'))['fields']}
        record = rules.check(report(), 64, UTC_NOW)
        self.assertLessEqual(set(record) | {'received_at', 'new_group'}, fields)
        self.assertFalse({'user', 'owner_email', 'employee', 'email', 'message'} & fields)

    def test_settings_record_matches_the_rules(self):
        import pathlib
        path = pathlib.Path(rules.__file__).parent / 'doctype' / 'app_crash_settings' / 'app_crash_settings.json'
        fields = {f['fieldname']: f for f in json.loads(path.read_text(encoding='utf-8'))['fields']}
        for spec in rules.SETTINGS:
            self.assertEqual(fields[spec['key']]['default'], str(spec['default']))
            self.assertIn(f"{spec['low']} to {spec['high']}", fields[spec['key']]['description'])



class HookTests(unittest.TestCase):
    def test_the_module_s_jobs_are_composed(self):
        from erpnext_drive_integrations import hooks
        self.assertIn('erpnext_drive_integrations.phone_app.crash.clean_up', hooks.scheduler_events['daily'])
        self.assertIn('erpnext_drive_integrations.phone_app.crash.check_rising', hooks.scheduler_events['hourly'])
        self.assertIn('erpnext_drive_integrations.phone_app.cockpit.ensure_default_cards', hooks.after_migrate)

if __name__ == '__main__':
    unittest.main()
