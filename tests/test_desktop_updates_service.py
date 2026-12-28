"""The approval of a Windows update from the administrator's computer to the file the PCs read (P198), with the real calls of
P364, the real guard and signature check, on the fake site of `test_computer_changes`; and which PCs get no updates.

These checks fail if a list comes out that no phone that counts approved; if the ERP publishes what the PCs would refuse;
if a new phone lets itself in; if two approvals follow the same list; or if a pause is lost in the next version."""
import base64
import copy
import dataclasses
import datetime
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_computer_changes as changes  # noqa: E402

gates, fake, api, presence = changes.gates, changes.fake, changes.api, changes.presence
from erpnext_drive_integrations.custom_hr import access, app_settings, ownership  # noqa: E402
from erpnext_drive_integrations.desktop_updates import api as updates, pcs, products, rules, service  # noqa: E402

ADMIN, ADMIN2, PERSON = changes.ADMIN, changes.ADMIN2, changes.PERSON
RID = 'p198-request-{:08d}'.format
WHY = 'the build of this week'


def key(user):
    return rules.plain_key(changes.KEYS[user][1])
PC = 'ab' * 16


def build(version, phones, **more):
    return json.dumps(dict({'v': 1, 'product': 'stand-in', 'channel': 'stable', 'version': version, 'engine': '156.0.8078.159',
                            'phones': rules.digest(rules.written(phones)),
                            'package': {'name': f'wc-{version}.zip', 'size': 1000, 'sha256': rules.digest(version.encode())}}, **more))


REAL_TEST_SITE = service._test_site
REAL_CHANNEL = getattr(service, '_channel', None)


def service_html(text):
    import html
    return html.escape(text)


class Site(changes.Computer):
    THIRD = 'second@site.example'

    def setUp(self):
        super().setUp()
        self.tables.update({service.RELEASES: {}, service.LISTS: {}, pcs.CLIENT: {}, 'System Alert': {}})
        self.requests = 0
        utc = mock.patch.object(service, '_utc', side_effect=lambda: gates.NOW[0].replace(
            microsecond=0, tzinfo=datetime.timezone.utc))
        cint = mock.patch.object(gates.utils, 'cint', lambda v: int(v or 0), create=True)
        ini = mock.patch.dict(gates.SETTINGS, {'windows_update_alert_days': 7, 'update_approval_remind_days': 15,
                                               'windows_client_name': 'Example Desktop', 'chat_calls_outside': 'no'})
        self.defaults, self.mails = {}, []
        self.owner_is, self.test = ADMIN, True      # who the owner is; whether this is a test site
        self.channel = 'stable'     # the tests go from one phone to two on one site, so its channel is a setting of its own here
        self.users[self.THIRD] = copy.copy(self.users[ADMIN2])
        fake.db.employees.update({self.THIRD: 'EMP-SECOND', ADMIN: 'EMP-OWNER'})
        self.new_phone(self.THIRD)
        owner = mock.patch.object(access, 'is_owner', side_effect=lambda user=None: (user or fake.session.user) == self.owner_is)
        users = mock.patch.object(ownership, 'users', side_effect=lambda: [self.owner_is])
        site = mock.patch.object(service, '_test_site', side_effect=lambda: self.test)
        mail = mock.patch.object(fake, 'sendmail', side_effect=lambda **more: self.mails.append(more), create=True)
        kept = mock.patch.object(fake.db, 'get_default', side_effect=self.defaults.get, create=True)
        keeps = mock.patch.object(fake.db, 'set_default', side_effect=self.defaults.__setitem__, create=True)
        channel = mock.patch.object(service, '_channel', side_effect=lambda: self.channel, create=True)
        for patch in (utc, cint, ini, kept, keeps, owner, users, site, channel, mail):
            patch.start()
            self.addCleanup(patch.stop)
        self.keep()

    def new_row(self, values):
        if values['doctype'] not in (service.RELEASES, service.LISTS):
            return super().new_row(values)
        table, doc = self.tables[values['doctype']], types.SimpleNamespace(flags=types.SimpleNamespace(), name=None)

        def insert(ignore_permissions=False):
            assert doc.flags.field_service is True
            self.number += 1
            doc.name = f"{values['product']}-{values.get('channel')}-{values['version']}" if 'version' in values else f'LIST-{self.number}'
            table[doc.name] = gates.Bag(dict.fromkeys(service.ROW), **{**values, 'name': doc.name, 'creation': gates.NOW[0]})
            return doc
        doc.insert = insert
        return doc

    def get_value(self, doctype, filters, field=None, as_dict=False, for_update=False, order_by=None, **_):
        if doctype not in self.tables or doctype in (changes.CHANGE, changes.LOG):
            return super().get_value(doctype, filters, field, as_dict, for_update)
        found = self.rows(doctype, filters)
        if order_by:
            found.sort(key=lambda row: row[order_by.split()[0]], reverse=order_by.endswith('desc'))
        if not found:
            return None
        return found[0].copy() and gates.Bag(found[0]) if isinstance(field, (list, tuple)) else found[0].get(field)

    def rows(self, doctype, filters):
        if doctype not in (pcs.CLIENT, 'System Alert'):
            return super().rows(doctype, filters)
        test = {'is': lambda a, b: bool(a), 'in': lambda a, b: a in b, '<': lambda a, b: a is not None and a < b, '>=': lambda a, b: (a or 0) >= b,
                'like': lambda a, b: a.startswith(b.rstrip('%')), '!=': lambda a, b: a != b}
        filters = {'name': filters} if isinstance(filters, str) else filters
        return [row for row in self.tables[doctype].values() if all(
            test[want[0]](row.get(k), want[1]) if isinstance(want, list) else row.get(k) == want for k, want in filters.items())]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None, **more):
        if doctype not in self.tables or doctype in (changes.CHANGE, changes.LOG):
            return super().get_all(doctype, filters, fields, pluck, **more)
        found = self.rows(doctype, filters or {})
        if order_by:
            found.sort(key=lambda row: row[order_by.split()[0]], reverse=order_by.endswith('desc'))
        return [row[pluck] for row in found] if pluck else [gates.Bag({f: row.get(f) for f in fields}) for row in found]

    slow = datetime.timedelta()     # so far is the phone's clock behind, and the phone does not know it

    def sign(self, body, request_id, **more):
        """As the app: the time with its zone, which the PCs need."""
        real = gates.signed
        with mock.patch.object(gates, 'signed', lambda key, kind, document: real(key, kind, dict(document, signed_at=(
                datetime.datetime.fromisoformat(document['signed_at']) - self.slow).isoformat() + '+00:00'))):
            return super().sign(body, request_id, **more)

    # ---------- the steps ----------
    def begin(self):
        return self.request(updates.first_phones, 'windows', 'stand-in')['trusted_phones']

    def phones(self, user=ADMIN, **more):
        """The owner changes the list."""
        self.computer(user)
        self.later(minutes=1)
        return self.approve(self.request(updates.start_phones, 'windows', WHY, **more), user)

    def refused(self, code, started, user=ADMIN):
        with self.assertRaises(Exception) as caught:
            self.approve(started, user)
        self.assertEqual(fake.local.response.get('code'), code, repr(caught.exception))

    def code(self, user):
        return rules.phone_code(key(user))

    def new_phone(self, user):
        """The old phone is lost: the sign-in service knows another one for this person now."""
        patch = mock.patch.dict(changes.KEYS, {user: gates.key_pair()})
        patch.start()
        self.addCleanup(patch.stop)

    def approve(self, started, user=ADMIN, **other):
        """The phone: scans, reads, signs exactly what it was shown."""
        self.phone(user)
        shown = self.request(api.computer_change, started['change'])
        self.requests += 1
        body = dict(page=shown['page'], key=shown['key'], value=shown['value'], reason=shown['reason'], before=shown['before'],
                    computer_request=started['change'], request_id=RID(self.requests))
        body.update(other)
        self.sign(body, RID(self.requests))
        try:
            return shown, self.request(api.admin_setting_set, **body)
        finally:
            self.back_to(user)

    def release(self, version, phones, **more):
        self.request(updates.add_release, 'windows', build(version, phones))
        self.later(minutes=1)
        return self.approve(self.request(updates.start_release, 'windows', version, WHY, **more))

    def out(self, now=None):
        """What a PC reads: (list, the phones that count for it), each approval checked as the PC does."""
        head, line, data = service.published('windows').split(b'\n')
        self.assertEqual(head.decode(), rules.HEAD)
        envelope, phones, waits = json.loads(line), self.config, None
        now = now or gates.NOW[0].replace(tzinfo=datetime.timezone.utc)
        for link in envelope['chain']:
            listed = json.loads(base64.b64decode(link['list']))
            if 'second' in link:
                self.check(link['approval'], [phones['admin']], rules.RECOVERY, listed)
                self.check(link['second'], [phones['helper']], rules.RECOVERY, listed)
                self.assertEqual(listed['prev'], rules.digest(rules.written(phones)))
                if 'stop' in link:
                    self.check(link['stop'], list(rules.phones_of(phones).values()), rules.STOP, listed)
                elif rules.counts_from(link['approval']['signed'], link['second']['signed']) <= now:
                    phones = listed
                else:
                    waits = listed
                continue
            self.assertIsNone(waits, 'nothing follows while a new phone of the owner waits')
            self.check(link['approval'], [phones['owner']], rules.PHONES, listed)
            phones = listed
        found = json.loads(data)
        self.check(envelope['approval'], rules.signers(phones), rules.RELEASE, found)
        return found, phones

    def check(self, said, keys, what, data):
        self.assertIn(rules.check(said['signed'], said['signature'], base64.b64decode(said['body']), keys, what, rules.SHOWN[what](data)), keys)


for _name in [n for n in dir(changes.Computer) if n.startswith('test')]:
    setattr(Site, _name, None)


