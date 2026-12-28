"""Fault reports of our PCs (docs/guides/fault-logs.md): who may send, what is kept, what is dropped, and what the administrators read.

The real rules, service, call, problems and mail decision on a fake database in memory; the PCs' keys and signatures are real.
Written with AI assistance (Claude).
"""
import datetime
import hashlib
import importlib
import json
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
ORIGIN = 'https://desk.example.com'
NOW = datetime.datetime(2026, 12, 28, 21, 10)
RECORD, ALERT = 'PC Fault Report', 'System Alert'
FIELDS = {'v': 1, 'client': 'windows', 'name': 'wc-1', 'machine_key': 'a' * 32, 'version': '0.4.1', 'at': '2026-12-28T15:40:00Z',
          'now': '2026-12-28T15:40:00Z', 'kind': 'page_hung', 'part': 'editor', 'mode': 'work', 'again': 0, 'up_s': 900}


class Row(dict):
    __getattr__ = dict.get


class Database:
    def __init__(self):
        self.rows, self.series, self.log = {}, 0, []

    def find(self, doctype, filters):
        filters = {'name': filters} if isinstance(filters, str) else filters or {}

        def fits(have, want):
            if isinstance(want, list):
                return {'>=': lambda: have >= want[1], '<': lambda: have < want[1]}[want[0]]()
            return have == want
        return [r for r in self.rows.get(doctype, {}).values() if all(fits(r.get(k), v) for k, v in filters.items())]

    def exists(self, doctype, filters):
        return doctype == 'DocType' or bool(self.find(doctype, filters))

    def get_value(self, doctype, filters, fields, as_dict=False, for_update=False):
        found = self.find(doctype, filters)
        if not found:
            return None
        return Row({f: found[0].get(f) for f in fields}) if as_dict else found[0].get(fields)

    def set_value(self, doctype, name, values, update_modified=True):
        self.rows[doctype][name].update(values)

    def delete(self, doctype, filters):
        for row in self.find(doctype, filters):
            del self.rows[doctype][row['name']]

    def sql(self, query, values):
        if query.startswith('UPDATE'):
            self.series += 1
        return ((self.series,),)

    def commit(self):
        self.log.append('commit')

    def savepoint(self, name):
        self.kept = {d: {n: Row(r) for n, r in rows.items()} for d, rows in self.rows.items()}

    def rollback(self, save_point=None):
        self.rows = self.kept


class Doc(Row):
    def insert(self, ignore_permissions=False):
        table = SITE[0].db.rows.setdefault(self['doctype'], {})
        self['name'] = self.get('report_id') or f'n{len(table) + 1}'
        table[self['name']] = Row(self)
        return self


SITE = [None]


