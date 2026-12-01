"""Mail alerts on the phone (P149; owner, 1 December 2026): the rules on the real module, and the surface.

Nothing about a message leaves the server: the phone gets the kind (`mail` or `read`) and the mailbox's JMAP ID only.
Mailboxes may be shared (owner, 26 November 2026): everyone who reaches one is told.
"""
import base64
import hashlib
import hmac
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.notifications import mail_rules as rules  # noqa: E402

MAIL = (ROOT / 'erpnext_drive_integrations/notifications/mail.py').read_text(encoding='utf-8')
BOOT = (ROOT / 'integrations/mail/stalwart_bootstrap.py').read_text(encoding='utf-8')


def event(kind, **data):
    return {'id': 'x', 'createdAt': '2026-12-01T10:00:00Z', 'type': kind, 'data': data}


class Ids(unittest.TestCase):
    def test_the_mail_servers_numerals(self):
        # Seen on the test mail server: users 1, 2, 3 are b, c, d; the system account (u32 max) is d333333.
        self.assertEqual([rules.jmap_id(n) for n in (0, 1, 2, 3, 31, 32)], ['a', 'b', 'c', 'd', '3', 'ba'])
        self.assertEqual(rules.jmap_id(4294967295), 'd333333')

    def test_only_whole_numbers(self):
        for bad in (-1, '3', 1.5, True, None):
            with self.assertRaises(rules.RuleError):
                rules.jmap_id(bad)


class Signature(unittest.TestCase):
    KEY = 'k' * 40

    def sign(self, body, key=KEY):
        return base64.b64encode(hmac.new(key.encode(), body, hashlib.sha256).digest()).decode()

    def test_the_servers_signature_is_accepted(self):
        body = b'{"events":[]}'
        self.assertTrue(rules.signed(self.KEY, body, self.sign(body)))

    def test_anything_else_is_refused(self):
        body = b'{"events":[]}'
        self.assertFalse(rules.signed(self.KEY, body, self.sign(body, 'x' * 40)))
        self.assertFalse(rules.signed(self.KEY, body + b' ', self.sign(body)))
        self.assertFalse(rules.signed(self.KEY, body, None))
        self.assertFalse(rules.signed('', body, self.sign(body, '')))


class Changes(unittest.TestCase):
    def test_new_mail_and_changed_mail(self):
        batch = {'events': [event('message-ingest.ham', accountId=2, messageId='<private@x>', blobId='ab'),
                            event('jmap.method-call', accountId=3, command='Email/set'),
                            event('jmap.method-call', accountId=3, command='Email/get'),
                            event('message-ingest.spam', accountId=4),
                            event('message-ingest.jmap-append', accountId=5),
                            event('auth.success', accountId=6)]}
        self.assertEqual(rules.changes(batch), [('mail', 'c'), ('read', 'd')])

    def test_new_mail_wins_over_a_change_of_the_same_mailbox(self):
        batch = {'events': [event('jmap.method-call', accountId=2, command='Email/set'),
                            event('message-ingest.ham', accountId=2),
                            event('jmap.method-call', accountId=2, command='Email/set')]}
        self.assertEqual(rules.changes(batch), [('mail', 'c')])

    def test_nothing_about_the_message_is_kept(self):
        found = rules.changes({'events': [event('message-ingest.ham', accountId=1, messageId='<m@x>', from_='a@b')]})
        self.assertEqual(found, [('mail', 'b')])
        self.assertNotIn('@', json.dumps(found))

    def test_a_broken_batch(self):
        for bad in (None, [], {'events': 'x'}):
            with self.assertRaises(rules.RuleError):
                rules.changes(bad)
        self.assertEqual(rules.changes({'events': [event('message-ingest.ham', accountId='2'), 'x']}), [])


