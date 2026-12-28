"""The lists of the Windows client's updates and the phone's approval (P198), without Frappe. The file
integrations/desktop-client/update/internal/wcu/testdata/approvals.json is written here (`python tests/test_desktop_updates.py
--write`, with keys that are thrown away) and read by Go's tests too, so that both sides stay alike."""
import base64
import datetime
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.desktop_updates import products, rules  # noqa: E402

VECTORS = ROOT / 'integrations/desktop-client/update/internal/wcu/testdata/approvals.json'
NOW = datetime.datetime(2027, 1, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)
SERIAL = int(NOW.timestamp())
BUILD = {'v': 1, 'product': 'stand-in', 'channel': 'stable', 'version': '1.2.0', 'engine': '45.8.2/156.0.8078.159',
         'phones': '0' * 64, 'package': {'name': 'wc-1.2.0.zip', 'size': 1000, 'sha256': 'ab' * 32}}


class Phone:
    """As the phone app signs: SignedDecision.kt and its request."""

    def __init__(self, word=None):
        """`word`: always the same key and the same signatures, for the example file."""
        self.fixed = word is not None
        self.key = ec.derive_private_key(int(rules.digest(f'example {word}'.encode()), 16) >> 1, ec.SECP256R1()) if self.fixed \
            else ec.generate_private_key(ec.SECP256R1())
        self.spki = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()

    def send(self, key, value, at=NOW, pair=False, document=None, **more):
        body = json.dumps(dict({'before': '', 'computer_request': 'A' * 22, 'key': key, 'page': rules.PAGE,
                                'reason': 'Größer, better', 'request_id': 'r-1', 'value': value}, **more),
                          sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
        said = dict({'user': 'admin@example.com', 'method': rules.CALL, 'request_id': 'r-1',
                     'body_sha256': rules.digest(body), 'signed_at': at.astimezone(datetime.timezone(
                         datetime.timedelta(hours=5, minutes=30))).isoformat(), 'clock_offset_s': 2}, **(document or {}))
        raw = json.dumps(said, separators=(',', ':')).encode()
        made = self.sign(b'unformat-decision-v1\n' + raw)
        if pair:
            made = b''.join(n.to_bytes(32, 'big') for n in utils.decode_dss_signature(made))
        return _b64(raw), _b64(made), body

    def sign(self, message):
        return self.key.sign(message, ec.ECDSA(hashes.SHA256(), deterministic_signing=self.fixed))


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def write():
    first, second = Phone(), Phone()
    config = rules.phones_list('stand-in', SERIAL - 7200, first.spki, Phone().spki)      # a real site's setup file names two people
    phones = rules.phones_list('stand-in', SERIAL - 3600, first.spki, second.spki, before=config)
    step = first.send(rules.PHONES, rules.shown_phones(phones), NOW - datetime.timedelta(hours=1))
    data = rules.release_list(BUILD, SERIAL, NOW, '2027-01-31', paused_below='1.1.0')
    sent = second.send(rules.RELEASE, rules.shown_release(data), pair=True)
    out = {
        'config': {'product': 'stand-in', 'name': 'Stand-in', 'publisher': 'Example',
                   'update_url': 'https://updates.example.com/updates.list', 'trusted_phones': config},
        'now': '2027-01-10T12:00:00Z',
        'file': rules.publish(rules.written(data), rules.approval(*sent),
                              [(rules.written(phones), rules.approval(*step))]).decode(),
        'release': rules.shown_release(data), 'phones': rules.shown_phones(phones),
        'codes': {s: rules.code(s) for s in ('00' * 32, 'ff' * 32, rules.digest(b'one'), '0123456789abcdef' * 4)}}
    VECTORS.parent.mkdir(exist_ok=True)
    VECTORS.write_text(json.dumps(out, indent=1) + '\n', 'utf-8', newline='\n')


def refused(call, *args, **more):
    try:
        call(*args, **more)
    except rules.RuleError as error:
        return error.code
    return None


class Lists(unittest.TestCase):
    def test_the_same_as_go(self):
        kept = json.loads(VECTORS.read_text('utf-8'))
        head, line, text = kept['file'].split('\n')
        envelope, data = json.loads(line), json.loads(text)
        self.assertEqual((head, rules.shown_release(data)), ('wc-update-v2', kept['release']))
        self.assertEqual(rules.written(data).decode(), text)
        phones = json.loads(base64.b64decode(envelope['chain'][0]['list']))
        self.assertEqual(rules.shown_phones(phones), kept['phones'])
        said = envelope['approval']
        self.assertIn(rules.check(said['signed'], said['signature'], base64.b64decode(said['body']), rules.signers(phones),
                                  rules.RELEASE, kept['release']), rules.signers(phones))
        for sum_hex, code in kept['codes'].items():
            self.assertEqual(rules.code(sum_hex), code)

    def test_a_release_file(self):
        good = json.dumps(BUILD)
        self.assertEqual(rules.read_release(good, products.WINDOWS), BUILD)
        bad = 'release_invalid'
        for change, code in (({'channel': 'trial'}, 'release_trial'), ({'version': '1.2'}, None), ({'version': 'x'}, bad),
                             ({'v': 2}, bad), ({'more': 1}, bad), ({'phones': ''}, bad), ({'version': '1.\u0663'}, bad),
                             ({'package': []}, bad), ({'package': dict(BUILD['package'], size=True)}, bad),
                             ({'package': dict(BUILD['package'], name='../wc.zip')}, bad)):
            self.assertEqual(refused(rules.read_release, json.dumps(dict(BUILD, **change)), products.WINDOWS), code, change)
        for change in ({'v': True}, {'v': 1.0}, {'engine': '1' * 41}, {'engine': 5}, {'engine': 'unknown'}, {'engine': '1/2/3'}, {'engine': '45.8.2/'}, {'engine': '45.8.2\n'}, {'version': ['1.2']}, {'product': None}, {'package': 'x'},
                       {'package': dict(BUILD['package'], size=1.5)}, {'package': dict(BUILD['package'], sha256='AB' * 32)}):
            self.assertEqual(refused(rules.read_release, json.dumps(dict(BUILD, **change)), products.WINDOWS), bad, change)
        # from a person's computer: anything may come, of any size and depth
        self.assertEqual(rules.read_release(good + ' ' * (rules.RELEASE_MAX - len(good)), products.WINDOWS), BUILD)
        for text in (None, 5, BUILD, good.encode(), good + ' ' * rules.RELEASE_MAX, '[' * 4000, '{"a":' * 700, '9' * 4090, '\x00', 'MZ\x90'):
            self.assertEqual(refused(rules.read_release, text, products.WINDOWS), bad, str(text)[:9])
        for text in ('', '[]', 'null', good + 'x', '{"v":1,' + good[1:]):
            self.assertEqual(refused(rules.read_release, text, products.WINDOWS), bad, text[:9])

    def test_the_pause_lives_on(self):
        def last(version, below=None, paused=False):
            return {'version': version, 'paused_below': below, 'paused': paused}
        no = 'pause_invalid'
        for what, before, version, paused, alarm, want, *told in (
                ('the first list', None, '1.0', False, False, None),
                ('nothing was ever paused', last('1.0'), '1.1', False, False, None),
                ('the fix', last('1.0', None, True), '1.1', False, False, '1.1'),
                ('the version after the fix', last('1.1', '1.1'), '1.2', False, False, '1.1'),
                ('the fix again, for its date', last('1.1', '1.1'), '1.1', False, False, '1.1'),
                ('a second pause', last('1.2', '1.1', True), '1.3', False, False, '1.3'),
                ('a new version that stays paused', last('1.0', None, True), '1.1', True, False, '1.1'),
                ('a false alarm', last('1.2', '1.1', True), '1.2', False, True, '1.1'),
                ('the paused version, without a word', last('1.0', None, True), '1.0', False, False, no),
                ('the pause again', last('1.0', None, True), '1.0', True, False, None),
                ('an older version in a pause', last('1.1', None, True), '1.0', False, False, no),
                ('a false alarm that frees older ones', last('1.2', '1.1', True), '1.2', False, True, no, 'none'),
                ('a false alarm that is a pause', last('1.2', '1.1', True), '1.2', True, True, no),
                ('a false alarm without a pause', last('1.0'), '1.0', False, True, no),
                ('a false alarm with another version', last('1.0', None, True), '1.1', False, True, no),
                ('a paused version', last('1.2', '1.1'), '1.0', False, False, no),
                ('by number, not by letter', last('1.9', '1.9'), '1.10', False, False, '1.9'),
                ('raised by hand', last('1.2'), '1.2', False, False, '1.1', '1.1'),
                ('taken away by hand', last('1.2', '1.2'), '1.2', False, False, None, 'none'),
                ('above the version itself', last('1.2'), '1.2', False, False, no, '1.3'),
                ('no version', last('1.2'), '1.2', False, False, no, 'all')):
            try:
                got = rules.lowest_good(before, version, paused, alarm, *told)
            except rules.RuleError as error:
                got = error.code
            self.assertEqual(got, want, what)

    def test_phones(self):
        one, two, three = Phone().spki, Phone().spki, Phone().spki
        data = rules.phones_list('stand-in', 1, one, two, three)
        self.assertEqual((rules.phones_of(data), rules.signers(data)), ({'owner': one, 'admin': two, 'helper': three}, [one, two]))
        self.assertEqual([line.rsplit(' ', 1)[0] for line in rules.shown_phones(data).split('\n')[2:5]],
                         ['Owner', 'Administrator', 'Second administrator, signs no updates'])
        self.assertEqual(len({call(data) for call in rules.SHOWN.values() if call != rules.shown_release}), 3, 'a signature is for one purpose')
        alone = rules.phones_list('stand-in', 1, one, helper=three)
        self.assertEqual((rules.signers(alone), 'admin' in alone), ([one], False))
        for keys in ((None, two), ('AAAA',), (one, one), (one, two, two), (one, None, one)):
            self.assertEqual(refused(rules.phones_list, 'stand-in', 1, *keys), 'phones_invalid', len(keys))
        self.assertEqual(refused(rules.phones_list, 'a b', 1, one), 'product_invalid')


class Products(unittest.TestCase):
    def test_every_product_has_every_fact(self):
        for key, product in products.ALL.items():
            self.assertEqual(product.key, key)
            self.assertTrue(product.package and product.size_max and product.place, key)
            self.assertLessEqual(product.fields, {'too_old_after', 'paused', 'paused_below'})
        self.assertEqual([product.label for product in products.ALL.values()], ['Updates of the Windows client', 'Updates of the thin client'],
                         'the headings on the phone (owner, 26 December 2026)')
        self.assertEqual((products.THIN_CLIENT.name, products.THIN_CLIENT.takes_name('thinclient')), ('thinclient', True))
        for name in ('thinclient', 'ThinClient', None, 5):
            self.assertFalse(products.WINDOWS.takes_name(name), name)

    def test_a_release_file_of_the_thin_client(self):
        thin, package = products.THIN_CLIENT, {'name': 'latest.json', 'size': 65536, 'sha256': 'ab' * 32}
        data = dict(BUILD, product='thinclient', version='1.15', package=package)
        self.assertEqual(rules.read_release(json.dumps(data), thin), data)
        for change in ({'size': 65537}, {'name': 'latest.json.sig'}, {'name': 'xlatest.json'}, {'name': 'wc-1.15.zip'}):
            self.assertEqual(refused(rules.read_release, json.dumps(dict(data, package=dict(package, **change))), thin), 'release_invalid')
        self.assertEqual(refused(rules.read_release, json.dumps(dict(data, version='v1.15')), thin), 'release_invalid')
        self.assertEqual(refused(rules.read_release, json.dumps(dict(data, channel='trial')), thin), 'release_trial')
        self.assertFalse(thin.on, 'the owner decides when')

    def test_the_records_know_the_products(self):
        for name in ('desktop_release', 'desktop_update_list'):
            data = json.loads((ROOT / f'erpnext_drive_integrations/cloud_integrations/doctype/{name}/{name}.json').read_text('utf-8'))
            field, = [f for f in data['fields'] if f['fieldname'] == 'product']
            self.assertEqual(field['options'].split('\n'), list(products.ALL))


class Approvals(unittest.TestCase):
    def test_only_what_the_phone_showed(self):
        phone, other = Phone(), Phone()
        shown = rules.shown_release(rules.release_list(BUILD, SERIAL, NOW))

        def ask(sent, keys=(phone.spki,), key=rules.RELEASE, text=shown):
            return refused(rules.check, *sent, keys, key, text)
        good = phone.send(rules.RELEASE, shown)
        self.assertIsNone(ask(good))
        self.assertIsNone(ask(phone.send(rules.RELEASE, shown, pair=True)))
        self.assertEqual(ask(good, (other.spki,)), 'phone_not_trusted')
        self.assertEqual(ask(('', good[1], good[2])), 'phone_not_trusted')
        self.assertEqual(ask((good[0], 'AAAA', good[2])), 'phone_not_trusted')
        self.assertEqual(ask(good, key=rules.PHONES), 'approval_other')
        self.assertEqual(ask(good, text=shown + ' '), 'approval_other')
        self.assertEqual(ask((good[0], good[1], good[2] + b' ')), 'approval_other')
        self.assertEqual(ask(phone.send(rules.RELEASE, 5)), 'approval_other')
        for more in ({'page': 'app'}, {'computer_request': None}, {'request_id': 'r-2'},
                     {'document': {'method': 'x'}}, {'document': {'signed_at': '2027-01-10T12:00:00'}}, {'document': {'user': ''}},
                     {'document': {'clock_offset_s': 86401}}, {'document': {'clock_offset_s': '2'}},
                     {'document': {'user': rules.key_mark({'spki': other.spki})}}):
            self.assertEqual(ask(phone.send(rules.RELEASE, shown, **more)), 'approval_other', more)
        self.assertIsNone(ask(phone.send(rules.RELEASE, shown, document={'user': rules.key_mark({'spki': phone.spki})})))
        # The time as the phone app writes it (SignedDecision.kt, `signedAt`), and what else the PCs' reader takes; Python alone takes more.
        for at, good in (('2027-01-10T17:30:00+05:30', True), ('2027-01-10T12:00:00Z', True), ('2027-01-10T12:00:00.123+00:00', True),
                         ('2027-01-10 17:30:00+05:30', False), ('2027-01-10T17:30:00+0530', False), ('2027-01-10T17:30+05:30', False),
                         ('20270110T173000+05:30', False), ('2027-W01-7T17:30:00+05:30', False), ('2027-01-10T24:00:00Z', False),
                         ('2027-02-30T12:00:00Z', False), ('2027-01-10T12:00:00z', False), ('2027-01-10T12:00:00Z\n', False), (5, False)):
            self.assertEqual(ask(phone.send(rules.RELEASE, shown, document={'signed_at': at})), None if good else 'approval_other', at)

    def test_when_a_new_phone_counts(self):
        """The later signature, and the later reading of each clock: nobody who answers the phones can make it earlier."""
        phone, hour = Phone(), datetime.timedelta(hours=1)
        sent = lambda at, offset=0: phone.send(rules.RECOVERY, 'x', at, document={'clock_offset_s': offset})[0]
        day = datetime.timedelta(hours=24)
        self.assertEqual(rules.counts_from(sent(NOW), sent(NOW - hour)), NOW + day)
        self.assertEqual(rules.counts_from(sent(NOW, -7200), sent(NOW - hour)), NOW + day)
        self.assertEqual(rules.counts_from(sent(NOW, 7200), sent(NOW)), NOW + day + 2 * hour)
        self.assertEqual(rules.moments(sent(NOW, -7200)), (NOW - 2 * hour, NOW))


class TheExampleFile(unittest.TestCase):
    def test_the_server_judges_the_time_of_a_step_as_the_pcs_do(self):
        """`rules.chain_moment` on the chain of each example: too early exactly where the PCs say so."""
        import desktop_update_vectors as vectors
        early, looked = [], 0
        for case in json.loads(vectors.OUT.read_text('utf-8'))['cases']:
            try:
                chain = json.loads(base64.b64decode(case['file']).split(b'\n')[1])['chain']
                steps = [(json.loads(base64.b64decode(link['list'])), link['approval'], link.get('second'), link.get('stop')) for link in chain]
                now = datetime.datetime.fromisoformat(case['now'].replace('Z', '+00:00'))
                late = rules.chain_moment(steps, now, case['known_phones'])[1]
            except (KeyError, ValueError, TypeError, IndexError):
                continue        # a file that is broken in another way: never published
            looked += bool(steps)
            if late:
                early.append(case['name'])
                self.assertEqual(case['want'], 'chain_broken', case['name'])
        self.assertEqual(early, ["the new phone's own list, signed before it counted and read after",
                                 'a second new phone, signed by the two before the first one counted',
                                 'a second new phone that the reader holds, signed before the first one counted',
                                 'the same, and the reader holds its stop too',
                                 'the reader knows a later list of the new phone, and one more signed before it counted',
                                 'the same with the step of the two first: a file alone cannot tell',
                                 'the same with the step of the two alone: a file alone cannot tell'])
        self.assertGreater(looked, 30)

    def test_a_step_dated_ahead_counts_already_while_a_signature_is_taken_in(self):
        """Else a step signed too early passed now, and the list disappeared once the far day had come."""
        import desktop_update_vectors as vectors
        [case] = [each for each in json.loads(vectors.OUT.read_text('utf-8'))['cases'] if 'dated a month ahead' in each['name']]
        steps = [(json.loads(base64.b64decode(link['list'])), link['approval'], link.get('second'), link.get('stop'))
                 for link in json.loads(base64.b64decode(case['file']).split(b'\n')[1])['chain']]
        now = datetime.datetime.fromisoformat(case['now'].replace('Z', '+00:00'))
        month = datetime.timedelta(days=31)
        self.assertEqual([rules.chain_moment(steps, each)[1] for each in (now, now + month, None)], [False, True, True])

    def test_the_look_at_a_published_file(self):
        """tools/check_update_list.py: reads one file, says it in its exit code, and prints no key and no name."""
        import contextlib
        import io
        import tempfile
        sys.path.insert(0, str(ROOT / 'tools'))
        import check_update_list
        import desktop_update_vectors as vectors
        cases = {case['name']: case for case in json.loads(vectors.OUT.read_text('utf-8'))['cases']}
        for name, want in (("the new phone's own list, once it counts here", 0), ("the new phone's own list, signed before it counted and read after", 1),
                           ('no approval', 2)):
            with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as said:
                file = Path(folder, 'updates.list')
                file.write_bytes(base64.b64decode(cases[name]['file']))
                with mock.patch.object(check_update_list, 'now', lambda: NOW):
                    self.assertEqual(check_update_list.main([str(file)]), want, name)
                self.assertEqual(check_update_list.main([str(file) + '.missing']), 2)
            self.assertNotRegex(said.getvalue(), r'MFkw|@|[0-9a-f]{32}')

    def test_the_server_judges_an_approval_as_the_pcs_do(self):
        """Every example that is about the approval of an update, without a chain: what the PCs refuse, `check` refuses."""
        cases, seen = json.loads((ROOT / 'integrations/desktop-client/update/internal/wcu/testdata/list-roles.json').read_text('utf-8'))['cases'], []
        for each in cases:
            if each['want'] != 'ok' and not each['want'].startswith('approval_') or 'known_recovery' in each:
                continue
            _head, line, data = base64.b64decode(each['file']).split(b'\n')
            line, data = json.loads(line), json.loads(data)
            if line['chain']:
                continue
            said = line['approval']
            answer = refused(rules.check, said['signed'], said['signature'], base64.b64decode(said['body']), rules.signers(each['known_phones']), rules.RELEASE,
                             rules.shown_release(data))
            self.assertEqual(answer is None, each['want'] == 'ok', each['name'])
            seen.append(each['want'])
        self.assertEqual(set(seen), {'ok', 'approval_unknown', 'approval_other', 'approval_damaged', 'approval_clock'})
        self.assertGreater(len(seen), 30)

    def test_the_committed_file_is_what_the_rules_write(self):
        """`python tests/desktop_update_vectors.py` writes it anew after a change of the rules."""
        with mock.patch.object(sys, 'path', [str(Path(__file__).resolve().parent), *sys.path]):
            import desktop_update_vectors as vectors
        first = vectors.made()
        self.assertEqual(first, vectors.made(), 'the same each time')
        self.assertTrue(first == vectors.OUT.read_text('utf-8'), 'list-roles.json is not what desktop_update_vectors.py writes now')


if __name__ == '__main__':
    if sys.argv[1:] == ['--write']:
        write()
    else:
        unittest.main()