class Base(unittest.TestCase):
    def setUp(self):
        SITE[0], self.db, self.at, self.counts, self.mails = self, Database(), NOW, {}, []
        self.settings = {'fault_keep_days': 30, 'fault_serious_pcs': 3, 'fault_serious_times': 3}
        f, utils, limiter, model = (types.ModuleType(n) for n in ('frappe', 'frappe.utils', 'frappe.rate_limiter', 'frappe.model'))
        f.conf, f.db, f.errors = {'host_name': ORIGIN}, self.db, []
        f.local = types.SimpleNamespace(response={})
        f.PermissionError, f.QueryDeadlockError = PermissionError, RuntimeError
        f.whitelist = lambda **kw: lambda fn: setattr(fn, 'how', kw) or fn
        f.get_doc = lambda a, b=None: Doc(a) if isinstance(a, dict) else Doc(self.db.rows[a][b])
        f.log_error = lambda title=None, message=None: f.errors.append((title, message))

        def get_all(doctype, filters=None, fields=None, pluck=None, order_by='', limit=None, limit_page_length=0):
            by, _, way = order_by.partition(' ')
            found = sorted(self.db.find(doctype, filters), key=lambda r: str(r.get(by)), reverse=way == 'desc')
            return [r.get(pluck) if pluck else Row({k: r.get(k) for k in fields}) for r in found]
        f.get_all = get_all
        f.cache = types.SimpleNamespace(make_key=lambda k: k, expire=lambda *_: None,
                                        incr=lambda k: self.counts.__setitem__(k, self.counts.get(k, 0) + 1) or self.counts[k])
        utils.now_datetime, utils.get_datetime = lambda: self.at, lambda v: v
        utils.add_days = utils.escape_html = utils.get_url = lambda *a: a[0]
        f.utils = utils
        limiter.rate_limit = lambda **_: lambda fn: fn
        settings = types.ModuleType('app_settings')
        settings.value = lambda key: self.settings[key]
        self.patch = mock.patch.dict(sys.modules, {'frappe': f, 'frappe.utils': utils, 'frappe.rate_limiter': limiter, 'frappe.model': model,
                                                   f'{APP}.custom_hr.app_settings': settings})
        self.patch.start()
        self.addCleanup(self.patch.stop)
        for name in [n for n in sys.modules if n.startswith((f'{APP}.fault_logs', f'{APP}.admin_alerts', f'{APP}.private_network', f'{APP}.thinclient_sessions'))]:
            del sys.modules[name]
        self.frappe = f
        load = lambda name: importlib.import_module(f'{APP}.{name}')
        self.rules, self.service, self.api, self.words = (load(f'fault_logs.{n}') for n in ('rules', 'service', 'api', 'words'))
        self.alerts, self.keys = load('admin_alerts.api'), load('private_network.thinclient_keys')
        self.alerts.notify = lambda doc, **_: self.mails.append(doc['title'])
        import erpnext_drive_integrations.custom_hr as custom_hr
        had = getattr(custom_hr, 'app_settings', None)
        custom_hr.app_settings = settings
        self.addCleanup(lambda: setattr(custom_hr, 'app_settings', had) if had else delattr(custom_hr, 'app_settings'))
        self.pcs = {}
        for n in range(1, 5):
            self.add_windows(n)

    def add_windows(self, n):
        key = Ed25519PrivateKey.generate()
        self.pcs[f'wc-{n}'] = key
        machine = f'{n:x}' * 32
        self.db.rows.setdefault('Windows Client', {})[machine] = Row(name=machine, node_name=f'wc-{n}', renew_key=key.public_key().public_bytes_raw().hex())

    def add_thin(self, name):
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes_raw().hex()
        self.pcs[name] = key
        self.db.rows.setdefault('Thin Client Key', {})[public] = Row(name=public, public_key=public, node_name=name, proof='TPM',
                                                                     valid_until=datetime.datetime(2100, 1, 1))
        return public

    def text(self, pc=1, **changes):
        self.ids = getattr(self, 'ids', 0) + 1
        found = {**FIELDS, 'id': f'{self.ids:032x}', 'name': f'wc-{pc}', 'machine_key': f'{pc:x}' * 32, **changes}
        return json.dumps({k: v for k, v in found.items() if v is not None})

    def sign(self, text, name, origin=ORIGIN):
        return self.pcs[name].sign('\n'.join(('pc-fault-v1', origin, hashlib.sha256(text.encode()).hexdigest())).encode()).hex()

    def call(self, **body):
        raw = json.dumps(body).encode()
        self.frappe.request = types.SimpleNamespace(content_length=len(raw), get_data=lambda: raw)
        self.frappe.local.response = {}
        said = self.api.report()
        return said.get('code') or 'ok', self.frappe.local.response.get('http_status_code', 200)

    def send(self, pc=1, **changes):
        text = self.text(pc, **changes)
        return self.call(report=text, signature=self.sign(text, f'wc-{pc}'))

    def reports(self):
        return list(self.db.rows.get(RECORD, {}).values())

    def problems(self):
        return list(self.db.rows.get(ALERT, {}).values())


