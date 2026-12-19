"""The app home (phone_app/home.py): one answer per person with Cockpit, the Inbox and the bell, from the calls the
phone already uses. These checks fail if one person could see another's rows, from the data or from the cache; if
an unchanged part came back in full or a changed one as unchanged; if a change left a kept answer in use; if the
message to the phone carried anything but its kind or went out more than once in its window; or if the call is
missing from the mobile contract. Frappe is faked; the module's own code is imported for real."""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='a@x')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
for _name in ('ValidationError', 'AuthenticationError', 'PermissionError', 'UniqueValidationError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
fake.throw = lambda message, exc=None: (_ for _ in ()).throw((exc or fake.ValidationError)(message))
fake.log_error = lambda title=None, **_: None
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: None
utils.add_days = lambda value, days: value
utils.add_to_date = lambda value, hours=0: value
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils})

# The Inbox's own call, as the phone asks it: the signed-in person's waiting rows only.
WAITING = {'a@x': [{'docname': 'A-1'}], 'b@x': [{'docname': 'B-1'}]}
inbox = types.ModuleType('erpnext_drive_integrations.notifications.api')
inbox.waiting = lambda: {'count': len(WAITING[fake.session.user]), 'items': list(WAITING[fake.session.user])}
sys.modules[inbox.__name__] = inbox

from erpnext_drive_integrations.custom_hr import contract  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules  # noqa: E402
from erpnext_drive_integrations.notifications import service  # noqa: E402
from erpnext_drive_integrations.phone_app import api, cockpit_rules, home  # noqa: E402
from erpnext_drive_integrations.phone_app import hooks as phone_hooks  # noqa: E402


class Cache:
    """The system's cache: values with their lifetime, and Redis's own set with nx."""
    def __init__(self):
        self.values, self.raw = {}, {}

    def get_value(self, key):
        return json.loads(self.values[key]) if key in self.values else None

    def set_value(self, key, value, expires_in_sec=None):
        self.values[key] = json.dumps(value)

    def make_key(self, key):
        return 'site|' + key

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.raw:
            return None
        self.raw[key] = value
        return True


class Site:
    def __init__(self):
        self.cache, self.counts, self.computed, self.after, self.jobs = Cache(), [], [], [], []
        self.bell = {'a@x': 2, 'b@x': 0}

    def install(self):
        fake.cache = self.cache
        fake.db = types.SimpleNamespace(count=lambda doctype, filters: self.bell[filters['for_user']],
                                        after_commit=types.SimpleNamespace(add=self.after.append),
                                        set_value=lambda *a, **k: None)
        fake.get_attr = lambda path: self.get_result
        fake.enqueue = lambda method, **kwargs: self.jobs.append((method, kwargs))
        fake.conf = {}

    def get_result(self, doc, filters):
        self.counts.append((fake.session.user, json.loads(doc)['name']))
        return {'a@x': 3, 'b@x': 7}[fake.session.user]


def card(name, money=False):
    return {'name': name, 'label': name, 'type': 'Document Type', 'money': money,
            'call': cockpit_rules.GET_RESULT, 'args': {'doc': {'name': name}, 'filters': []}}


def cards(user):
    return {'cards': [card('Waiting'), card('Paid', money=True)], 'skipped': []}


