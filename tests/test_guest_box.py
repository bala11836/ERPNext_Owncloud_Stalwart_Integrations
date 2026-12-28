"""P236 (owner, 28 December 2026): the key of a person's box in Guest (thinclient_sessions/guest_box.py): who gets it, that nobody else
does, what ends it, and that nothing of it is said. Frappe is the small one of test_thinclient_sessions; the registry, the keys and
the signatures are real. `guest_box_example.json` holds one full example with fixed keys, for the thin client's side too.
Written with AI assistance (Claude).
"""
import contextlib
import datetime
import hashlib
import hmac
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import test_thinclient_sessions as base  # noqa: E402

FRAPPE, api, rules = base.FRAPPE, base.api, base.rules
from erpnext_drive_integrations.private_network import client_renewal, thinclient_approval, thinclient_keys  # noqa: E402
from erpnext_drive_integrations.thinclient_sessions import guest_box, ticket_proof  # noqa: E402

EXAMPLE = json.loads((Path(__file__).parent / 'guest_box_example.json').read_text(encoding='utf-8'))
ORIGIN = 'https://erp.example.com'
ANN, BOB = 'ann@example.com', 'bob@example.com'
ROOM, ROOM2 = '1' * 32, '2' * 32
RAW = (serialization.Encoding.Raw, serialization.PublicFormat.Raw)
DAY, DESK = 86400, base.DEVICE + '-d2'


def public(private):
    return private.public_key().public_bytes(*RAW).hex()


def hkdf(secret, salt, info, length):
    """RFC 5869 with SHA-256, as the thin client does it: Python's own modules only."""
    first, out, last = hmac.new(salt, secret, hashlib.sha256).digest(), b'', b''
    for number in range(1, -(-length // 32) + 1):
        last = hmac.new(first, last + info + bytes([number]), hashlib.sha256).digest()
        out += last
    return out[:length]


def opened(answer, private, session, device, room):
    """The thin client's side, written from the contract alone; None when the tag is wrong."""
    sealed, box = answer['sealed'], answer['box']
    shared = private.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(sealed['key'])))
    both = hkdf(shared, private.public_key().public_bytes(*RAW) + bytes.fromhex(sealed['key']), f'tc-guest-box-v2\n{session}\n{box}'.encode(), 64)
    data = bytes.fromhex(sealed['data'])
    said = '\n'.join(('tc-guest-answer-v2', session, device, room, box, '1' if answer['new'] else '0', str(answer['space_mb']))).encode()
    if not hmac.compare_digest(hmac.new(both[32:], data + said, hashlib.sha256).hexdigest(), sealed['tag']):
        return None
    return bytes(a ^ b for a, b in zip(data, both[:32], strict=True))


class Flags(dict):
    __setattr__ = dict.__setitem__