class WhoMaySend(Base):
    def test_an_approved_windows_pc_before_anybody_signs_in(self):
        self.assertEqual(self.send(mode='none', kind='sign_in_failed', part='sign_in'), ('ok', 200))
        self.assertEqual(self.reports()[0]['pc'], 'wc-1')

    def test_a_thin_client_with_its_key(self):
        public = self.add_thin('thinclient-1')
        text = self.text(client='thin', name='thinclient-1', machine_key=None, version='39b87bb')
        self.assertEqual(self.call(report=text, key=public, signature=self.sign(text, 'thinclient-1')), ('ok', 200))
        other = self.text(client='thin', name='thinclient-2', machine_key=None)     # it speaks for itself only
        self.assertEqual(self.call(report=other, key=public, signature=self.sign(other, 'thinclient-1')), ('not_known', 403))

    def test_a_thin_client_with_its_ticket(self):
        from erpnext_drive_integrations.thinclient_sessions import rules as sessions
        api = types.ModuleType('api')
        api._key, api.settings = lambda: b'k' * 32, lambda: {'ticket_max_hours': 24}
        import time
        session = '1' * 32
        try:
            sessions.check_request('work', session, 'thinclient-1')
        except sessions.Refused:
            session = '11111111-1111-4111-8111-111111111111'
        make = lambda age: sessions.make_ticket(b'k' * 32, session, 'ravi@example.com', 'work', 'thinclient-1', 'Asia/Kolkata', time.time() - age)
        text = self.text(client='thin', name='thinclient-1', machine_key=None)
        with mock.patch.dict(sys.modules, {f'{APP}.thinclient_sessions.api': api}), mock.patch.object(sys.modules[f'{APP}.thinclient_sessions'], 'api', api, create=True):
            self.assertEqual(self.call(report=text, ticket=make(0)), ('ok', 200))
            self.assertNotIn('ravi', json.dumps(self.reports(), default=str))
            for bad in (make(90000), make(0)[:-2] + 'xx', '', 5):
                self.assertEqual(self.call(report=self.text(client='thin', name='thinclient-1', machine_key=None), ticket=bad), ('not_known', 403))
            self.assertEqual(self.call(report=self.text(client='thin', name='thinclient-9', machine_key=None), ticket=make(0)), ('not_known', 403))
            self.assertEqual(self.call(report=self.text(), ticket=make(0)), ('not_known', 403))

    def test_strangers_all_get_the_same_answer_and_leave_nothing(self):
        text = self.text()
        good = self.sign(text, 'wc-1')
        tries = [{'report': text}, {'report': text, 'signature': self.sign(text, 'wc-2')}, {'report': text + ' ', 'signature': good},
                 {'report': text, 'signature': self.sign(text, 'wc-1', 'https://other.example.com')}, {'report': text, 'signature': 7},
                 {'report': text, 'signature': good[:-1]}]
        for change in ({'machine_key': 'f' * 32}, {'machine_key': ['a']}, {'machine_key': None}, {'client': 'phone'}, {'client': ['thin']}):
            other = self.text(**change)
            tries.append({'report': other, 'signature': self.sign(other, 'wc-1')})
        renewal = self.pcs['wc-1'].sign('\n'.join(('wc-renew-v1', ORIGIN, '0' * 64, '1' * 32, 'wc-1')).encode()).hex()
        tries.append({'report': text, 'signature': renewal})        # what the key signs elsewhere opens nothing here
        for body in tries:
            self.assertEqual(self.call(**body), ('not_known', 403), body)
        self.assertEqual((self.reports(), self.problems(), self.counts), ([], [], {}))

    def test_a_removed_pc_is_a_stranger(self):
        del self.db.rows['Windows Client']['1' * 32]
        self.assertEqual(self.send(), ('not_known', 403))

    def test_the_call_answers_nothing_of_a_report(self):
        source = (ROOT / APP / 'fault_logs/api.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('@frappe.whitelist'), 1)
        self.assertEqual(self.api.report.how, {'allow_guest': True, 'methods': ['POST']})


class TheForm(Base):
    def test_only_the_form(self):
        for change in ({'v': 2}, {'v': True}, {'note': 'x'}, {'kind': 'hacked'}, {'part': 'C:\\x'}, {'mode': 'x'}, {'again': -1}, {'again': '1'}, {'up_s': True},
                       {'version': 'a b'}, {'at': '28 December'}, {'now': 5}, {'id': 'x'}, {'mem': {'who': 1}}, {'mem': {'free_mb': 'x'}}, {'log': 'text'},
                       {'log': [{'s': 1, 'e': 'other', 't': 'text'}]}, {'log': [{'s': 601, 'e': 'other'}]}, {'log': [{'s': 1, 'e': 'other'}] * 201},
                       {'tech': [{'s': 1, 'f': 'kernel', 't': 'x'}] * 41}, {'tech': ['x']}, {'again': None}):
            self.at += datetime.timedelta(hours=1, minutes=1) if len(self.counts) else datetime.timedelta(0)
            self.counts.clear()
            self.assertEqual(self.send(**change), ('bad_request', 400), change)
        self.assertEqual((self.reports(), self.problems()), ([], []))

    def test_bad_bodies(self):
        for raw in (b'', b'[]', b'{', b'[' * 40000, b'{"report":"[[["}', b'{"x":1}'):
            self.frappe.request = types.SimpleNamespace(content_length=len(raw), get_data=lambda: raw)
            self.assertFalse(self.api.report()['ok'])
        self.frappe.request = types.SimpleNamespace(content_length=10 ** 9, get_data=lambda: self.fail('read'))
        self.assertEqual(self.api.report()['code'], 'too_big')
        text = json.dumps('x' * 33000)
        self.assertEqual(self.call(report=text, signature=self.sign(text, 'wc-1')), ('too_big', 400))

    def test_the_largest_report_fits(self):
        line = 'i915 0000:00:02.0: [drm] ' + 'GPU HANG ' * 19
        self.assertEqual(self.send(log=[{'s': 600, 'e': 'private_network_back', 'n': 2147483647}] * 200, tech=[{'s': 600, 'f': 'kernel', 't': line[:200]}] * 40,
                                   mem={'total_mb': 9, 'free_mb': 1, 'app_mb': 1}), ('ok', 200))
        self.assertEqual(len(json.loads(self.reports()[0]['tech'])), 40)

    def test_the_same_report_again_is_kept_once(self):
        text = self.text()
        for _ in range(3):
            self.assertEqual(self.call(report=text, signature=self.sign(text, 'wc-1')), ('ok', 200))
        self.assertEqual((len(self.reports()), self.problems()[0]['repeat_count']), (1, 1))

    def test_a_wrong_clock_does_no_harm_and_an_old_one_is_not_taken(self):
        self.send(at='2001-01-01T00:00:00Z', now='2001-01-01T02:00:00Z')
        self.assertEqual(self.reports()[0]['fault_at'], NOW - datetime.timedelta(hours=2))
        self.assertEqual(self.send(at='2026-12-20T00:00:00Z'), ('too_old', 400))

    def test_a_limit_for_each_pc(self):
        self.assertEqual([self.send()[0] for _ in range(8)], ['ok'] * 6 + ['too_many'] * 2)
        self.assertEqual(self.send(2), ('ok', 200))
        for _ in range(24):
            self.at += datetime.timedelta(minutes=10)
            last = self.send(2)
        self.at = NOW.replace(hour=23)
        self.assertEqual([self.send(3)[1] for _ in range(7)][-1], 429)

    def test_one_pc_cannot_flood_the_administrators(self):
        said = []
        for n in range(8):          # a made-up version each time would be a new problem each time
            self.at = NOW.replace(hour=1 + 2 * n)
            said.append(self.send(kind='screen_frozen', part='screen', again=9999, version=f'9.{n}')[0])
        self.assertEqual(said, ['ok'] * 5 + ['too_many'] * 3)
        self.assertEqual((len(self.problems()), len(self.reports()), len(self.mails)), (5, 5, 5))
        self.at = NOW.replace(hour=20)
        self.assertEqual(self.send(kind='screen_frozen', part='screen', version='9.0')[0], 'ok')      # an open one goes on counting, without a mail
        self.assertEqual((self.problems()[0]['repeat_count'], len(self.mails)), (2, 5))

    def test_all_pcs_together_neither(self):
        for n in range(5, 10):
            self.add_windows(n)
        said = [self.send(pc, version=f'{pc}.{n}')[0] for pc in range(1, 10) for n in range(3)]
        self.assertEqual((said.count('ok'), len(self.problems())), (20, 20))

    def test_a_server_that_cannot_write_says_so_and_keeps_nothing_half(self):
        self.service.told = lambda *_: 1 / 0
        self.assertEqual(self.send(), ('not_available', 503))
        self.assertEqual((self.reports(), self.problems()), ([], []))
        self.assertEqual(self.frappe.errors, [('A fault of a PC could not be kept', 'ZeroDivisionError')])

    def test_switched_off(self):
        self.frappe.conf['cloud_features'] = {'fault_logs': False}
        self.assertEqual(self.send(), ('off', 404))


# One of each kind that must never arrive. Each is tried everywhere a client could put it by mistake.
PLANTED = {
    'password': 'password=Mango-Tree-77', 'token': 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.dozjgNryP4J3', 'key': '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822c',
    'cookie': 'sid cookie 4711', 'typed text': '"please pay Ravi today"', 'file name': 'salary-december.xlsx', 'windows path': 'C:\\Users\\ravi\\x', 'path': '/home/ravi/letters',
    'title': "title 'Notice to Meena'", 'website': 'https://bank.example.org/login?acc=1', 'site name': 'bank.example.org', 'mail address': 'ravi@example.com',
    'network address': '192.168.1.20', 'network card': '3c:22:fb:10:aa:01', 'ipv6': 'fe80:0:1:2:3:4:5:6', 'phone': '+91 98480 22338', 'card': '4111 1111 1111 1111',
    'other script': 'రవి', 'serial': 'SerialNumber: 0123', 'passkey': 'passkey of Ravi', 'network name': 'SSID OfficeWifi'}
LINES = {'kernel': 'i915 0000:00:02.0: [drm] GPU HANG {}', 'window': '00:01:02.123 [ERROR] [wlr] [backend/drm/atomic.c:79] {}',
         'graphics': '[1:1:1228/203712.123456:ERROR:gpu_watchdog_thread.cc(456)] {}', 'browser': '[1:1:1228/2037.1:ERROR:child_process_host.cc(4)] {}'}


class NeverSent(Base):
    def kept(self):
        return json.dumps([self.reports(), self.problems()], default=str, ensure_ascii=False) + str(self.frappe.errors)

    def test_each_kind_planted_in_the_log(self):
        for what, text in PLANTED.items():
            self.counts.clear()
            self.assertEqual(self.send(log=[{'s': 5, 'e': text}])[0], 'ok', what)
            self.assertNotIn(text, self.kept(), what)
        self.assertEqual({e['e'] for r in self.reports() for e in json.loads(r['log'])}, {'other'})

    def test_each_kind_planted_in_the_technical_lines(self):
        from erpnext_drive_integrations.fault_logs import tech
        for source, line in LINES.items():
            self.assertTrue(tech.clean(source, line.format('Terminating after 10000 ms')), source)
            for what, text in PLANTED.items():
                self.assertIsNone(tech.clean(source, line.format(text)), (source, what))
        for text in PLANTED.values():
            self.counts.clear()
            self.assertEqual(self.send(tech=[{'s': 5, 'f': f, 't': t.format(text)} for f, t in LINES.items()])[0], 'ok')
        self.assertEqual({r['tech'] for r in self.reports()}, {'[]'})

    def test_each_kind_planted_in_every_other_field(self):
        for what, text in PLANTED.items():
            for field in ('id', 'kind', 'part', 'mode', 'version', 'at', 'now', 'again', 'up_s', 'mem', 'client', 'machine_key', 'note'):
                if field == 'version' and self.rules.VERSION.fullmatch(text):
                    continue        # below
                self.counts.clear()
                self.assertNotEqual(self.send(**{field: text})[0], 'ok', (what, field))
        self.assertEqual((self.reports(), self.problems()), ([], []))
        self.send(name='ravi-salary')       # the name is the one we know the PC by, never the one it says
        self.assertNotIn('salary', self.kept())

    def test_sources_that_are_left_out(self):
        from erpnext_drive_integrations.fault_logs import tech
        for source, line in (('console', LINES['kernel'].format('')), ('browser', '[1:1:1228/2037.1:INFO:CONSOLE(4)] hello'), ('browser', '[1:1:1228/2037.1:ERROR:ssl_client_socket_impl.cc(9)] handshake failed'),
                             ('kernel', 'usb 1-2: Product: Ravis phone'), ('kernel', 'audit: type=1400 comm=x'), ('kernel', 'hello'), ('window', 'hello'), ('graphics', 'hello'), ('kernel', None)):
            self.assertIsNone(tech.clean(source, line), line)

    def test_cleaned_once_or_twice_is_the_same(self):
        from erpnext_drive_integrations.fault_logs import tech
        for source, line in LINES.items():
            once = tech.clean(source, line.format('x ' * 150))
            self.assertLessEqual(len(once), 200)
            self.assertEqual(tech.clean(source, once), once)

    def test_the_rule_for_lines_can_be_carried_alone(self):
        source = (ROOT / APP / 'fault_logs/tech.py').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'^(?:import|from) .*', source, re.M), ['import re'])

    def test_personal_says_only_that_it_hung(self):
        self.send(mode='personal', part='editor', mem={'free_mb': 77}, log=[{'s': 4, 'e': 'document_opened'}], tech=[{'s': 4, 'f': 'kernel', 't': LINES['kernel'].format('x')}])
        row = self.reports()[0]
        self.assertEqual((row['part'], row['memory'], row['log'], row['tech']), ('browser', None, '[]', '[]'))
        self.assertEqual(self.service.shown('WINDOWS-1')[0]['only'], 'Personal: only that it hung is reported.')