class Home(unittest.TestCase):
    def setUp(self):
        self.site = Site()
        self.site.install()
        patcher = mock.patch.object(home.cockpit, 'cards', side_effect=cards)
        patcher.start()
        self.addCleanup(patcher.stop)
        for patch in (mock.patch.object(api.crash, 'require_feature', lambda: None),
                      mock.patch.object(api.crash, 'require_user', lambda: fake.session.user)):
            patch.start()
            self.addCleanup(patch.stop)

    def as_user(self, user, versions=None):
        fake.session.user = user
        return api.app_home(versions)

    def test_one_answer_from_the_calls_the_phone_already_uses(self):
        answer = self.as_user('a@x')
        self.assertEqual(set(answer), {'cockpit', 'inbox', 'alerts', 'ttl_s'})
        self.assertEqual(answer['inbox']['items'], [{'docname': 'A-1'}])
        self.assertEqual(answer['alerts']['unread'], 2)
        waiting, paid = answer['cockpit']['cards']
        self.assertEqual(waiting['value'], 3)
        self.assertNotIn('value', paid, 'an amount is never counted here nor kept in the cache')
        self.assertEqual(self.site.counts, [('a@x', 'Waiting')])
        for part in home.PARTS:
            self.assertRegex(answer[part]['version'], r'^[0-9a-f]{16}$')

    def test_a_person_never_sees_another_s_rows_nor_their_kept_answer(self):
        a = self.as_user('a@x')
        b = self.as_user('b@x')
        self.assertEqual(b['inbox']['items'], [{'docname': 'B-1'}])
        self.assertEqual(b['cockpit']['cards'][0]['value'], 7)
        self.assertEqual(b['alerts']['unread'], 0)
        self.assertNotIn('A-1', json.dumps(b))
        self.assertNotEqual(a['inbox']['version'], b['inbox']['version'])
        keys = list(self.site.cache.values)
        self.assertTrue(any(k.startswith('app_home:a@x:') for k in keys))
        self.assertTrue(any(k.startswith('app_home:b@x:') for k in keys))
        # From the cache, each still gets only their own.
        self.assertEqual(self.as_user('a@x')['inbox']['items'], [{'docname': 'A-1'}])
        self.assertEqual(self.as_user('b@x')['inbox']['items'], [{'docname': 'B-1'}])
        self.assertEqual(len(self.site.counts), 2, 'each answered once from the data, then from the cache')

    def test_parts_the_phone_holds_come_back_unchanged_and_changed_ones_in_full(self):
        first = self.as_user('a@x')
        versions = {part: first[part]['version'] for part in home.PARTS}
        again = self.as_user('a@x', json.dumps(versions))
        for part in home.PARTS:
            self.assertEqual(again[part], {'unchanged': True, 'version': versions[part]})
        WAITING['a@x'].append({'docname': 'A-2'})
        self.addCleanup(WAITING['a@x'].pop)
        home.changed(['a@x'])
        later = self.as_user('a@x', versions)
        self.assertEqual([i['docname'] for i in later['inbox']['items']], ['A-1', 'A-2'])
        self.assertNotEqual(later['inbox']['version'], versions['inbox'])
        self.assertEqual(later['alerts'], {'unchanged': True, 'version': versions['alerts']})
        self.assertEqual(later['cockpit'], {'unchanged': True, 'version': versions['cockpit']})
        # Versions that are no object, or old: the whole answer.
        for wrong in ('not json', '[1]', {'inbox': 'old'}):
            self.assertNotIn('unchanged', json.dumps(self.as_user('a@x', wrong)['inbox']))

    def test_a_change_drops_the_kept_answer_of_those_it_concerns(self):
        self.as_user('a@x'), self.as_user('b@x')
        home.changed(['a@x'])
        self.as_user('a@x'), self.as_user('b@x')
        self.assertEqual([u for u, _ in self.site.counts], ['a@x', 'b@x', 'a@x'], 'a again; b from its kept answer')
        self.assertEqual(len(self.site.after), 1, 'dropped again after the commit')

    def test_a_counted_document_drops_every_home(self):
        self.as_user('a@x'), self.as_user('b@x')
        home.on_counted(types.SimpleNamespace(doctype='Field Attendance Entry'))
        self.as_user('a@x'), self.as_user('b@x')
        self.assertEqual([u for u, _ in self.site.counts], ['a@x', 'b@x', 'a@x', 'b@x'])
        self.assertEqual(self.site.jobs, [], 'a change for everyone wakes no phone')

    def test_an_answer_computed_before_the_commit_is_never_used_after_it(self):
        fake.session.user = 'a@x'
        key = home._key('a@x')        # a request read the generation, then the data before the change committed
        home.changed(['a@x'])
        self.site.after[0]()          # the commit
        self.site.cache.set_value(key, {'stale': True})
        self.assertNotIn('stale', self.as_user('a@x'))

    def test_the_feeding_changes_are_hooked(self):
        for doctype in {c['document_type'] for c in cockpit_rules.DEFAULT_CARDS}:
            self.assertEqual(set(phone_hooks.doc_events[doctype].values()), {home.__name__ + '.on_counted'})
            self.assertIn('on_update_after_submit', phone_hooks.doc_events[doctype])
        self.assertEqual(phone_hooks.doc_events['Notification Log'], {'after_insert': home.__name__ + '.on_bell'})
        with mock.patch.object(home, 'changed') as changed:
            home.on_bell({'for_user': 'b@x'})
        changed.assert_called_once_with(['b@x'])

    def test_the_notification_service_drops_the_homes_of_the_people_it_writes_for(self):
        # A decision closes the approvers' records; the requester (the document's maker) is told too.
        fake.db.get_value = lambda doctype, name, field: {('ToDo', 'T-1', 'owner'): 'req@x'}.get((doctype, name, field))
        fake.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda field: False)
        with mock.patch.object(home, 'changed') as changed, mock.patch.object(service, '_sender', return_value=None):
            service._close([types.SimpleNamespace(name='R1', user='a@x', channel=None, waiting_since=None),
                            types.SimpleNamespace(name='R2', user='b@x', channel=None, waiting_since=None)],
                           'ToDo', 'T-1')
            fake.get_all = lambda *a, **k: []
            service.forget('b@x')
        self.assertEqual(changed.call_args_list, [mock.call(['a@x', 'b@x', 'req@x']), mock.call(['b@x'])])

    def test_leave_entered_by_hr_tickles_the_employee_s_phone_too(self):
        values = {('Leave Application', 'L-1', 'owner'): 'hr@x', ('Leave Application', 'L-1', 'employee'): 'EMP-1',
                  ('Employee', 'EMP-1', 'user_id'): 'worker@x'}
        fake.db.get_value = lambda doctype, name, field: values.get((doctype, name, field))
        fake.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda field: doctype == 'Leave Application')
        with mock.patch.object(service, '_sender', return_value=object()):
            service._close([types.SimpleNamespace(name='R1', user='a@x', channel=None, waiting_since=None)],
                           'Leave Application', 'L-1')
        self.assertEqual(self.site.jobs[-1][1]['users'], ['a@x', 'hr@x', 'worker@x'])
        self.assertEqual(home.requesters('Purchase Order', 'gone'), [], 'a gone document: nobody')
        values[('Employee', 'EMP-1', 'user_id')] = 'hr@x'
        self.assertEqual(home.requesters('Leave Application', 'L-1'), ['hr@x', 'hr@x'])
        with mock.patch.object(service, '_sender', return_value=object()):
            home.changed(home.requesters('Leave Application', 'L-1'))
        self.assertEqual(self.site.jobs[-1][1]['users'], ['hr@x'], 'the maker who is the employee: once')


