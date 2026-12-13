"""P236 (owner, 13 December 2026): the thin clients' Work and Personal profiles, the server's side.

Who may open Personal, where and when (the admin's settings: the company switch, rules per company, site, role and
person, time windows), the session log for both profiles (ticket, events from the thin client, resends, the stale and
retention jobs), the admin page's reads and the Desk page's half of the agreement with the thin client's helper.
Frappe is faked; the module's own code is imported for real. Written with AI assistance (Claude).
"""
import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
UTC = datetime.timezone.utc
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


# ---------- a small Frappe ----------

class PermissionError_(Exception):
    pass


class ValidationError(Exception):
    pass


def _match(doc, filters):
    for key, want in (filters or {}).items():
        have = doc.get(key)
        if isinstance(want, list):
            op, value = want
            if op == '<' and not (have is not None and have < value):
                return False
        elif have != want:
            return False
    return True


class Store:
    def __init__(self):
        self.rows = {}

    def get_all(self, doctype, filters=None, fields=None, limit=None, order_by=None, limit_start=0,
                limit_page_length=None):
        assert doctype == 'Thin Client Session'
        out = [dict(d) for d in self.rows.values() if _match(d, filters)]
        if order_by == 'started_at desc':
            out.sort(key=lambda d: d['started_at'], reverse=True)
        if limit_page_length:
            out = out[limit_start:limit_start + limit_page_length]
        if limit:
            out = out[:limit]
        return [{k: d.get(k) for k in fields} for d in out]


def make_frappe():
    frappe = types.ModuleType('frappe')
    store = Store()
    frappe.store = store
    frappe.roles = {}
    frappe.single = {}
    frappe.whitelist = lambda **kw: (lambda f: f)
    frappe.session = types.SimpleNamespace(user='Guest')
    frappe.local = types.SimpleNamespace(response={}, flags=types.SimpleNamespace())
    frappe.form_dict = {}
    frappe.PermissionError = PermissionError_

    def throw(message, exc=None, title=None):
        raise (exc or ValidationError)(message)
    frappe.throw = throw
    frappe.get_roles = lambda user=None: list(frappe.roles.get(user or frappe.session.user, []))
    frappe.get_single = lambda doctype: types.SimpleNamespace(as_dict=lambda: dict(frappe.single))
    frappe.get_all = store.get_all

    class Doc(dict):
        def insert(self, ignore_permissions=False):
            assert ignore_permissions
            assert self['name'] not in store.rows, 'a duplicate row'
            store.rows[self['name']] = {k: v for k, v in self.items() if k != 'doctype'}
            return self
    frappe.get_doc = lambda data: Doc(data)

    def set_value(doctype, name, values, update_modified=True):
        store.rows[name].update(values)
    frappe.db = types.SimpleNamespace(set_value=set_value, exists=lambda doctype, name: True)
    frappe.delete_doc = lambda doctype, name, **kw: store.rows.pop(name)
    utils = types.ModuleType('frappe.utils')
    utils.get_fullname = lambda user: {'ann@example.com': 'Ann Example'}.get(user, user)
    utils.get_system_timezone = lambda: 'UTC'
    password = types.ModuleType('frappe.utils.password')
    password.get_encryption_key = lambda: 'a test key, not a secret'
    utils.password = password
    frappe.utils = utils
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password})
    return frappe


FRAPPE = make_frappe()
from erpnext_drive_integrations.thinclient_sessions import api, rules  # noqa: E402

SID = 'a' * 32
SID2 = 'b' * 32
EXT = 'abcdefghijklmnopabcdefghijklmnop'


def at(text, tz=UTC):
    """An aware moment: '2026-12-14 10:30' (a Monday)."""
    return datetime.datetime.strptime(text, '%Y-%m-%d %H:%M').replace(tzinfo=tz)


def settings(**values):
    devices = values.pop('devices', [{'device': 'thinclient-a1b2c3', 'site': 'Head office', 'company': 'Co A'}])
    personal_rules = values.pop('rules', [])
    return rules.clean(values, devices, personal_rules)


def rule(level, value, personal='', days='', start='', end=''):
    return {'applies_to': level, 'value': value, 'personal': personal, 'days': days, 'from_time': start,
            'to_time': end}


# ---------- the settings ----------