class Wiring(unittest.TestCase):
    def test_the_proxy_passes_this_one_call_and_cleans_it(self):
        text = (ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text(encoding='utf-8')
        self.assertEqual(text.count('fault_logs'), 2)       # the route and the note that names the file
        self.assertIn("Path(`/api/method/erpnext_drive_integrations.fault_logs.api.report`) && Method(`POST`)\n      entryPoints:\n      - https\n      priority: 335\n"
                      "      service: public-erp@file\n      middlewares:\n      - cloud-native-pc-fault-size\n      - cloud-native-clean-headers\n", text)

    def test_the_settings_and_the_guide_agree(self):
        guide = (ROOT / 'docs/guides/fault-logs.md').read_text(encoding='utf-8')
        fields = {f['fieldname']: f for f in json.loads((ROOT / APP / 'custom_hr/doctype/phone_app_settings/phone_app_settings.json').read_text(encoding='utf-8'))['fields']}
        for key, default, low, high in (('fault_keep_days', 30, 7, 90), ('fault_serious_pcs', 3, 2, 50), ('fault_serious_times', 3, 2, 50)):
            self.assertIn(f'| `{key}` | {default} | {low} to {high} ', guide)
            self.assertEqual(fields[key]['default'], str(default))
        from erpnext_drive_integrations.fault_logs import rules
        for word in (*rules.KINDS, *rules.PARTS, *rules.MODES, 'bad_request', 'too_big', 'too_old', 'not_known', 'off', 'too_many', 'not_available'):
            self.assertIn(f'`{word}`', guide)


class TheWindowsClient(Base):
    def test_what_its_own_program_makes_is_taken(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('no node here')
        script = """const { Faults } = require(process.argv[1]);
const f = new Faults({ data: '.', version: '0.4.1', origin: 'https://desk.example.com', now: () => Date.parse('2026-12-28T15:40:00Z'), up: () => 9e6, read: () => null, write: () => true, mode: () => 'work',
  sign: async sha => ({ machine_key: '1'.repeat(32), signature: sha }), post: (o, body) => { process.stdout.write(body); process.exit(0); } });
for (const l of ['start: 0.4.1', 'node: lost timeout', 'page: did not load, -105, desk', 'what ever']) f.line(l);
f.slow('desk'); f.send();"""
        said = json.loads(subprocess.run([node, '-e', script, str(ROOT / 'integrations/desktop-client/app/src/faults.js')], capture_output=True, text=True, timeout=60, check=True).stdout)
        self.assertEqual(hashlib.sha256(said['report'].encode()).hexdigest(), said['signature'])
        self.assertEqual(self.call(report=said['report'], signature=self.sign(said['report'], 'wc-1')), ('ok', 200))
        self.assertEqual([e['e'] for e in json.loads(self.reports()[0]['log'])], ['program_started', 'private_network_lost', 'page_not_loaded', 'other'])


class WhatTheAdministratorsRead(Base):
    def at_time(self, hour, minute, pc, **changes):
        self.at = NOW.replace(hour=hour, minute=minute)
        self.assertEqual(self.send(pc, **changes)[0], 'ok')

    def test_the_owners_example(self):
        log = [{'s': 300, 'e': 'signed_in'}, {'s': 40, 'e': 'document_opened'}, {'s': 3, 'e': 'second_document'}]
        for pc, name in enumerate(('thinclient-1', 'thinclient-2', 'thinclient-3')):
            public = self.add_thin(name)
            self.at = NOW.replace(hour=20 + (pc == 2), minute=(37, 50, 10)[pc])
            text = self.text(client='thin', name=name, machine_key=None, version='39b87bb', kind='screen_frozen', part='screen', log=log)
            self.assertEqual(self.call(report=text, key=public, signature=self.sign(text, name))[0], 'ok')
        problem, = self.problems()
        self.assertEqual(problem['title'], 'Problem THIN-1: Screen froze on 3 thin clients')
        self.assertEqual(problem['detail'], 'First 28 December 20:37, last 21:10. Version 39b87bb. Just before each time: a second document was opened.')
        self.assertEqual((problem['severity'], problem['link'], self.mails), ('critical', '/pc-faults?problem=THIN-1', [problem['title']]))

    def test_one_problem_for_each_kind_part_and_version(self):
        self.at_time(9, 0, 1), self.at_time(9, 1, 2), self.at_time(9, 2, 1, part='mail'), self.at_time(9, 3, 1, version='0.4.2'), self.at_time(9, 4, 1, kind='page_crashed')
        self.assertEqual([p['title'] for p in self.problems()], ['Problem WINDOWS-1: The editor stopped answering on 2 Windows PCs', 'Problem WINDOWS-2: Mail stopped answering on 1 Windows PC',
                         'Problem WINDOWS-3: The editor stopped answering on 1 Windows PC', 'Problem WINDOWS-4: The editor closed by itself on 1 Windows PC'])
        self.assertEqual({p['severity'] for p in self.problems()}, {'warning'})
        self.assertEqual(self.mails, [])

    def test_after_solved_it_gets_a_new_number(self):
        self.at_time(9, 0, 1)
        self.problems()[0].update(status='Resolved', resolved_at=NOW)
        self.at_time(10, 0, 2)
        self.assertEqual((self.problems()[1]['problem'], self.problems()[1]['earlier'], self.problems()[1]['title'][-15:]), ('WINDOWS-2', 'WINDOWS-1', 'on 1 Windows PC'))

    def test_serious_on_three_pcs_within_the_hour_and_one_mail(self):
        for minute, pc in ((0, 1), (10, 1), (50, 2)):
            self.at_time(9, minute, pc, kind='program_crashed', part='program')
        self.at_time(10, 30, 3, kind='program_crashed', part='program')       # the first PC was more than an hour ago
        self.assertEqual(self.mails, [])
        self.at_time(10, 40, 4, kind='program_crashed', part='program', version='0.4.2')     # another version counts too
        self.assertEqual(len(self.mails), 1)
        self.at_time(10, 41, 4, kind='program_crashed', part='program', version='0.4.2')
        self.assertEqual(len(self.mails), 1)

    def test_a_failed_update_counts_for_a_day(self):
        for hour, pc in ((1, 1), (10, 2), (20, 3)):
            self.at_time(hour, 0, pc, kind='update_failed', part='update')
        self.assertEqual(len(self.mails), 1)

    def test_one_pc_whose_screen_freezes_three_times_in_a_day(self):
        self.at_time(1, 0, 1, kind='screen_frozen', part='screen')
        self.assertEqual(self.mails, [])
        self.at_time(20, 0, 1, kind='screen_frozen', part='desk', again=1)
        self.assertEqual(len(self.mails), 1)
        self.at_time(20, 1, 2, kind='page_hung', again=9)       # another kind does not
        self.assertEqual(len(self.mails), 1)

    def test_nothing_is_said_of_before_until_three_agree(self):
        one = {'log': [{'s': 5, 'e': 'usb_plugged'}, {'s': 4, 'e': 'page_loaded'}]}
        self.at_time(9, 0, 1, **one), self.at_time(9, 1, 2, **one)
        self.assertNotIn('before', self.problems()[0]['detail'])
        self.at_time(9, 2, 3, **one)
        self.assertTrue(self.problems()[0]['detail'].endswith('Just before each time: something was plugged in.'))
        self.at_time(9, 3, 4)
        self.assertNotIn('before', self.problems()[0]['detail'])

    def test_the_log(self):
        self.send(again=2, mem={'total_mb': 4096, 'free_mb': 100}, log=[{'s': 0, 'e': 'page_slow'}, {'s': 60, 'e': 'other'}],
                  tech=[{'s': 30, 'f': 'graphics', 't': LINES['graphics'].format('The GPU process hung.')}])
        shown, = self.service.shown('WINDOWS-1')
        self.assertEqual((shown['pc'], shown['facts']), ('wc-1', 'Work · 2 more times · 100 of 4096 MB memory free'))
        self.assertEqual(shown['log'], [('21:09:00', 'Something else'), ('21:09:30', 'graphics: [ERROR:gpu_watchdog_thread.cc(456)] The GPU process hung.'), ('21:10:00', 'A page was slow to answer')])

    def test_the_logs_go_after_the_days_and_the_problem_stays(self):
        self.send()
        self.at = NOW + datetime.timedelta(days=29)
        self.service.clean_up()
        self.assertEqual(len(self.reports()), 1)
        self.at = NOW + datetime.timedelta(days=31)
        self.service.clean_up()
        self.assertEqual((self.reports(), len(self.problems()), self.service.shown('WINDOWS-1')), ([], 1, []))
        hooks = (ROOT / APP / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('scheduler_events["daily"].append("erpnext_drive_integrations.fault_logs.service.clean_up")', hooks)

    def test_the_page_is_for_administrators_and_escapes(self):
        page, screen = ((ROOT / APP / 'www' / n).read_text(encoding='utf-8') for n in ('pc_faults.py', 'pc_faults.html'))
        self.assertIn('if not alerts.enabled() or not alerts.is_admin():', page)
        self.assertLess(page.index('is_admin()'), page.index('service.shown'))
        for shown in re.findall(r'{{(.*?)}}', screen):
            self.assertTrue(shown.strip().endswith('| e'), shown)
        self.assertEqual(json.loads((ROOT / APP / 'fault_logs/doctype/pc_fault_report/pc_fault_report.json').read_text(encoding='utf-8'))['permissions'],
                         [{'role': 'System Manager', 'read': 1, 'delete': 1, 'report': 1}])

    def test_every_kind_part_and_event_has_its_words(self):
        self.assertEqual((set(self.words.KINDS), set(self.words.PARTS), set(self.words.MODES)), (set(self.rules.KINDS), set(self.rules.PARTS), set(self.rules.MODES)))
        self.assertTrue(set(self.rules.SERIOUS) <= set(self.rules.KINDS))
        for code, (words, cause) in self.rules.EVENTS.items():
            self.assertRegex(code, r'^[a-z_]{1,40}$')
            self.assertTrue(words and self.words.said(code)[0].isupper() and type(cause) is bool, code)
        self.assertEqual((self.words.said('personal_started', True), self.words.said('usb_plugged', True)), ('Personal was opened', 'something was plugged in'))
        for file in ('events.json', 'words.py'):        # the name of that browser stands in one place
            self.assertEqual((ROOT / APP / 'fault_logs' / file).read_text(encoding='utf-8').count('Personal'), int(file == 'words.py'))


if __name__ == '__main__':
    unittest.main()