class AnUpdate(Site):
    def setUp(self):
        super().setUp()
        self.config = self.begin()

    def test_the_whole_way(self):
        self.assertIsNone(service.published('windows'))
        shown, answer = self.release('1.0.0', self.config)
        code = rules.code(rules.digest(b'1.0.0'))
        self.assertEqual(shown['value'].split('\n')[:4], ['stand-in 1.0.0', f'Code {code}', 'Channel stable', 'Pause: none'])
        self.assertEqual((shown['before'], shown['default'], answer['code']), ('', '', 'done'))
        self.assertIsNotNone(shown['label'])
        found, _phones = self.out()
        self.assertEqual((found['version'], found['serial']), ('1.0.0', int(gates.NOW[0].replace(
            tzinfo=datetime.timezone.utc).timestamp())))
        shown, _answer = self.release('1.1.0', self.config)
        self.assertEqual(shown['before'].split('\n')[0], 'stand-in 1.0.0')
        self.assertEqual(self.out()[0]['version'], '1.1.0')
        log = [r['subject'] for r in self.records if r['doctype'] == 'Activity Log']
        self.assertTrue(any('approved for the Windows client: stand-in 1.1.0' in line for line in log), log)
        self.assertEqual((self.values[changes.KEY], self.saves), ('3', 0), 'no setting is touched')
        seen = self.request(updates.overview, 'windows')
        self.assertEqual((seen['out']['version'], seen['out']['phone_removed'], len(seen['releases'])), ('1.1.0', False, 2))

    def test_what_was_typed_stays_in_the_erp(self):
        """The list lies on a public server: what an administrator typed is not in it, for a release or a change of phones."""
        typed = ['Our bank asked for it', 'Meera is on leave']
        self.later(minutes=1)
        self.test = False
        self.approve(self.request(updates.start_phones, 'windows', typed[0], add=ADMIN2))
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.later(minutes=1)
        shown, _answer = self.approve(self.request(updates.start_release, 'windows', '1.0.0', typed[1]))
        self.assertEqual(shown['reason'], service.REASON)
        envelope = json.loads(service.published('windows').split(b'\n')[1])
        said = [envelope['approval'], *(link['approval'] for link in envelope['chain'])]
        self.assertEqual(len(said), 2)
        for approval in said:
            body = json.loads(base64.b64decode(approval['body']))
            self.assertEqual(body['reason'], service.REASON)
            for text in typed:
                self.assertNotIn(text, json.dumps(body))
        self.assertEqual([row.reason for row in self.tables[service.LISTS].values() if row.approval], typed)
        log = [r['subject'] + str(r.get('content')) for r in self.records if r['doctype'] == 'Activity Log']
        for text in typed:
            self.assertTrue(any(text in line for line in log), log)

    def test_the_list_is_no_call_for_a_guest(self):
        self.release('1.0.0', self.config)
        wrappers = types.SimpleNamespace(Response=lambda data, **more: types.SimpleNamespace(data=data, headers={}, **more))
        with mock.patch.dict(sys.modules, {'werkzeug': types.ModuleType('werkzeug'), 'werkzeug.wrappers': wrappers}):
            answer = self.request(updates.published, 'windows')
        self.assertEqual((answer.data, answer.status), (service.published('windows'), 200))
        self.computer(PERSON)
        self.turned_away('not_allowed', updates.published, 'windows')
        self.assertNotIn('allow_guest', Path(updates.__file__).read_text('utf-8'))

    def test_the_copy_for_the_update_server(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(fake.conf):
            self.assertEqual(service.write_published(), {'state': 'off'})
            fake.conf[service.FOLDER] = 'relative'
            with self.assertRaises(ValueError):
                service.write_published()
            fake.conf[service.FOLDER] = os.path.join(folder, 'missing')     # a mount that is not there: never made here
            with self.assertRaises(FileNotFoundError):
                service.write_published()
            fake.conf[service.FOLDER] = folder
            self.assertEqual(service.write_published(), {'state': 'on', 'windows': 'nothing approved'})
            self.assertEqual(os.listdir(folder), [])
            self.release('1.0.0', self.config)
            place = Path(folder, 'windows', 'updates.list')
            self.assertEqual(service.write_published()['windows'], 'written')
            self.assertEqual(place.read_bytes(), service.published('windows'))
            self.assertEqual(service.write_published()['windows'], 'the same')
            before = place.read_bytes()
            self.release('1.1.0', self.config)
            with mock.patch.object(service.os, 'replace', side_effect=OSError('the power went')), self.assertRaises(OSError):
                service.write_published()
            self.assertEqual((place.read_bytes(), os.listdir(place.parent)), (before, ['updates.list']), 'whole, and nothing left over')
            self.assertEqual(service.write_published()['windows'], 'written')
            self.assertEqual(place.read_bytes(), service.published('windows'))

    def test_nothing_without_the_phone(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.assertIsNone(service.published('windows'))
        body = dict(page=rules.PAGE, key=rules.RELEASE, value=started['value'], reason=started['reason'], before='',
                    computer_request=started['change'], request_id=RID(90))
        self.sign(body, RID(90), signer=changes.KEYS[ADMIN])
        self.turned_away('phone_only', api.admin_setting_set, **body)      # the computer itself
        self.phone()
        body['request_id'] = RID(91)
        self.sign(body, RID(91), signer=changes.KEYS[ADMIN2])
        self.turned_away('signature_invalid', api.admin_setting_set, **body)
        self.assertIsNone(service.published('windows'))

    def test_not_what_was_shown(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        with self.assertRaises(Exception):
            self.approve(started, value=started['value'].replace('1.0.0', '1.0.1'))
        self.assertEqual(fake.local.response.get('code'), 'change_mismatch')
        # Someone changed what waits: the phone's text and the list no longer agree, and nothing goes out.
        row, = self.rows(service.LISTS, {'state': 'Waiting'})
        self.tables[service.LISTS][row.name]['list_text'] = row.list_text.replace('1.0.0', '6.6.6')
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'approval_other')
        self.assertIsNone(service.published('windows'))

    def test_the_first_phones_made_again(self):
        self.later(minutes=1)
        again = self.begin()
        self.turned_away('release_phones', updates.add_release, 'windows', build('1.0.0', self.config))
        self.config = again
        self.release('1.0.0', again)
        self.assertEqual(self.out()[0]['version'], '1.0.0')

    def test_the_computer_is_refused(self):
        for text, code in (('x', 'release_invalid'), (build('1.0.0', self.config, channel='trial'), 'release_trial'),
                           (build('1.0.0', self.config, product='other'), 'product_invalid'),
                           (build('1.0.0', dict(self.config, serial=5)), 'release_phones')):
            self.turned_away(code, updates.add_release, 'windows', text)
        self.turned_away('release_unknown', updates.start_release, 'windows', '1.0.0', WHY)
        self.release('1.1.0', self.config)
        other = json.loads(build('1.1.0', self.config))
        other['package']['sha256'] = '0' * 64
        self.turned_away('release_exists', updates.add_release, 'windows', json.dumps(other))
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.turned_away('release_older', updates.start_release, 'windows', '1.0.0', WHY)
        self.turned_away('day_invalid', updates.start_release, 'windows', '1.1.0', WHY, too_old_after='soon')
        self.turned_away('reason_needed', updates.start_release, 'windows', '1.1.0', '')
        self.turned_away('phones_exist', self.begin)
        self.owner_is = ADMIN2
        self.turned_away('owner_only', updates.first_phones, 'windows', 'stand-in')
        self.computer(PERSON)
        for call in (lambda: updates.overview('windows'), lambda: updates.add_release('windows', 'x'), lambda: updates.start_release('windows', '1.1.0', WHY),
                     lambda: updates.start_phones('windows', WHY)):
            self.turned_away('not_allowed', call)
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.1.0', WHY)
        self.owner_is = ADMIN
        self.turned_away('owner_only', updates.start_phones, 'windows', WHY, add=ADMIN2)   # nobody lets themselves in

    def test_a_pause_and_its_end(self):
        self.release('1.0.0', self.config)
        shown, _answer = self.release('1.0.0', self.config, paused=1)
        self.assertIn('Pause: every version', shown['value'].split('\n'))
        self.assertTrue(self.out()[0]['paused'])
        self.turned_away('pause_invalid', updates.start_release, 'windows', '1.0.0', WHY)
        shown, _answer = self.release('1.1.0', self.config)
        self.assertIn('Pause: every version older than 1.1.0', shown['value'].split('\n'))
        self.assertEqual((self.out()[0].get('paused'), self.out()[0]['paused_below']), (None, '1.1.0'))
        self.release('1.2.0', self.config)
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')
        self.later(days=50)
        self.computer(ADMIN)
        shown, _answer = self.release('1.2.0', self.config)     # again before its 60 days end: the same code
        self.assertIn('Code ' + rules.code(rules.digest(b'1.2.0')), shown['value'])

    def test_a_false_alarm(self):
        """It frees the paused version and nothing older: what was paused before for a flaw stays named in this list and in every later one."""
        self.release('1.0.0', self.config)
        self.release('1.0.0', self.config, paused=1)
        self.release('1.1.0', self.config)      # the fix: everything older is bad for good
        old = service.published('windows')
        self.release('1.1.0', self.config, paused=1, too_old_after='2030-01-31')
        self.request(updates.add_release, 'windows', build('1.2.0', self.config))
        for more in (dict(paused_below='none'), dict(paused_below='1.0.0'), dict(paused=1)):
            self.turned_away('pause_invalid', updates.start_release, 'windows', '1.1.0', WHY, false_alarm=1, **more)
        self.turned_away('pause_invalid', updates.start_release, 'windows', '1.2.0', WHY, false_alarm=1)
        shown, _answer = self.release('1.1.0', self.config, false_alarm=1, too_old_after='2030-01-31')
        self.assertIn('Pause: every version older than 1.1.0', shown['value'].split('\n'))
        self.assertIn('Pause: every version, and later still every version older than 1.1.0', shown['before'].split('\n'))
        found = self.out()[0]
        self.assertEqual((found.get('paused'), found['paused_below'], found['too_old_after']), (None, '1.1.0', '2030-01-31'))
        self.assertGreater(found['serial'], json.loads(old.split(b'\n')[2])['serial'], 'a PC takes no older list after it')
        self.turned_away('pause_invalid', updates.start_release, 'windows', '1.1.0', WHY, false_alarm=1)    # nothing is paused now
        self.release('1.2.0', self.config)
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')
        # a pause of a version before any flaw was known leaves nothing behind when it was a false alarm
        self.assertIsNone(rules.lowest_good({'version': '1.0', 'paused': True}, '1.0', False, True))

    def test_a_pause_while_a_new_version_waits(self):
        self.release('1.0.0', self.config)
        self.request(updates.add_release, 'windows', build('1.1.0', self.config))
        self.release('1.0.0', self.config, paused=1)
        self.assertTrue(self.out()[0]['paused'])
        self.release('1.1.0', self.config)
        self.assertEqual((self.out()[0].get('paused'), self.out()[0]['paused_below']), (None, '1.1.0'))

    def test_what_is_shown_is_what_is_signed(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.tables[service.RELEASES]['windows-stable-1.0.0'].update(code='AAAA-AAAA-AAAA-AAAA', version='9.9.9')    # changed in the records
        seen, = self.request(updates.overview, 'windows')['releases']
        self.assertEqual((seen['version'], seen['code']), ('1.0.0', rules.code(rules.digest(b'1.0.0'))))
        self.tables[service.RELEASES]['windows-stable-1.0.0'].update(version='1.0.0')
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.assertIn('Code ' + seen['code'], started['value'].split('\n'))

    def test_the_first_phone_without_a_product_name(self):
        def first():
            return self.request(updates.first_phones, 'windows')['trusted_phones']['product']
        self.assertEqual(first(), 'stand-in', 'made again it keeps its name')
        self.tables[service.LISTS].clear()
        self.assertEqual(first(), 'ExampleDesktop')
        self.tables[service.LISTS].clear()
        with mock.patch.dict(fake.conf, {service.NAME: 'wc-prod'}):
            self.assertEqual(first(), 'wc-prod')
        self.tables[service.LISTS].clear()
        for shown in ('\u0928\u092e', 'Thin Client', 'x'):
            with mock.patch.dict(gates.SETTINGS, windows_client_name=shown):
                self.turned_away('product_invalid', updates.first_phones, 'windows')

    def test_the_reminder_goes_to_the_administrators(self):
        def night():
            self.alerts.clear()
            pcs.approvals_daily()
            return [(a, k.get('state', 'open')) for a, k in self.alerts]
        self.assertEqual(night(), [])
        self.release('1.0.0', self.config)
        end = gates.NOW[0] + datetime.timedelta(days=60)
        self.later(days=44)
        self.assertEqual(night(), [])
        self.later(days=1)
        text = f'Approve version 1.0.0 again before {end.day} {pcs.MONTHS[end.month - 1]}. After that, PCs stop getting updates.'
        self.assertEqual(night(), [(('update-approval-windows', 'Updates of the Windows client', text), 'open')])
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key='custom_hr:update-approval-windows', status='Open')
        self.later(days=20)
        text = f'Version 1.0.0 was not approved again by {end.day} {pcs.MONTHS[end.month - 1]}. PCs no longer get updates. Approve it again.'
        self.assertEqual([(a[2], state) for a, state in night()], [(text, 'open')], 'it does not close itself because the day has passed')
        self.computer(ADMIN)
        self.release('1.0.0', self.config)
        self.assertEqual([state for _a, state in night()], ['resolved'])

    def test_calls_with_other_servers_changed(self):
        def told():
            self.alerts.clear()
            pcs.calls_changed()
            return [a[1:] for a, _k in self.alerts]
        self.assertEqual(told(), [])
        said = 'Calls with people on other Matrix servers was changed. It takes effect after the server has been updated.'
        for value, wanted in (('yes', [(said, '')]), ('yes', []), ('no', [(said, '')]), ('no', [])):
            with mock.patch.dict(gates.SETTINGS, chat_calls_outside=value):
                self.assertEqual(told(), wanted)
        self.assertLessEqual(len(said), 140, 'an alert takes no longer title')

    def test_what_the_page_is_told(self):
        seen = lambda: self.request(updates.overview, 'windows')
        self.assertEqual((seen()['name'], seen()['out'], seen()['releases']), ('Example Desktop', None, []))
        self.assertEqual([(each['user'], each['code']) for each in seen()['others']],
                         [(user, self.code(user)) for user in (ADMIN2, self.THIRD)], 'not the person who asks')
        self.release('1.0.0', self.config)
        self.assertEqual([(r['version'], r['known'], 'release_text' in r) for r in seen()['releases']], [('1.0.0', True, False)])
        told = lambda: (seen()['out']['ending'], seen()['out']['over'])
        self.assertEqual(told(), (False, False))
        for days, wanted in ((44, (False, False)), (1, (True, False)), (14, (True, False)), (1, (False, True))):
            self.later(days=days)
            self.computer(ADMIN)
            self.assertEqual(told(), wanted, days)
        with mock.patch.dict(self.tables[service.RELEASES]['windows-stable-1.0.0'], release_text=build('1.0.0', dict(self.config, serial=5))):
            self.assertFalse(seen()['releases'][0]['known'])

    def test_the_settings_of_the_page(self):
        days, name = (app_settings.BY_KEY[key] for key in ('update_approval_remind_days', 'windows_client_name'))
        self.assertEqual((days.default, days.low, days.high, days.owner_only, days.phone), (15, 7, 30, False, False))
        self.assertEqual((name.default, name.owner_only, name.phone, name.range_text()), ('ERP Desktop', False, False, 'up to 60 characters'))
        for bad in ('x' * 61, 'a<b', 'a' + chr(10) + 'b'):
            with self.assertRaises(app_settings.SettingError):
                app_settings.check(name, bad)

    def test_two_at_the_same_moment(self):
        self.test = False
        self.phones(add=ADMIN2)
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        first = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.computer(ADMIN2)
        second = self.request(updates.start_release, 'windows', '1.0.0', 'the same, by another')
        self.approve(second, ADMIN2)
        self.back_to(ADMIN)
        self.refused('stale_decision', first)

    def test_only_the_owner_changes_the_phones(self):
        self.release('1.0.0', self.config)
        self.test = False
        self.turned_away('person_invalid', updates.start_phones, 'windows', WHY, add=PERSON)
        self.turned_away('nothing_to_change', updates.start_phones, 'windows', WHY, add=ADMIN)
        self.turned_away('phones_invalid', updates.start_phones, 'windows', WHY, remove=self.code(ADMIN))     # the owner's stays
        shown, _answer = self.phones(add=ADMIN2)
        self.assertEqual(shown['value'].split('\n')[2:4], [f'Owner {self.code(ADMIN)}', f'Administrator {self.code(ADMIN2)}'])
        self.assertNotIn('Administrator', shown['before'])
        self.assertEqual(rules.phones_of(self.out()[1]), {'owner': key(ADMIN), 'admin': key(ADMIN2)})
        self.computer(ADMIN2)
        for more in (dict(remove=self.code(ADMIN)), dict(remove=self.code(ADMIN2)), dict(add=ADMIN2), dict(helper=ADMIN)):
            self.turned_away('owner_only', updates.start_phones, 'windows', WHY, **more)
        # The administrator alone signs an update; once another one has the place, the PCs refuse what that phone signed.
        self.later(minutes=1)
        self.approve(self.request(updates.start_release, 'windows', '1.0.0', WHY), ADMIN2)
        self.assertEqual(self.out()[0]['version'], '1.0.0')
        self.phones(add=self.THIRD)
        with self.assertRaises(rules.RuleError):
            self.out()
        self.assertTrue(self.request(updates.overview, 'windows')['out']['phone_removed'])
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.0.0', WHY)

    def test_a_signature_of_the_administrator_under_a_change_of_phones(self):
        """A change that waits on the server says it is the owner's; the phone that signs decides."""
        self.test = False
        self.phones(add=ADMIN2)
        self.computer(ADMIN)
        self.request(updates.start_phones, 'windows', WHY, add=self.THIRD)
        row, = self.rows(service.LISTS, {'state': 'Waiting'})
        change, = self.rows(changes.CHANGE, {'state': 'Waiting'})
        self.computer(ADMIN2)
        self.tables[changes.CHANGE][change.name].update(user=ADMIN2, computer_session=changes.sso.digest(f'c-{ADMIN2}'))
        self.keep()
        self.refused('owner_only', dict(change=change.public_id), ADMIN2)
        self.owner_is = ADMIN2      # and if the server were made to say so, the signature is not of the owner's phone on the list
        self.refused('phone_not_trusted', dict(change=change.public_id), ADMIN2)
        self.assertEqual(self.tables[service.LISTS][row.name].state, 'Waiting')

    def test_a_real_site_needs_two_and_a_test_site_has_one(self):
        self.turned_away('test_site', updates.start_phones, 'windows', WHY, add=ADMIN2)
        self.turned_away('test_site', updates.start_phones, 'windows', WHY, helper=ADMIN2)
        self.release('1.0.0', self.config)
        self.assertFalse(self.request(updates.overview, 'windows')['admin_needed'])
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.test = False
        self.assertTrue(self.request(updates.overview, 'windows')['admin_needed'])
        self.refused('admin_needed', started)
        self.turned_away('admin_needed', updates.start_release, 'windows', '1.0.0', WHY)
        self.release('1.0.0', self.config, paused=1)
        self.assertTrue(self.out()[0]['paused'], 'a pause never waits for a second person')
        self.phones(add=ADMIN2)
        self.release('1.1.0', self.config)
        self.assertEqual(self.out()[0]['version'], '1.1.0')

    def test_what_makes_a_test_site(self):
        real = REAL_TEST_SITE
        with mock.patch.dict(fake.conf), mock.patch.dict(os.environ):
            os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)
            self.assertFalse(real())
            fake.conf['cloud_test_copy'] = 1
            self.assertTrue(real())
            fake.conf['cloud_test_copy'] = 0
            for tier, wanted in (('test', True), ('production', False)):
                os.environ['CLOUD_DEPLOYMENT_TIER'] = tier
                self.assertEqual(real(), wanted)

    def test_the_owner_is_told(self):
        self.test = False
        self.later(minutes=1)
        at = gates.NOW[0] + datetime.timedelta(minutes=1)
        self.phones(add=ADMIN2)
        owner, other = ownership.full_name(ADMIN), ownership.full_name(ADMIN2)
        when = f'{at.day} {pcs.MONTHS[at.month - 1]} at {at:%H:%M}'
        can = (f"{other}'s phone can now approve updates. {owner} approved this on {when}. If this is not right, open the updates page and "
               'take the phone off the list.')
        self.assertEqual([(m['recipients'], m['message']) for m in self.mails], [([ADMIN], service_html(can))])
        found, = self.request(updates.news)['news']
        self.assertEqual((found['event'], found['text']), ('updates_phone', can))
        self.computer(ADMIN2)
        self.assertEqual(self.request(updates.news)['news'], [], 'only the owner')
        self.request(updates.seen, found['id'])
        self.computer(ADMIN)
        self.assertEqual(len(self.request(updates.news)['news']), 1, 'nobody else ends it')
        for wrong in (None, 'x', found['id'] + '0', ['x']):
            self.assertEqual(self.request(updates.seen, wrong), {'ok': True})
        self.request(updates.seen, found['id'])
        self.assertEqual(self.request(updates.news)['news'], [])
        # A new phone of the same person is one notice; taken off is the other text; a mail that fails stops nothing.
        self.new_phone(ADMIN2)
        self.mails.clear()
        self.phones(add=ADMIN2)
        self.assertEqual([m['message'].startswith(service_html(f"{other}'s phone can now")) for m in self.mails], [True])
        with mock.patch.object(fake, 'sendmail', side_effect=OSError('no mail server')):
            self.phones(add=self.THIRD)
        texts = [each['text'] for each in self.request(updates.news)['news']]
        at = gates.NOW[0]
        self.assertIn(f"{other}'s phone can no longer approve updates. {owner} approved this on {at.day} {pcs.MONTHS[at.month - 1]} at {at:%H:%M}.", texts)
        self.later(days=31)
        self.computer(ADMIN)
        self.assertEqual(self.request(updates.news)['news'], [], 'not for ever')

    def test_what_nobody_approved_goes(self):
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.later(hours=25)
        service.purge()
        self.assertEqual([r.state for r in self.tables[service.LISTS].values()], ['Approved'])


class WhoCounts(Site):
    """A phone in the list, and the person it belongs to."""

    def setUp(self):
        super().setUp()
        self.config = self.begin()
        self.release('1.0.0', self.config)
        self.test = False
        self.phones(add=ADMIN2)
        self.later(minutes=1)
        self.request(updates.add_release, 'windows', build('1.1.0', self.config))

    def pause(self, *who):
        patch = mock.patch.object(ownership, 'current', return_value={
            'owner': None, 'admins': [ADMIN, ADMIN2], 'paused': {user: {} for user in who}})
        patch.start()
        self.addCleanup(patch.stop)

    def role_gone(self, user=ADMIN2):
        self.users[user].roles = []

    def disabled(self, user=ADMIN2):
        self.users[user].enabled = 0

    def test_who_may_no_longer_neither_starts_nor_approves(self):
        for name, stop, code in (('role gone', self.role_gone, 'not_allowed'), ('disabled', self.disabled, 'account_disabled'),
                                 ('paused', lambda: self.pause(ADMIN2), 'admin_paused')):
            with self.subTest(name):
                self.computer(ADMIN2)
                before = service.published('windows')
                started = self.request(updates.start_release, 'windows', '1.1.0', WHY)     # still an administrator
                roles, enabled = self.users[ADMIN2].roles, self.users[ADMIN2].enabled
                stop()
                self.back_to(ADMIN2)
                self.assertEqual(len(self.rows(service.LISTS, {'state': 'Approved'})), 3, 'the key is still in the list')
                self.turned_away(code, updates.start_release, 'windows', '1.1.0', WHY)
                self.turned_away(code, updates.start_phones, 'windows', WHY, remove='x')
                self.phone(ADMIN2)
                body = dict(page=rules.PAGE, key=rules.RELEASE, value=started['value'], reason=started['reason'],
                            before=started['before'], computer_request=started['change'], request_id=RID(70))
                self.sign(body, RID(70))
                self.turned_away(code, api.admin_setting_set, **body)
                self.assertEqual(service.published('windows'), before)
                self.users[ADMIN2].roles, self.users[ADMIN2].enabled = roles, enabled
                self.later(minutes=1)

    def test_nobody_paused_is_added(self):
        self.pause(self.THIRD)
        self.turned_away('person_invalid', updates.start_phones, 'windows', WHY, add=self.THIRD)
        self.turned_away('person_invalid', updates.start_phones, 'windows', WHY, helper=self.THIRD)

    def test_a_phone_without_an_administrator_is_marked_and_told(self):
        def seen():
            return {row['user']: row['administrator'] for row in self.request(updates.overview, 'windows')['phones']}

        def names():
            return sorted(row['name'] for row in self.request(updates.overview, 'windows')['phones'])

        def night():
            self.alerts.clear()
            pcs.phones_daily()
            return [(a, k.get('state', 'open')) for a, k in self.alerts]
        code = rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1]))
        self.assertEqual(seen(), {ADMIN: True, ADMIN2: True})
        self.assertEqual(night(), [])
        self.role_gone()
        self.assertEqual(seen(), {ADMIN: True, ADMIN2: False}, 'whose it was is still known')
        (args, state), = night()
        who = ownership.full_name(ADMIN2)
        self.assertEqual((args[1:], state), (('Updates of the Windows client', f"{who}'s phone still approves updates, but {who} is no longer an "
                                              'administrator. Take the phone off the list.'), 'open'))
        self.assertEqual(names(), sorted([ownership.full_name(ADMIN), who]), 'the page can still say whose it is')
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key='custom_hr:' + args[0], status='Open')
        # the sign-in service does not answer: neither a new alert nor an end of this one
        with mock.patch.object(service, '_phones_of_administrators', side_effect=fake.ValidationError('down')):
            self.assertEqual(night(), [])
            self.assertEqual({row['administrator'] for row in self.request(updates.overview, 'windows')['phones']}, {None})
        self.approve(self.request(updates.start_phones, 'windows', WHY, add=self.THIRD))
        self.assertEqual([state for _a, state in night()], ['resolved'])

    def test_a_phone_is_not_said_to_be_of_no_administrator_when_that_is_not_so(self):
        def night():
            self.alerts.clear()
            pcs.phones_daily()
            return [a[2] for a, _k in self.alerts]
        self.pause(ADMIN2)
        who = ownership.full_name(ADMIN2)
        self.assertEqual(night(), [f"{who} is paused, but the PCs still accept updates from {who}'s phone. The owner can take it off the list."])

    def test_an_administrator_with_a_new_phone(self):
        who, code = ownership.full_name(ADMIN2), rules.phone_code(rules.plain_key(changes.KEYS[ADMIN2][1]))
        self.new_phone(ADMIN2)
        pcs.phones_daily()
        self.assertEqual([a[2] for a, _k in self.alerts],
                         [f'{who} has a new phone. The PCs still accept updates from the old one. The owner can change that.'])
        self.alerts.clear()
        for row in self.tables[service.LISTS].values():
            row.pop('people', None)     # a list from before the names were kept
        pcs.phones_daily()
        self.assertEqual([(a[2], code.lower() in a[0]) for a, _k in self.alerts], [
            ('Nobody knows whose phone this is, but the PCs accept updates from it. The owner should take it off the list.', True)])
        # The owner's own phone cannot be taken off, only replaced; here nobody can help with that.
        self.alerts.clear()
        self.new_phone(ADMIN)
        pcs.phones_daily()
        self.assertIn('Nobody knows whose phone this is, but the PCs accept updates from it. The owner has to start again on the updates page. '
                      'Every PC then needs a visit with a new setup file.', [a[2] for a, _k in self.alerts])

    def test_whose_phone_it_is_stays_with_the_server(self):
        self.assertEqual(self.defaults, {}, "Frappe gives its defaults to everybody who opens the Desk")
        code = lambda user: rules.phone_code(rules.plain_key(changes.KEYS[user][1]))
        newest = max((row for row in self.tables[service.LISTS].values() if row.kind == 'Phones'), key=lambda row: row.serial)
        self.assertEqual(json.loads(newest.people), {code(ADMIN): ADMIN, code(ADMIN2): ADMIN2})
        self.assertNotIn(ADMIN2.encode(), service.published('windows').split(b'\n')[2])
        self.assertNotIn(ADMIN2, newest.list_text)
        doctype = json.loads((Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/cloud_integrations/doctype/desktop_update_list/desktop_update_list.json').read_text('utf-8'))
        field, = [f for f in doctype['fields'] if f['fieldname'] == 'people']
        self.assertEqual((field['permlevel'], field['hidden']), (1, 1))
        self.approve(self.request(updates.start_phones, 'windows', WHY, add=self.THIRD))
        newest = max((row for row in self.tables[service.LISTS].values() if row.kind == 'Phones'), key=lambda row: row.serial)
        self.assertEqual(json.loads(newest.people), {code(ADMIN): ADMIN, code(self.THIRD): self.THIRD})

    def test_a_lost_phone_goes_while_nobody_can_say_whose_phones_there_are(self):
        self.phones(helper=self.THIRD)
        self.later(minutes=1)
        started = self.request(updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD))
        with mock.patch.object(service, '_phones_of_administrators', side_effect=fake.ValidationError('down')):
            self.assertEqual(self.approve(started)[1]['code'], 'done')
            self.assertEqual([row['name'] for row in self.request(updates.overview, 'windows')['phones']], [ownership.full_name(ADMIN), ownership.full_name(ADMIN2)])

    def test_the_page_knows_when_every_phone_is_lost(self):
        seen = lambda: self.request(updates.overview, 'windows')
        self.assertEqual((seen()['lost'], seen()['you']), (False, {'owner': True, 'phone': rules.phone_code(rules.plain_key(changes.KEYS[ADMIN][1]))}))
        self.disabled()
        self.assertFalse(seen()['lost'])
        self.new_phone(ADMIN)
        self.assertEqual((seen()['lost'], seen()['owner_phone']), (True, 'visit'))
        self.users[ADMIN2].enabled = 1
        self.assertEqual((seen()['lost'], seen()['owner_phone']), (False, 'visit'), 'the administrator still signs updates')
        self.disabled()
        with mock.patch.object(service, '_phones_of_administrators', side_effect=fake.ValidationError('down')):
            self.assertFalse(seen()['lost'], 'not known is not lost')

    def restart(self):
        return updates.restart_phones('windows', 'all phones are lost')

    def test_a_new_beginning_only_when_no_phone_is_left(self):
        self.owner_is = ADMIN2
        self.turned_away('owner_only', self.restart)
        self.owner_is = ADMIN
        self.turned_away('phones_exist', self.restart)
        self.new_phone(ADMIN)
        old, old_list = service.published('windows'), len(self.tables[service.LISTS])
        started = self.request(self.restart)
        self.assertEqual(service.published('windows'), old, 'nothing changes before the fingerprint')
        fresh = started['trusted_phones']
        self.assertNotIn('prev', fresh)
        self.assertEqual(rules.phones_of(fresh), {'owner': key(ADMIN)})
        self.assertGreater(fresh['serial'], max(row.serial for row in self.rows(service.LISTS, {'state': 'Approved'})))
        self.owner_is = ADMIN2
        self.refused('owner_only', started)
        self.owner_is = ADMIN
        shown, _answer = self.approve(started)
        self.assertIn(f"Owner {rules.phone_code(fresh['owner'])}", shown['value'].split('\n'))
        seen = self.request(updates.overview, 'windows')
        self.assertEqual((seen['config'], seen['out']), (fresh, None))
        self.assertIsNone(service.published('windows'), 'the list for the old phones is no longer ours to give')
        self.assertEqual(len(self.tables[service.LISTS]), old_list + 1, 'the old lists stay')
        self.turned_away('phones_exist', self.restart)      # the owner's phone counts again
        self.test = True
        # a build for the old phones is no way round it, and the version goes on from where it was
        self.turned_away('release_phones', updates.start_release, 'windows', '1.1.0', WHY)
        self.turned_away('release_phones', updates.add_release, 'windows', build('1.2.0', self.config))
        self.release('1.2.0', fresh)
        self.config = fresh
        found, phones = self.out()
        self.assertEqual((found['version'], phones), ('1.2.0', fresh))
        self.assertGreater(found['serial'], fresh['serial'])
        self.assertEqual(json.loads(service.published('windows').split(b'\n')[1])['chain'], [])

    def test_what_waited_before_the_new_beginning_is_over(self):
        started = self.request(updates.start_release, 'windows', '1.1.0', WHY)
        row, = [row for row in self.tables[service.LISTS].values() if row.state == 'Waiting']
        self.later(minutes=1)
        self.new_phone(ADMIN)
        self.disabled()
        self.approve(self.request(self.restart))
        self.assertEqual(self.tables[service.LISTS][row.name].state, 'Waiting')
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertIsNone(service.published('windows'))

    def test_a_pause_lives_on_after_a_new_beginning(self):
        self.approve(self.request(updates.start_release, 'windows', '1.1.0', WHY, paused_below='1.1.0'))
        self.later(minutes=1)
        self.new_phone(ADMIN)
        self.disabled()
        fresh = self.request(self.restart)
        self.approve(fresh)
        self.test = True
        self.release('1.2.0', fresh['trusted_phones'])
        self.config = fresh['trusted_phones']
        self.assertEqual(self.out()[0]['paused_below'], '1.1.0')


class TheOwnersPhoneIsLost(Site):
    """The administrator and the second one put in the owner's new phone: both, nothing else, 24 hours, and the old phone can stop it."""

    def setUp(self):
        super().setUp()
        self.config = self.begin()
        self.release('1.0.0', self.config)
        self.test = False
        self.phones(add=ADMIN2)
        self.phones(helper=self.THIRD)
        self.computer(ADMIN2)
        self.later(minutes=1)
        self.approve(self.request(updates.start_release, 'windows', '1.0.0', WHY), ADMIN2)
        self.lost_key, self.lost_code = changes.KEYS[ADMIN], self.code(ADMIN)

    def lose(self):
        self.new_phone(ADMIN)

    def put_in(self, user):
        self.computer(user)
        self.later(minutes=1)
        return self.approve(self.request(updates.start_owner_phone, 'windows', WHY), user)

    def seen(self, user=ADMIN):
        self.computer(user)
        return self.request(updates.overview, 'windows')

    def test_the_second_administrator_signs_no_update(self):
        self.computer(self.THIRD)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.0.0', WHY)
        self.turned_away('owner_only', updates.start_phones, 'windows', WHY, add=self.THIRD)
        self.assertEqual({p['code']: p['role'] for p in self.seen()['phones']},
                         {self.code(ADMIN): 'owner', self.code(ADMIN2): 'admin', self.code(self.THIRD): 'helper'})
        self.assertEqual([f"{ownership.full_name(ADMIN2)}'s phone can now" in m['message'].replace('&#x27;', "'") for m in self.mails], [True],
                         'no notice says that the second one can approve updates')

    def test_the_whole_way(self):
        self.computer(ADMIN)
        self.turned_away('phone_not_trusted', updates.start_owner_phone, 'windows', WHY)     # the owner
        self.computer(ADMIN2)
        self.turned_away('owner_phone_counts', updates.start_owner_phone, 'windows', WHY)
        self.lose()
        self.assertEqual((self.seen()['owner_phone'], self.seen()['new_owner_phone']), ('pair', None))
        before = service.published('windows')
        shown, _answer = self.put_in(ADMIN2)
        self.assertIn(f'Owner {self.code(ADMIN)}', shown['value'].split('\n'))
        self.assertEqual(service.published('windows'), before, 'one signature is nothing yet')
        state = self.seen()['new_owner_phone']
        self.assertEqual((state['state'], state['by'], state['missing'], state['code']), ('one', self.code(ADMIN2), self.code(self.THIRD), self.code(ADMIN)))
        self.computer(ADMIN2)
        self.turned_away('recovery_second', updates.start_owner_phone, 'windows', WHY)      # the same one twice
        self.put_in(self.THIRD)
        at = gates.NOW[0]
        state = self.seen()['new_owner_phone']
        self.assertEqual((state['state'], state['counts_from']), ('waits', (at + datetime.timedelta(hours=24)).strftime('%Y-%m-%dT%H:%M:%SZ')))
        self.assertEqual(self.out()[1]['owner'], rules.plain_key(self.lost_key[1]), 'the old list holds')
        # Meanwhile: the administrator goes on, the new phone does nothing, and nobody changes the list.
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.0.0', WHY)
        self.turned_away('phone_not_trusted', updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD))
        self.computer(ADMIN2)
        self.turned_away('recovery_waiting', updates.start_owner_phone, 'windows', WHY)
        self.later(minutes=1)
        self.approve(self.request(updates.start_release, 'windows', '1.0.0', WHY), ADMIN2)
        self.out()
        self.later(hours=24)
        self.assertEqual((self.seen()['owner_phone'], self.seen()['new_owner_phone']), ('counts', None))
        self.assertEqual(self.out()[1]['owner'], key(ADMIN))
        self.computer(ADMIN)
        self.turned_away('recovery_over', updates.stop_owner_phone, 'windows', WHY)
        self.phones(remove=self.code(self.THIRD))      # and the new phone changes the list like every owner's
        self.assertEqual(rules.phones_of(self.out()[1]), {'owner': key(ADMIN), 'admin': key(ADMIN2)})
        links = json.loads(service.published('windows').split(b'\n')[1])['chain']
        self.assertEqual([sorted(link) for link in links], [['approval', 'list'], ['approval', 'list'], ['approval', 'list', 'second'], ['approval', 'list']])

    def test_the_signatures_lie_in_their_places_whoever_was_first(self):
        self.lose()
        self.put_in(self.THIRD)
        self.put_in(ADMIN2)
        self.later(hours=25)
        self.assertEqual(self.out()[1]['owner'], key(ADMIN))

    def passed_on(self):
        """Somebody else was made the owner, so the old phone still belongs to a working account."""
        self.owner_is = PERSON
        self.users[PERSON] = copy.copy(self.users[ADMIN2])
        self.new_phone(PERSON)
        self.put_in(ADMIN2)
        self.put_in(self.THIRD)

    def stop(self, user):
        self.computer(user)
        self.later(minutes=1)
        return self.approve(self.request(updates.stop_owner_phone, 'windows', 'it was not the owner'), user)

    def test_the_old_phone_stops_it(self):
        """It can only where its person still signs in with it."""
        self.passed_on()
        self.computer(PERSON)
        self.turned_away('phone_not_trusted', updates.stop_owner_phone, 'windows', WHY)     # the new phone itself
        shown, _answer = self.stop(ADMIN)
        self.assertIn("Stop the owner's new phone", shown['value'].split('\n'))
        self.later(hours=25)
        self.assertEqual(self.out()[1]['owner'], key(ADMIN))
        self.assertIsNone(self.seen()['new_owner_phone'])
        self.assertIn('stop', json.loads(service.published('windows').split(b'\n')[1])['chain'][-1])
        self.computer(ADMIN)
        self.turned_away('recovery_over', updates.stop_owner_phone, 'windows', WHY)
        # The old owner puts the new one in, as it should have been; that needs no second person and no wait.
        self.approve(self.request(updates.start_phones, 'windows', WHY, owner=1))
        self.assertEqual(self.out()[1]['owner'], key(PERSON))

    def test_either_of_the_two_stops_it_alone(self):
        for user in (ADMIN2, self.THIRD):
            with self.subTest(user):
                old = json.loads(service._counting(service.products.WINDOWS).list_text)['owner']
                self.lose()
                self.put_in(ADMIN2)
                self.put_in(self.THIRD)
                self.stop(user)
                self.later(hours=25)
                self.assertEqual(self.out()[1]['owner'], old)
                self.assertEqual(self.seen(ADMIN)['owner_phone'], 'pair', 'the two can put in another one')
                self.assertTrue([r for r in self.records if r['doctype'] == 'Activity Log' and r['user'] == user and 'new phone stopped' in r['subject']])

    def test_who_was_taken_off_meanwhile_stops_nothing(self):
        self.lose()
        self.put_in(ADMIN2)
        self.put_in(self.THIRD)
        self.computer(ADMIN2)
        started = self.request(updates.stop_owner_phone, 'windows', WHY)
        self.users[ADMIN2].enabled = 0
        with self.assertRaises(Exception):
            self.approve(started, ADMIN2)
        self.users[ADMIN2].enabled = 1
        old = changes.KEYS[ADMIN2]
        self.new_phone(ADMIN2)          # another phone now, which is not on the list
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.stop_owner_phone, 'windows', WHY)
        self.assertNotEqual(old, changes.KEYS[ADMIN2])
        self.stop(self.THIRD)
        self.later(hours=25)
        self.assertEqual(self.out()[1]['owner'], rules.plain_key(self.lost_key[1]))

    def test_nobody_pushes_a_stop_aside(self):
        """Whoever asks for a stop and never approves it takes nobody else's request away."""
        self.passed_on()
        self.computer(ADMIN)
        mine = self.request(updates.stop_owner_phone, 'windows', WHY)
        for user in (ADMIN2, self.THIRD, ADMIN2):
            self.computer(user)
            other = self.request(updates.stop_owner_phone, 'windows', WHY)
        self.approve(mine, ADMIN)
        self.assertIsNone(self.seen()['new_owner_phone'])
        self.refused('recovery_over', other, ADMIN2)
        # A request of a stop is no list: it never reaches the PCs, and goes after a day.
        self.assertEqual(self.out()[1]['owner'], key(ADMIN))
        self.later(days=2)
        service.purge()
        self.assertEqual(self.rows(service.LISTS, {'state': 'Waiting'}), [])

    def night(self):
        self.alerts.clear()
        pcs.phones_daily()
        return sorted(a[2] for a, _k in self.alerts)

    def test_the_alerts_of_the_owners_and_the_second_administrators_phone(self):
        owner, admin, helper = map(ownership.full_name, (ADMIN, ADMIN2, self.THIRD))
        can = f"{admin} and {helper} can put in the owner's new phone on the updates page."
        cannot = 'The owner has to start again on the updates page. Every PC then needs a visit with a new setup file.'
        self.assertEqual(self.night(), [])
        with mock.patch.dict(changes.KEYS, {ADMIN: gates.key_pair()}):
            self.assertEqual(self.night(), [f'{owner} has a new phone. The PCs still accept updates from the old one. {can}'])
            with mock.patch.dict(changes.KEYS, {self.THIRD: gates.key_pair()}):
                self.assertEqual(self.night(), sorted([
                    f'{owner} has a new phone. The PCs still accept updates from the old one. {cannot}',
                    f"{helper} has a new phone and cannot help if {owner}'s phone is lost. The owner can add the new phone."]))
        roles, self.users[self.THIRD].roles = self.users[self.THIRD].roles, []
        self.assertEqual(self.night(), [f"{helper} is no longer an administrator and can no longer help if {owner}'s phone is lost. "
                                        'The owner should choose somebody else.'])
        self.users[self.THIRD].roles = roles

    def test_every_reason_has_its_sentence_for_every_place(self):
        for role in (rules.OWNER, rules.ADMIN, rules.HELPER):
            self.assertEqual(set(pcs.WHY[role]), {'left', 'paused', 'replaced', 'unknown'}, role)
        said = [text for name, text in {**vars(pcs), **vars(service)}.items() if name.isupper() and isinstance(text, str) and ' ' in text]
        said += [text for each in pcs.WHY.values() for text in each.values()]
        self.assertIn(service.ONE_OF_TWO, said)
        for text in said:
            self.assertNotRegex(re.sub(r'\{\w+\}', '', text), r'[a-z]_[a-z]|\{')
            self.assertNotIn('  ', text)

    def test_the_owner_hears_of_it_and_all_three_of_the_stop(self):
        self.lose()
        self.mails.clear()
        self.put_in(ADMIN2)
        other = ownership.full_name(self.THIRD)
        first = (f'{ownership.full_name(ADMIN2)} approved a new phone for you to approve updates. {other} has to approve it too. '
                 f'If this is not right, call {other} now.')
        self.assertEqual([(m['recipients'], m['message']) for m in self.mails], [([ADMIN], service_html(first))])
        self.computer(ADMIN)
        self.assertEqual([each['text'] for each in self.request(updates.news)['news']][-1:], [first])
        for user in (ADMIN2, self.THIRD):
            self.computer(user)
            self.assertFalse([each for each in self.request(updates.news)['news'] if each['text'] == first], 'only the owner')
        self.mails.clear()
        self.put_in(self.THIRD)
        owner, admin, helper = map(ownership.full_name, (ADMIN, ADMIN2, self.THIRD))
        at = gates.NOW[0] + datetime.timedelta(hours=24, seconds=59)
        text = (f'{admin} and {helper} put in a new phone for you to approve updates. It counts from {at.day} {pcs.MONTHS[at.month - 1]} at {at:%H:%M}. '
                f'If this is not right, call {helper} or {admin} now. Either of them can stop it.')
        self.assertEqual([(m['recipients'], m['message']) for m in self.mails], [([ADMIN], service_html(text))])

        def news(user):
            self.computer(user)
            return [each['text'] for each in self.request(updates.news)['news']][-1:]
        self.assertEqual(news(ADMIN), [text])
        self.assertFalse([each for each in self.request(updates.news)['news'] if each['text'] == first], 'the second notice takes its place')
        self.assertEqual(news(ADMIN2), [])
        self.mails.clear()
        self.stop(self.THIRD)
        text = f"{owner}'s new phone for updates was stopped. The old one stays on the list."
        self.assertEqual([(m['recipients'], m['message']) for m in self.mails], [([user], service_html(text)) for user in (ADMIN, ADMIN2, self.THIRD)])
        for user in (ADMIN, ADMIN2, self.THIRD):
            self.assertEqual(news(user), [text])
        self.assertFalse([each for each in self.request(updates.news)['news'] if 'put in a new phone' in each['text']])
        self.request(updates.seen, self.request(updates.news)['news'][-1]['id'])
        self.assertEqual((news(self.THIRD), news(ADMIN2)), ([], [text]), 'each reads it for themselves')

    def test_a_stop_that_comes_too_late(self):
        self.owner_is = PERSON
        self.users[PERSON] = copy.copy(self.users[ADMIN2])
        self.new_phone(PERSON)
        self.put_in(ADMIN2)
        self.put_in(self.THIRD)
        self.later(hours=23, minutes=58)
        self.computer(ADMIN)
        started = self.request(updates.stop_owner_phone, 'windows', WHY)
        self.later(minutes=3)
        self.refused('recovery_over', started)
        self.assertEqual(self.out()[1]['owner'], key(PERSON))

    AGAIN = 'The fingerprint for this was given too long ago. Do it again.'

    def new_phone_counts(self, **more):
        """The two put in the new one, and it counts since one minute."""
        self.lose()
        self.put_in(ADMIN2)
        self.put_in(self.THIRD)
        self.later(hours=24, minutes=1)

    def too_early(self, started, user=ADMIN):
        before, rows = service.published('windows'), copy.deepcopy(self.tables[service.LISTS])
        with self.assertRaises(Exception) as caught:
            self.approve(started, user)
        self.assertEqual((fake.local.response.get('code'), str(caught.exception)), ('signature_expired', self.AGAIN))
        self.assertEqual((service.published('windows'), self.tables[service.LISTS]), (before, rows), 'nothing was stored')

    def test_a_slow_phone_right_after_the_new_one_counts(self):
        """The server's clock says that the new phone counts, the phone's own not yet: every PC would refuse that list and each later one."""
        self.new_phone_counts()
        self.computer(ADMIN)
        started = self.request(updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD))
        self.slow = datetime.timedelta(seconds=90)
        self.too_early(started)
        with mock.patch.object(rules, '_near', return_value=False):     # as if the step before were dated far ahead
            self.too_early(started)
        self.later(minutes=1)
        self.approve(started)       # the same clock, a minute later, and the same request on the computer
        self.assertEqual(rules.phones_of(self.out()[1]), {'owner': key(ADMIN), 'admin': key(ADMIN2)})
        self.assertFalse(service.chain_early(products.WINDOWS))

    def test_a_slow_phone_behind_a_proper_list(self):
        """The moment stays while the owner's phone is the same, not only for the first list after it."""
        self.new_phone_counts()
        self.phones(remove=self.code(self.THIRD))
        self.computer(ADMIN)
        started = self.request(updates.start_phones, 'windows', WHY, helper=self.THIRD)
        self.slow = datetime.timedelta(seconds=119)
        gates.NOW[0] -= datetime.timedelta(seconds=30)
        self.too_early(started)
        self.slow = datetime.timedelta()
        self.approve(started)
        self.assertEqual(self.out()[1]['helper'], key(self.THIRD))

    def test_phones_whose_serial_is_more_than_a_day_after_the_approval(self):
        """The PCs refuse such a step for good. It comes about when the server's clock was ahead as the list was made; a serial is the clock's
        seconds, and never lower than the one before."""
        made, minute = service._serial, 60

        def ahead(more):
            return mock.patch.object(service, '_serial', lambda *rows: made(*rows) + 86400 + more)
        self.lose()     # so the owner's new phone can be put in too
        self.computer(ADMIN2)
        for more, end in ((2 * minute, self.too_early), (-2 * minute, self.approve)):
            with ahead(more):
                started = self.request(updates.start_owner_phone, 'windows', WHY)
            end(started, ADMIN2)
        self.computer(self.THIRD)
        started = self.request(updates.start_owner_phone, 'windows', WHY)
        self.slow = datetime.timedelta(seconds=118)      # the second signature is looked at by itself; here its clock decides
        with mock.patch.object(rules, 'SERIAL_AHEAD_HOURS', 24 - 1 / 30):
            self.too_early(started, self.THIRD)
            self.slow = datetime.timedelta()
            self.approve(started, self.THIRD)
        self.later(hours=24, minutes=1)
        self.computer(ADMIN)
        with ahead(2 * minute):
            started = self.request(updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD))
        self.too_early(started)

    def test_an_update_whose_serial_is_more_than_a_day_after_the_approval(self):
        made = service._serial
        self.request(updates.add_release, 'windows', build('1.0.0', self.out()[1]))
        self.computer(ADMIN)
        for more, end in ((86520, self.too_early), (86280, self.approve)):
            with mock.patch.object(service, '_serial', lambda *rows, more=more: made(*rows) + more):
                started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
            end(started)

    def test_a_late_signature_is_refused_before_whatever_the_hours_are(self):
        self.computer(ADMIN)
        started = self.request(updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD))
        self.slow = datetime.timedelta(days=1, minutes=2)
        with mock.patch.dict(gates.SETTINGS, decision_resend_hours=72):
            self.refused('decision_too_old', started)

    def second_new_phone(self, slow_one, slow_other, good):
        """The two put in yet another phone in the minute in which the first one begins to count; the later of the two decides."""
        self.new_phone_counts()
        gates.NOW[0] -= datetime.timedelta(minutes=1)
        self.lose()
        for user, slow in ((ADMIN2, slow_one), (self.THIRD, slow_other)):
            self.computer(user)
            self.slow = datetime.timedelta(seconds=slow)
            started = self.request(updates.start_owner_phone, 'windows', WHY)
            if user == self.THIRD and not good:
                self.too_early(started, user)
                self.later(minutes=2)
            self.approve(started, user)
        self.slow = datetime.timedelta()
        self.assertFalse(service.chain_early(products.WINDOWS))
        self.assertEqual(self.seen()['new_owner_phone']['state'], 'waits')

    def test_a_second_new_phone_and_one_slow_clock(self):
        self.second_new_phone(0, 100, True)

    def test_a_second_new_phone_and_the_other_slow_clock(self):
        self.second_new_phone(100, 0, True)

    def test_a_second_new_phone_and_two_slow_clocks(self):
        self.second_new_phone(100, 100, False)

    def test_a_chain_that_the_pcs_would_refuse_is_never_put_out(self):
        """The second look: such a step lies in the records all the same. What is out stays out, and the administrators are told."""
        self.new_phone_counts()
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(fake.conf, {service.FOLDER: folder}):
            place = Path(folder, 'windows', 'updates.list')
            self.assertEqual(service.write_published()['windows'], 'written')
            before = place.read_bytes()
            self.assertEqual(self.alerts, [])
            self.computer(ADMIN)
            started = self.request(updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD))
            self.slow = datetime.timedelta(seconds=90)
            with mock.patch.object(service, '_not_too_early'):
                self.approve(started)
            self.assertTrue(service.chain_early(products.WINDOWS))
            self.assertIsNone(service.published('windows'))
            self.assertEqual(service.write_published()['windows'], 'kept, a step was signed too early')
            self.assertEqual(place.read_bytes(), before)
            self.assertEqual([a[:3] for a, _k in self.alerts], [(pcs.CHAIN_KEY + 'windows', pcs.TITLE, '')])
            # When it is good again, the alert closes.
            self.alerts.clear()
            self.tables['System Alert']['one'] = {'name': 'one', 'alert_key': 'custom_hr:' + pcs.CHAIN_KEY + 'windows', 'status': 'Open'}
            with mock.patch.object(service, 'chain_early', return_value=False):
                service.write_published()
            self.assertEqual([k.get('state') for _a, k in self.alerts], ['resolved'])

    def test_the_owner_has_another_phone_meanwhile(self):
        self.lose()
        self.put_in(ADMIN2)
        self.computer(self.THIRD)
        started = self.request(updates.start_owner_phone, 'windows', WHY)
        self.lose()
        self.refused('stale_decision', started, self.THIRD)
        self.put_in(self.THIRD)     # that is a new one, so the administrator is asked again
        self.assertEqual((self.seen()['new_owner_phone']['state'], self.seen()['new_owner_phone']['missing']), ('one', self.code(ADMIN2)))

    def test_a_first_signature_does_not_wait_for_ever(self):
        self.lose()
        self.put_in(ADMIN2)
        self.later(days=4)
        self.assertIsNone(self.seen()['new_owner_phone'])
        self.put_in(self.THIRD)
        self.assertEqual(self.seen()['new_owner_phone']['missing'], self.code(ADMIN2))
        service.purge()
        self.assertEqual(len(self.rows(service.LISTS, {'state': service.HALF})), 1)

    def test_no_visit_while_the_two_can_help(self):
        self.lose()
        self.computer(ADMIN)
        again = lambda: updates.restart_phones('windows', 'the phone is lost')
        self.turned_away('recovery_possible', again)
        self.users[self.THIRD].enabled = 0
        self.assertEqual((self.seen()['owner_phone'], self.seen()['lost']), ('visit', False))
        self.assertIn('trusted_phones', self.request(again))

    def test_without_a_second_administrator(self):
        self.phones(remove=self.code(self.THIRD))
        self.lose()
        self.computer(ADMIN2)
        self.turned_away('recovery_not_possible', updates.start_owner_phone, 'windows', WHY)

    def test_the_administrator_stays_on_the_list(self):
        """A real site always has two people: another one can take the place, but it is never empty again."""
        self.computer(ADMIN)
        for more in (dict(remove=self.code(ADMIN2)), dict(helper=ADMIN2)):
            self.turned_away('admin_needed', updates.start_phones, 'windows', WHY, **more)
        self.phones(add=self.THIRD, helper=ADMIN2)      # they change places in one step, and nobody stands twice
        self.assertEqual(rules.phones_of(self.out_phones()), {'owner': key(ADMIN), 'admin': key(self.THIRD), 'helper': key(ADMIN2)})
        self.turned_away('nothing_to_change', updates.start_phones, 'windows', WHY, helper=ADMIN)
        # The ownership goes to the administrator only together with another administrator.
        self.owner_is = self.THIRD
        self.turned_away('admin_needed', updates.start_phones, 'windows', WHY, owner=1)
        self.approve(self.request(updates.start_phones, 'windows', WHY, owner=1, add=ADMIN2))
        self.assertEqual(rules.phones_of(self.out_phones()), {'owner': key(self.THIRD), 'admin': key(ADMIN2)})

    def out_phones(self):
        return service._data(service._counting(service.products.WINDOWS))

    def test_two_accounts_of_one_person(self):
        """An employee has one account, so a second account of the same person has no employee record."""
        for other, code in ((None, 'person_unknown'), ('EMP-BOSS', 'person_same')):
            with self.subTest(code):
                fake.db.employees[self.THIRD] = 'EMP-SECOND'
                self.computer(ADMIN)
                self.later(minutes=1)
                self.approve(self.request(updates.start_phones, 'windows', WHY, remove=self.code(self.THIRD)))
                started = self.request(updates.start_phones, 'windows', WHY, helper=self.THIRD)
                fake.db.employees[self.THIRD] = other
                self.turned_away(code, updates.start_phones, 'windows', WHY, helper=self.THIRD)
                self.refused(code, started)     # and when it changed after the question was asked
                fake.db.employees[self.THIRD] = 'EMP-SECOND'
                self.phones(helper=self.THIRD)
        # The owner's own second account as the administrator, also when the record hangs on that one and the owner's has none.
        for owner, code in (('EMP-OWNER', 'person_same'), (None, 'person_unknown')):
            fake.db.employees[ADMIN] = 'EMP-REAL'
            self.computer(ADMIN)
            self.later(minutes=1)
            started = self.request(updates.start_phones, 'windows', WHY, add=self.THIRD)
            fake.db.employees.update({ADMIN: owner, self.THIRD: 'EMP-OWNER'})
            self.turned_away(code, updates.start_phones, 'windows', WHY, add=self.THIRD)
            self.refused(code if owner else 'no_check_in', started)
            fake.db.employees[self.THIRD] = 'EMP-SECOND'
        fake.db.employees[ADMIN] = 'EMP-OWNER'
        # On the list from before, and the same person after all: the two put in no phone of the owner, and nobody waits for them.
        self.lose()
        fake.db.employees[self.THIRD] = 'EMP-SECOND'
        self.put_in(ADMIN2)
        for other, code in ((None, 'person_unknown'), ('EMP-BOSS', 'person_same')):
            fake.db.employees[self.THIRD] = 'EMP-SECOND'
            self.computer(self.THIRD)
            started = self.request(updates.start_owner_phone, 'windows', WHY)
            fake.db.employees[self.THIRD] = other
            self.refused('person_same' if other else 'no_check_in', started, self.THIRD)    # without a record the phone decides nothing at all
            self.computer(self.THIRD)
            self.turned_away(code, updates.start_owner_phone, 'windows', WHY)
            self.assertEqual(self.seen()['owner_phone'], 'visit')
        self.assertIsNone(service._new_owner(service.products.WINDOWS))

    def test_a_phone_can_be_taken_off_whoever_has_no_record(self):
        fake.db.employees[ADMIN2] = None        # the administrator has left the company's records
        self.phones(remove=self.code(self.THIRD))
        self.assertEqual(rules.phones_of(self.out_phones()), {'owner': key(ADMIN), 'admin': key(ADMIN2)})
        self.phones(add=self.THIRD)
        self.assertEqual(rules.phones_of(self.out_phones()), {'owner': key(ADMIN), 'admin': key(self.THIRD)})

    def test_a_build_with_a_phone_that_does_not_count(self):
        self.lose()
        self.put_in(ADMIN2)
        self.put_in(self.THIRD)
        waits = json.loads(max(self.rows(service.LISTS, {'state': 'Approved', 'kind': 'Phones'}), key=lambda row: row.serial).list_text)
        self.computer(ADMIN2)
        self.turned_away('release_phones', updates.add_release, 'windows', build('1.1.0', waits))
        self.later(hours=25)
        self.computer(ADMIN2)
        self.request(updates.add_release, 'windows', build('1.1.0', waits))


