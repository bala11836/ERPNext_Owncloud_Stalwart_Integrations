"""custom-hr: the phone app's settings on a (faked) site (P141, P142, P143; the review of 7c2511c).

The real modules run here (app_settings, face_settings, app_start, app_release, access, the doctype controllers,
team_tasks' trail rule) against a small fake Frappe: the stored settings, the numbered settings versions, the owner
named on the server, writes that went around the page, the stricter of then and now, the start answer, the download
page's limit, headers and file. Nothing here needs a live site.
"""
import hashlib
import importlib
import json
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOW = datetime(2026, 12, 1, 9)
PKG = 'erpnext_drive_integrations.custom_hr'
FRESH = (f'{PKG}.access', f'{PKG}.app_release', f'{PKG}.app_start',
         f'{PKG}.doctype.phone_app_settings.phone_app_settings',
         f'{PKG}.doctype.phone_app_settings_version.phone_app_settings_version',
         f'{PKG}.doctype.field_face_settings.field_face_settings')
FAKED = ('frappe', 'frappe.utils', 'frappe.utils.response', 'frappe.model', 'frappe.model.document',
         'frappe.rate_limiter', 'werkzeug', 'werkzeug.wrappers', 'erpnext_drive_integrations.admin_alerts.api')


class Refused(Exception):
    pass


class Duplicate(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Response:
    def __init__(self, body=b'', status=200, mimetype=None):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}


class Site:
    """The fake site: singles, settings versions, users and their roles, the admin alert inbox, the error log."""

    def __init__(self, folder):
        self.singles = {'Phone App Settings': {}, 'Field Face Settings': {}}
        self.rules = []
        self.versions = []
        self.roles = {'admin@x': {'System Manager'}, 'owner@x': {'System Manager'}, 'hr@x': {'HR User'},
                      'Administrator': {'System Manager'}}
        self.users = {'admin@x': Row(enabled=1, full_name='An Admin'), 'owner@x': Row(enabled=1, full_name='The Owner'),
                      'hr@x': Row(enabled=1, full_name='A Person'), 'gone@x': Row(enabled=0)}
        self.alerts, self.logged, self.sent = [], [], []
        self.folder = folder