class Tickle(unittest.TestCase):
    def setUp(self):
        self.site = Site()
        self.site.install()

    def test_a_change_queues_the_message_after_the_commit(self):
        with mock.patch.object(service, '_sender', return_value=object()):
            home.changed(['a@x', 'b@x', 'a@x'])
        self.assertEqual(self.site.jobs, [(home.__name__ + '.tickle',
                                           {'queue': 'short', 'enqueue_after_commit': True,
                                            'users': ['a@x', 'b@x']})])
        with mock.patch.object(service, '_sender', return_value=None):
            home.changed(['a@x'])
        self.assertEqual(len(self.site.jobs), 1, 'no phone channel: nothing queued')

    def test_the_message_carries_only_its_kind_and_goes_once_in_its_window(self):
        sent = []
        with mock.patch('erpnext_drive_integrations.mobile_push.sender.deliver',
                        side_effect=lambda users, kind: sent.append((users, kind))):
            home.tickle(['a@x', 'Administrator'])
            home.tickle(['a@x', 'b@x'])
        self.assertEqual(sent, [(['a@x'], 'home_changed'), (['b@x'], 'home_changed')])
        self.assertEqual(self.site.cache.raw, {'site|app_home_tickle:a@x': 1, 'site|app_home_tickle:b@x': 1})
        message = push_rules.message('token', home.KIND)['message']
        self.assertEqual(message['data'], {'v': '2', 'kind': 'home_changed'})
        # It shows nothing, so normal priority (Android lowers apps that wake phones for nothing); collapsed.
        self.assertEqual(message['android']['priority'], 'NORMAL')
        self.assertEqual(message['android']['collapse_key'], 'home_changed:')
        self.assertEqual(push_rules.priority('approval'), 'HIGH')


class Contract(unittest.TestCase):
    def test_the_call_is_in_the_contract(self):
        self.assertIn('phone_app/api.py:app_home', [what for what, _ in contract.parts()])
        self.assertEqual(contract.FINGERPRINT, contract.compute())

    def test_the_locked_phone_may_not_read_the_home(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/send_token.py').read_text(encoding='utf-8')
        self.assertNotIn("'phone_app.api.app_home'", text.split('CALLS = {')[1].split('}')[0], 'the app home needs the open app')
        self.assertIn("_P + 'notifications.api.waiting': None,", text)


if __name__ == '__main__':
    unittest.main()