class ATestSite(Site):
    """It is a copy of the real site's database, and the same phones approve on it: nothing of one may serve the other."""

    def test_the_channel(self):
        with mock.patch.object(service, '_channel', REAL_CHANNEL):
            self.assertEqual(service._channel(), 'test')
            self.test = False
            self.assertEqual(service._channel(), 'stable')

    def test_a_copy_of_the_real_database(self):
        self.config = self.begin()
        self.release('1.0.0', self.config)
        self.test = False
        self.phones(add=ADMIN2)
        waits = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        real, rows = service.published('windows'), copy.deepcopy(self.tables[service.LISTS])
        self.test, self.channel = True, 'test'      # the copy
        self.assertIsNone(service.published('windows'), 'the real list is not given out')
        seen = self.request(updates.overview, 'windows')
        self.assertEqual((seen['out'], seen['phones'], seen['releases'], seen['config']), (None, [], [], None))
        self.assertEqual(self.request(updates.news)['news'], [])
        self.refused('stale_decision', waits)
        self.computer(ADMIN)
        self.turned_away('phones_missing', updates.start_phones, 'windows', WHY, remove='x')
        self.turned_away('phones_missing', updates.start_release, 'windows', '1.0.0', WHY)
        self.later(minutes=1)
        self.computer(ADMIN)
        config = self.begin()
        self.assertEqual((config['channel'], 'prev' in config), ('test', False), 'its own beginning, under its own name')
        self.turned_away('release_channel', updates.add_release, 'windows', build('1.0.0', config))
        shown, _answer = self.release_here('1.0.0', config)
        self.assertIn('Channel test', shown['value'].split('\n'))
        self.config = config
        self.assertEqual(self.out()[0]['channel'], 'test')
        # What was signed here lies beside the real records and changes none of them.
        for name, row in rows.items():
            self.assertEqual(self.tables[service.LISTS][name], row)
        self.test, self.channel = False, 'stable'
        self.assertEqual(service.published('windows'), real)
        self.turned_away('release_channel', updates.add_release, 'windows', build('1.1.0', self.config, channel='test'))

    def release_here(self, version, phones):
        self.request(updates.add_release, 'windows', build(version, phones, channel='test'))
        self.later(minutes=1)
        return self.approve(self.request(updates.start_release, 'windows', version, WHY))


