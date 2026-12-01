"""Mail alerts on the phone (P149; owner, 1 December 2026): the rules on the real module, the webhook on a fake site
with the real phone sender, and the mail server's set-up against a fake server.

Nothing about a message leaves the server: the phone gets the kind (`mail` or `read`), the mailbox's JMAP ID and the
sound only. Mailboxes may be shared (owner, 26 November 2026): everyone who reaches one is told.

The webhook's shape below is what the test mail server (Stalwart 1.1.1) sent on 1 December 2026 (register MAIL-8).
"""
import base64
import datetime
import hashlib
import hmac
import importlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.notifications import mail_rules as rules  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules  # noqa: E402

NOW = datetime.datetime(2026, 12, 1, 10, 0, 0)
STAMP = '2026-12-01T09:59:30Z'


def event(kind, created=STAMP, ident='17647792000001', **data):
    # As captured: id is a string of digits, createdAt is "YYYY-MM-DDTHH:MM:SSZ", data holds ints and strings.
    base = {'spanId': 42, 'elapsed': 3, 'listenerId': 'http', 'localPort': 8080, 'remoteIp': '192.0.2.9',
            'remotePort': 50000} if kind == rules.CALL else {}
    return {'id': ident, 'createdAt': created, 'type': kind, 'data': dict(base, **data)}


ACCOUNTS = [
    {'id': 'b', '@type': 'User', 'name': 'alex', 'emailAddress': 'alex@example.com', 'memberGroupIds': {'d': True}},
    {'id': 'c', '@type': 'User', 'name': 'sam', 'emailAddress': 'sam@example.com', 'memberGroupIds': {'d': True, 'e': False}},
    {'id': 'd', '@type': 'Group', 'name': 'office', 'emailAddress': 'office@example.com', 'memberGroupIds': {}},
    {'id': 'f', '@type': 'User', 'name': 'nobody', 'emailAddress': 'nobody@example.com'},
]


class Ids(unittest.TestCase):
    def test_the_mail_servers_numerals(self):
        # Seen on the test mail server: users 1 to 3 are b, c, d; the system account (u32 max) is d333333; a user's
        # event accountId converted this way equals its ID in x:Account/get.
        self.assertEqual([rules.jmap_id(n) for n in (0, 1, 2, 3, 31, 32)], ['a', 'b', 'c', 'd', '3', 'ba'])
        self.assertEqual(rules.jmap_id(4294967295), 'd333333')

    def test_only_whole_numbers(self):
        for bad in (-1, '3', 1.5, True, None):
            with self.assertRaises(rules.RuleError):
                rules.jmap_id(bad)

    def test_the_key_fingerprint_is_the_same_on_both_sides(self):
        spec = importlib.util.spec_from_file_location('boot_for_id', ROOT / 'integrations/mail/stalwart_bootstrap.py')
        boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(boot)
        self.assertEqual(boot.key_id('k' * 40), rules.key_id('k' * 40))
        self.assertEqual(len(rules.key_id('k' * 40)), 12)
        self.assertEqual(boot.ALERT_METHOD, '/api/method/' + rules.METHOD)


class Signature(unittest.TestCase):
    KEY = 'k' * 40

    def sign(self, body, key=KEY):
        return base64.b64encode(hmac.new(key.encode(), body, hashlib.sha256).digest()).decode()

    def test_the_servers_signature_with_the_current_or_previous_key(self):
        body = b'{"events":[]}'
        self.assertTrue(rules.signed([self.KEY], body, self.sign(body)))
        self.assertTrue(rules.signed(['n' * 40, self.KEY], body, self.sign(body)))

    def test_anything_else_is_refused_never_an_error(self):
        body = b'{"events":[]}'
        self.assertFalse(rules.signed([self.KEY], body, self.sign(body, 'x' * 40)))
        self.assertFalse(rules.signed([self.KEY], body + b' ', self.sign(body)))
        self.assertFalse(rules.signed([self.KEY], body, None))
        self.assertFalse(rules.signed([], body, self.sign(body)))
        self.assertFalse(rules.signed([''], body, self.sign(body, '')))
        self.assertFalse(rules.signed([self.KEY], body, 'ünïcödé=='))
        self.assertFalse(rules.signed([self.KEY], 'text', self.sign(body)))