class Owners(unittest.TestCase):
    ACCOUNTS = [
        {'id': 'b', '@type': 'User', 'name': 'alex', 'emailAddress': 'alex@example.com', 'memberGroupIds': {'d': True}},
        {'id': 'c', '@type': 'User', 'name': 'sam', 'emailAddress': 'sam@example.com', 'memberGroupIds': {'d': True, 'e': False}},
        {'id': 'd', '@type': 'Group', 'name': 'office', 'emailAddress': 'office@example.com', 'memberGroupIds': {}},
        {'id': 'f', '@type': 'User', 'name': 'nobody', 'emailAddress': 'nobody@example.com'},
    ]

    def test_a_shared_mailbox_reaches_every_member(self):
        logins = rules.logins_by_address(['alex@example.com', 'sam@example.com'])
        table = rules.owners(self.ACCOUNTS, logins)
        self.assertEqual(table['d'], ['alex@example.com', 'sam@example.com'])
        self.assertEqual(table['b'], ['alex@example.com'])
        self.assertNotIn('e', table)
        self.assertNotIn('f', table)

    def test_several_people_on_one_shared_login(self):
        logins = rules.logins_by_address(['p@example.org', 'q@example.org'],
                                         {'p@example.org': 'office@example.com', 'q@example.org': 'OFFICE'})
        self.assertEqual(rules.owners(self.ACCOUNTS, logins)['d'], ['p@example.org', 'q@example.org'])

    def test_the_private_table_replaces_the_own_address(self):
        logins = rules.logins_by_address(['alex@example.com'], {'alex@example.com': 'sam'})
        table = rules.owners(self.ACCOUNTS, logins)
        self.assertEqual(table.get('c'), ['alex@example.com'])
        self.assertNotIn('b', table)


class Sound(unittest.TestCase):
    def test_quiet_at_night_and_read_is_silent(self):
        self.assertEqual(rules.sound('mail', True), 'normal')
        self.assertEqual(rules.sound('mail', False), 'silent')
        self.assertEqual(rules.sound('mail', False, quiet_at_night=False), 'normal')
        self.assertEqual(rules.sound('read', True), 'silent')