class TheMarkOfAPhone(Site):
    """In place of the sign-in name the app may sign the mark of its key, for the approval of an update and for nothing else."""

    def setUp(self):
        super().setUp()
        self.config = self.begin()
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))

    def mark(self, user=ADMIN):
        return rules.key_mark(changes.KEYS[user][1])

    def send(self, mark, page=rules.PAGE, method=changes.METHOD, call=None, **other):
        self.computer(ADMIN)
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.phone()
        shown = self.request(api.computer_change, started['change'])
        self.requests += 1
        rid = RID(self.requests)
        body = dict(page=page, key=shown['key'], value=shown['value'], reason=shown['reason'], before=shown['before'],
                    computer_request=started['change'], request_id=rid, **other)
        self.sign(body, rid, by=mark, method=method)
        return self.request(call or api.admin_setting_set, **body)

    def test_it_is_read_like_the_name(self):
        self.assertEqual(self.send(self.mark())['code'], 'done')
        found = service.published('windows')
        self.assertNotIn(ADMIN.encode(), base64.urlsafe_b64decode(json.loads(found.split(b'\n')[1])['approval']['signed'] + '=='))
        self.assertEqual(self.out()[0]['version'], '1.0.0')
        row, = self.rows(service.LISTS, {'kind': 'Update', 'state': 'Approved'})
        self.assertEqual(row.approved_by, ADMIN, 'the records still say who it was')
        self.assertIn(ADMIN, [r['user'] for r in self.records if r['doctype'] == 'Activity Log' and 'approved for' in r['subject']])

    def test_every_other_mark_is_refused(self):
        older = changes.KEYS[ADMIN]
        for what, mark in (("another person's", self.mark(ADMIN2)), ('capitals', self.mark().upper()), ('one digit short', self.mark()[:-1]),
                           ('one digit more', self.mark() + '0'), ('a word before it', 'key:' + self.mark()), ('nothing', '')):
            with self.subTest(what):
                with self.assertRaises(Exception):
                    self.send(mark or ' ')
                self.assertEqual(fake.local.response.get('code'), 'signature_mismatch')
        old = self.mark()
        self.new_phone(ADMIN)
        self.later(minutes=1)
        self.computer(ADMIN)
        self.tables[service.RELEASES].clear()
        self.request(updates.add_release, 'windows', build('1.0.0', self.begin()))
        with self.assertRaises(Exception):
            self.send(old)      # the new phone, with the mark of the person's phone before
        self.assertEqual(fake.local.response.get('code'), 'signature_mismatch')
        with mock.patch.object(changes.Computer, 'sign', lambda this, body, rid, method, by: REAL_SIGN(this, body, rid, method, signer=older, by=by)):
            with self.assertRaises(Exception):
                self.send(old)  # the phone before, which signs well but is nobody's now
        self.assertEqual(fake.local.response.get('code'), 'signature_invalid')
        self.assertIsNone(service.published('windows'))

    def test_only_for_updates(self):
        """Another settings page, and another call that is signed too."""
        change = self.start()['change']
        self.phone()
        body = self.body(change)
        self.sign(body, changes.RID(1), by=self.mark())
        self.turned_away('signature_mismatch', api.admin_setting_set, **dict(body, request_id=changes.RID(1)))
        for what, fields, sent in (('a page only beside the signed body', dict(page=changes.PAGE), dict(page=rules.PAGE)),
                                   ('a page only in the signed body', dict(page=rules.PAGE), dict(page=changes.PAGE))):
            with self.subTest(what):
                self.sign(self.body(change, **fields), changes.RID(2), by=self.mark())
                fake.local.form_dict.update(sent)
                self.turned_away('signature_mismatch', api.admin_setting_set, **dict(self.body(change, **sent), request_id=changes.RID(2)))
        other = 'erpnext_drive_integrations.custom_hr.api.admin_role_set'
        self.sign(self.body(change, page=rules.PAGE), changes.RID(3), by=self.mark(), method=other)
        with self.assertRaises(Exception):
            presence.require_signed_decision('approve')
        self.assertEqual(fake.local.response.get('code'), 'signature_mismatch')