class Events(unittest.TestCase):
    def test_only_new_mail_and_changes(self):
        batch = {'events': [event(rules.INGEST, ident='1', accountId=2, messageId='<private@x>', blobId='ab'),
                            event(rules.CALL, ident='2', accountId=3, command='Email/set'),
                            event(rules.CALL, ident='3', accountId=3, command='Email/get'),
                            event('message-ingest.spam', ident='4', accountId=4),
                            event('message-ingest.jmap-append', ident='5', accountId=5),
                            event('auth.success', ident='6', accountId=6)]}
        found = rules.events(batch, NOW, 360)
        self.assertEqual([(k, a, c) for _, k, a, c in found], [(rules.INGEST, 2, None), (rules.CALL, 3, 'Email/set')])

    def test_old_future_and_repeated_events_are_dropped(self):
        batch = {'events': [event(rules.INGEST, created='2026-12-01T09:50:00Z', ident='1', accountId=2),
                            event(rules.INGEST, created='2026-12-01T10:05:00Z', ident='2', accountId=2),
                            event(rules.INGEST, created='not a time', ident='3', accountId=2),
                            event(rules.INGEST, ident='4', accountId=2),
                            event(rules.INGEST, ident='4', accountId=2)]}
        found = rules.events(batch, NOW, 360)
        self.assertEqual([key for key, *_ in found], ['4@' + STAMP])
        self.assertEqual(rules.events(batch, NOW, 360, seen={'4@' + STAMP}), [])

    def test_a_broken_batch(self):
        for bad in (None, [], {'events': 'x'}):
            with self.assertRaises(rules.RuleError):
                rules.events(bad, NOW, 360)
        self.assertEqual(rules.events({'events': [event(rules.INGEST, accountId='2'), 'x']}, NOW, 360), [])


class Changes(unittest.TestCase):
    GROUPS = rules.groups(ACCOUNTS)

    def found(self, *items):
        return [(str(i), kind, account, command) for i, (kind, account, command) in enumerate(items)]

    def test_new_mail_goes_to_the_mailbox_that_received_it(self):
        self.assertEqual(rules.changes(self.found((rules.INGEST, 3, None)), self.GROUPS.get), [('mail', 'd')])

    def test_a_change_refreshes_the_callers_own_and_group_mailboxes(self):
        # jmap.method-call names the caller's account, not the mailbox it changed (seen on test), so every mailbox
        # the caller reaches is refreshed.
        found = self.found((rules.CALL, 1, 'Email/set'))
        self.assertEqual(rules.changes(found, self.GROUPS.get), [('read', 'b'), ('read', 'd')])

    def test_new_mail_wins_over_a_change(self):
        found = self.found((rules.CALL, 1, 'Email/set'), (rules.INGEST, 3, None))
        self.assertEqual(rules.changes(found, self.GROUPS.get), [('mail', 'd'), ('read', 'b')])


class Owners(unittest.TestCase):
    def test_a_shared_mailbox_reaches_every_member(self):
        table = rules.owners(ACCOUNTS, rules.logins_by_address(['alex@example.com', 'sam@example.com']))
        self.assertEqual(table['d'], ['alex@example.com', 'sam@example.com'])
        self.assertEqual(table['b'], ['alex@example.com'])
        self.assertEqual(table['f'], [])            # listed, nobody reaches it: no lookup at every event
        self.assertNotIn('e', table)

    def test_several_people_on_one_shared_login(self):
        logins = rules.logins_by_address(['p@example.org', 'q@example.org'],
                                         {'p@example.org': 'office@example.com', 'q@example.org': 'OFFICE'})
        self.assertEqual(rules.owners(ACCOUNTS, logins)['d'], ['p@example.org', 'q@example.org'])

    def test_only_enabled_users_count_from_the_private_table(self):
        logins = rules.logins_by_address(['alex@example.com'], {'alex@example.com': 'sam', 'left@example.com': 'office'})
        self.assertEqual(logins, {'alex@example.com': 'sam'})
        table = rules.owners(ACCOUNTS, logins)
        self.assertEqual(table['c'], ['alex@example.com'])
        self.assertEqual(table['b'], [])