def install(site, owners=('owner@x',), limiter=True):
    """A fake Frappe for `site`, put in sys.modules; the modules under test are imported fresh on it."""
    frappe = types.ModuleType('frappe')
    frappe.conf = {'custom_hr_owners': list(owners)}
    frappe.flags = Row()
    frappe.local = types.SimpleNamespace()
    frappe.session = types.SimpleNamespace(user='admin@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DuplicateEntryError = Refused, Refused, Duplicate
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe._ = lambda text: text

    class Cache:
        store = {}

        def get_value(self, key):
            return self.store.get(key)

        def set_value(self, key, value, expires_in_sec=None):
            self.store[key] = value

    frappe.cache = Cache()
    frappe.cache.store = {}

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.log_error = lambda title=None, message=None: site.logged.append(title)
    frappe.get_roles = lambda user=None: sorted(site.roles.get(user or frappe.session.user, set()))
    frappe.get_site_path = lambda *parts: str(site.folder.joinpath(*parts[1:]))

    def get_all(doctype, filters=None, fields=None, order_by=None, limit=None, pluck=None):
        if doctype == 'Role':
            return sorted({r for roles in site.roles.values() for r in roles} | {'HR Manager', 'Employee'})
        if doctype == 'Phone App Module Rule':
            return [Row(role=r, modules=m) for r, m in site.rules]
        if doctype == 'Phone App Settings Version':
            rows = list(site.versions)
            if filters and 'changed_at' in filters:
                rows = [r for r in rows if r.changed_at <= filters['changed_at'][1]]
            rows.sort(key=lambda r: r.version, reverse='desc' in (order_by or ''))
            return [Row({k: r[k] for k in fields}) for r in rows][:limit or None]
        return []

    frappe.get_all = get_all

    def get_value(doctype, name, field=None, *a, **k):
        if doctype == 'User':
            return (site.users.get(name) or Row()).get(field)
        if doctype == 'Employee':
            return 'A Worker' if field == 'employee_name' else None
        return None

    def sql(query, values=None, as_dict=False):
        assert 'FOR UPDATE' in query
        rows = sorted(site.versions, key=lambda r: r.version, reverse=True)[:1]
        return [Row(version=r.version, settings=r.settings) for r in rows]

    frappe.db = types.SimpleNamespace(get_singles_dict=lambda doctype, cast=False: dict(site.singles.get(doctype, {})),
                                      get_value=get_value, sql=sql)

    class Doc(Row):
        def __init__(self, values):
            super().__init__(values)
            self['flags'] = Row()

        def insert(self, ignore_permissions=False):
            from erpnext_drive_integrations.custom_hr.doctype.phone_app_settings_version.phone_app_settings_version \
                import PhoneAppSettingsVersion
            PhoneAppSettingsVersion.before_insert(self)  # the real controller's check
            if any(r.version == self.version for r in site.versions):
                raise Duplicate(self.version)
            site.versions.append(Row(version=self.version, settings=self.settings, changed_at=self.changed_at,
                                     changed_by=self.changed_by, source=self.source))
            return self

    frappe.get_doc = lambda values: Doc(values)

    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: site.now
    utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.get_url = lambda path='': 'https://erp.example.com' + path
    response = types.ModuleType('frappe.utils.response')

    def send_private_file(path):
        site.sent.append(path)
        sent = Response(b'')
        sent.headers['X-Accel-Redirect'] = '/protected/' + path
        return sent

    response.send_private_file = send_private_file
    model = types.ModuleType('frappe.model')
    document = types.ModuleType('frappe.model.document')

    class Document(Row):
        def __init__(self, values=None):
            super().__init__(values or {})
            self['flags'] = Row()

        def get(self, key, default=None):
            return dict.get(self, key, default)

        def set(self, key, value):
            self[key] = value

        def is_new(self):
            return not self.get('name')

    document.Document = Document
    limiter_module = types.ModuleType('frappe.rate_limiter')
    limits = []

    def rate_limit(**kw):
        limits.append(kw)
        return lambda fn: fn

    limiter_module.rate_limit = rate_limit
    werkzeug = types.ModuleType('werkzeug')
    wrappers = types.ModuleType('werkzeug.wrappers')
    wrappers.Response = Response
    alerts = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
    alerts.enabled = lambda: True
    alerts.validate = lambda body: body
    alerts.upsert = lambda source, body: site.alerts.append(body['key'])
    modules = {'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.response': response, 'frappe.model': model,
               'frappe.model.document': document, 'werkzeug': werkzeug, 'werkzeug.wrappers': wrappers,
               'erpnext_drive_integrations.admin_alerts.api': alerts}
    if limiter:
        modules['frappe.rate_limiter'] = limiter_module
    else:
        sys.modules.pop('frappe.rate_limiter', None)
    frappe.utils = utils
    sys.modules.update(modules)
    import erpnext_drive_integrations.admin_alerts as package
    package.api = alerts
    for name in FRESH:
        forget(name)
    if not limiter:  # whatever imported it meanwhile: this site has no rate limiter
        sys.modules.pop('frappe.rate_limiter', None)
    site.now = NOW
    site.frappe, site.limits = frappe, limits
    return frappe


def forget(name):
    """Drop a module so it is imported again on this test's fake Frappe: from sys.modules and from its package (a
    `from package import module` would otherwise hand back the copy bound to an earlier test's fake)."""
    sys.modules.pop(name, None)
    parent, _, short = name.rpartition('.')
    package = sys.modules.get(parent)
    if package is not None and hasattr(package, short):
        delattr(package, short)


class SiteTest(unittest.TestCase):
    def setUp(self):
        saved = {name: sys.modules.get(name) for name in FAKED + FRESH}
        import erpnext_drive_integrations.admin_alerts as package
        had_api = getattr(package, 'api', None)

        def restore():
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
            if had_api is None:
                if hasattr(package, 'api'):
                    del package.api
            else:
                package.api = had_api
        self.addCleanup(restore)
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        self.site = Site(folder)
        self.frappe = install(self.site, **self.options())
        self.a = importlib.import_module(f'{PKG}.app_settings')
        self.face = importlib.import_module(f'{PKG}.face_settings')

    def options(self):
        return {}

    def fresh(self, name):
        return importlib.import_module(f'{PKG}.{name}')

    def save_page(self, doctype, values, user):
        """The settings page's own save: validate on the real controller, store, then on_update."""
        self.frappe.session.user = user
        if doctype == 'Phone App Settings':
            module = self.fresh('doctype.phone_app_settings.phone_app_settings')
            doc = module.PhoneAppSettings({**self.site.singles[doctype], **values, 'module_rules': [],
                                           'doctype': doctype})
        else:
            module = self.fresh('doctype.field_face_settings.field_face_settings')
            doc = module.FieldFaceSettings({**self.site.singles[doctype], **values, 'doctype': doctype})
        doc.validate()
        self.site.singles[doctype] = {k: v for k, v in doc.items()
                                      if k not in ('flags', 'module_rules', 'name', 'doctype')}
        self.a.forget_newest()
        doc.on_update()
        return doc


class Owner(SiteTest):
    def test_only_a_user_listed_on_the_server_is_the_owner(self):
        access = self.fresh('access')
        self.assertTrue(access.is_owner('owner@x'))
        self.assertFalse(access.is_owner('admin@x'))  # a System Manager is the admin, not the owner
        self.frappe.conf['custom_hr_owners'].append('gone@x')
        self.assertFalse(access.is_owner('gone@x'))  # a disabled user is nobody's owner
        self.frappe.conf['custom_hr_owners'] = 'owner@x'  # not a list: nobody
        self.assertFalse(access.is_owner('owner@x'))

    def test_administrator_only_while_installing_or_migrating(self):
        access = self.fresh('access')
        self.assertFalse(access.is_owner('Administrator'))
        for flag in ('in_install', 'in_migrate', 'in_patch'):
            self.frappe.flags.clear()
            self.frappe.flags[flag] = True
            self.assertTrue(access.is_owner('Administrator'), flag)

    def test_an_admin_cannot_change_a_security_setting_and_the_owner_can(self):
        with self.assertRaises(Refused):
            self.save_page('Phone App Settings', {'lock_away_minutes': 10}, 'admin@x')
        self.save_page('Phone App Settings', {'lock_away_minutes': 10}, 'owner@x')
        self.assertEqual(self.site.singles['Phone App Settings']['lock_away_minutes'], 10)
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')  # the rest is the admin's
        self.assertEqual(self.a.values()['lock_away_minutes'], 10)

    def test_before_is_what_the_database_holds_not_what_the_form_claims(self):
        self.save_page('Phone App Settings', {'lock_away_minutes': 10}, 'owner@x')
        module = self.fresh('doctype.phone_app_settings.phone_app_settings')
        self.frappe.session.user = 'admin@x'
        doc = module.PhoneAppSettings({**self.site.singles['Phone App Settings'], 'lock_away_minutes': 20,
                                       'module_rules': [], 'doctype': 'Phone App Settings'})
        doc.get_doc_before_save = lambda: Row(lock_away_minutes=20)  # a form claiming the old value was 20
        with self.assertRaises(Refused):
            doc.validate()

    def test_the_face_security_numbers_too(self):
        with self.assertRaises(Refused):
            self.save_page('Field Face Settings', {'match_line': 0.5}, 'admin@x')
        self.save_page('Field Face Settings', {'match_line': 0.5}, 'owner@x')
        self.assertEqual(self.face.values()['match_line'], 0.5)


class Versions(SiteTest):
    def test_every_save_that_changes_a_value_is_a_numbered_version(self):
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')  # no change: no new version
        self.save_page('Field Face Settings', {'reregistration_days': 9}, 'admin@x')
        self.assertEqual([v.version for v in self.site.versions], [1, 2])
        self.assertEqual(self.a.settings_version(), 2)
        last = json.loads(self.site.versions[-1].settings)
        self.assertEqual((last['app']['remind_hours'], last['face']['reregistration_days']), (4, 9))

    def test_nobody_but_the_server_writes_a_version(self):
        module = self.fresh('doctype.phone_app_settings_version.phone_app_settings_version')
        forged = module.PhoneAppSettingsVersion({'version': 9, 'settings': '{}'})
        with self.assertRaises(Refused):
            forged.before_insert()
        forged.flags.server_record = True
        forged.before_insert()  # what record_version sets

    def test_a_number_taken_meanwhile_is_retried(self):
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        real = self.frappe.db.sql
        calls = []

        def stale(query, values=None, as_dict=False):  # the first read misses a save that came in between
            calls.append(query)
            return [] if len(calls) == 1 else real(query, values, as_dict)
        self.frappe.db.sql = stale
        self.site.singles['Phone App Settings']['remind_hours'] = 5
        self.assertEqual(self.a.record_version('Phone App Settings'), 2)
        self.assertEqual([v.version for v in self.site.versions], [1, 2])

    def test_in_force_reads_the_one_version_of_that_moment(self):
        self.save_page('Phone App Settings', {'location_max_age_minutes': 10}, 'admin@x')
        self.site.now = NOW + timedelta(hours=2)
        self.save_page('Phone App Settings', {'location_max_age_minutes': 3}, 'admin@x')
        self.assertEqual(self.a.in_force(NOW + timedelta(hours=1))['app']['location_max_age_minutes'], 10)
        self.assertEqual(self.a.in_force(NOW + timedelta(hours=3))['app']['location_max_age_minutes'], 3)
        self.assertEqual(self.a.in_force(NOW - timedelta(hours=1))['app']['location_max_age_minutes'], 3)  # before any

    def test_the_stricter_of_then_and_now(self):
        self.save_page('Phone App Settings', {'location_max_age_minutes': 3, 'auto_check_out_hours': 8}, 'admin@x')
        self.site.now = NOW + timedelta(hours=2)
        self.save_page('Phone App Settings', {'location_max_age_minutes': 10, 'auto_check_out_hours': 12}, 'admin@x')
        # A capture of the first hour: 3 then, 10 now -> 3. A capture now: 10.
        self.assertEqual(self.a.location_max_age(NOW + timedelta(hours=1)), timedelta(minutes=3))
        self.assertEqual(self.a.location_max_age(NOW + timedelta(hours=3)), timedelta(minutes=10))
        self.assertEqual(self.a.auto_check_out_hours(NOW + timedelta(hours=1)), 8)
        self.site.now = NOW + timedelta(hours=4)
        self.save_page('Phone App Settings', {'location_max_age_minutes': 2}, 'admin@x')
        self.assertEqual(self.a.location_max_age(NOW + timedelta(hours=3)), timedelta(minutes=2))  # now is stricter


class AroundThePage(SiteTest):
    def test_a_security_value_written_without_the_page_is_not_used_and_alerted(self):
        self.save_page('Phone App Settings', {'lock_misses': 5}, 'admin@x')
        self.site.singles['Phone App Settings']['lock_misses'] = 10  # a script wrote it
        self.a.forget_newest()
        self.assertEqual(self.a.values()['lock_misses'], 5)
        self.assertIn('phone-app-settings-held', self.site.alerts)

    def test_a_face_number_written_without_the_page_too(self):
        self.save_page('Field Face Settings', {'reregistration_days': 9}, 'admin@x')
        self.site.singles['Field Face Settings']['match_line'] = 0.39
        self.a.forget_newest()
        self.assertEqual(self.face.values()['match_line'], 0.45)
        self.assertIn('face-settings-held', self.site.alerts)

    def test_an_out_of_range_value_falls_back_alone(self):
        self.site.singles['Phone App Settings'].update(remind_hours=99, chat_keep_days=9)
        found = self.a.values()
        self.assertEqual((found['remind_hours'], found['chat_keep_days']), (2, 9))
        self.assertIn('phone-app-settings-invalid', self.site.alerts)


class StartAnswer(SiteTest):
    def test_the_start_answer_on_a_site(self):
        self.site.rules = [('HR User', 'hr\ntasks')]
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        start = self.fresh('app_start')
        out = start.extras('hr@x', 'EMP-1')
        self.assertEqual(out['settings']['modules'], ['tasks', 'hr'])
        self.assertEqual(out['settings']['remind_hours'], 4)
        self.assertEqual(out['settings']['match_line'], 0.45)
        self.assertEqual(out['settings_version'], 1)
        self.assertEqual((out['employee_name'], out['role_word'], out['roles']), ('A Worker', 'HR Exec', ['HR User']))
        self.assertEqual(out['app_download_url'], 'https://erp.example.com/app-download')
        self.assertEqual((out['has_mailbox'], out['mailboxes'], out['office_mailbox']), (False, [], None))
        self.assertNotIn('latest_app_version', out)  # no release offered

    def test_the_release_is_announced_only_while_the_page_offers_it(self):
        start = self.fresh('app_start')
        (self.site.folder / 'app-release').mkdir()
        (self.site.folder / 'app-release' / 'app-1.4.0.apk').write_bytes(b'apk')
        self.site.singles['Phone App Settings'].update(latest_app_version='1.4.0',
                                                       latest_app_sha256=hashlib.sha256(b'apk').hexdigest())
        self.assertEqual(start.extras('hr@x')['latest_app_version'], '1.4.0')
        self.site.singles['Phone App Settings']['latest_app_sha256'] = 'e' * 64
        self.frappe.cache.store.clear()
        self.assertNotIn('latest_app_version', start.extras('hr@x'))


class DownloadLimit(SiteTest):
    def test_both_addresses_are_limited_per_address_and_hour_by_the_setting(self):
        release = self.fresh('app_release')
        self.assertEqual(len(self.site.limits), 2)
        for limit in self.site.limits:
            self.assertEqual((limit['seconds'], limit['methods'], limit['ip_based'], limit['user_based']),
                             (3600, ['GET'], True, False))
            self.assertEqual(limit['limit'](), 300)
        self.site.singles['Phone App Settings']['app_download_per_hour'] = 50
        self.assertEqual(self.site.limits[0]['limit'](), 50)
        self.assertTrue(release)

    def test_the_page_headers(self):
        release = self.fresh('app_release')
        page = release.page()
        self.assertEqual((page.status, page.mimetype), (200, 'text/html'))
        self.assertEqual(page.headers['Cache-Control'], 'no-store')
        self.assertIn("default-src 'none'", page.headers['Content-Security-Policy'])
        self.assertIn("frame-ancestors 'none'", page.headers['Content-Security-Policy'])
        self.assertEqual(page.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('No release is offered', page.body)

    def test_the_file_through_the_web_server_and_404_without_a_release(self):
        release = self.fresh('app_release')
        self.assertEqual(release.file().status, 404)
        self.assertEqual(self.site.sent, [])
        (self.site.folder / 'app-release').mkdir()
        (self.site.folder / 'app-release' / 'app-1.4.0.apk').write_bytes(b'apk')
        self.site.singles['Phone App Settings'].update(latest_app_version='1.4.0',
                                                       latest_app_sha256=hashlib.sha256(b'apk').hexdigest())
        sent = release.file()
        self.assertEqual(self.site.sent, ['app-release/app-1.4.0.apk'])
        self.assertEqual(sent.mimetype, 'application/vnd.android.package-archive')
        self.assertEqual(sent.headers['Content-Disposition'], 'attachment; filename="app-1.4.0.apk"')
        self.assertEqual(sent.headers['X-Accel-Redirect'], '/protected/app-release/app-1.4.0.apk')


class NoLimiter(SiteTest):
    def options(self):
        return {'limiter': False}

    def test_without_the_rate_limiter_the_download_refuses_and_says_why(self):
        release = self.fresh('app_release')
        for call in (release.page, release.file):
            with self.assertRaises(Refused):
                call()
        self.assertEqual(len(self.site.logged), 2)
        self.assertIn('rate limiter', self.site.logged[0])


class TaskTrail(SiteTest):
    def test_the_trail_is_answered_only_to_the_people_the_setting_names(self):
        sys.modules.pop('erpnext_drive_integrations.team_tasks.api', None)
        sys.modules.pop('erpnext_drive_integrations.team_tasks.service', None)
        stub = types.ModuleType('erpnext_drive_integrations.team_tasks.service')
        saved = sys.modules.get('erpnext_drive_integrations.team_tasks.service')
        sys.modules['erpnext_drive_integrations.team_tasks.service'] = stub
        self.addCleanup(lambda: sys.modules.__setitem__('erpnext_drive_integrations.team_tasks.service', saved)
                        if saved else sys.modules.pop('erpnext_drive_integrations.team_tasks.service', None))
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.team_tasks.api', None)
        api = importlib.import_module('erpnext_drive_integrations.team_tasks.api')
        self.assertTrue(api._trail_visible('admin@x'))
        self.assertFalse(api._trail_visible('hr@x'))  # `admin`, the default
        self.site.singles['Phone App Settings']['trace_visible_to'] = 'all'
        self.assertTrue(api._trail_visible('hr@x'))


if __name__ == '__main__':
    unittest.main()
