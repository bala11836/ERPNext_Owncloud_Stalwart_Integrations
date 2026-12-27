"""The emergency account with a real Django and its own small database, not with Paperless itself (made up accounts only).

    python integrations/dms/test_native.py      # needs django (Paperless-ngx 3.4.2 uses 5.2) and djangorestframework

It uses Django's sign-in, sessions, signals and migrate as Paperless does. Not covered: Paperless's own start and its web pages.
Written with AI assistance (Claude).
"""
import base64
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import django
from django.conf import settings

sys.path.insert(0, str(Path(__file__).resolve().parent))
FOLDER = tempfile.mkdtemp()
settings.configure(
    SECRET_KEY='x' * 50, DATA_DIR=FOLDER, ALLOWED_HOSTS=['*'], ROOT_URLCONF='native_urls', USE_TZ=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'rest_framework', 'rest_framework.authtoken',
                    'cloud_session.apps.CloudSessionConfig'],
    MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.csrf.CsrfViewMiddleware',
                'django.contrib.auth.middleware.AuthenticationMiddleware'],
    REST_FRAMEWORK={'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.BasicAuthentication',
                                                       'rest_framework.authentication.TokenAuthentication',
                                                       'rest_framework.authentication.SessionAuthentication']})
urls = types.ModuleType('native_urls')
sys.modules['native_urls'] = urls
django.setup()

from django.contrib.auth import authenticate  # noqa: E402
from django.contrib.auth.models import Group, Permission, User  # noqa: E402
from django.core.exceptions import PermissionDenied  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import transaction  # noqa: E402
from django.test import Client, TestCase  # noqa: E402
from django.urls import path  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402
from rest_framework.decorators import api_view  # noqa: E402
from rest_framework.response import Response  # noqa: E402

from cloud_session import emergency as e  # noqa: E402

urls.urlpatterns = [path('who/', api_view(['GET'])(lambda request: Response({'who': request.user.username})))]
PASSWORD = 'Quartz!Lemon7&Otter'