class Case(base.CallsBase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.file = str(Path(folder.name) / 'sessions.sqlite3')
        FRAPPE.enabled = {ANN: 1, BOB: 1, 'boss@example.com': 1}
        FRAPPE.roles[BOB] = list(base.PEOPLE)
        self.left, self.gone, self.logged, self.errors, counts = set(), set(), [], [], {}
        self.signin, self.proof, self.number = 'fresh', 'Approval', 0

        @contextlib.contextmanager
        def registry():
            db = sqlite3.connect(self.file, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        def guest_signin():
            """A new sign-in each time, with the person's own passkey, unless a test says what it is."""
            self.number += 1
            return (f'passkey of {FRAPPE.session.user}', f'signin {self.number}', self.now - 30) if self.signin == 'fresh' else self.signin

        portal = types.ModuleType('erpnext_drive_integrations.portal')
        portal.sso = types.SimpleNamespace(registry=registry, enabled=lambda: self.enabled_here, computer_session=lambda: 'key-1', guest_signin=guest_signin,
                                           computer_session_current=lambda *a: True)
        real_doc, real_exists, real_all = FRAPPE.get_doc, FRAPPE.db.exists, FRAPPE.get_all
        self.waiting, self.deleted, self.still, self.enabled_here = [], {}, set(), True
        clock = lambda: datetime.datetime.fromtimestamp(self.now, datetime.timezone.utc).replace(tzinfo=None)
        rows = {'Employee': lambda asked: [1] * (asked['user_id'] in self.still),
                'Deleted Document': lambda asked: [clock() - datetime.timedelta(seconds=self.now - at) for name, at in self.deleted.items()
                                                   if name == asked['deleted_name']]}

        def exists(doctype, name):
            return name not in self.gone if doctype == 'User' else real_exists(doctype, name)

        def get_doc(data):
            if data.get('doctype') == 'Activity Log':
                return types.SimpleNamespace(insert=lambda ignore_permissions: self.logged.append(data))
            return real_doc(data)
        cache = types.SimpleNamespace(make_key=lambda name: name, expire=lambda *a: None,
                                      incr=lambda name: counts.__setitem__(name, counts.get(name, 0) + 1) or counts[name])
        FRAPPE.local.site = 'erp.example.com'
        self.keys = {}
        records = types.SimpleNamespace(db=types.SimpleNamespace(exists=lambda doctype, name: name in self.keys),
                                        get_doc=lambda doctype, name: self.keys[name])
        for patch in (mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': portal}),
                      mock.patch.object(FRAPPE, 'get_doc', get_doc), mock.patch.object(FRAPPE, 'cache', cache, create=True),
                      mock.patch.object(FRAPPE, 'log_error', lambda *a, **k: self.errors.append((a, k))),
                      mock.patch.object(FRAPPE.db, 'exists', exists), mock.patch.object(FRAPPE.db, 'after_commit', types.SimpleNamespace(add=self.waiting.append), create=True),
                      mock.patch.object(FRAPPE, 'get_all', lambda doctype, **k: rows[doctype](k['filters']) if doctype in rows else real_all(doctype, **k)),
                      mock.patch.object(FRAPPE, 'flags', Flags(), create=True), mock.patch.object(FRAPPE.utils, 'now_datetime', clock, create=True),
                      mock.patch.object(FRAPPE, 'conf', {}, create=True),
                      mock.patch.object(guest_box, 'frappe', FRAPPE), mock.patch.object(ticket_proof, 'mode', lambda: 'off'),
                      mock.patch.object(ticket_proof, 'check', lambda *a: self.proof),
                      mock.patch.object(client_renewal, 'site_origin', lambda: ORIGIN),
                      mock.patch.object(thinclient_keys, 'frappe', records),
                      mock.patch.object(thinclient_keys, '_now', lambda: datetime.datetime(2026, 12, 14)),
                      mock.patch.object(guest_box, '_left', lambda user: user in self.left)):
            patch.start()
            self.addCleanup(patch.stop)
        self.mine = self.machine(base.DEVICE)

    def saved(self, good=True):
        """The ERP's database keeps the change, or refuses it and forgets what waited for it."""
        waiting, self.waiting[:] = list(self.waiting), []
        for run in waiting if good else ():
            run()

    def machine(self, device, which=None, kept='vault'):
        private = Ed25519PrivateKey.generate()
        self.keys[public(private)] = types.SimpleNamespace(valid_until=datetime.datetime(2027, 1, 1), node_name=device, public_key=public(private),
                                                           proof='Approval', machine=which or f'node:{device}', kept=kept)
        return private

    def guest(self, user=ANN, session='a' * 32, device=base.DEVICE, signer=None):
        FRAPPE.session.user = user
        got = api.ticket(profile='personal', session_id=session, device=device, tz='UTC', key=public(signer or self.mine))
        self.assertTrue(got['ok'], got)
        FRAPPE.session.user = 'Guest'
        return got['ticket']

    def call(self, fn, **values):
        FRAPPE.local.response.clear()
        got = fn(**values)
        self.assertEqual('http_status_code' in FRAPPE.local.response, not got['ok'] and got['code'] != 'clock')
        return got

    def signed(self, text, signer, pc):
        out = dict(key=public(signer), signature=signer.sign(text.encode()).hex())
        return out if pc is None else {**out, 'pc_key': public(pc), 'pc_signature': pc.sign(text.encode()).hex()}

    def open(self, ticket, session='a' * 32, device=base.DEVICE, room=ROOM, medium='stick', free='1', kept='vault', signer=None, pc=None, change=()):
        self.seal = X25519PrivateKey.generate()
        self.asked, seal = (session, device, room), public(self.seal)
        text = '\n'.join(('tc-guest-open-v2', ORIGIN, device, session, room, medium, free, kept, seal, hashlib.sha256(ticket.encode()).hexdigest()))
        self.sent = {**dict(ticket=ticket, device=device, room=room, medium=medium, free=free, kept=kept, seal=seal),
                     **self.signed(text, signer or self.mine, pc), **dict(change)}
        return self.call(guest_box.open_box, **self.sent)

    def key_of(self, got):
        self.assertTrue(got.get('keep'), got)
        key = opened(got, self.seal, *self.asked)
        self.assertEqual(len(key), 32)
        return key

    def nothing(self, got, reason):
        self.assertEqual(got, {'ok': True, 'keep': False, 'reason': reason})

    def fresh(self, ticket, session='a' * 32, room=ROOM, signer=None):
        text = '\n'.join(('tc-guest-fresh-v2', ORIGIN, base.DEVICE, session, room, hashlib.sha256(ticket.encode()).hexdigest()))
        return self.call(guest_box.start_fresh, ticket=ticket, device=base.DEVICE, room=room, **self.signed(text, signer or self.mine, None))

    def told(self, boxes, room=ROOM, at=None, device=base.DEVICE, signer=None):
        at = str(self.now if at is None else at)
        said = boxes if isinstance(boxes, str) else json.dumps([{'box': box, 'mb': mb, 'used': used} for box, mb, used in boxes])
        text = '\n'.join(('tc-guest-boxes-v2', ORIGIN, device, room, at, hashlib.sha256(said.encode()).hexdigest()))
        return self.call(guest_box.boxes, device=device, room=room, at=at, boxes=said, **self.signed(text, signer or self.mine, None))


class TheKey(Case):
    def test_the_same_box_again_the_next_day(self):
        first = self.open(self.guest())
        self.assertEqual((first['ok'], first['new'], first['space_mb']), (True, True, 500))
        key = self.key_of(first)
        self.now += DAY
        again = self.open(self.guest(session='b' * 32), 'b' * 32, medium='disk')
        self.assertEqual((again['box'], again['new'], again['space_mb']), (first['box'], False, 5000))
        self.assertEqual(self.key_of(again), key)

    def test_another_person_machine_or_room_has_another(self):
        keys = {self.key_of(self.open(self.guest())), self.key_of(self.open(self.guest(BOB, 'b' * 32), 'b' * 32))}
        self.now += DAY
        keys.add(self.key_of(self.open(self.guest(session='c' * 32), 'c' * 32, room=ROOM2)))
        other = self.machine('thinclient-other')
        keys.add(self.key_of(self.open(self.guest(session='d' * 32, device='thinclient-other', signer=other), 'd' * 32, 'thinclient-other', signer=other)))
        self.assertEqual(len(keys), 4)

    def test_the_machine_counts_not_its_name(self):
        box = self.open(self.guest())['box']
        self.now += DAY
        renamed = self.machine('thinclient-new', which=f'node:{base.DEVICE}')
        self.assertEqual(self.open(self.guest(session='b' * 32, device='thinclient-new', signer=renamed), 'b' * 32, 'thinclient-new', signer=renamed)['box'], box)
        self.now += DAY
        double = self.machine(base.DEVICE, which='node:somebody-else')          # approved under the same name
        got = self.open(self.guest(session='c' * 32, signer=double), 'c' * 32, signer=double)
        self.assertTrue(got['new'])
        self.assertNotEqual(got['box'], box)

    def test_the_very_same_request_gets_the_same_and_another_nothing(self):
        ticket = self.guest()
        first = self.open(ticket)
        key = self.key_of(first)
        again = self.call(guest_box.open_box, **self.sent)
        self.assertEqual(self.key_of(again), key)
        self.assertNotEqual(again['sealed']['key'], first['sealed']['key'], 'sealed anew')
        self.assertEqual(self.open(ticket), {'ok': False, 'code': 'already_given'})

    def test_one_sign_in_gives_one_key(self):
        """Somebody at the PC just after another person, while the sign-in service still has the login."""
        self.signin = ('p1', 'one sign-in', self.now - 30)
        self.key_of(self.open(self.guest()))
        self.assertEqual(self.open(self.guest(session='b' * 32), 'b' * 32)['code'], 'already_given')

    def test_only_the_thin_client_of_the_ticket(self):
        """The finding on tickets: a name anybody may write into a ticket gives nothing."""
        ticket, stranger = self.guest(), Ed25519PrivateKey.generate()
        self.assertEqual(self.open(ticket, signer=stranger)['code'], 'not_proven')
        other = self.machine('thinclient-other')
        self.assertEqual(self.open(ticket, signer=other)['code'], 'not_proven')
        self.assertEqual(self.open(ticket, device='thinclient-other', signer=other)['code'], 'bad_ticket')
        self.assertEqual(self.open(ticket, signer=self.machine(base.DEVICE))['code'], 'not_proven')   # approved, but not the one that proved itself
        self.keys[public(self.mine)].valid_until = datetime.datetime(2026, 12, 1)
        self.assertEqual(self.open(ticket)['code'], 'not_proven')
        self.assertEqual(self.logged, [])

    def test_a_ticket_without_the_thin_clients_proof(self):
        self.proof = 'none'
        self.nothing(self.open(self.guest()), 'not_passkey')

    def test_every_field_is_signed(self):
        ticket = self.guest()
        for change in ({'room': ROOM2}, {'medium': 'disk'}, {'free': '0'}, {'kept': 'tpm'}, {'seal': public(X25519PrivateKey.generate())}):
            self.assertEqual(self.open(ticket, change=change)['code'], 'not_proven', change)

    def test_fields_that_cannot_be_read(self):
        ticket = self.guest()
        for change in ({'room': 'x'}, {'room': ROOM + '\n'}, {'medium': 'tape'}, {'free': '2'}, {'seal': None}, {'device': 'a b'}, {'ticket': None}, {'kept': None}):
            self.assertEqual(self.open(ticket, change=change)['code'], 'bad_request', change)
        self.assertEqual(self.open('v1.x.y')['code'], 'bad_ticket')

    def test_a_work_ticket_and_a_late_one(self):
        FRAPPE.session.user = ANN
        work = api.ticket(profile='work', session_id='b' * 32, device=base.DEVICE, tz='UTC')['ticket']
        self.assertEqual(self.open(work, 'b' * 32)['code'], 'bad_ticket')
        ticket = self.guest()
        self.now += 121
        self.assertEqual(self.open(ticket)['code'], 'too_late')

    def test_only_after_the_persons_own_passkey(self):
        for number, signin in enumerate((None, ('p1', 'i1', self.now - 601))):
            self.signin, session = signin, str(number) * 32
            self.nothing(self.open(self.guest(session=session), session), 'not_passkey')

    def test_a_passkey_the_box_does_not_know(self):
        """An account that was recovered: a new passkey of the same person gets no key and deletes nothing."""
        ticket = self.guest()
        box, key = self.open(ticket)['box'], self.key_of(self.open(self.guest(BOB, 'b' * 32), 'b' * 32))
        self.now += DAY
        self.signin = ('another passkey', 'signin x', self.now - 30)
        ticket = self.guest(session='c' * 32)
        self.nothing(self.open(ticket, 'c' * 32), 'new_passkey')
        self.assertEqual(self.fresh(ticket, 'c' * 32)['code'], 'not_open')      # it was given no box, so it deletes none
        self.assertEqual(self.told([(box, 1, self.now)])['delete'], [])
        self.signin = 'fresh'
        self.assertEqual(self.open(self.guest(session='d' * 32), 'd' * 32)['box'], box)
        self.assertTrue(key)

    def test_a_session_that_is_over_or_a_person_who_may_not(self):
        ticket = self.guest()
        FRAPPE.enabled[ANN] = 0
        self.assertEqual(self.open(ticket)['code'], 'not_open')
        FRAPPE.enabled[ANN] = 1
        self.left.add(ANN)
        self.assertEqual(self.open(ticket)['code'], 'not_open')
        self.left.clear()
        roles = FRAPPE.roles[ANN]
        FRAPPE.roles[ANN] = ['Employee']
        self.assertEqual(self.open(ticket)['code'], 'not_open')
        FRAPPE.roles[ANN] = roles
        FRAPPE.store.rows['a' * 32]['status'] = 'ended'
        self.assertEqual(self.open(ticket)['code'], 'not_open')

    def test_switched_off_at_the_site(self):
        FRAPPE.single['devices'] = [{'device': base.DEVICE, 'site': 'Head office', 'company': ''}]
        self.assertIs(api.offer(base.DEVICE)['keep'], True)
        FRAPPE.single['sites'] = [{'site': 'Head office', 'personal': 1, 'keep': 0}]
        self.assertIs(api.offer(base.DEVICE)['keep'], False)
        self.nothing(self.open(self.guest()), 'off')

    def test_how_the_thin_client_keeps_its_key(self):
        """What the approval recorded decides; the word in the request can only make it worse."""
        ticket = self.guest()
        self.nothing(self.open(ticket, kept='clear'), 'key_in_clear')
        for recorded in ('clear', 'memory', '', None):
            self.keys[public(self.mine)].kept = recorded
            self.nothing(self.open(ticket, kept='tpm'), 'key_in_clear')

    def test_the_switch_for_a_tpm(self):
        FRAPPE.single['guest_only_tpm'] = 1
        ticket = self.guest()
        self.nothing(self.open(ticket), 'no_tpm')
        self.keys[public(self.mine)].kept = 'tpm'
        self.key_of(self.open(ticket, kept='tpm'))

    def test_no_room_makes_nothing_and_an_old_box_still_opens(self):
        ticket = self.guest()
        self.nothing(self.open(ticket, free='0'), 'no_room')
        key = self.key_of(self.open(ticket))
        self.now += DAY
        self.assertEqual(self.key_of(self.open(self.guest(session='b' * 32), 'b' * 32, free='0')), key)

    def test_a_desk_only_with_its_pc(self):
        self.assertEqual(thinclient_approval.pc_of(DESK), (base.DEVICE, 2))
        box = self.open(self.guest())['box']
        desk = self.machine(DESK)
        self.nothing(self.open(self.guest(session='b' * 32, device=DESK, signer=desk), 'b' * 32, DESK, signer=desk, pc=self.mine), 'in_use')
        self.now += DAY
        ticket = self.guest(session='c' * 32, device=DESK, signer=desk)
        self.assertEqual(self.open(ticket, 'c' * 32, DESK, signer=desk)['code'], 'not_proven')
        self.assertEqual(self.open(ticket, 'c' * 32, DESK, signer=desk, pc=desk)['code'], 'not_proven')
        self.assertEqual(self.open(ticket, 'c' * 32, DESK, signer=desk, pc=self.mine)['box'], box)
        self.keys[public(self.mine)].kept = 'clear'
        self.nothing(self.open(ticket, 'c' * 32, DESK, signer=desk, pc=self.mine), 'key_in_clear')
        self.assertEqual(self.told([], device=DESK, signer=desk)['code'], 'bad_request')

    def test_a_server_that_cannot_tell(self):
        ticket = self.guest()
        with mock.patch.object(guest_box, '_lock_up', side_effect=RuntimeError('SECRET')):
            self.assertEqual(self.open(ticket), {'ok': False, 'code': 'not_available'})
        self.assertNotIn('SECRET', repr(self.errors))
        self.key_of(self.open(ticket))          # nothing was given, so it can be asked again

    def test_the_erps_database_is_written_without_the_registrys_lock(self):
        """Every sign-in waits for that lock; and what is not on record is not given."""
        def write(*a):
            with contextlib.closing(sqlite3.connect(self.file, timeout=0)) as db:
                db.execute('BEGIN IMMEDIATE')
            seen.append(a[0])
            if len(seen) == 1:
                raise OSError
        ticket, seen = self.guest(), []
        with mock.patch.object(guest_box, '_log', write):
            self.assertEqual(self.open(ticket), {'ok': False, 'code': 'not_available'})
            again = self.call(guest_box.open_box, **self.sent)
            self.key_of(again)
            self.assertEqual(self.fresh(ticket), {'ok': True})
            other = self.open(self.guest(session='b' * 32), 'b' * 32)['box']
            FRAPPE.session.user = 'boss@example.com'
            guest_box.empty(other)
        self.assertEqual([word.split(' ')[0] for word in seen], ['key', 'key', 'started', 'key', 'emptied'])

    def test_too_many(self):
        ticket = self.guest()
        with mock.patch.object(guest_box, 'ASKS_PER_HOUR', 1):
            self.key_of(self.open(ticket))
            self.assertEqual(self.open(ticket)['code'], 'too_many')


class WhatIsKept(Case):
    def test_the_key_is_nowhere_in_the_open(self):
        got = self.open(self.guest())
        key = self.key_of(got)
        raw = b''.join(path.read_bytes() for path in Path(self.file).parent.iterdir())
        self.assertNotIn(key, raw)
        self.assertNotIn(key.hex().encode(), raw)
        self.assertNotIn(key.hex(), json.dumps(got))
        self.assertNotIn(key.hex(), repr((self.logged, self.errors, FRAPPE.store.rows)))
        self.assertEqual([(row['user'], row['subject']) for row in self.logged], [(ANN, f'Guest box: key given: {base.DEVICE}')])

    def test_a_row_moved_to_another_person_does_not_open(self):
        self.open(self.guest())
        with contextlib.closing(sqlite3.connect(self.file)) as db, db:
            db.execute('UPDATE guest_boxes SET user=?, passkeys=?', (BOB, json.dumps([f'passkey of {BOB}'])))
        self.assertEqual(self.open(self.guest(BOB, 'b' * 32), 'b' * 32)['code'], 'not_available')

    def test_the_administrator_sees_no_key(self):
        box = self.open(self.guest())['box']
        self.told([(box, 120, self.now)])
        FRAPPE.session.user = ANN
        for call in (guest_box.kept, lambda: guest_box.empty(box)):
            with self.assertRaises(base.PermissionError_):
                call()
        FRAPPE.session.user = 'boss@example.com'
        self.assertEqual(guest_box.kept(), {'boxes': [{'box': box, 'user': ANN, 'pc': base.DEVICE, 'mb': 120, 'used': self.now, 'full_name': 'Ann Example'}]})
        self.assertEqual(guest_box.empty(box), {'ok': True})
        self.assertEqual(guest_box.kept(), {'boxes': []})
        self.assertEqual(self.told([(box, 1, 0)])['delete'], [box])


class WhatEndsIt(Case):
    def setUp(self):
        super().setUp()
        self.ticket_ = self.guest()
        self.box = self.open(self.ticket_)['box']

    def said(self):
        got = self.told([(self.box, 10, self.now)])
        return 'delete' if self.box in got['delete'] else 'unknown' if self.box in got['unknown'] else 'keep'

    def test_start_fresh(self):
        self.assertEqual(self.fresh(self.ticket_, signer=Ed25519PrivateKey.generate())['code'], 'not_proven')
        self.assertEqual(self.said(), 'keep')
        self.assertEqual(self.fresh(self.ticket_), {'ok': True})
        self.assertEqual(self.fresh(self.ticket_), {'ok': True})          # its answer was lost
        self.assertEqual(self.said(), 'delete')
        self.assertEqual(self.open(self.ticket_)['code'], 'already_given')
        self.now += DAY
        new = self.open(self.guest(session='b' * 32), 'b' * 32)
        self.assertTrue(new['new'])
        self.assertNotEqual(new['box'], self.box)

    def test_start_fresh_never_says_yes_while_the_key_is_there(self):
        self.assertEqual(self.fresh(self.ticket_, room='e' * 32)['code'], 'not_open')
        self.assertEqual(self.said(), 'keep')
        self.assertEqual(self.fresh(self.ticket_), {'ok': True})
        self.assertEqual(self.said(), 'delete')

    def test_a_late_repeat_never_reaches_the_next_box(self):
        self.fresh(self.ticket_)
        new = self.open(self.guest(session='b' * 32), 'b' * 32)['box']
        FRAPPE.store.rows['a' * 32]['status'] = 'open'                    # even while the first session still counts as open
        self.assertEqual(self.fresh(self.ticket_), {'ok': True})
        self.assertEqual(self.told([(new, 1, self.now)])['delete'], [])
        FRAPPE.store.rows['a' * 32]['status'] = 'ended'
        self.assertEqual(self.fresh(self.ticket_)['code'], 'not_open')

    def test_switched_off_is_not_gone(self):
        FRAPPE.enabled[ANN] = 0
        guest_box.employee_saved({'user_id': ANN, 'status': 'Suspended'})
        guest_box.purge()
        self.assertEqual(self.said(), 'keep')

    def test_missing_from_a_list_is_not_gone(self):
        self.told([])
        self.told([('f' * 32, 1, 1)])
        guest_box.purge()
        self.assertEqual(self.said(), 'keep')

    def test_left_by_the_staff_record(self):
        guest_box.employee_saved({'user_id': ANN, 'status': 'Left'})     # another record of theirs goes on
        self.saved()
        self.assertEqual(self.said(), 'keep')
        self.left.add(ANN)
        for good, then in ((False, 'keep'), (True, 'delete')):            # a later step refuses the first save
            guest_box.employee_saved({'user_id': ANN, 'status': 'Left'})
            self.assertEqual(self.said(), 'keep')
            self.saved(good)
            self.assertEqual(self.said(), then)

    def test_the_daily_job_finds_whoever_was_missed(self):
        self.left.add(ANN)
        self.assertEqual(guest_box.purge(), 1)
        self.assertEqual(self.said(), 'delete')

    def test_a_leaving_date_alone_gives_no_key_and_deletes_nothing(self):
        self.left.add(ANN)
        self.still.add(ANN)                                              # the record's state does not say so
        self.assertEqual(self.open(self.guest(session='b' * 32), 'b' * 32)['code'], 'not_open')
        guest_box.employee_saved({'user_id': ANN, 'status': 'Left'})
        self.saved()
        self.assertEqual(guest_box.purge(), 0)
        self.assertEqual(self.said(), 'keep')

    def test_a_deleted_account(self):
        for good, then in ((False, 'keep'), (True, 'delete')):            # refused the first time
            guest_box.user_deleted(types.SimpleNamespace(name=ANN))
            self.assertEqual(self.said(), 'keep')
            self.gone.update([ANN] * good)
            self.saved(good)
            self.assertEqual(self.said(), then)

    def test_a_deleted_account_that_was_missed(self):
        self.gone.add(ANN)
        self.assertEqual(guest_box.purge(), 0, 'only missing: it may have been renamed')
        self.assertEqual(self.said(), 'keep')
        self.deleted[ANN] = self.now - DAY
        self.assertEqual(guest_box.purge(), 0, 'an account of that name before this one')
        self.now += 60
        self.deleted[ANN] = self.now
        guest_box.purge()
        self.assertEqual(self.said(), 'delete')

    def renamed(self, *hooks):
        guest_box.user_renames(None, 'before_rename', ANN, BOB, False)
        for hook in hooks or ('renamed',):
            if hook == 'renamed':
                guest_box.user_renamed(None, 'after_rename', ANN, BOB, False)
            else:
                guest_box.user_deleted(types.SimpleNamespace(name=ANN))
                self.deleted[ANN] = self.now
        self.gone.add(ANN)
        self.saved()

    def test_a_renamed_account_keeps_its_box(self):
        self.signin = ('p', 'i1', self.now)
        ticket = self.guest(session='b' * 32)                            # a second box, with a passkey that has a name of its own
        first = self.open(ticket, 'b' * 32, room=ROOM2)
        key = self.key_of(first)
        self.renamed()
        self.assertEqual(guest_box.purge(), 0)
        self.signin = ('p', 'i2', self.now)
        got = self.open(self.guest(BOB, 'c' * 32), 'c' * 32, room=ROOM2)
        self.assertEqual((got['box'], got['new'], self.key_of(got)), (first['box'], False, key))

    def made_into_one(self, *hooks):
        theirs = self.open(self.guest(BOB, 'b' * 32), 'b' * 32)
        other = self.open(self.guest(session='d' * 32), 'd' * 32, room=ROOM2)['box']
        self.renamed(*hooks)
        with contextlib.closing(sqlite3.connect(self.file)) as db:
            self.assertEqual(db.execute('SELECT user FROM guest_boxes WHERE box=?', (other,)).fetchone()[0], BOB)
        self.assertEqual(self.said(), 'keep')
        self.assertEqual(guest_box.purge(), 1, 'only the one that could not move')
        self.assertEqual(self.said(), 'delete')
        self.assertEqual(self.open(self.guest(BOB, 'c' * 32), 'c' * 32)['box'], theirs['box'])
        self.assertEqual((self.errors, FRAPPE.flags['guest_box_renames']), ([], set()))

    def test_two_accounts_made_into_one(self):
        self.made_into_one('renamed', 'deleted')

    def test_the_same_when_frappe_deletes_first(self):
        self.made_into_one('deleted', 'renamed')

    def test_started_fresh_although_it_could_not_be_written_down(self):
        with mock.patch.object(guest_box, '_log', side_effect=OSError):
            self.assertEqual(self.fresh(self.ticket_), {'ok': True})
        self.assertEqual((self.said(), len(self.errors)), ('delete', 1))

    def test_a_site_without_the_registry(self):
        self.enabled_here = False
        with mock.patch.object(guest_box, '_keys', side_effect=OSError):
            self.assertEqual(guest_box.purge(), 0)
            guest_box.user_deleted(types.SimpleNamespace(name=ANN))
            guest_box.employee_saved({'user_id': ANN, 'status': 'Left'})
        self.assertEqual((self.waiting, self.errors), ([], []))

    def test_days_without_use(self):
        self.now += 80 * DAY
        self.assertEqual(self.said(), 'keep')                            # used now, says the thin client
        self.now += 89 * DAY
        self.assertEqual(guest_box.purge(), 0)
        self.now += 2 * DAY
        self.assertEqual(guest_box.purge(), 1)
        self.assertEqual(self.said(), 'delete')
        self.now += (guest_box.GONE_DAYS + 1) * DAY                       # the record of it is over
        guest_box.purge()
        self.assertEqual(self.said(), 'unknown')

    def test_a_clock_ahead_does_not_keep_it_longer(self):
        self.told([(self.box, 1, self.now + 900 * DAY)])
        self.now += 91 * DAY
        self.assertEqual(guest_box.purge(), 1)

    def test_what_the_server_does_not_know_is_not_deleted(self):
        """A server put back from an older backup, or an empty registry."""
        with contextlib.closing(sqlite3.connect(self.file)) as db, db:
            db.execute('DELETE FROM guest_boxes')
        got = self.told([(self.box, 1, self.now)])
        self.assertEqual((got['delete'], got['unknown'], got['days'], got['now']), ([], [self.box], 90, self.now))


class TheList(Case):
    def test_refused(self):
        for text in ('x', '{}', '[1]', '[{"box": "x", "mb": 1, "used": 1}]', '[{"box": "%s", "mb": true, "used": 1}]' % ROOM,
                     '[{"box": "%s", "mb": 1, "used": 1, "name": "photo.jpg"}]' % ROOM, json.dumps([{'box': ROOM, 'mb': 1, 'used': 1}] * 201)):
            self.assertEqual(self.told(text)['code'], 'bad_request', text[:60])

    def test_a_clock_that_is_wrong(self):
        self.assertEqual(self.told([], at=self.now - 601), {'ok': False, 'code': 'clock', 'now': self.now})
        self.assertEqual(self.told([], at=self.now - 601, signer=Ed25519PrivateKey.generate())['code'], 'not_proven')
        self.assertTrue(self.told([], at=self.now - 599)['ok'])

    def test_another_machine_or_room_does_not_touch_it(self):
        box = self.open(self.guest())['box']
        self.assertEqual(self.told([(box, 1, 1)], signer=self.machine(base.DEVICE, which='node:somebody-else'))['unknown'], [box])
        self.assertEqual(self.told([(box, 1, 1)], room=ROOM2)['unknown'], [box])


class WhatTheApprovalRecords(unittest.TestCase):
    KEY = 'ab' * 32

    def announced(self, name=base.DEVICE, **more):
        return thinclient_approval.announced('a' * 24, 'cd' * 16, name, **more)

    def test_the_word_of_the_waiting_message(self):
        self.assertEqual([self.announced(renew_key=self.KEY, kept=word)['kept'] for word in ('vault', 'clear', 'memory', 'tpm', None, ['vault'])],
                         ['vault', 'clear', 'memory', 'clear', 'clear', 'clear'])
        self.assertNotIn('kept', self.announced(kept='vault'))

    def test_two_words_for_one_request(self):
        entry = self.announced(renew_key=self.KEY, kept='clear')
        thinclient_approval.one_renew_key(entry, self.announced(renew_key=self.KEY, kept='vault'))
        self.assertEqual((entry['kept'], entry['renew_key']), ('clear', self.KEY))
        entry = self.announced(renew_key=self.KEY, kept='vault')
        thinclient_approval.one_renew_key(entry, self.announced(renew_key=self.KEY, kept='vault'))
        self.assertEqual(entry['kept'], 'vault')

    def test_it_goes_with_the_key(self):
        kept = []
        with mock.patch.object(thinclient_keys, 'remember', lambda *a, **k: kept.append(k)), \
                mock.patch.object(thinclient_keys, 'frappe', types.SimpleNamespace(cache=types.SimpleNamespace(get_value=lambda key: None))):
            for entry in ({'machine_key': 'cd' * 16, 'renew_key': self.KEY, 'kept': 'vault'}, {'machine_key': 'cd' * 16, 'renew_key': self.KEY}):
                thinclient_keys.after_approval(entry, {'name': base.DEVICE, 'until': '2027-01-01T00:00:00'})
        self.assertEqual(kept, [{'machine': 'node:' + 'cd' * 16, 'kept': 'vault'}, {'machine': 'node:' + 'cd' * 16, 'kept': 'clear'}])


class TheExample(unittest.TestCase):
    """What both sides must come to with the same fixed values."""

    def answer(self, **change):
        e = EXAMPLE
        return {'box': e['box'], 'new': e['new'], 'space_mb': e['space_mb'], 'sealed': e['sealed'], **change}

    def test_the_servers_side(self):
        e = EXAMPLE
        self.assertEqual(guest_box.seal_answer(bytes.fromhex(e['box_key']), e['seal_public'], e['session_id'], e['device'], e['room'], e['box'],
                                               e['new'], e['space_mb'], bytes.fromhex(e['server_private'])), e['sealed'])

    def test_the_thin_clients_side(self):
        e = EXAMPLE
        private = X25519PrivateKey.from_private_bytes(bytes.fromhex(e['seal_private']))
        where = e['session_id'], e['device'], e['room']
        self.assertEqual(public(private), e['seal_public'])
        self.assertEqual(opened(self.answer(), private, *where).hex(), e['box_key'])
        for change in ({'new': False}, {'space_mb': 501}, {'box': 'c' * 32}, {'sealed': {**e['sealed'], 'data': '0' * 64}}):
            self.assertIsNone(opened(self.answer(**change), private, *where), change)
        self.assertIsNone(opened(self.answer(), private, e['session_id'], 'thinclient-other', e['room']))

    def test_the_signature(self):
        e = EXAMPLE
        signer = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(e['thin_client_private']))
        self.assertEqual(public(signer), e['thin_client_public'])
        self.assertEqual(e['open_text'].split('\n')[-1], hashlib.sha256(e['ticket'].encode()).hexdigest())
        self.assertEqual(signer.sign(e['open_text'].encode()).hex(), e['open_signature'])

    def test_a_seal_without_a_secret(self):
        with self.assertRaises(guest_box.No):
            guest_box.seal_answer(b'k' * 32, '0' * 64, 'a' * 32, base.DEVICE, ROOM, 'b' * 32, True, 500)

    def test_x25519_by_rfc_7748(self):
        """Section 6.1."""
        alice = X25519PrivateKey.from_private_bytes(bytes.fromhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'))
        bob = X25519PublicKey.from_public_bytes(bytes.fromhex('de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f'))
        self.assertEqual(public(alice), '8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a')
        self.assertEqual(alice.exchange(bob).hex(), '4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742')

    def test_hkdf_by_rfc_5869(self):
        """Test case 1; the server uses the library's, the thin client this one."""
        self.assertEqual(hkdf(b'\x0b' * 22, bytes(range(13)), bytes(range(0xf0, 0xfa)), 42).hex(),
                         '3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865')


if __name__ == '__main__':
    unittest.main()