class Surface(unittest.TestCase):
    def test_signed_post_only_and_nothing_logged(self):
        self.assertIn("@frappe.whitelist(allow_guest=True, methods=['POST'])", MAIL)
        self.assertIn("mail_rules.signed(key, body, frappe.get_request_header('X-Signature'))", MAIL)
        self.assertIn('len(body) > mail_rules.MAX_BODY', MAIL)
        # The body is never written anywhere: no log line carries it.
        for line in MAIL.splitlines():
            if 'log_error' in line:
                self.assertNotIn('body', line)

    def test_the_phone_gets_the_kind_and_the_mailbox_only(self):
        self.assertIn("sender.send(users, kind, marks={user: mailbox for user in users},", MAIL)
        self.assertIn("extra={'sound': mail_rules.sound(kind, in_day, quiet)}", MAIL)

    def test_switches(self):
        self.assertIn("service._feature('mail_alerts')", MAIL)
        self.assertIn("_setting('mail_alerts')", MAIL)
        settings = json.loads((ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/'
                               'notification_service_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in settings['fields']}
        self.assertEqual(fields['mail_alerts']['default'], '1')
        self.assertEqual(fields['mail_quiet_at_night']['default'], '1')
        self.assertTrue(set(['mail_alerts', 'mail_quiet_at_night']) <= set(settings['field_order']))

    def test_the_mail_server_sends_two_events_only_signed(self):
        self.assertIn("ALERT_EVENTS={'message-ingest.ham':True,'jmap.method-call':True}", BOOT)
        # Stalwart's default policy is "exclude": the list must be the events to include.
        self.assertIn("'eventsPolicy':'include'", BOOT)
        self.assertIn("'signatureKey':{'@type':'Value','secret':key}", BOOT)


class Webhook(unittest.TestCase):
    """stalwart_bootstrap.alert_webhook against a fake mail server."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location('stalwart_bootstrap', ROOT / 'integrations/mail/stalwart_bootstrap.py')
        self.boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.boot)
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.key = Path(self.dir.name) / 'key'
        self.key.write_text('s' * 40)

    def tearDown(self):
        self.dir.cleanup()

    def client(self, rows):
        calls = []

        class Fake:
            def call(self, method, arguments):
                calls.append((method, arguments))
                return {'list': rows} if method.endswith('/get') else {}
        return Fake(), calls

    def alerts(self, **more):
        return dict({'url': 'http://erp:8000/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events',
                     'site': 'erp.example.com', 'signature_key_file': str(self.key)}, **more)

    def test_made_once_then_updated(self):
        client, calls = self.client([])
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))
        made = calls[-1][1]['create']['alerts']
        self.assertEqual(made['events'], {'message-ingest.ham': True, 'jmap.method-call': True})
        self.assertEqual(made['httpHeaders'], {'X-Frappe-Site-Name': 'erp.example.com'})
        stored = dict(made, id='w1')
        stored.pop('signatureKey')
        client, calls = self.client([stored])
        self.assertFalse(self.boot.alert_webhook(client, self.alerts()))
        self.assertIn('w1', calls[-1][1]['update'])

    def test_refuses_a_short_key_or_another_address(self):
        client, _ = self.client([])
        self.key.write_text('short')
        with self.assertRaises(ValueError):
            self.boot.alert_webhook(client, self.alerts())
        self.key.write_text('s' * 40)
        with self.assertRaises(ValueError):
            self.boot.alert_webhook(client, self.alerts(url='https://elsewhere.example.com/hook'))


class Endpoint(unittest.TestCase):
    """The webhook as it runs: the real `mail` and `service` modules on a fake frappe, the phone channel faked."""
    KEY = 'w' * 40

    def setUp(self):
        import datetime
        from unittest import mock
        self.sent = []
        self.cache = {}
        test = self

        class Throw(Exception):
            pass
        fake = types.ModuleType('frappe')
        fake.conf = {'cloud_mail_alerts': {'signature_key_file': 'key', 'jmap_url': 'http://mail', 'account_reader_file': 'r'},
                     'cloud_features': {}}
        fake.whitelist = lambda **_: (lambda f: f)
        fake._ = lambda s: s
        fake.PermissionError, fake.ValidationError = type('P', (Throw,), {}), type('V', (Throw,), {})
        fake.Throw = Throw

        def throw(message, kind=Throw):
            raise kind(message)
        fake.throw = throw
        fake.log_error = lambda *a, **k: test.sent.append(('log', a))
        fake.get_cached_doc = lambda name: {'mail_alerts': 1, 'mail_quiet_at_night': 1}
        fake.get_all = lambda doctype, **k: ['alex@example.com', 'sam@example.com']
        fake.cache = types.SimpleNamespace(get_value=lambda k: test.cache.get(k),
                                           set_value=lambda k, v, expires_in_sec=None: test.cache.__setitem__(k, v))
        fake.request = types.SimpleNamespace(get_data=lambda cache=False: test.body)
        fake.get_request_header = lambda name: test.signature
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime = lambda: datetime.datetime(2026, 12, 1, 10, 0)
        phone = types.ModuleType('erpnext_drive_integrations.mobile_push.sender')
        phone.send = lambda users, kind, **k: test.sent.append((kind, users, k))
        phone.configured = lambda: True
        patch = mock.patch.dict(sys.modules, {'frappe': fake, 'frappe.utils': utils, phone.__name__: phone})
        patch.start()
        self.addCleanup(patch.stop)
        import importlib
        import erpnext_drive_integrations.notifications as package

        def forget():
            for name in ('service', 'mail'):
                sys.modules.pop('erpnext_drive_integrations.notifications.' + name, None)
                package.__dict__.pop(name, None)
        forget()
        mail = importlib.import_module('erpnext_drive_integrations.notifications.mail')
        self.addCleanup(forget)
        self.mail, self.fake = mail, fake
        mail._read_file = lambda path: test.KEY
        mail._accounts = lambda: Owners.ACCOUNTS

    def post(self, events, key=None):
        self.body = json.dumps({'events': events}).encode()
        self.signature = base64.b64encode(hmac.new((key or self.KEY).encode(), self.body, hashlib.sha256).digest()).decode()
        return self.mail.stalwart_events()

    def test_new_mail_in_a_shared_mailbox_reaches_every_member_without_content(self):
        answer = self.post([event('message-ingest.ham', accountId=3, messageId='<m@x>')])
        self.assertEqual(answer, {'alerts': 1})
        kind, users, extra = self.sent[0]
        self.assertEqual((kind, users), ('mail', ['alex@example.com', 'sam@example.com']))
        self.assertEqual(extra['marks'], {'alex@example.com': 'd', 'sam@example.com': 'd'})
        self.assertEqual(extra['extra'], {'sound': 'normal'})
        self.assertNotIn('@x', json.dumps(self.sent))

    def test_unsigned_is_refused(self):
        with self.assertRaises(self.fake.PermissionError):
            self.post([event('message-ingest.ham', accountId=3)], key='z' * 40)
        self.assertEqual(self.sent, [])

    def test_read_at_most_once_in_thirty_seconds(self):
        self.post([event('jmap.method-call', accountId=1, command='Email/set')])
        self.post([event('jmap.method-call', accountId=1, command='Email/set')])
        self.assertEqual([(k, u) for k, u, _ in self.sent], [('read', ['alex@example.com'])])
        self.assertEqual(self.sent[0][2]['extra'], {'sound': 'silent'})

    def test_off_when_the_admin_switches_it_off(self):
        self.fake.get_cached_doc = lambda name: {'mail_alerts': 0}
        with self.assertRaises(self.fake.PermissionError):
            self.post([event('message-ingest.ham', accountId=3)])


if __name__ == '__main__':
    unittest.main()