REAL_SIGN = changes.Computer.sign


class TwoProducts(Site):
    """The thin client, switched on for the test only."""

    def setUp(self):
        super().setUp()
        self.config = self.begin()
        self.thin = dataclasses.replace(products.THIN_CLIENT, on=True)

    def switched_on(self):
        patch = mock.patch.dict(products.ALL, thinclient=self.thin)
        patch.start()
        self.addCleanup(patch.stop)

    def thin_build(self, version, phones, **more):
        return build(version, phones, **{'product': 'thinclient', 'package': {
            'name': 'latest.json', 'size': 400, 'sha256': rules.digest(b'thin' + version.encode())}, **more})

    def test_off_until_the_owner_decides(self):
        for call in (lambda: updates.first_phones('thinclient'), lambda: updates.add_release('thinclient', 'x'),
                     lambda: updates.start_release('thinclient', '1.0.0', WHY), lambda: updates.start_phones('thinclient', WHY),
                     lambda: updates.overview('thinclient')):
            self.turned_away('product_off', call)
        for unknown in (None, 'Windows', 'stand-in', ['windows']):
            self.turned_away('product_unknown', updates.overview, unknown)
            self.assertIsNone(service.published(unknown))
        self.assertIsNone(service.published('thinclient'))

    def test_nothing_of_one_serves_the_other(self):
        self.switched_on()
        self.release('1.0.0', self.config)
        windows = service.published('windows')
        self.turned_away('phones_missing', updates.start_release, 'thinclient', '1.0.0', WHY)
        self.turned_away('product_invalid', updates.first_phones, 'thinclient', 'stand-in')
        self.later(minutes=1)
        phones = self.request(updates.first_phones, 'thinclient')['trusted_phones']
        self.assertEqual((phones['product'], phones['owner']), ('thinclient', self.config['owner']))
        self.assertIsNone(service.published('thinclient'))
        # each product's build under the other's name, and with the other's phones
        self.turned_away('release_invalid', updates.add_release, 'thinclient', build('1.0.0', self.config))
        self.turned_away('release_invalid', updates.add_release, 'windows', self.thin_build('1.0.0', phones))
        self.turned_away('product_invalid', updates.add_release, 'thinclient', self.thin_build('1.0.0', phones, product='stand-in'))
        self.turned_away('product_invalid', updates.add_release, 'windows', build('1.0.0', phones, product='ThinClient'))
        self.turned_away('release_phones', updates.add_release, 'thinclient', self.thin_build('1.0.0', self.config))
        self.turned_away('release_unknown', updates.start_release, 'thinclient', '1.0.0', WHY)
        # the same version of both: two records, two codes, two approvals
        self.request(updates.add_release, 'thinclient', self.thin_build('1.0.0', phones))
        self.assertEqual(len(self.tables[service.RELEASES]), 2)
        for more in (dict(paused=1), dict(paused_below='1.0.0'), dict(too_old_after='2027-01-31')):
            self.turned_away('field_not_possible', updates.start_release, 'thinclient', '1.0.0', WHY, **more)
        shown, _answer = self.approve(self.request(updates.start_release, 'thinclient', '1.0.0', WHY))
        self.assertEqual((shown['label'], shown['value'].split('\n')[0]), ('Updates of the thin client', 'thinclient 1.0.0'))
        self.assertEqual(shown['before'], '', 'the Windows client\'s list is not what holds now')
        self.assertEqual(service.published('windows'), windows)
        self.assertEqual(json.loads(service.published('thinclient').split(b'\n')[2])['product'], 'thinclient')
        # a phone added to one does not count for the other
        self.later(minutes=1)
        self.test = False
        self.approve(self.request(updates.start_phones, 'thinclient', WHY, add=ADMIN2))
        self.assertEqual([len(self.request(updates.overview, key)['phones']) for key in products.ALL], [1, 2])
        self.assertEqual(json.loads(service.published('windows').split(b'\n')[1])['chain'], [])
        self.computer(ADMIN2)
        self.turned_away('phone_not_trusted', updates.start_release, 'windows', '1.0.0', WHY)

    def test_a_waiting_list_moved_to_the_other_product(self):
        self.switched_on()
        self.request(updates.add_release, 'windows', build('1.0.0', self.config))
        started = self.request(updates.start_release, 'windows', '1.0.0', WHY)
        self.request(updates.first_phones, 'thinclient')
        row, = self.rows(service.LISTS, {'state': 'Waiting'})
        self.tables[service.LISTS][row.name]['product'] = 'thinclient'
        with self.assertRaises(Exception):
            self.approve(started)
        self.assertEqual(fake.local.response.get('code'), 'stale_decision')
        self.assertIsNone(service.published('thinclient'))