class Settings(unittest.TestCase):
    def test_defaults_and_limits(self):
        self.assertEqual(rules.settings(), {'mail_read_every_seconds': 30, 'mail_sound_every_seconds': 60,
                                            'mail_max_age_seconds': 360, 'mail_owners_seconds': 600})
        self.assertEqual(rules.setting('mail_sound_every_seconds', 0), 0)
        for name, bad in (('mail_read_every_seconds', 9), ('mail_read_every_seconds', 601), ('mail_max_age_seconds', 59),
                          ('mail_owners_seconds', 3601), ('mail_sound_every_seconds', 'x')):
            with self.assertRaises(rules.RuleError):
                rules.setting(name, bad)

    def test_the_page_carries_every_setting_with_its_default(self):
        page = json.loads((ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/'
                           'notification_service_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in page['fields']}
        self.assertEqual(fields['mail_alerts']['default'], '1')
        self.assertEqual(fields['mail_quiet_at_night']['default'], '1')
        for name, (default, _, _) in rules.LIMITS.items():
            self.assertEqual(fields[name]['default'], str(default), name)
            self.assertIn(name, page['field_order'])
        controller = (ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/'
                      'notification_service_settings.py').read_text(encoding='utf-8')
        self.assertIn('mail_rules.settings({name: self.get(name) for name in mail_rules.LIMITS})', controller)

    def test_sound(self):
        self.assertEqual(rules.sound('mail', True), 'normal')
        self.assertEqual(rules.sound('mail', False), 'silent')
        self.assertEqual(rules.sound('mail', False, quiet_at_night=False), 'normal')
        self.assertEqual(rules.sound('mail', True, recently_sounded=True), 'silent')
        self.assertEqual(rules.sound('read', True), 'silent')


class Endpoint(unittest.TestCase):
    """The webhook as it runs: the real `mail`, `service` and phone `sender` modules on a fake frappe; only
    frappe.enqueue (the phone job) and the mail server's HTTP answer are faked."""
    KEY = 'w' * 40

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        folder = Path(self.dir.name)
        (folder / 'key').write_text(self.KEY)
        (folder / 'reader').write_text(json.dumps({'login': 'mail-alert-reader@example.com', 'secret': 'r' * 30}))
        self.jobs, self.logs, self.cache, self.inbox, self.account_calls = [], [], {}, [], []
        self.users = ['alex@example.com', 'sam@example.com']
        test = self

        class Throw(Exception):
            pass
        fake = types.ModuleType('frappe')
        fake.conf = {'cloud_mail_alerts': {'signature_key_file': str(folder / 'key'), 'jmap_url': 'http://mail.internal',
                                           'account_reader_file': str(folder / 'reader')},
                     'cloud_features': {}, 'mobile_push_fcm_key_file': '/not/read/here'}
        fake.whitelist = lambda **_: (lambda f: f)
        fake._ = lambda s: s
        fake.PermissionError, fake.ValidationError = type('P', (Throw,), {}), type('V', (Throw,), {})
        fake.session = types.SimpleNamespace(user='Guest')

        def throw(message, kind=Throw):
            raise kind(message)
        fake.throw = throw
        fake.log_error = lambda title, text=None: test.logs.append((title, text))
        test.settings = {'mail_alerts': 1, 'mail_quiet_at_night': 1}
        fake.get_cached_doc = lambda name: test.settings
        fake.get_all = lambda doctype, **k: list(test.users)
        fake.enqueue = lambda method, **kwargs: test.jobs.append((method, kwargs))
        fake.cache = types.SimpleNamespace(get_value=lambda k: test.cache.get(k),
                                           set_value=lambda k, v, expires_in_sec=None: test.cache.__setitem__(k, v))
        fake.request = types.SimpleNamespace(get_data=lambda cache=False: test.body)
        fake.get_request_header = lambda name: test.signature if name == 'X-Signature' else None
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime = lambda: datetime.datetime(2026, 12, 1, 15, 30)   # site time, inside the day window
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **_: (lambda f: f)
        inbox = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
        inbox.enabled = lambda: True
        inbox.upsert = lambda source, alert: test.inbox.append((source, alert))
        patch = mock.patch.dict(sys.modules, {'frappe': fake, 'frappe.utils': utils, 'frappe.rate_limiter': limiter,
                                              inbox.__name__: inbox})
        patch.start()
        self.addCleanup(patch.stop)
        import erpnext_drive_integrations.notifications as package
        import erpnext_drive_integrations.mobile_push as push_package

        def forget():
            for pkg, names in ((package, ('service', 'mail')), (push_package, ('sender',))):
                for name in names:
                    sys.modules.pop(pkg.__name__ + '.' + name, None)
                    pkg.__dict__.pop(name, None)
        forget()
        self.addCleanup(forget)
        self.mail = importlib.import_module('erpnext_drive_integrations.notifications.mail')
        self.fake = fake

        class Answer:
            def __init__(self, data):
                self.data = data

            def read(self):
                return self.data

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(request, timeout=None):
            test.account_calls.append((request.full_url, request.get_header('Authorization')))
            return Answer(json.dumps({'methodResponses': [['x:Account/get', {'list': ACCOUNTS}, 'a']]}).encode())
        patch_url = mock.patch.object(self.mail.urllib.request, 'urlopen', urlopen)
        patch_url.start()
        self.addCleanup(patch_url.stop)
        clock = mock.patch.object(self.mail, 'datetime', types.SimpleNamespace(
            datetime=types.SimpleNamespace(now=lambda tz=None: NOW.replace(tzinfo=tz)), timezone=datetime.timezone))
        clock.start()
        self.addCleanup(clock.stop)

    def post(self, events, key=None, raw=None):
        self.body = raw if raw is not None else json.dumps({'events': events}).encode()
        self.signature = base64.b64encode(hmac.new((key or self.KEY).encode(), self.body, hashlib.sha256).digest()).decode()
        return self.mail.stalwart_events()

    def sent(self):
        return [(kw['kind'], kw['users'], kw['marks'], kw['extra']) for _, kw in self.jobs]

    def test_new_mail_in_a_shared_mailbox_reaches_every_member_without_content(self):
        self.assertEqual(self.post([event(rules.INGEST, accountId=3, messageId='<m@x>')]), {'alerts': 1})
        self.assertEqual(self.sent(), [('mail', self.users, {u: 'd' for u in self.users}, {'sound': 'normal'})])
        self.assertEqual(self.jobs[0][0], 'erpnext_drive_integrations.mobile_push.sender.deliver')
        # What a phone would get from Google, built by the real message rule: nothing but these four fields.
        kind, users, marks, extra = self.sent()[0]
        message = push_rules.message('t' * 120, kind, None, marks[users[0]], extra)
        self.assertEqual(set(message['message']['data']), {'v', 'kind', 'mark', 'sound'})
        self.assertNotIn('@x', json.dumps(message))
        # The account list is read with the reader's login, from the reader file.
        url, auth = self.account_calls[0]
        self.assertEqual(url, 'http://mail.internal/jmap')
        self.assertEqual(base64.b64decode(auth.split()[1]).decode(), 'mail-alert-reader@example.com:' + 'r' * 30)

    def test_a_change_refreshes_silently_once_per_interval(self):
        self.post([event(rules.CALL, ident='1', accountId=1, command='Email/set')])
        self.post([event(rules.CALL, ident='2', accountId=1, command='Email/set')])
        self.assertEqual([(k, u, x) for k, u, _, x in self.sent()],
                         [('read', ['alex@example.com'], {'sound': 'silent'}), ('read', self.users, {'sound': 'silent'})])

    def test_sound_at_most_once_a_minute_per_mailbox(self):
        self.post([event(rules.INGEST, ident='1', accountId=3)])
        self.post([event(rules.INGEST, ident='2', accountId=3)])
        self.assertEqual([x for *_, x in self.sent()], [{'sound': 'normal'}, {'sound': 'silent'}])

    def test_a_replayed_event_is_dropped(self):
        batch = [event(rules.INGEST, ident='7', accountId=3)]
        self.assertEqual(self.post(batch), {'alerts': 1})
        self.assertEqual(self.post(batch), {'alerts': 0})
        self.assertEqual(self.post([event(rules.INGEST, created='2026-12-01T09:40:00Z', ident='8', accountId=3)]),
                         {'alerts': 0})

    def test_unsigned_is_refused_and_counted_then_the_inbox_is_told_once(self):
        for _ in range(7):
            with self.assertRaises(self.fake.PermissionError):
                self.post([event(rules.INGEST, accountId=3)], key='z' * 40)
        self.assertEqual(self.jobs, [])
        self.assertEqual(len(self.inbox), 1)
        source, alert = self.inbox[0]
        self.assertEqual((source, alert['key'], alert['severity']), ('mail-alerts', 'signature-refused', 'warning'))

    def test_a_non_ascii_signature_is_refused_not_an_error(self):
        self.body = b'{"events":[]}'
        self.signature = 'ŝïġñ'
        with self.assertRaises(self.fake.PermissionError):
            self.mail.stalwart_events()

    def test_the_previous_key_still_works_during_a_change(self):
        (Path(self.dir.name) / 'old').write_text('o' * 40)
        self.fake.conf['cloud_mail_alerts']['previous_signature_key_file'] = str(Path(self.dir.name) / 'old')
        self.assertEqual(self.post([event(rules.INGEST, accountId=3)], key='o' * 40), {'alerts': 1})

    def test_an_oversized_body_is_refused_unread(self):
        with self.assertRaises(self.fake.ValidationError):
            self.post(None, raw=b' ' * (rules.MAX_BODY + 1))

    def test_an_unknown_mailbox_refreshes_the_list_at_most_once_a_minute(self):
        self.post([event(rules.INGEST, ident='1', accountId=3)])
        self.assertEqual(len(self.account_calls), 1)
        self.post([event(rules.INGEST, ident='2', accountId=9)])
        self.post([event(rules.INGEST, ident='3', accountId=9)])
        self.assertEqual(len(self.account_calls), 2)

    def test_switched_off_answers_ignored(self):
        self.settings['mail_alerts'] = 0
        self.assertEqual(self.post([event(rules.INGEST, accountId=3)]), {'alerts': 0, 'ignored': True})
        self.settings['mail_alerts'] = 1
        self.fake.conf['cloud_features'] = {'mail_alerts': False}
        self.assertEqual(self.post([event(rules.INGEST, accountId=3)]), {'alerts': 0, 'ignored': True})
        self.assertEqual(self.jobs, [])

    def test_a_failure_is_logged_as_a_fixed_text_once(self):
        def broken(request, timeout=None):
            raise RuntimeError('secret-looking detail')
        with mock.patch.object(self.mail.urllib.request, 'urlopen', broken):
            self.assertEqual(self.post([event(rules.INGEST, ident='1', accountId=3)]), {'alerts': 0})
            self.assertEqual(self.post([event(rules.INGEST, ident='2', accountId=3)]), {'alerts': 0})
        self.assertEqual(self.logs, [('Mail alerts', 'Mail alerts failed (RuntimeError).')])


class Webhook(unittest.TestCase):
    """stalwart_bootstrap's webhook and reader against a fake mail server."""
    URL = 'http://erp:8000/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events'

    def setUp(self):
        spec = importlib.util.spec_from_file_location('stalwart_bootstrap', ROOT / 'integrations/mail/stalwart_bootstrap.py')
        self.boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.boot)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.key = Path(self.dir.name) / 'key'
        self.key.write_text('s' * 40)

    def client(self, hooks=(), passwords=()):
        calls, state = [], {'hooks': list(hooks), 'passwords': list(passwords)}

        class Fake:
            def call(self, method, arguments):
                calls.append((method, arguments))
                if method == 'x:WebHook/get':
                    return {'list': state['hooks']}
                if method == 'x:AppPassword/get':
                    return {'list': state['passwords']}
                if method == 'x:Account/set' and 'create' in arguments:
                    return {'created': {'reader': {'id': 'r'}}}
                if method == 'x:AppPassword/set' and 'create' in arguments:
                    state['passwords'] = [{'id': 'p2'}]
                    return {'created': {'reader': {'id': 'p2', 'secret': 'generated'}}}
                return {}
        return Fake(), calls

    def alerts(self, **more):
        return dict({'url': self.URL, 'site': 'erp.example.com', 'signature_key_file': str(self.key),
                     'reader_file': str(Path(self.dir.name) / 'out' / 'reader.json')}, **more)

    def test_made_once_then_kept_and_a_new_key_counts_as_a_change(self):
        client, calls = self.client()
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))
        made = calls[-1][1]['create']['alerts']
        self.assertEqual(made['events'], {'message-ingest.ham': True, 'jmap.method-call': True})
        self.assertEqual(made['eventsPolicy'], 'include')
        self.assertEqual(made['httpHeaders'], {'X-Cloud-Webhook': 'mail-alerts', 'X-Cloud-Key-Id': rules.key_id('s' * 40),
                                               'X-Frappe-Site-Name': 'erp.example.com'})
        stored = {k: v for k, v in made.items() if k != 'signatureKey'}
        stored['id'] = 'w1'
        client, calls = self.client([stored])
        self.assertFalse(self.boot.alert_webhook(client, self.alerts()))
        self.key.write_text('t' * 40)
        client, calls = self.client([stored])
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))

    def test_one_webhook_only_copies_are_removed(self):
        ours = {'id': 'w1', 'url': self.URL, 'httpHeaders': {'X-Cloud-Webhook': 'mail-alerts'}}
        copy = {'id': 'w2', 'url': 'https://erp.example.net' + self.boot.ALERT_METHOD, 'httpHeaders': {}}
        other = {'id': 'w3', 'url': 'https://elsewhere.example.com/hook', 'httpHeaders': {}}
        client, calls = self.client([ours, copy, other])
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))
        self.assertIn(('x:WebHook/set', {'destroy': ['w2']}), calls)
        self.assertIn('w1', calls[-1][1]['update'])

    def test_refuses_a_short_key_or_another_address(self):
        client, _ = self.client()
        self.key.write_text('short')
        with self.assertRaises(ValueError):
            self.boot.alert_webhook(client, self.alerts())
        self.key.write_text('s' * 40)
        for url in ('https://elsewhere.example.com/hook', self.URL + '/x', self.URL.replace('stalwart_events', 'other'),
                    'http://erp:8000/api/method/x?' + self.boot.ALERT_METHOD):
            with self.assertRaises(ValueError):
                self.boot.alert_webhook(client, self.alerts(url=url))

    def test_the_reader_is_made_with_list_only_rights_and_kept(self):
        client, calls = self.client()
        profile = {'mail_domain': 'example.com'}
        self.assertTrue(self.boot.alert_reader(client, profile, self.alerts(), 'dom', {}))
        account = next(a for m, a in calls if m == 'x:Account/set')['create']['reader']
        self.assertEqual(account['permissions'], {'@type': 'Replace', 'disabledPermissions': {},
                                                  'enabledPermissions': {'authenticate': True, 'sysAccountGet': True}})
        self.assertEqual(account['roles'], {'@type': 'Custom', 'roleIds': {}})
        written = json.loads((Path(self.dir.name) / 'out' / 'reader.json').read_text())
        self.assertEqual((written['login'], written['secret'], written['credential_id']),
                         ('mail-alert-reader@example.com', 'generated', 'p2'))
        client, calls = self.client(passwords=[{'id': 'p2'}])
        self.assertFalse(self.boot.alert_reader(client, profile, self.alerts(), 'dom',
                                                {'mail-alert-reader': {'id': 'r', '@type': 'User'}}))
        self.assertFalse(any(m == 'x:AppPassword/set' for m, _ in calls))

    def test_the_reader_file_never_lands_in_the_repository(self):
        client, _ = self.client()
        with self.assertRaises(ValueError):
            self.boot.alert_reader(client, {'mail_domain': 'example.com'},
                                   self.alerts(reader_file=str(ROOT / 'reader.json')), 'dom', {})

    def test_the_test_clean_up_spares_the_reader(self):
        source = (ROOT / 'integrations/mail/stalwart_bootstrap.py').read_text(encoding='utf-8')
        self.assertIn("if row.get('@type')=='User' and row.get('name')!=READER}", source)