class Emergency(TestCase):
    def setUp(self):
        self.account = User.objects.get(username=e.NAME)       # made by migrate itself
        self.addCleanup(e._file().unlink, missing_ok=True)

    def owner_sets_the_password(self):
        self.account.set_password(PASSWORD)
        self.account.save()

    def who(self, client=None, **headers):
        return (client or Client()).get('/who/', **headers).json().get('who', '')

    def test_after_a_migrate_it_is_there_once_off_and_without_a_password(self):
        self.assertEqual((self.account.is_superuser, self.account.is_active, self.account.has_usable_password()), (True, False, False))
        self.owner_sets_the_password()
        call_command('migrate', verbosity=0)
        self.account.refresh_from_db()
        self.assertEqual((User.objects.count(), self.account.check_password(PASSWORD), self.account.is_active), (1, True, False))

    def test_nobody_else_becomes_a_superuser(self):
        with self.assertRaises(PermissionDenied):
            User.objects.create_superuser('ravi', 'ravi@example.com', 'x')
        ravi = User.objects.create_user('ravi')
        ravi.is_superuser = True
        with self.assertRaises(PermissionDenied):
            ravi.save()

    def test_open_sign_in_once_and_closed_by_itself(self):
        self.owner_sets_the_password()
        basic = {'HTTP_AUTHORIZATION': 'Basic ' + base64.b64encode(f'{e.NAME}:{PASSWORD}'.encode()).decode()}
        self.assertEqual(self.who(**basic), '')
        address = e.open_for(30)
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get(address).status_code, 200)
        self.assertEqual(client.post(address, {'password': 'wrong'}).status_code, 403)
        self.assertEqual(client.post(address, {'password': PASSWORD}).status_code, 302)
        self.assertEqual(self.who(client), e.NAME)
        self.assertEqual(self.who(**basic), '', 'the password works on the page only')
        self.assertIsNone(authenticate(username=e.NAME, password=PASSWORD))
        self.assertEqual(Client().get(address).status_code, 404, 'once')
        token = {'HTTP_AUTHORIZATION': 'Token ' + Token.objects.create(user=self.account).key}
        self.assertEqual(self.who(**token), e.NAME)
        later = e.time.time() + 30 * 60 + 1
        with mock.patch.object(e.time, 'time', return_value=later):
            self.assertEqual([self.who(client), self.who(**token), self.who(**basic)], ['', '', ''])
        self.account.refresh_from_db()
        self.assertEqual((self.account.is_active, Token.objects.count(), e._file().exists()), (False, 0, False))

    def test_an_old_session_does_not_come_back_at_the_next_opening(self):
        self.owner_sets_the_password()
        old, new, meena = Client(), Client(), Client()
        old.post(e.open_for(), {'password': PASSWORD})
        self.assertEqual(self.who(old), e.NAME)
        meena.force_login(User.objects.create_user('meena'), backend='django.contrib.auth.backends.ModelBackend')
        e.close()
        new.post(e.open_for(), {'password': PASSWORD})
        self.assertEqual([self.who(c) for c in (old, new, meena)], ['', e.NAME, 'meena'])

    def test_its_name_and_number_stay_and_nobody_outlives_the_hour(self):
        self.owner_sets_the_password()
        with e._restore():
            named = User.objects.create_superuser('meena', 'meena@example.com', 'x')     # from before `apply`
        ravi = User.objects.create_user('ravi')
        e.open_for(30)
        account = User.objects.get(username=e.NAME)
        for change in (dict(username='helper'), dict(pk=99, username='helper'), dict(pk=99)):
            other = User.objects.get(pk=account.pk)
            vars(other).update({'id' if k == 'pk' else k: v for k, v in change.items()})
            with self.assertRaises(PermissionDenied), transaction.atomic():
                other.save()
        with self.assertRaises(PermissionDenied), transaction.atomic():
            account.delete()
        with self.assertRaises(PermissionDenied), transaction.atomic():
            User(username=e.NAME + 'x', is_superuser=True).save()
        # Past the locks, straight in the table.
        User.objects.filter(pk=account.pk).update(username='helper')
        User.objects.create_user('second')
        User.objects.filter(username='second').update(username=e.NAME)
        User.objects.filter(pk=ravi.pk).update(is_superuser=True)
        Token.objects.create(user=ravi)
        with mock.patch.object(e.time, 'time', return_value=e.time.time() + 1801), self.assertLogs('paperless.auth', 'CRITICAL') as said:
            Client().get('/who/')
        account.refresh_from_db(), ravi.refresh_from_db(), named.refresh_from_db()
        self.assertEqual((account.username, account.is_active, ravi.is_superuser, named.is_superuser, Token.objects.count()), (e.NAME, False, False, True, 0))
        self.assertIn('ravi became a superuser', str(said.output))
        self.assertEqual(User.objects.filter(is_superuser=True).count(), 2)

    def test_tries_at_once_are_counted_one_by_one(self):
        self.owner_sets_the_password()
        e.open_for()
        with ThreadPoolExecutor(8) as pool:
            tries = list(pool.map(e._try, [e._window()] * 40))
        self.assertEqual(sorted(t for t in tries if t), [1, 2, 3, 4, 5])
        e.close()
        self.assertEqual(list(e._file().parent.glob('cloud-emergency*')), [])

    def test_wrong_addresses_and_five_wrong_passwords(self):
        with self.assertRaises(RuntimeError):
            e.open_for()
        self.owner_sets_the_password()
        self.assertEqual(Client().get(e.PAGE).status_code, 404)
        address = e.open_for()
        self.assertEqual(Client().get(e.PAGE + 'x').status_code, 404)
        self.assertEqual([Client().post(address, {'password': str(n)}).status_code for n in range(6)], [403] * 4 + [404] * 2)
        self.assertFalse(e.is_open())
        for wrong in (0, e.LONGEST + 1, '5'):
            with self.assertRaises(ValueError):
                e.open_for(wrong)

    def test_an_installation_with_a_named_superuser_and_back(self):
        office = Group.objects.create(name='office')
        with e._restore():
            meena = User.objects.create_superuser('meena', 'meena@example.com', 'x')
        meena.last_name = 'M'
        meena.save()                                           # a sign-in of a superuser from before still works
        receipt = str(Path(FOLDER) / f'{id(self)}.json')
        with self.assertRaises(RuntimeError):
            e.apply(receipt)
        self.owner_sets_the_password()
        self.assertEqual(e.check(), ['meena is a superuser'])
        self.assertEqual(len(e.apply(receipt)), 1)
        meena.refresh_from_db()
        self.assertEqual((meena.is_superuser, meena.is_staff, list(meena.groups.all()), e.check()), (False, False, [office], []))
        self.assertEqual(e.apply(receipt), [])
        e.rollback(receipt)
        meena.refresh_from_db()
        self.assertEqual((meena.is_superuser, meena.is_staff, meena.groups.count()), (True, True, 0))

    def test_who_may_change_people_is_named(self):
        self.owner_sets_the_password()
        ravi = User.objects.create_user('ravi')
        ravi.user_permissions.add(Permission.objects.get(codename='change_user'))
        self.assertEqual(e.check(), ['ravi may change people or groups'])


if __name__ == '__main__':
    from django.test.runner import DiscoverRunner
    runner = DiscoverRunner(verbosity=1)
    old = runner.setup_databases()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Emergency))
    runner.teardown_databases(old)
    sys.exit(not result.wasSuccessful())