class ThePCs(Site):
    def setUp(self):
        super().setUp()
        self.config = None
        self.tables[pcs.CLIENT][PC] = gates.Bag(dict.fromkeys(['update_told_on', 'update_days', 'update_checked_on', 'approved_on']), name=PC,
                                                node_name='PC-12', person=PERSON)
        self.keep()

    def tells(self, good, key=PC, **more):
        self.back_to(PERSON)
        text = good.strftime('%Y-%m-%dT%H:%M:%SZ') if good else ''
        return self.request(updates.pc_told, key, more.get('version', '1.0.0'), text, 'ok')

    def night(self):
        self.alerts.clear()
        with mock.patch.object(service, 'purge'), mock.patch.object(pcs, 'phones_daily', create=True), mock.patch.object(pcs, 'approvals_daily'), mock.patch.object(fake.db, 'get_value', side_effect=lambda doctype, *a, **k: (
                'Ravi' if doctype == 'User' else self.get_value(doctype, *a, **k))):
            pcs.daily()
        return [(a[1], a[2], k.get('state', 'open')) for a, k in self.alerts]

    def test_a_pc_that_no_longer_looks(self):
        good = gates.NOW[0]
        self.tells(good)
        for _day in range(6):
            self.later(days=1)
            self.tells(good)
        self.assertEqual(self.night(), [])
        self.later(days=1, minutes=1)
        self.tells(good)
        text = f'PC-12, used by Ravi, last checked for updates on {good.day} {pcs.MONTHS[good.month - 1]}. Check that ERP Desktop is running and connected on it.'
        self.assertEqual(self.night(), [('A Windows PC gets no updates.', text, 'open')])
        key = 'custom_hr:' + self.alerts[0][0][0]
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key=key, status='Open')
        self.tells(gates.NOW[0])
        self.assertEqual([state for _t, _d, state in self.night()], ['resolved'])

    def test_a_pc_that_never_had_a_good_check(self):
        self.tables[pcs.CLIENT][PC]['approved_on'] = gates.NOW[0]
        self.tells(None)
        self.later(days=6)
        self.tells(None)
        self.assertEqual(self.night(), [], 'two days of use, but not yet 7 days')
        self.later(days=1, minutes=1)
        self.assertEqual(self.night(), [('A Windows PC gets no updates.', 'PC-12 has never looked for updates.', 'open')])
        self.tables['System Alert']['A'] = gates.Bag(name='A', alert_key='custom_hr:' + self.alerts[0][0][0], status='Open')
        self.tells(gates.NOW[0])
        self.assertEqual([state for _t, _d, state in self.night()], ['resolved'])

    def test_approved_and_then_not_used(self):
        self.tables[pcs.CLIENT][PC]['approved_on'] = gates.NOW[0]
        self.tells(None)
        self.later(days=30)
        self.assertEqual(self.night(), [], 'one day of use')
        self.tells(None)
        self.assertEqual(len(self.night()), 1)

    def test_back_from_a_holiday(self):
        good = gates.NOW[0]
        self.tells(good)
        self.later(days=14)
        self.tells(good)            # its Desk opens before its updater has looked
        self.assertEqual(self.night(), [])
        self.tells(gates.NOW[0])
        self.later(days=1)
        self.assertEqual(self.night(), [])

    def test_what_a_pc_says_is_only_read(self):
        ahead = gates.NOW[0] + datetime.timedelta(days=900)
        self.tells(ahead)
        self.assertLessEqual(self.tables[pcs.CLIENT][PC].update_checked_on, gates.NOW[0])
        for bad in (None, 5, 'x' * 32, PC + 'a', 'cd' * 16):
            self.assertEqual(self.tells(gates.NOW[0], key=bad)['ok'], True)
        self.assertEqual(len(self.tables[pcs.CLIENT]), 1)
        self.back_to(PERSON)
        self.request(updates.pc_told, PC, '<b>', 'yesterday', 'x y')
        row = self.tables[pcs.CLIENT][PC]
        self.assertEqual((row.update_version, row.update_reason), (None, None))

    def test_the_setting(self):
        setting = app_settings.BY_KEY['windows_update_alert_days']
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), (7, 3, 30, False))


if __name__ == '__main__':
    unittest.main()
