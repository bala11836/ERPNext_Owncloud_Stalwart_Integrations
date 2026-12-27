"""Numbered problems (owner, 27 December 2026): the number, "Take it", "Solved", the reminder and the Desk's report.

The real `admin_alerts.problems` and `api` on a fake database in memory whose row locks are real locks held until the call commits,
so two workers at the same moment wait for each other as in MariaDB. Written with AI assistance (Claude).
"""
import datetime
import importlib
import json
import re
import shutil
import subprocess
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
MEENA, RAVI, MD, ADMIN = (f'{name}@example.com' for name in ('meena', 'ravi', 'md', 'admin'))
NAMES = {MEENA: 'Meena', RAVI: 'Ravi', MD: 'MD', ADMIN: 'Admin'}


class Row(dict):
    __getattr__ = dict.get

    def __missing__(self, key):
        return None      # a column nobody filled


class Database:
    """Rows, a counter table and locks by name; a lock is held by the thread until `end`."""

    def __init__(self, site):
        self.site, self.rows, self.series, self.locks, self.held, self.guard = site, {}, {}, {}, threading.local(), threading.Lock()
        self.points = []

    def lock(self, key):
        with self.guard:
            lock = self.locks.setdefault(key, threading.RLock())
        lock.acquire()
        self.held.__dict__.setdefault('all', []).append(lock)

    def end(self):
        for lock in self.held.__dict__.pop('all', []):
            lock.release()

    commit = end

    def savepoint(self, name):
        self.points.append(name)

    def rollback(self, save_point=None):
        self.points.append(('back', save_point))

    def sql(self, query, values):
        if self.site.broken:
            raise RuntimeError('no database, private text')
        self.lock(values[0])
        if query.startswith('INSERT'):
            self.series.setdefault(values[0], 0)
        elif query.startswith('UPDATE'):
            seen = self.series[values[0]]
            self.site.pause()
            self.series[values[0]] = seen + 1
        else:
            return ((self.series[values[0]],),)

    def find(self, doctype, filters):
        if isinstance(filters, str):
            filters = {'name': filters}
        def fits(have, want):
            return bool(have) if want == ['is', 'set'] else have == want
        return [row for row in list(self.rows.get(doctype, {}).values()) if all(fits(row.get(k), v) for k, v in filters.items())]

    def get_value(self, doctype, filters, fields=None, as_dict=False, for_update=False):
        found = self.find(doctype, filters)
        if found and for_update:
            self.lock(found[0]['name'])
            found = self.find(doctype, filters)
        if not found:
            return None
        return Row({f: found[0].get(f) for f in fields}) if as_dict else found[0].get(fields)

    def set_value(self, doctype, name, values, value=None, update_modified=True):
        self.site.pause()
        self.rows[doctype][name].update(values)


class Doc(dict):
    def insert(self, ignore_permissions=False):
        table = DB[0].rows.setdefault(self['doctype'], {})
        if any(row.get('problem') == self.get('problem') for row in table.values()) and self.get('problem'):
            raise RuntimeError('duplicate number')
        self['name'] = f"n{len(table) + 1}"
        table[self['name']] = Row(self)
        return self


DB = [None]


