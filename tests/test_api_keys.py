"""P198: who may have an API key (custom_hr/api_keys.py). These checks fail if a key can be made for, or used by, a person's, an
administrator's, the owner's or an unnamed account; if a request with a key from before the rule goes on; if the owner is not told; if a
key cannot be taken away; or if the phone app's own token, the report reader or the load test's accounts are stopped. Written with AI
assistance (Claude)."""
import json
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

from erpnext_drive_integrations.custom_hr import access, administrators, api_key_hooks, api_keys, app_settings, owner_rules, ownership  # noqa: E402
from erpnext_drive_integrations.admin_record import service  # noqa: E402
import erpnext_drive_integrations.custom_hr as custom_hr  # noqa: E402

fake, Bag = gates.fake, gates.Bag
READER, LOAD = 'reader@x', api_keys.LOAD_TEST + '01@qa.example'
FACE = 'erpnext_drive_integrations.custom_hr.face_phone'      # it brings the face model along: only its two names are needed


class Doc(dict):
    def __init__(self, before=None, **values):
        super().__init__({'name': 'bot@x', **values})
        self.before = before

    name = property(lambda self: self['name'])

    def is_new(self):
        return self.before is None

    def get_doc_before_save(self):
        return self.before


class Case(unittest.TestCase):
    def setUp(self):
        self.named, self.jobs, self.kept, self.header = ['bot@x'], [], {}, 'token a:b'
        roles = {'admin@x': [administrators.ADMIN_ROLE]}
        fake.session, fake.local.response = Bag(user='admin@x'), {}
        face = types.ModuleType(FACE)
        face.QA_DOMAIN, face.test_copy = 'qa.example', lambda: self.copy
        cache = types.SimpleNamespace(get_value=self.kept.get, set_value=lambda key, value, **_: self.kept.update({key: value}))
        for patch in (mock.patch.object(app_settings, 'value', side_effect=lambda key: self.named), mock.patch.object(fake, 'cache', cache),
                      mock.patch.object(ownership, 'users', return_value=['owner@x']), mock.patch.object(fake, 'conf', Bag({api_keys.READER: READER})),
                      mock.patch.object(fake, 'get_roles', side_effect=lambda user: roles.get(user, []), create=True),
                      mock.patch.object(fake, 'get_all', side_effect=lambda doctype, filters=None, **k: ['HR-1'] if filters == {'user_id': 'pm@x'} else []),
                      mock.patch.object(fake, 'get_request_header', side_effect=lambda name, default='': self.header, create=True),
                      mock.patch.dict(sys.modules, {FACE: face}), mock.patch.object(custom_hr, 'face_phone', face, create=True),
                      mock.patch.object(fake, 'enqueue', side_effect=lambda method, **kw: self.jobs.append((method, kw)), create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.copy, self.noted, self.where = False, [], types.SimpleNamespace(owner=True, server=False)
        for patch in (mock.patch.object(access, 'is_owner', side_effect=lambda user=None: self.where.owner), mock.patch.object(ownership, 'console', side_effect=lambda: self.where.server),
                      mock.patch.object(service, 'refused', side_effect=lambda *a, **k: self.noted.append(('refused', a[2], k['code']))),
                      mock.patch.object(service, 'note', side_effect=lambda *a, **k: self.noted.append((a[0], a[4], k['code'])))):
            patch.start()
            self.addCleanup(patch.stop)

    def refused(self, call, *args):
        fake.local.response = {}
        try:
            call(*args)
        except (fake.PermissionError, fake.AuthenticationError) as error:
            self.assertEqual(str(error), owner_rules.text('not_allowed'))
            return fake.local.response['code']
        return None


class AKey(Case):
    OLD = {'api_key': 'old', 'api_secret': 'old'}

    def test_whose_account_may_have_one(self):
        for user, code in (('bot@x', None), ('BOT@x', None), ('other@x', 'api_key_not_named'), ('pm@x', 'api_key_person'), ('admin@x', 'api_key_person'),
                           ('owner@x', 'api_key_person'), ('Administrator', 'api_key_person'), (READER, None), (LOAD, 'api_key_not_named')):
            self.named = ['bot@x'] + (['pm@x', 'admin@x', 'owner@x', 'Administrator'] if code == 'api_key_person' else [])     # named or not
            for before in (None, {}, self.OLD):
                self.assertEqual(self.refused(api_keys.guard, Doc(before, name=user, api_key='new', api_secret='new')), code, user)
        self.copy = True
        self.assertIsNone(self.refused(api_keys.guard, Doc({}, name=LOAD, api_key='new')), 'the load test, on a marked test copy')

    def test_the_two_names_kept_here_are_those_of_their_modules(self):
        for file, line in (('phone_app/test_reports.py', f"READER_KEY = '{api_keys.READER}'"), ('custom_hr/load_test.py', f"PREFIX = '{api_keys.LOAD_TEST}'"),
                           ('custom_hr/face_phone.py', 'QA_DOMAIN = ')):
            self.assertIn('\n' + line, (ROOT / 'erpnext_drive_integrations' / file).read_text(encoding='utf-8'))

    def test_only_a_secret_too_and_nothing_that_changes_no_key(self):
        self.assertEqual(self.refused(api_keys.guard, Doc(self.OLD, name='pm@x', api_key='old', api_secret='new')), 'api_key_person')
        for values in ({**self.OLD, 'api_secret': '*****'}, self.OLD, {'api_key': None, 'api_secret': None}, {'first_name': 'x'}):
            self.assertIsNone(self.refused(api_keys.guard, Doc(self.OLD, name='pm@x', **values)), values)

    def test_only_the_owner_or_the_server_makes_a_key_for_a_named_program(self):
        for before in ({}, self.OLD):
            self.where.owner, self.jobs[:], self.noted[:] = False, [], []
            self.assertEqual(self.refused(api_keys.guard, Doc(before, name='bot@x', api_secret='new')), 'api_key_owner_only', 'whoever makes it holds it')
            self.assertEqual(self.noted, [('refused', 'bot@x', 'api_key_owner_only')])
            self.kept.clear(), self.noted.clear(), self.jobs.clear()
            self.where.owner = True
            self.assertIsNone(self.refused(api_keys.guard, Doc(before, name='bot@x', api_secret='new')))
            self.assertEqual(self.noted, [('change', 'bot@x', 'api_key_made')])
            self.where.owner, self.where.server = False, True
            self.assertIsNone(self.refused(api_keys.guard, Doc(before, name='bot@x', api_secret='new')))
            self.assertEqual([(kw['code'], kw['user'], kw['enqueue_after_commit']) for _, kw in self.jobs], [('api_key_made', 'bot@x', True)] * 2, 'the owner hears of both')
            self.where.server = False
        self.assertIsNone(self.refused(api_keys.guard, Doc(self.OLD, name='bot@x', api_key=None, api_secret=None)), 'anybody may take one away')

    def test_a_list_that_cannot_be_read_names_nobody(self):
        with mock.patch.object(app_settings, 'value', side_effect=OSError):
            self.assertEqual(self.refused(api_keys.guard, Doc({}, api_key='new')), 'api_key_not_named')


class ARequest(Case):
    def test_an_old_key_opens_nothing(self):
        for header, user, code in (('token a:b', 'pm@x', 'api_key_person'), ('Basic YTpi', 'pm@x', 'api_key_person'), ('TOKEN a:b', 'other@x', 'api_key_not_named'),
                                   ('token a:b', 'Administrator', 'api_key_person'), ('token a:b', 'bot@x', None), ('token a:b', READER, None),
                                   ('token a:b', 'Guest', None), ('Bearer x', 'pm@x', None), ('', 'pm@x', None), (None, 'pm@x', None)):
            self.header, fake.session = header, Bag(user=user)
            self.assertEqual(self.refused(api_keys.check_request), code, (header, user))

    def test_the_owner_is_told_once_a_day_of_each(self):
        for _ in range(3):
            self.refused(api_keys.guard, Doc({}, name='pm@x', api_key='new'))
        (method, said), = self.jobs
        self.assertEqual((method, said['enqueue_after_commit']), (api_keys.JOB, False), 'the refused request rolls back')
        with mock.patch.object(app_settings, 'alert') as inbox, mock.patch.object(ownership, 'tell') as told:
            api_keys.report(said['code'], said['user'], said['by'])
        told.assert_called_once_with(['owner@x'], 'api_key_person', line='api_key_person: admin@x, pm@x')
        inbox.assert_called_once()
        with mock.patch.object(fake, 'cache', None):
            self.assertEqual(self.refused(api_keys.guard, Doc({}, name='pm@x', api_key='new')), 'api_key_person', 'refused also when nobody can be told')

    def test_who_has_one_today(self):
        with mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **k: [{'name': 'bot@x', 'enabled': 1}, {'name': 'other@x', 'enabled': 0}]
                               if doctype == 'User' else []):
            self.assertEqual(api_keys.with_a_key(), [{'user': 'bot@x', 'enabled': True, 'refused': None},
                                                     {'user': 'other@x', 'enabled': False, 'refused': 'api_key_not_named'}])


class Wiring(unittest.TestCase):
    def test_it_is_registered_whatever_is_switched_off(self):
        off = {name: False for name in ('portal', 'custom_hr', 'phone_app', 'onboarding', 'drive_store', 'notifications')}
        with mock.patch.object(fake, 'conf', Bag(cloud_features=off)):
            hooks = runpy.run_path(str(ROOT / 'erpnext_drive_integrations/hooks.py'))
        self.assertIn(api_key_hooks.K + 'check_request', hooks['auth_hooks'])
        self.assertIn(api_key_hooks.K + 'guard', hooks['doc_events']['User']['validate'])

    def test_the_setting_is_the_owners_and_names_nobody_by_itself(self):
        setting = app_settings.BY_KEY[api_keys.SETTING]
        self.assertEqual((setting.default, setting.kind, setting.owner_only, setting.phone), ([], 'users', True, False))
        page = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/phone_app_settings/phone_app_settings.json').read_text(encoding='utf-8'))
        self.assertEqual([field['permlevel'] for field in page['fields'] if field['fieldname'] == api_keys.SETTING], [1])
        code = (ROOT / 'erpnext_drive_integrations/custom_hr/doctype/phone_app_settings/phone_app_settings.py').read_text(encoding='utf-8')
        self.assertIn('api_keys.of_a_person(user)', code, 'a person cannot be named')


if __name__ == '__main__':
    unittest.main()