class Routes(unittest.TestCase):
    def test_the_webhook_is_on_the_private_entry_point_only(self):
        import yaml
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-alert-report.yaml').read_text())['http']
        router = http['routers']['mail-alert-webhook']
        self.assertEqual(router['entryPoints'], ['mailprivate'])
        self.assertIn('Path(`/api/method/' + rules.METHOD + '`)', router['rule'])
        self.assertIn('Method(`POST`)', router['rule'])
        for f in (ROOT / 'deployment/config/proxy').glob('*.y*ml'):
            if f.name != 'cloud-alert-report.yaml':
                self.assertNotIn(rules.METHOD, f.read_text(), f.name)

    def test_the_test_ingress_serves_the_webhook_to_private_networks_only_and_the_page_without_sign_in(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        from prepare_ingress import prepare as ingress
        hosts = {name: ('test.example.net' if name == 'erp' else 'test-' + name + '.example.net')
                 for name in ['erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond']}
        http = ingress(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated'})['http']
        hook = [(n, r) for n, r in http['routers'].items() if rules.METHOD in r['rule']]
        self.assertEqual([n for n, _ in hook], ['isolated-mail-alert-webhook'])
        self.assertEqual(hook[0][1]['middlewares'], ['isolated-cloud-alert-report-clean', 'isolated-private-admin'])
        self.assertGreater(hook[0][1]['priority'], http['routers']['isolated-erp']['priority'])
        self.assertIn('Path(`/mail-signed-in`)', http['routers']['isolated-erp-bootstrap']['rule'])

    def test_the_return_page_needs_no_sign_in_and_drops_the_answer(self):
        self.assertEqual((ROOT / 'deployment/config/proxy/identity-apps.yaml').read_text().count('Path(`/mail-signed-in`)'), 2)
        self.assertIn("'Path(`/mail-signed-in`)'", (ROOT / 'tools/prepare_ingress.py').read_text())
        page = (ROOT / 'erpnext_drive_integrations/www/mail_signed_in.html').read_text(encoding='utf-8')
        self.assertIn("history.replaceState(null,'',location.pathname)", page)
        self.assertIn('no-referrer', page)
        hooks = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text()
        self.assertIn("{'from_route':'/mail-signed-in','to_route':'mail_signed_in'}", hooks)


if __name__ == '__main__':
    unittest.main()