class Settings(unittest.TestCase):
    def test_defaults_in_one_place(self):
        self.assertEqual({k: v[:3] for k, v in rules.SETTINGS.items()},
                         {'idle_minutes': (10, 2, 60), 'retention_days': (90, 30, 365)})
        s = rules.clean({})
        self.assertFalse(s['personal_enabled'])          # off by default
        self.assertIsNone(s['window'])                    # no time restriction by default
        self.assertEqual((s['idle_minutes'], s['retention_days']), (10, 90))
        self.assertEqual(s['extensions_allowed'], [])     # every extension
        self.assertEqual(s['log_reader_roles'], [])

    def test_out_of_range_values_fall_back(self):
        s = rules.clean({'idle_minutes': 1, 'retention_days': '400', 'personal_from': '25:00', 'personal_to': '1'})
        self.assertEqual((s['idle_minutes'], s['retention_days'], s['window']), (10, 90, None))
        s = rules.clean({'idle_minutes': '60', 'retention_days': 30})
        self.assertEqual((s['idle_minutes'], s['retention_days']), (60, 30))

    def code(self, values=None, devices=(), personal_rules=(), **kw):
        with self.assertRaises(rules.SettingError) as caught:
            rules.check(values or {}, devices, personal_rules, **kw)
        return caught.exception.code

    def test_every_refusal_code(self):
        rules.check({'idle_minutes': 2, 'retention_days': 365, 'personal_from': '22:00', 'personal_to': '06:00',
                     'personal_days': 'mon, Fri'})
        self.assertEqual(self.code({'idle_minutes': 61}), 'tc_setting_out_of_range')
        self.assertEqual(self.code({'idle_minutes': 1}), 'tc_setting_out_of_range')
        self.assertEqual(self.code({'retention_days': 29}), 'tc_setting_out_of_range')
        self.assertEqual(self.code({'retention_days': 366}), 'tc_setting_out_of_range')
        self.assertEqual(self.code({'idle_minutes': 'soon'}), 'tc_setting_not_a_number')
        self.assertEqual(self.code({'retention_days': 2.5}), 'tc_setting_not_a_number')
        self.assertEqual(self.code({'personal_from': '09:00'}), 'tc_bad_time')            # to missing
        self.assertEqual(self.code({'personal_from': '09:00', 'personal_to': '09:00'}), 'tc_bad_time')
        self.assertEqual(self.code({'personal_from': '24:00', 'personal_to': '09:00'}), 'tc_bad_time')
        self.assertEqual(self.code({'personal_days': 'Mon'}), 'tc_bad_time')               # days without times
        self.assertEqual(self.code({'personal_days': 'Monday', 'personal_from': '9:00', 'personal_to': '17:00'}),
                         'tc_bad_days')
        self.assertEqual(self.code({'extensions_allowed': 'not-an-id'}), 'tc_bad_extension_id')
        self.assertEqual(self.code({'extensions_allowed': EXT, 'extensions_blocked': EXT}), 'tc_bad_extension_id')
        self.assertEqual(self.code({'extensions_blocked': '\n'.join([EXT] * 201)}), 'tc_bad_extension_id')
        self.assertEqual(self.code({'log_reader_roles': 'Nobody'}, role_exists=lambda r: False), 'tc_bad_role')
        self.assertEqual(self.code(personal_rules=[rule('Role', 'Ghost', 'Allowed')], role_exists=lambda r: False),
                         'tc_bad_role')
        self.assertEqual(self.code(personal_rules=[rule('Person', 'ghost@example.com', 'Allowed')],
                                   user_exists=lambda u: False), 'tc_bad_user')
        self.assertEqual(self.code(devices=[{'device': 'Bad Name', 'site': 'x'}]), 'tc_bad_device')
        self.assertEqual(self.code(devices=[{'device': 'thinclient-1', 'site': ''}]), 'tc_bad_device')
        self.assertEqual(self.code(devices=[{'device': 'thinclient-1', 'site': 'a'}] * 2), 'tc_bad_device')
        self.assertEqual(self.code(personal_rules=[rule('Site', 'Head office', 'Allowed'),
                                                   rule('Site', 'head office', 'Not allowed')]), 'tc_duplicate_rule')
        self.assertEqual(self.code(personal_rules=[rule('Role', 'Staff', '', 'Mon', '09:00', '')]), 'tc_bad_time')

    def test_every_refusal_code_is_in_the_readme(self):
        readme = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/README.md').read_text(encoding='utf-8')
        source = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/rules.py').read_text(encoding='utf-8') + \
            (ROOT / 'erpnext_drive_integrations/thinclient_sessions/api.py').read_text(encoding='utf-8')
        for code in sorted(set(re.findall(r"'(tc_[a-z_]+)'", source))):
            self.assertIn(code, readme, code)
        for key in rules.SETTINGS:
            self.assertIn(key, readme)

    def test_the_screen_matches_the_defaults_logs_changes_and_is_for_the_admin(self):
        folder = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype'
        screen = json.loads((folder / 'thin_client_profile_settings/thin_client_profile_settings.json').read_text())
        self.assertEqual((screen['issingle'], screen['track_changes']), (1, 1))
        self.assertEqual([p['role'] for p in screen['permissions']], ['System Manager'])
        fields = {f['fieldname']: f for f in screen['fields']}
        self.assertEqual(fields['personal_enabled']['default'], '0')
        for key, (default, low, high, _what) in rules.SETTINGS.items():
            self.assertEqual(fields[key]['default'], str(default))
            self.assertIn(f'{low} to {high}', fields[key]['description'])
        self.assertEqual(set(screen['field_order']), set(fields))
        session = json.loads((folder / 'thin_client_session/thin_client_session.json').read_text())
        self.assertEqual(session['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1, 'export': 1}])
        names = {f['fieldname'] for f in session['fields']}
        # who, where, which profile and when; nothing about what was done
        self.assertEqual(names, {'session_id', 'user', 'full_name', 'profile', 'device', 'site', 'status',
                                 'started_at', 'last_seen', 'ended_at', 'duration_seconds', 'end_reason',
                                 'closed_by_server'})
        reasons = [f for f in session['fields'] if f['fieldname'] == 'end_reason'][0]['options'].split('\n')
        self.assertEqual(reasons, [''] + list(rules.END_REASONS))


# ---------- who, where and when ----------

class Offer(unittest.TestCase):
    DEVICE = 'thinclient-a1b2c3'

    def test_off_by_default(self):
        self.assertEqual(rules.offer(settings(), self.DEVICE, at('2026-12-14 10:00')),
                         {'personal': False, 'until': None})

    def test_the_company_switch_then_the_site_wins(self):
        on = settings(personal_enabled=1)
        self.assertEqual(rules.offer(on, self.DEVICE, at('2026-12-14 10:00')), {'personal': True, 'until': None})
        s = settings(personal_enabled=1, rules=[rule('Company', 'Co A', 'Not allowed')])
        self.assertFalse(rules.offer(s, self.DEVICE, at('2026-12-14 10:00'))['personal'])
        s = settings(personal_enabled=0, rules=[rule('Company', 'Co A', 'Not allowed'),
                                                rule('Site', 'Head office', 'Allowed')])
        self.assertTrue(rules.offer(s, self.DEVICE, at('2026-12-14 10:00'))['personal'])
        # a thin client with no site follows the general switch
        self.assertFalse(rules.offer(s, 'thinclient-other', at('2026-12-14 10:00'))['personal'])

    def test_outside_the_window_it_is_hidden(self):
        s = settings(personal_enabled=1, personal_days='Mon,Tue,Wed,Thu,Fri', personal_from='12:00',
                     personal_to='14:00')
        self.assertEqual(rules.offer(s, self.DEVICE, at('2026-12-14 12:30')),
                         {'personal': True, 'until': int(at('2026-12-14 14:00').timestamp())})
        self.assertFalse(rules.offer(s, self.DEVICE, at('2026-12-14 14:00'))['personal'])
        self.assertFalse(rules.offer(s, self.DEVICE, at('2026-12-13 12:30'))['personal'])   # a Sunday
        # the site's window wins over the general one
        s = settings(personal_enabled=1, personal_from='12:00', personal_to='14:00',
                     rules=[rule('Site', 'Head office', '', '', '18:00', '20:00')])
        self.assertFalse(rules.offer(s, self.DEVICE, at('2026-12-14 12:30'))['personal'])
        self.assertTrue(rules.offer(s, self.DEVICE, at('2026-12-14 19:00'))['personal'])

    def test_the_thin_clients_own_time_zone(self):
        s = settings(personal_enabled=1, personal_from='09:00', personal_to='10:00')
        moment = at('2026-12-14 04:00')                           # 09:30 in India
        self.assertFalse(rules.offer(s, self.DEVICE, moment)['personal'])
        self.assertTrue(rules.offer(s, self.DEVICE, moment.astimezone(IST))['personal'])


class Decide(unittest.TestCase):
    DEVICE = 'thinclient-a1b2c3'

    def decide(self, s, roles=('Employee',), when='2026-12-14 10:00', user='ann@example.com'):
        return rules.decide(s, self.DEVICE, user, roles, at(when))

    def refused(self, s, **kw):
        with self.assertRaises(rules.Refused) as caught:
            self.decide(s, **kw)
        return caught.exception.code

    def test_the_default_allows_everyone_once_the_switch_is_on(self):
        self.assertIsNone(self.decide(settings(personal_enabled=1)))
        self.assertEqual(self.refused(settings()), 'tc_personal_off')

    def test_a_blocked_person_is_refused(self):
        s = settings(personal_enabled=1, rules=[rule('Person', 'Ann@Example.com', 'Not allowed')])
        self.assertEqual(self.refused(s), 'tc_personal_not_for_you')
        self.assertIsNone(self.decide(s, user='bob@example.com'))

    def test_a_blocked_role_and_the_person_wins_over_the_role(self):
        s = settings(personal_enabled=1, rules=[rule('Role', 'Accounts', 'Not allowed')])
        self.assertEqual(self.refused(s, roles=('Employee', 'Accounts')), 'tc_personal_not_for_you')
        s = settings(personal_enabled=1, rules=[rule('Role', 'Accounts', 'Not allowed'),
                                                rule('Person', 'ann@example.com', 'Allowed')])
        self.assertIsNone(self.decide(s, roles=('Accounts',)))
        # and the other way round: a person blocked although their role is allowed
        s = settings(personal_enabled=1, rules=[rule('Role', 'Accounts', 'Allowed'),
                                                rule('Person', 'ann@example.com', 'Not allowed')])
        self.assertEqual(self.refused(s, roles=('Accounts',)), 'tc_personal_not_for_you')

    def test_the_most_specific_window_wins(self):
        s = settings(personal_enabled=1, personal_from='12:00', personal_to='13:00',
                     rules=[rule('Role', 'Staff', '', '', '17:00', '19:00'),
                            rule('Person', 'ann@example.com', '', '', '07:00', '08:00')])
        self.assertEqual(self.refused(s, roles=('Staff',), when='2026-12-14 12:30'), 'tc_personal_outside_hours')
        self.assertEqual(self.decide(s, roles=('Staff',), when='2026-12-14 07:30'),
                         int(at('2026-12-14 08:00').timestamp()))
        self.assertEqual(self.decide(s, roles=('Staff',), user='bob@example.com', when='2026-12-14 18:00'),
                         int(at('2026-12-14 19:00').timestamp()))
        self.assertEqual(self.decide(s, roles=('Other',), user='bob@example.com', when='2026-12-14 12:30'),
                         int(at('2026-12-14 13:00').timestamp()))

    def test_several_roles_with_windows_open_when_any_is_open(self):
        s = settings(personal_enabled=1, rules=[rule('Role', 'A', '', '', '09:00', '11:00'),
                                                rule('Role', 'B', '', '', '10:00', '12:00')])
        self.assertEqual(self.decide(s, roles=('A', 'B'), when='2026-12-14 10:30'),
                         int(at('2026-12-14 12:00').timestamp()))
        self.assertEqual(self.refused(s, roles=('A', 'B'), when='2026-12-14 12:30'), 'tc_personal_outside_hours')

    def test_an_overnight_window(self):
        s = settings(personal_enabled=1, personal_days='Mon', personal_from='22:00', personal_to='06:00')
        # Monday 23:00: open until Tuesday 06:00
        self.assertEqual(self.decide(s, when='2026-12-14 23:00'), int(at('2026-12-15 06:00').timestamp()))
        # Tuesday 05:59: still Monday's window
        self.assertEqual(self.decide(s, when='2026-12-15 05:59'), int(at('2026-12-15 06:00').timestamp()))
        # Tuesday 06:00, Tuesday 23:00 (not a start day), Monday 05:00 (Sunday's window is not set)
        for when in ('2026-12-15 06:00', '2026-12-15 23:00', '2026-12-14 05:00', '2026-12-14 21:59'):
            self.assertEqual(self.refused(s, when=when), 'tc_personal_outside_hours', when)

    def test_the_policy_for_a_running_session(self):
        s = settings(personal_enabled=1, idle_minutes=5, extensions_blocked=EXT, personal_from='09:00',
                     personal_to='17:00')
        p = rules.policy(s, self.DEVICE, 'ann@example.com', ['Employee'], at('2026-12-14 16:55'))
        self.assertEqual(p, {'allowed': True, 'idle_minutes': 5, 'ends_at': int(at('2026-12-14 17:00').timestamp()),
                             'extensions_allowed': [], 'extensions_blocked': [EXT]})
        # past the window's end: ends now; blocked meanwhile: not allowed
        p = rules.policy(s, self.DEVICE, 'ann@example.com', ['Employee'], at('2026-12-14 17:01'))
        self.assertEqual((p['allowed'], p['ends_at']), (False, int(at('2026-12-14 17:01').timestamp())))
        s = settings(personal_enabled=1, rules=[rule('Person', 'ann@example.com', 'Not allowed')])
        p = rules.policy(s, self.DEVICE, 'ann@example.com', [], at('2026-12-14 12:00'))
        self.assertEqual((p['allowed'], p['ends_at']), (False, None))


# ---------- the ticket ----------

class Ticket(unittest.TestCase):
    KEY = rules.ticket_key('one key')

    def test_a_ticket_is_read_back_and_a_changed_one_refused(self):
        t = rules.make_ticket(self.KEY, SID, 'ann@example.com', 'personal', 'thinclient-a1b2c3', 'Asia/Kolkata', 1)
        self.assertEqual(rules.read_ticket(self.KEY, t)['u'], 'ann@example.com')
        version, body, mac = t.split('.')
        claim = json.loads(rules._unb64(body))
        claim['u'] = 'boss@example.com'
        forged = '.'.join([version, rules._b64(json.dumps(claim).encode()), mac])
        for bad in (forged, t[:-2] + 'AA', 'v2.' + body + '.' + mac, '', None, 'x' * 3000,
                    rules.make_ticket(rules.ticket_key('another key'), SID, 'ann@example.com', 'work',
                                      'thinclient-a1b2c3', '', 1)):
            with self.assertRaises(rules.Refused) as caught:
                rules.read_ticket(self.KEY, bad)
            self.assertEqual(caught.exception.code, 'tc_bad_ticket')


# ---------- the calls, end to end on a small Frappe ----------

class Calls(unittest.TestCase):
    T0 = int(at('2026-12-14 10:00').timestamp())

    def setUp(self):
        FRAPPE.store.rows.clear()
        FRAPPE.single = {'personal_enabled': 1, 'devices': [{'device': 'thinclient-a1b2c3', 'site': 'Head office',
                                                             'company': 'Co A'}], 'personal_rules': []}
        FRAPPE.roles = {'ann@example.com': ['Employee'], 'boss@example.com': ['System Manager'],
                        'reader@example.com': ['HR Manager']}
        FRAPPE.local.response = {}
        FRAPPE.session.user = 'ann@example.com'
        self.now = self.T0
        api.clock = lambda: self.now

    def ticket(self, profile='work', sid=SID, user='ann@example.com', tz='UTC', device='thinclient-a1b2c3'):
        FRAPPE.session.user = user
        FRAPPE.local.response = {}
        return api.ticket(profile, sid, device, tz)

    def event(self, ticket, kind, at_, reason=None):
        FRAPPE.local.response = {}
        FRAPPE.session.user = 'Guest'
        return api.event(ticket, kind, at_, reason)

    def row(self, sid=SID):
        return api._load(sid)

    def test_offer_says_only_yes_or_no_and_until_when(self):
        self.assertEqual(set(api.offer('thinclient-a1b2c3', 'UTC')), {'personal', 'until'})
        self.assertEqual(api.offer('Bad name', 'UTC'), {'personal': False, 'until': None})

    def test_a_work_session_is_logged_from_start_to_sign_out(self):
        answer = self.ticket('work')
        self.assertTrue(answer['ok'])
        row = self.row()
        self.assertEqual((row['profile'], row['device'], row['site'], row['status'], row['started']),
                         ('Work', 'thinclient-a1b2c3', 'Head office', 'open', self.T0))
        self.assertEqual(self.event(answer['ticket'], 'start', self.T0), {'ok': True, 'policy': {}})
        self.now += 300
        self.event(answer['ticket'], 'beat', self.now)
        self.now += 300
        self.event(answer['ticket'], 'end', self.now, 'sign-out')
        row = self.row()
        self.assertEqual((row['status'], row['reason'], row['duration']), ('ended', 'sign-out', 600))
        self.assertEqual(len(FRAPPE.store.rows), 1)

    def test_a_personal_session_and_every_end_reason(self):
        for n, reason in enumerate(rules.END_REASONS):
            sid = f'{n:032x}'
            answer = self.ticket('personal', sid)
            self.assertTrue(answer['ok'], answer)
            got = self.event(answer['ticket'], 'start', self.now)
            self.assertEqual(got['policy']['idle_minutes'], 10)
            self.assertTrue(got['policy']['allowed'])
            self.event(answer['ticket'], 'end', self.now + 60, reason)
            row = self.row(sid)
            self.assertEqual((row['profile'], row['reason'], row['duration']), ('Personal', reason, 60))
        bad = self.event(answer['ticket'], 'end', self.now, 'crashed')
        self.assertEqual(bad['error'], 'tc_bad_request')

    def test_personal_refused_by_the_rules_writes_nothing(self):
        FRAPPE.single['personal_rules'] = [rule('Person', 'ann@example.com', 'Not allowed')]
        answer = self.ticket('personal')
        self.assertEqual((answer['ok'], answer['error']), (False, 'tc_personal_not_for_you'))
        self.assertEqual(FRAPPE.local.response['http_status_code'], 403)
        self.assertEqual(FRAPPE.store.rows, {})
        FRAPPE.single['personal_enabled'] = 0
        FRAPPE.single['personal_rules'] = []
        self.assertEqual(self.ticket('personal')['error'], 'tc_personal_off')
        self.assertTrue(self.ticket('work')['ok'])          # Work is never refused by Personal's rules

    def test_a_guest_or_a_bad_request_gets_no_ticket(self):
        self.assertEqual(self.ticket(user='Guest')['error'], 'tc_not_signed_in')
        self.assertEqual(self.ticket(sid='XYZ')['error'], 'tc_bad_request')
        self.assertEqual(self.ticket(profile='admin')['error'], 'tc_bad_request')

    def test_resends_change_nothing(self):
        answer = self.ticket('work')
        self.assertEqual(self.ticket('work')['ticket'], answer['ticket'])      # the Desk asked twice: same ticket
        self.assertEqual(self.ticket('work', user='boss@example.com')['error'], 'tc_session_taken')
        self.now = self.T0 + 900
        for _ in range(3):
            self.event(answer['ticket'], 'start', self.T0)
        self.event(answer['ticket'], 'beat', self.T0 + 300)
        self.event(answer['ticket'], 'beat', self.T0 + 200)      # an older beat arriving late
        self.assertEqual(self.row()['last_seen'], self.T0 + 300)
        self.event(answer['ticket'], 'end', self.T0 + 600, 'sign-out')
        first = self.row()
        self.event(answer['ticket'], 'end', self.T0 + 900, 'restart')    # resent, or a later end: no change
        self.event(answer['ticket'], 'start', self.T0)
        self.assertEqual(self.row(), first)
        self.assertEqual(len(FRAPPE.store.rows), 1)

    def test_a_cut_connection_then_the_resend(self):
        """The ticket row exists; the thin client's start and end arrive late, together, after the network is back;
        an end for a row the server never saw (deleted) writes it again from the ticket, once."""
        answer = self.ticket('work')
        self.now = self.T0 + 3 * 3600
        self.event(answer['ticket'], 'start', self.T0)
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        row = self.row()
        self.assertEqual((row['started'], row['ended'], row['duration']), (self.T0, self.T0 + 1800, 1800))
        FRAPPE.store.rows.clear()
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        self.assertEqual(len(FRAPPE.store.rows), 1)
        self.assertEqual(self.row()['reason'], 'sign-out')

    def test_a_forged_ticket_is_refused(self):
        self.ticket('work')
        got = self.event('v1.e30.AAAA', 'start', self.T0)
        self.assertEqual((got['ok'], got['error']), (False, 'tc_bad_ticket'))
        self.assertEqual(FRAPPE.local.response['http_status_code'], 403)

    def test_a_clock_far_ahead_is_held_back(self):
        answer = self.ticket('work')
        self.event(answer['ticket'], 'end', self.T0 + 10 ** 7, 'sign-out')
        self.assertEqual(self.row()['ended'], self.T0 + rules.CLOCK_AHEAD_SECONDS)

    def test_a_new_session_on_the_same_thin_client_closes_the_last_as_unknown(self):
        first = self.ticket('work')
        self.event(first['ticket'], 'beat', self.T0 + 120)
        self.now = self.T0 + 3600                               # the power was cut; the PC starts again
        self.ticket('work', SID2)
        old = self.row()
        self.assertEqual((old['status'], old['reason'], old['ended']), ('ended', 'unknown', self.T0 + 120))
        # the thin client kept the end and sends it after the restart: "restart" replaces "unknown"
        self.event(first['ticket'], 'end', self.T0 + 120, 'restart')
        self.assertEqual(self.row()['reason'], 'restart')

    def test_the_stale_job(self):
        answer = self.ticket('personal')
        self.event(answer['ticket'], 'beat', self.T0 + 60)
        self.now = self.T0 + 60 + 29 * 60
        self.assertEqual(api.close_stale(), 0)
        self.now = self.T0 + 60 + 30 * 60
        self.assertEqual(api.close_stale(), 1)
        row = self.row()
        self.assertEqual((row['status'], row['reason'], row['ended'], row['duration']),
                         ('ended', 'unknown', self.T0 + 60, 60))

    def test_the_retention_job(self):
        for n, days_ago in enumerate((10, 89, 91, 400)):
            self.now = self.T0 - days_ago * 86400
            self.ticket('work', f'{n:032x}')
        self.now = self.T0
        self.assertEqual(api.purge(), 2)
        self.assertEqual(sorted(FRAPPE.store.rows), [f'{0:032x}', f'{1:032x}'])
        FRAPPE.single['retention_days'] = 5              # out of range: the default 90 is kept
        self.assertEqual(api.purge(), 0)
        FRAPPE.single['retention_days'] = 30
        self.assertEqual(api.purge(), 1)
        self.assertEqual(rules.purge_before(1000 * 86400, 1), 910 * 86400)   # clamped to the default

    def test_live_lists_only_current_personal_sessions(self):
        work = self.ticket('work', SID, device='thinclient-other')
        personal = self.ticket('personal', SID2)
        quiet = self.ticket('personal', 'c' * 32, user='boss@example.com', device='thinclient-third')
        FRAPPE.store.rows['c' * 32].update(last_seen=api._dt(self.T0 - 20 * 60))     # not heard from for 20 minutes
        ended = self.ticket('personal', 'd' * 32, user='reader@example.com', device='thinclient-fourth')
        self.event(ended['ticket'], 'end', self.T0, 'idle')
        self.assertTrue(work['ok'] and personal['ok'] and quiet['ok'])
        FRAPPE.session.user = 'boss@example.com'
        got = api.live()['sessions']
        self.assertEqual([(s['session_id'], s['user'], s['site']) for s in got],
                         [(SID2, 'ann@example.com', 'Head office')])
        self.assertEqual(set(got[0]), {'session_id', 'user', 'full_name', 'profile', 'device', 'site', 'started',
                                       'last_seen', 'ended', 'duration', 'reason', 'status'})

    def test_totals_per_person_per_day_and_week(self):
        monday = int(at('2026-12-14 00:00').timestamp())
        spans = [('Work', monday + 9 * 3600, monday + 13 * 3600), ('Personal', monday + 13 * 3600,
                 monday + 13 * 3600 + 1800), ('Work', monday + 86400 + 9 * 3600, monday + 86400 + 10 * 3600),
                 ('Work', monday - 3600, monday + 3600)]                 # across Sunday midnight
        for n, (profile, start, end) in enumerate(spans):
            self.now = start
            answer = self.ticket(profile.lower(), f'{n:032x}')
            self.now = end
            self.event(answer['ticket'], 'end', end, 'sign-out')
        FRAPPE.session.user = 'boss@example.com'
        self.now = monday + 86400 + 12 * 3600                            # Tuesday noon
        day = api.totals('day')['people']
        self.assertEqual([(p['user'], p['Work'], p['Personal']) for p in day], [('ann@example.com', 3600, 0)])
        week = api.totals('week')['people']
        self.assertEqual([(p['user'], p['Work'], p['Personal']) for p in week],
                         [('ann@example.com', 4 * 3600 + 3600 + 3600, 1800)])
        self.assertEqual(week[0]['full_name'], 'Ann Example')
        with self.assertRaises(ValidationError):
            api.totals('year')

    def test_only_readers_read(self):
        self.ticket('work')
        for user in ('ann@example.com', 'reader@example.com', 'Guest'):
            FRAPPE.session.user = user
            for call in (api.live, api.totals, api.sessions):
                with self.assertRaises(PermissionError_) as caught:
                    call()
                self.assertIn('tc_not_allowed', str(caught.exception))
        FRAPPE.single['log_reader_roles'] = 'HR Manager'
        FRAPPE.session.user = 'reader@example.com'
        self.assertEqual(len(api.sessions()['sessions']), 1)
        FRAPPE.session.user = 'boss@example.com'                 # System Manager always reads
        self.assertEqual(api.sessions(limit=1)['sessions'][0]['profile'], 'Work')


# ---------- the Desk page's half ----------

PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
CODE = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
BLOCK = SCRIPT[SCRIPT.index('/* P236 (owner, 13 December 2026)'):SCRIPT.index('/* P219 (owner, 10 December 2026)')]

PROBE = r"""
const calls=[];let helperState=null,ticketAnswer=null,beginFails=false,finished=0;
const thinClient=true,signoutEnds=[];const finish=()=>{finished++;};
const els={};const mk=id=>({id,hidden:false,style:{},children:[],textContent:'',setAttribute(){},append(...c){this.children.push(...c);},
 replaceChildren(){this.children=[];},addEventListener(t,f){this['on'+t]=f;},focus(){}});
const $=id=>els[id]||null;
els['ph-tc-data']={textContent:JSON.stringify({user:'ann@example.com',csrf:'tok'})};
globalThis.document={createElement:t=>{const e=mk(t);return e;},body:{append(e){els[e.id]=e;}}};
globalThis.window={thinclientWebToken:'T0'};
globalThis.setTimeout=(f,ms)=>{if(ms===1500)f();return 1;};globalThis.clearTimeout=()=>{};
globalThis.fetch=async(url,init)=>{init=init||{};const body=init.body?JSON.parse(init.body):undefined;calls.push([url.replace('http://127.0.0.1:8768',''),body,init.headers||{}]);
 const reply=(status,data)=>({ok:status<300,status,json:async()=>data});
 if(url.endsWith('/session/status'))return reply(200,helperState);
 if(url.includes('thinclient_sessions.api.ticket'))return ticketAnswer.ok?reply(200,{message:ticketAnswer}):reply(403,{message:ticketAnswer});
 if(url.endsWith('/session/begin'))return beginFails?reply(500,{error:'failed',message:'no'}):reply(200,{ok:true});
 return reply(200,{});};
const settle=()=>new Promise(r=>setImmediate(r));
async function run(state,answer){calls.length=0;helperState=state;ticketAnswer=answer;finished=0;for(const k of Object.keys(els))if(k!=='ph-tc-data')delete els[k];
 signoutEnds.length=0;
""" + '\n' + 'BLOCK_HERE' + '\n' + r"""
 for(let i=0;i<20;i++)await settle();return {calls:calls.map(c=>[c[0].replace(/^\/api\/method\/erpnext_drive_integrations\.thinclient_sessions\.api\./,'api.'),c[1]]),
  finished,note:els['ph-tc-note']?els['ph-tc-note'].children.map(c=>c.textContent):[],ends:signoutEnds.length,headers:calls.map(c=>c[2])};}
(async()=>{const st={available:true,device:'thinclient-a1b2c3',tz:'Asia/Kolkata',chosen:'work',offered:true,current:null,next_id:'a'.repeat(32)};
const out={};
out.work=await run(st,{ok:true,ticket:'TK'});
out.same=await run(Object.assign({},st,{current:{session_id:'a'.repeat(32),profile:'work',user:'ann@example.com'}}),{ok:true,ticket:'TK'});
out.personal=await run(Object.assign({},st,{chosen:'personal'}),{ok:true,ticket:'TP'});
out.refused=await run(Object.assign({},st,{chosen:'personal'}),{ok:false,error:'tc_personal_outside_hours',message:'x'});
ticketAnswer={ok:true,ticket:'TK'};els['ph-tc-note'].children[1].onclick();for(let i=0;i<20;i++)await settle();out.afterContinue=calls.map(c=>c[0].replace(/^\/api\/method\/erpnext_drive_integrations\.thinclient_sessions\.api\./,'api.'));
out.old=await run({available:false},{ok:true,ticket:'TK'});
const w=await run(st,{ok:true,ticket:'TK'});signoutEnds[0]();await settle();out.signout=calls.slice(-1).map(c=>[c[0],c[1]]);
console.log(JSON.stringify(out));})();
"""


class DeskPage(unittest.TestCase):
    def test_the_block_runs_only_on_a_marked_thin_client_and_before_p219(self):
        self.assertTrue(BLOCK.startswith('/* P236'))
        self.assertIn("if(thinClient){let T={};", BLOCK)
        self.assertEqual(re.findall(r"'http://[^']*'", BLOCK), ["'http://127.0.0.1:8768'"])
        self.assertIn('<script id="ph-tc-data" type="application/json">{{ (thinclient_sessions or {}) | tojson }}'
                      '</script>', PAGE)
        self.assertIn("context.thinclient_sessions = {'user': frappe.session.user, 'csrf': get_csrf_token()}", CODE)
        self.assertIn("'Your time here is recorded under your name.'", BLOCK)
        self.assertIn("'Personal is starting. Nothing is saved. Your time here is recorded under your name.'", BLOCK)
        self.assertIn("credentials:'omit'", BLOCK)                   # no cookies to the thin client's helper
        self.assertIn('sessions_desk.entries()', CODE)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_calls_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(PROBE.replace('BLOCK_HERE', BLOCK), encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout)
        sid = 'a' * 32
        self.assertEqual(out['work']['calls'], [
            ['/session/status', None],
            ['api.ticket', {'profile': 'work', 'session_id': sid, 'device': 'thinclient-a1b2c3', 'tz': 'Asia/Kolkata'}],
            ['/session/begin', {'session_id': sid, 'ticket': 'TK', 'profile': 'work', 'user': 'ann@example.com'}]])
        self.assertEqual(out['work']['note'], ['Your time here is recorded under your name.'])
        self.assertEqual(out['work']['headers'][0], {'X-Thinclient-Web-Token': 'T0'})
        self.assertEqual(out['work']['headers'][1]['X-Frappe-CSRF-Token'], 'tok')
        self.assertEqual(out['work']['finished'], 0)
        self.assertEqual(out['same']['calls'], [['/session/status', None]])   # a reload: the session goes on
        self.assertEqual(out['personal']['calls'][2],
                         ['/session/begin', {'session_id': sid, 'ticket': 'TP', 'profile': 'personal',
                                             'user': 'ann@example.com'}])
        self.assertEqual(out['personal']['finished'], 1)                     # signed out of the Desk at once
        self.assertEqual(out['refused']['note'], ['Personal is not open at this hour.', 'Continue to Work'])
        self.assertEqual(out['refused']['finished'], 0)
        self.assertEqual(out['afterContinue'][-2:], ['api.ticket', '/session/begin'])
        self.assertEqual(out['old']['calls'], [['/session/status', None]])   # an older image: nothing more
        self.assertEqual(out['signout'], [['/session/end', {'reason': 'sign-out'}]])


class Page(unittest.TestCase):
    def test_the_admin_page_says_what_is_never_recorded_and_checks_the_reader(self):
        page = (ROOT / 'erpnext_drive_integrations/www/thin-client-sessions.html').read_text(encoding='utf-8')
        self.assertIn('never the sites visited, page titles or anything typed', page)
        code = (ROOT / 'erpnext_drive_integrations/www/thin_client_sessions.py').read_text(encoding='utf-8')
        self.assertIn('if not api.may_read():\n        raise frappe.PermissionError', code)
        hooks = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/hooks.py').read_text(encoding='utf-8')
        self.assertIn('thinclient_sessions.api.purge', hooks)
        self.assertIn('thinclient_sessions.api.close_stale', hooks)
        self.assertIn('"thinclient_sessions"', (ROOT / 'erpnext_drive_integrations/hooks.py').read_text())

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_scripts_parse(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in (('desk.js', SCRIPT), ('sessions.js', (ROOT / 'erpnext_drive_integrations/public/'
                                                                     'thin_client_sessions/sessions.js').read_text())):
                path = Path(folder) / name
                path.write_text(text, encoding='utf-8')
                done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[:400])


if __name__ == '__main__':
    unittest.main()