class Problems(unittest.TestCase):
    def setUp(self):
        self.at, self.broken, self.cache, self.errors, self.setting = datetime.datetime(2026, 12, 27, 9, 0), False, {}, [], 60
        self.pause = lambda: None
        self.roles = {MD: ['System Manager'], ADMIN: ['System Manager']}
        self.db = DB[0] = Database(self)
        self.db.rows['User'] = {user: Row(name=user, enabled=1, full_name=name) for user, name in NAMES.items()}
        self.who = threading.local()
        f = types.ModuleType('frappe')
        f.conf, f.PermissionError = {}, PermissionError
        site = self

        class Session:
            user = property(lambda _: getattr(site.who, 'user', 'Guest'))
        f.session = Session()
        f.whitelist = lambda **kw: lambda fn: setattr(fn, 'methods', kw.get('methods')) or fn
        f.get_roles = lambda user: self.roles.get(user, [])
        f.db, f.get_doc = self.db, Doc
        f.get_all = lambda doctype, filters=None, pluck=None, fields=None, order_by='', limit=None: [
            row.get(pluck) if pluck else Row(row) for row in sorted(self.db.find(doctype, filters or {}), key=lambda r: str(r.get('resolved_at')),
                                                                    reverse=True)]
        f.log_error = lambda title=None, message=None: self.errors.append((title, message))
        f.cache = types.SimpleNamespace(make_key=lambda key: key, expire=lambda *_: None,
                                        incr=lambda key: self.cache.__setitem__(key, self.cache.get(key, 0) + 1) or self.cache[key])
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime, utils.get_datetime = lambda: self.at, lambda value: value
        utils.add_days, utils.escape_html, utils.get_url = lambda d, n: d + datetime.timedelta(days=n), str, str
        f.utils = utils
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **_: lambda fn: fn
        settings = types.ModuleType('app_settings')
        settings.value = lambda key: {'problem_remind_minutes': self.setting}[key]
        patch = mock.patch.dict(sys.modules, {'frappe': f, 'frappe.utils': utils, 'frappe.rate_limiter': limiter,
                                              f'{APP}.custom_hr.app_settings': settings})
        patch.start()
        self.addCleanup(patch.stop)
        for package, names in ((f'{APP}.admin_alerts', ('api', 'problems')), (f'{APP}.custom_hr', ('app_settings',))):
            kept = mock.patch.dict(vars(importlib.import_module(package)))
            kept.start()
            self.addCleanup(kept.stop)
            for name in names:
                vars(sys.modules[package]).pop(name, None)
        importlib.import_module(f'{APP}.custom_hr').app_settings = settings
        for name in ('api', 'problems'):
            sys.modules.pop(f'{APP}.admin_alerts.{name}', None)
        self.problems = importlib.import_module(f'{APP}.admin_alerts.problems')

    def as_(self, user, call, *args, **kw):
        self.who.user = user
        try:
            return call(*args, **kw)
        finally:
            self.db.end()

    def help_(self, code='not_allowed', person=MEENA, title='Meena could not help Ravi.'):
        return self.as_(person, self.problems.raise_problem, 'HELP', 'take', code, person, title)

    def row(self, number):
        return next(row for row in self.db.rows['System Alert'].values() if row['problem'] == number)

    def shown(self, number, user):
        return self.problems.shown(self.row(number), user)

    def told(self):
        return [(row['for_user'], row['subject']) for row in self.db.rows.get('Notification Log', {}).values()]

    def at_once(self, *calls):
        """Every call in a thread of its own, started together; each step inside is slow, so without the locks they mix."""
        out, start = [None] * len(calls), threading.Barrier(len(calls))
        self.pause = lambda: threading.Event().wait(0.01)

        def run(n, user, call, args):
            start.wait()
            out[n] = self.as_(user, call, *args)
        threads = [threading.Thread(target=run, args=(n, *call)) for n, call in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        self.pause = lambda: None
        return out

    # ---- numbers

    def test_each_application_has_its_own_series(self):
        self.assertEqual([self.help_('a'), self.help_('b'), self.as_(MEENA, self.problems.report, 'drive_not_saved', 'no-answer')['problem']],
                         ['HELP-1', 'HELP-2', 'DRIVE-1'])
        self.assertEqual(self.row('HELP-1')['title'], 'Problem HELP-1: Meena could not help Ravi.')

    def test_the_prefixes_are_the_agreed_ones(self):
        self.assertEqual(set(self.problems.APPLICATIONS), {'DRIVE', 'MAIL', 'CHAT', 'HELP', 'DESK', 'ERP', 'WINDOWS', 'THIN', 'SIGNIN', 'PHONE'})
        for prefix in ('P', 'PP', 'OTHER'):
            with self.assertRaises(ValueError):
                self.problems.raise_problem(prefix, 'x', 'y', MEENA, 'z')

    def test_two_workers_at_once_never_get_the_same_number(self):
        raise_ = self.problems.raise_problem
        found = self.at_once(*[(MEENA, raise_, ('HELP', 'take', f'code-{n}', MEENA, 'x')) for n in range(8)])
        self.assertEqual(sorted(found), [f'HELP-{n}' for n in range(1, 9)])

    def test_the_same_fault_at_once_is_one_number(self):
        raise_ = self.problems.raise_problem
        found = self.at_once(*[(user, raise_, ('HELP', 'take', 'not_allowed', user, 'x')) for user in (MEENA, RAVI, MEENA, RAVI)])
        self.assertEqual(set(found), {'HELP-1'})
        self.assertEqual(self.row('HELP-1')['repeat_count'], 4)
        self.assertEqual(set(json.loads(self.row('HELP-1')['people'])), {MEENA, RAVI})

    def test_each_pair_has_its_own_number_and_hears_only_of_that(self):   # the review of 27 December 2026
        pair = lambda person, about: self.as_(person, self.problems.raise_problem, 'HELP', 'take', 'no_session', person, 'x', about)
        self.assertEqual([pair(MEENA, 'a@example.com'), pair(RAVI, 'a@example.com'), pair(MEENA, 'b@example.com'), pair(MEENA, 'A@example.com')],
                         ['HELP-1', 'HELP-2', 'HELP-3', 'HELP-1'])
        self.assertLessEqual(max(len(row['fault']) for row in self.db.rows['System Alert'].values()), 140)
        self.as_(MD, self.problems.take, 'HELP-2')
        self.as_(MD, self.problems.solve, 'HELP-2', 'x')
        self.assertEqual(self.told(), [(RAVI, 'Problem HELP-2 is solved.')])

    def test_a_number_is_not_used_again_after_the_alert_is_deleted(self):
        self.help_()
        self.db.rows['System Alert'].clear()
        self.assertEqual(self.help_(), 'HELP-2')

    def test_after_solved_the_same_fault_gets_a_new_number_that_names_the_earlier_one(self):
        self.help_()
        self.as_(MD, self.problems.take, 'HELP-1')
        self.assertEqual(self.help_(), 'HELP-1', 'open, also when somebody has it')
        self.as_(MD, self.problems.solve, 'HELP-1', 'The line was wrong')
        self.assertEqual(self.help_(), 'HELP-2')
        self.assertEqual((self.row('HELP-2')['earlier'], self.row('HELP-2')['repeat_count']), ('HELP-1', 1))
        self.assertIn('HELP-1', self.row('HELP-2')['detail'])

    def test_a_failing_report_gives_no_number_and_logs_no_text(self):
        self.broken = True
        self.assertIsNone(self.help_())
        self.assertEqual(self.as_(MEENA, self.problems.report, 'drive_not_saved', 'no-answer'), {'ok': False, 'code': 'not_available'})
        self.assertEqual(self.db.points[:2], ['numbered_problem', ('back', 'numbered_problem')])
        self.assertNotIn('private', str(self.errors))

    def test_with_the_alert_inbox_off_there_is_no_number(self):
        sys.modules['frappe'].conf['cloud_features'] = {'admin_alerts': False}
        self.assertIsNone(self.help_())

    # ---- the Desk's report

    def test_only_fixed_kinds_and_codes_and_nothing_else_is_kept(self):
        for kind in (None, '', 'mail', 'secret plan.docx', ['drive_not_saved'], {'a': 1}):
            self.assertEqual(self.as_(MEENA, self.problems.report, kind)['code'], 'bad_request')
        self.assertNotIn('System Alert', self.db.rows)
        for code in ('secret plan.docx', None, {'a': 'secret'}):
            self.assertEqual(self.as_(MEENA, self.problems.report, 'drive_not_saved', code)['problem'], 'DRIVE-1')
        self.assertNotIn('secret', str(self.db.rows['System Alert']))
        self.assertEqual(self.as_('Guest', self.problems.report, 'drive_not_saved')['code'], 'not_signed_in')

    def test_one_person_cannot_flood_the_inbox(self):
        codes = [self.as_(MEENA, self.problems.report, 'drive_not_saved', 'no-answer') for _ in range(9)]
        self.assertEqual([c.get('code') for c in codes], [None] * 5 + ['too_many'] * 4)
        self.assertEqual(self.row('DRIVE-1')['repeat_count'], 5)
        self.assertTrue(self.as_(RAVI, self.problems.report, 'drive_not_saved', 'no-answer')['ok'], 'the limit is of each person')

    # ---- the administrators

    def test_the_calls_change_something_only_by_post(self):
        for name in ('report', 'take', 'give_back', 'solve'):
            self.assertEqual(getattr(self.problems, name).methods, ['POST'], name)

    def test_only_an_administrator_whose_account_is_on(self):
        self.help_()
        self.db.rows['User'][ADMIN]['enabled'] = 0
        for user in (MEENA, 'Guest', ADMIN):
            for call, args in ((self.problems.take, ()), (self.problems.give_back, ()), (self.problems.solve, ('x',))):
                self.assertEqual(self.as_(user, call, 'HELP-1', *args)['code'], 'not_allowed', user)
        for bad in (None, '', 'HELP-9', ['HELP-1'], {'problem': 'HELP-1'}):
            self.assertEqual(self.as_(MD, self.problems.take, bad)['code'], 'not_known')

    def test_two_who_press_take_it_at_once_one_has_it(self):
        self.help_()
        found = self.at_once((MD, self.problems.take, ('HELP-1',)), (ADMIN, self.problems.take, ('HELP-1',)))
        self.assertEqual(sorted(each['ok'] for each in found), [False, True])
        lost = next(each for each in found if not each['ok'])
        winner = NAMES[self.row('HELP-1')['taken_by']]
        self.assertEqual((lost['code'], lost['text']), ('taken_by_other', f'{winner} is working on problem HELP-1.'))

    def test_what_each_administrator_reads(self):
        self.help_()
        self.assertEqual(self.shown('HELP-1', MD), {'number': 'HELP-1', 'state': 'open', 'text': 'Problem HELP-1: Meena could not help Ravi.'})
        self.as_(MD, self.problems.take, 'HELP-1')
        self.assertEqual(self.shown('HELP-1', ADMIN), {'number': 'HELP-1', 'state': 'other', 'text': 'MD is working on problem HELP-1.'})
        self.assertEqual(self.shown('HELP-1', MD)['state'], 'mine')

    def test_give_back(self):
        self.help_()
        self.as_(MD, self.problems.take, 'HELP-1')
        self.assertEqual(self.as_(ADMIN, self.problems.give_back, 'HELP-1')['code'], 'not_yours')
        self.assertTrue(self.as_(MD, self.problems.give_back, 'HELP-1')['ok'])
        self.assertEqual(self.shown('HELP-1', ADMIN)['state'], 'open')
        self.assertTrue(self.as_(ADMIN, self.problems.take, 'HELP-1')['ok'])

    def test_solved_needs_a_cause_and_tells_the_persons(self):
        self.help_()
        self.help_(person=RAVI)
        self.help_(person=MD)
        self.assertEqual(self.as_(MD, self.problems.solve, 'HELP-1', 'x')['code'], 'not_yours', 'nobody took it')
        self.as_(MD, self.problems.take, 'HELP-1')
        self.assertEqual(self.as_(ADMIN, self.problems.solve, 'HELP-1', 'x')['code'], 'not_yours')
        for cause in (None, '', ' \n\t ', ['x']):
            self.assertEqual(self.as_(MD, self.problems.solve, 'HELP-1', cause)['code'], 'cause_missing')
        self.assertEqual(self.as_(MD, self.problems.solve, 'HELP-1', 'x' * 141)['code'], 'cause_too_long')
        self.assertEqual(self.told(), [])
        self.assertTrue(self.as_(MD, self.problems.solve, 'HELP-1', 'The line\nwas wrong ')['ok'])
        self.assertEqual((self.row('HELP-1')['status'], self.row('HELP-1')['cause']), ('Resolved', 'The line was wrong'))
        self.assertEqual(self.told(), [(MEENA, 'Problem HELP-1 is solved.'), (RAVI, 'Problem HELP-1 is solved.')])
        for call, args in ((self.problems.take, ()), (self.problems.solve, ('x',)), (self.problems.give_back, ())):
            self.assertEqual(self.as_(MD, call, 'HELP-1', *args)['code'], 'solved')
        self.assertEqual(len(self.told()), 2)

    # ---- the reminder

    def later(self, minutes):
        self.at += datetime.timedelta(minutes=minutes)
        self.as_('Administrator', self.problems.remind)

    def test_not_taken_is_told_again_once(self):
        self.help_()
        self.later(59)
        self.assertIsNone(self.row('HELP-1').get('reminded_at'))
        self.row('HELP-1')['_seen'] = json.dumps([MD])
        self.later(1)
        at = self.row('HELP-1')['reminded_at']
        self.assertEqual((self.shown('HELP-1', MD)['text'], self.shown('HELP-1', MD)['state']), ('Nobody has taken problem HELP-1 yet.', 'open'))
        self.assertIsNone(self.row('HELP-1')['_seen'], 'unread again')
        self.later(300)
        self.assertEqual(self.row('HELP-1')['reminded_at'], at, 'once')

    def test_the_setting_says_when_and_a_taken_one_is_left_alone(self):
        self.setting = 10
        self.help_('a')
        self.help_('b')
        self.as_(MD, self.problems.take, 'HELP-1')
        self.later(10)
        self.assertEqual([bool(self.row(n).get('reminded_at')) for n in ('HELP-1', 'HELP-2')], [False, True])

    def test_who_is_no_administrator_any_more_does_not_keep_it(self):
        self.help_()
        self.as_(MD, self.problems.take, 'HELP-1')
        self.roles[MD] = []
        self.later(5)
        self.assertEqual(self.shown('HELP-1', ADMIN)['state'], 'open')

    def test_the_job_is_on_and_the_fields_are_there(self):
        hooks = (ROOT / APP / 'admin_alerts/hooks.py').read_text(encoding='utf-8')
        self.assertIn(f'"{APP}.admin_alerts.problems.remind"', hooks)
        kept = json.loads((ROOT / APP / 'admin_alerts/doctype/system_alert/system_alert.json').read_text(encoding='utf-8'))
        fields = {field['fieldname']: field for field in kept['fields']}
        source = (ROOT / APP / 'admin_alerts/problems.py').read_text(encoding='utf-8')
        for name in ('problem', 'fault', 'earlier', 'people', 'waiting_since', 'reminded_at', 'taken_by', 'taken_at', 'cause'):
            self.assertIn(name, fields)
            self.assertIn(f"'{name}'", source)
        self.assertEqual(fields['problem'].get('unique'), 1, 'the database refuses a second one as well')
        self.assertEqual(set(kept['field_order']), set(fields))

    def test_the_screens_say_only_the_agreed_words(self):
        page = (ROOT / APP / 'www/admin_alerts.html').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'<button[^>]*>([^<]*)</button>', page), ['Take it', 'Solved'])
        script = (ROOT / APP / 'public/team_tasks/inbox.js').read_text(encoding='utf-8')
        self.assertIn("button('Take it'", script)
        self.assertIn("button('Solved'", script)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_inbox_offers_take_it_or_solved_with_a_cause(self):
        script = (ROOT / APP / 'public/team_tasks/inbox.js').read_text(encoding='utf-8')
        part = script[script.index('  function problemLine('):script.index('  function drawInform(')]
        run = '''
let typing = false; const sent = [], onProblem = (call, body) => sent.push([call, body]);
const el = (tag, cls, text) => ({tag, text, kids: [], on: {}, value: '', focused: 0, focus() { this.focused++; }, setAttribute() {},
  addEventListener(name, f) { this.on[name] = f; }, append(...k) { this.kids.push(...k); }});
''' + part + '''
const look = state => problemLine({problem: {number: 'HELP-4', state}}, el('div')).kids.slice(1);
const open = look('open'), mine = look('mine'), other = look('other');
open[0].on.click();
mine[1].on.click();                       // no cause yet: nothing is sent
mine[0].value = 'The line'; mine[0].on.input(); mine[1].on.click();
console.log(JSON.stringify({open: open.map(k => k.text), mine: mine.map(k => k.text || k.tag), other: other.length, sent, typing, focused: mine[0].focused}));
'''
        done = subprocess.run(['node', '-e', run], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {
            'open': ['Take it'], 'mine': ['input', 'Solved'], 'other': 0, 'typing': True, 'focused': 1,
            'sent': [['take', {'problem': 'HELP-4'}], ['solve', {'problem': 'HELP-4', 'cause': 'The line'}]]})


if __name__ == '__main__':
    unittest.main()
