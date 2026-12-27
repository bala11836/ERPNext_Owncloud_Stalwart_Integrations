"""The record of what administrators do (P398): `admin_record/`, `tools/admin_record_copy.py`, `/admin-report`.

These fail if an act of an administrator is not written (also when it was refused and undone), if a line holds what was in a
record, if a line can be changed, taken out, cut off or put back without the owner hearing of it, if a log can be deleted, shared
or shortened by anybody but the server, if anybody but the owner sees the report, or if a sentence is not an agreed one.
"""
import datetime
import importlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from owner_site import A, B, OWNER, PERSON, OwnerSite, Row, access, administrators, fake, gates, owner_recovery, owner_rules, ownership

ROOT = Path(__file__).resolve().parents[1]
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: lambda call: call
sys.modules.setdefault('frappe.rate_limiter', limiter)

from erpnext_drive_integrations.admin_record import api, guards, hooks, rules, service  # noqa: E402

sys.path.insert(0, str(ROOT / 'tools'))
import admin_record_copy  # noqa: E402

MONDAY = datetime.date(2026, 12, 21)


def at(day, hour=10, minute=0):
    return datetime.datetime.combine(MONDAY + datetime.timedelta(days=day), datetime.time(hour, minute), datetime.timezone.utc)


def did(kind, day=0, what='other', hour=10, **more):
    return dict({'kind': kind, 'what': what, 'at': at(day, hour)}, **more)


class WhatIsWrittenDown(unittest.TestCase):
    def kind(self, verb, path, form=None, status=200, single=False):
        found = rules.act(verb, path, form or {}, status, lambda _: single)
        return found and (found['kind'], found['what'])

    def test_what_counts_and_as_what(self):
        method = '/api/method/'
        for verb, path, form, status, expected in (
                ('POST', method + 'frappe.desk.form.save.savedocs', {'doc': '{"doctype": "Item", "name": "I1", "secret": "x"}'}, 200, ('change', 'other')),
                ('POST', method + 'frappe.desk.reportview.delete_items', {'doctype': 'Item', 'items': '["a", "b"]'}, 200, ('delete', 'other')),
                ('DELETE', '/api/resource/Item/I1', {}, 202, ('delete', 'other')),
                ('GET', '/api/resource/Salary%20Slip/S1', {}, 200, ('open', 'salary')),
                ('GET', '/api/v2/document/Salary Slip', {}, 200, ('list', 'salary')),
                ('POST', method + 'frappe.desk.reportview.get', {'doctype': 'Salary Slip'}, 200, ('list', 'salary')),
                ('POST', method + 'frappe.desk.reportview.get', {'doctype': 'Item'}, 200, None),
                ('GET', method + 'frappe.desk.form.load.getdoc', {'doctype': 'Version', 'name': 'v'}, 200, ('open', 'records')),
                ('GET', method + 'frappe.desk.form.load.getdoc', {'doctype': 'Employee', 'name': 'e'}, 200, None),
                ('GET', method + 'frappe.desk.form.load.getdoc', {'doctype': 'Employee', 'name': 'e'}, 403, ('refused', 'personnel')),
                ('GET', method + 'frappe.desk.query_report.export_query', {'report_name': 'Salary Register'}, 200, ('export', 'other')),
                ('GET', '/private/files/plan.pdf', {}, 200, ('file', 'other')),
                ('GET', method + 'frappe.utils.file_manager.download_file', {'file_url': '/private/files/a.pdf'}, 200, ('file', 'other')),
                ('POST', '/', {'cmd': 'frappe.client.delete', 'doctype': 'Item', 'name': 'I'}, 200, ('delete', 'other')),
                ('POST', method + 'erpnext_drive_integrations.notifications.api.approval_decide', {}, 200, ('approve', 'other')),
                ('POST', method + 'erpnext_drive_integrations.custom_hr.api.admin_setting_set', {}, 200, ('setting', 'other')),
                ('POST', method + 'frappe.desk.form.save.savedocs', {'doc': '{"doctype": "PC Browser Block", "pass_until": "x"}'}, 200, ('pass', 'other')),
                ('POST', method + 'erpnext_drive_integrations.custom_hr.owner_api.owner_pass_on', {}, 403, ('refused', 'owner')),
                ('POST', method + 'frappe.desk.doctype.system_console.system_console.execute_code', {}, 200, ('console', 'other')),
                ('POST', method + 'frappe.handler.run_doc_method', {'method': 'delete_all', 'dt': 'Item', 'dn': 'I'}, 200, ('delete', 'other')),
                ('POST', method + 'frappe.client.save', {'doc': '{broken'}, 200, ('change', 'other')),
                ('POST', method + 'something.nobody.knows', {}, 200, ('change', 'other')),
                ('POST', method + 'something.nobody.knows', {}, 417, None),
                ('POST', method + 'erpnext_drive_integrations.custom_hr.api.personal_data_read', {}, 200, None),
                ('POST', method + 'frappe.model.utils.user_settings.save', {}, 200, None),
                ('GET', '/app/item', {}, 200, None),
                ('GET', '/app/item', {}, 403, ('refused', 'other'))):
            self.assertEqual(self.kind(verb, path, form, status), expected, (verb, path, form, status))
        self.assertEqual(self.kind('POST', method + 'frappe.client.save', {'doctype': 'System Settings'}, single=True), ('setting', 'other'))

    def test_a_line_names_the_record_and_never_what_is_in_it(self):
        found = rules.act('POST', '/api/method/frappe.desk.form.save.savedocs',
                          {'doc': json.dumps({'doctype': 'Item', 'name': 'I1', 'note': 'the secret'}), 'action': 'Save'}, 200)
        self.assertEqual(found, {'kind': 'change', 'what': 'other', 'call': 'frappe.desk.form.save.savedocs', 'type': 'Item', 'name': 'I1', 'rows': None})
        self.assertEqual(rules.rows({'message': {'keys': ['a'], 'values': [['secret'], ['x']]}}), 2)
        self.assertEqual(rules.rows({'message': {'result': [1, 2, 3]}}), 3)
        self.assertIsNone(rules.rows({'message': 'text'}))

    def test_the_days_kept_never_go_below_the_least(self):
        self.assertEqual([rules.keep_days(v) for v in (None, 1, 179, 180, 400, 99999, '200', True)], [365, 180, 180, 180, 400, 3650, 365, 365])


class TheWeek(unittest.TestCase):
    since = MONDAY - datetime.timedelta(weeks=9)

    def page(self, *acts, since=None):
        return rules.page(list(acts), MONDAY, since or self.since)

    def test_the_agreed_examples_word_for_word(self):
        found = self.page(*[did('approve')] * 6, *[did('pass')] * 2, did('setting'), did('refused', what='owner'),
                          *[did('file', 3)] * 412, *[did('file', -7)] * 20, did('tamper', 3, 'records', 23))
        self.assertEqual(found, {
            'Please ask': ['tried to change the records on Thursday at 23:00. It was refused.'],
            'Unusual': ['downloaded 412 files on Thursday. No reason given.'],
            'Normal': ['6 approvals, 2 passes with a reason, 1 setting changed, 412 files downloaded.'],
            'Refused': ["tried once to open the owner's page."]})
        self.assertEqual(rules.week_text(MONDAY), '21 to 27 December')
        self.assertEqual(rules.week_text(datetime.date(2026, 12, 28)), '28 December to 3 January')

    def test_refused_tries(self):
        self.assertEqual(self.page(*[did('refused', what='salary')] * 2), {'Refused': ['tried twice to open a salary slip.']})
        self.assertEqual(self.page(*[did('refused', what='salary')] * 5), {'Please ask': ['tried 5 times to open salary slips. It was refused.']})
        self.assertEqual(self.page(did('open', 1, 'salary', 23, name='S1'), did('open', 1, 'salary', 23, name='S2')),
                         {'Please ask': ['opened 2 salary slips on Tuesday at 23:00.']}, 'if a door was left open the owner sees it')
        once, again = did('open', 1, 'salary', case='C1'), did('open', 1, 'salary', case='C1')
        found = self.page(once, again)
        self.assertEqual(list(found), ['Normal'], 'one record that was approved')
        self.assertEqual([line.startswith('opened a salary slip on ') for line in found['Normal']], [True], 'one line for each case')
        self.assertTrue(self.page(did('open', 1, 'other', case='C2'))['Normal'][0].startswith('opened a personnel record on '))

    def test_unusual_is_against_the_same_persons_own_weeks(self):
        before = [did('export', -7 * n) for n in range(1, 9)]
        self.assertEqual(self.page(*[did('export')] * 9, *before)['Unusual'], ['exported 9 reports this week. Usually 1.'])
        self.assertNotIn('Unusual', self.page(*[did('export')] * 9, *before * 3), 'three times is not more than three times')
        self.assertNotIn('Unusual', self.page(*[did('export')] * 4))
        self.assertEqual(self.page(did('delete', rows=40), *[did('delete', -7 * n, rows=2) for n in range(1, 9)])['Unusual'],
                         ['deleted 40 records this week. Usually 2.'])
        nights = [did('change', d, hour=h) for d, h in ((0, 23), (1, 2), (2, 23), (4, 4))]   # the first two are one night
        self.assertEqual(self.page(*nights)['Unusual'], ['worked at night on 3 days, between 22:00 and 05:00. Usually never.'])

    def test_too_little_to_compare_judges_nothing(self):
        since = MONDAY - datetime.timedelta(weeks=3)
        self.assertNotIn('Unusual', self.page(*[did('export')] * 50, since=since))
        self.assertEqual(rules.whole_weeks(MONDAY, since), 3)
        self.assertEqual(rules.whole_weeks(MONDAY, since + datetime.timedelta(days=1)), 2)

    def test_the_window_stands_apart_and_is_never_unusual(self):
        found = self.page(*[did('change', window='W1')] * 500, *[did('open', what='salary', window='W1')] * 9, did('refused', what='bank', window='W1'))
        self.assertEqual(found, {'During the migration': ['500 records changed.'], 'Refused': ['tried once to open bank details.']})


class Doc(dict):
    def __init__(self, doctype, before=None, new=False, **values):
        super().__init__(values, doctype=doctype)
        self.before, self.new = before, new

    doctype = property(lambda self: self['doctype'])

    def is_new(self):
        return self.new

    def get_doc_before_save(self):
        return self.before


class Site(OwnerSite):
    """The owner's site with the two tables of the record in SQLite, one transaction like the stand-in's."""

    def setUp(self):
        super().setUp()
        self.start(datetime.datetime(2026, 12, 23, 10, 0))
        self.sqlite = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.sqlite.close)
        common = 'name TEXT PRIMARY KEY, creation, modified, owner, modified_by, sealed TEXT'
        self.sqlite.execute(f'CREATE TABLE `tab{rules.STATE}` ({common})')
        self.sqlite.execute(f'CREATE TABLE `tab{rules.LINE}` ({common}, seq INTEGER, at TEXT, day TEXT, chain TEXT)')
        self.sqlite.execute('BEGIN')
        world, plain = self.world, fake.db.sql

        def sql(query, values=None, **more):
            if 'tabAdmin Record' not in query:
                return plain(query, values, **more)
            return self.sqlite.execute(query.replace('%s', '?').replace(' FOR UPDATE', ''), values or ()).fetchall()

        def end(how, stored):
            def ended(*args, **kwargs):
                self.sqlite.execute(how)
                self.sqlite.execute('BEGIN')
                return stored()
            return ended
        self.logs_kept = Doc('Log Settings', logs_to_clear=[])
        self.windows, stored = {}, fake.get_doc
        fake.local.form_dict, fake.local.db = {}, fake.db
        for patch in (
                mock.patch.object(fake.db, 'sql', sql), mock.patch.object(fake.db, 'commit', end('COMMIT', world.commit)),
                mock.patch.object(fake.db, 'rollback', end('ROLLBACK', world.rollback)),
                mock.patch.object(fake, 'get_doc', lambda *a, **k: types.SimpleNamespace(save=lambda **_: guards.log_settings(self.logs_kept))
                                  if a == ('Log Settings',) else stored(*a, **k)),
                mock.patch.object(fake, 'get_hooks', create=True, side_effect=lambda name: ['window'] if name == 'admin_record_window' else []),
                mock.patch.object(fake, 'get_attr', create=True, side_effect=lambda path: self.windows.get),
                mock.patch.object(fake, 'get_meta', create=True, side_effect=lambda doctype: types.SimpleNamespace(issingle=doctype == 'System Settings'))):
            patch.start()
            self.addCleanup(patch.stop)
        self.make_owner()
        with self.on_server():
            service.setup()
            fake.db.commit()
        self.mails.clear()
        world.notices.clear()

    def start(self, moment):
        before = gates.NOW[0]
        self.addCleanup(lambda: gates.NOW.__setitem__(0, before))
        gates.NOW[0] = moment

    def later(self, **time):
        gates.NOW[0] += datetime.timedelta(**time)

    def request(self, user, verb='POST', path='/api/method/frappe.client.save', form=None, status=200, call=None):
        """One request of this person, ended as Frappe ends it: undone when refused, then the hooks."""
        self.act(user)
        fake.local.form_dict, code = form or {}, None
        fake.local.request = types.SimpleNamespace(method=verb, path=path, headers={})
        if call:
            try:
                call()
            except Exception:  # noqa: BLE001
                status, code = 403, fake.local.response.get('code')
                fake.db.rollback()
        service.after_request(response=types.SimpleNamespace(status_code=status), request=fake.local.request)
        return code

    def lines(self):
        return [dict(service._open(sealed), day=day) for sealed, day in
                self.sqlite.execute(f'SELECT sealed, day FROM `tab{rules.LINE}` ORDER BY seq')]

    def tick(self):
        self.act('Administrator')
        fake.local.request, fake.local.job = None, True
        self.addCleanup(lambda: hasattr(fake.local, 'job') and delattr(fake.local, 'job'))
        service.tick()
        del fake.local.job

    def change(self, query, *values):
        self.sqlite.execute(query, values)
        fake.db.commit()


class TheRecord(Site):
    def test_only_administrators_are_written_down_and_nothing_readable_is_stored(self):
        self.request(PERSON)
        self.request(A, form={'doctype': 'Item', 'name': 'the-hidden-name'})
        line, = self.lines()
        self.assertEqual((line['user'], line['kind'], line['type'], line['name'], line['address']), (A, 'change', 'Item', 'the-hidden-name', '203.0.113.7'))
        stored = str(self.sqlite.execute(f'SELECT * FROM `tab{rules.LINE}`').fetchall())
        for word in (A, 'Item', 'the-hidden-name', '203.0.113.7'):
            self.assertNotIn(word, stored)

    def test_a_refusal_is_written_though_the_request_was_undone_and_only_once(self):
        def guard():
            service.refused(None, 'Salary Slip', 'S1', code='private')
            ownership.refuse('owner_only')
        form = {'doctype': 'Salary Slip', 'name': 'S1'}
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', form, call=guard)
        self.assertEqual([(a['kind'], a['what'], a['name']) for a in self.lines()], [('refused', 'salary', 'S1')])
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', form, call=guard)
        self.assertEqual(len(self.lines()), 1, 'a page that asks by itself')
        self.request(A, 'GET', '/api/method/frappe.desk.form.load.getdoc', dict(form, name='S2'), status=403)
        self.assertEqual(self.lines()[-1]['name'], 'S2')
        self.request(PERSON, 'GET', '/x', call=guard)
        self.assertEqual(len(self.lines()), 2)

    def test_a_session_opened_as_somebody_else_and_the_built_in_account(self):
        self.request('Administrator')
        with mock.patch.object(service, '_behind', return_value=A):
            self.request(PERSON)
        self.assertEqual([(a['user'], a.get('behind')) for a in self.lines()], [('Administrator', None), (PERSON, A)])

    def test_the_window_and_a_single_case_are_marked(self):
        self.windows[A] = 'W1'
        self.request(A)
        self.request(B, call=lambda: service.note('open', 'salary', 'x', 'Salary Slip', 'S1', case='C1'))
        self.assertEqual([(a['user'], a.get('window'), a.get('case')) for a in self.lines()][:2], [(A, 'W1', None), (B, None, 'C1')])

    def test_what_the_database_does_not_take_waits_outside_it(self):
        with mock.patch.object(service, '_write', side_effect=OSError):
            self.request(A)
        fake.flags.read_only = True
        self.request(B)
        fake.flags.read_only = False
        self.assertEqual(self.lines(), [])
        self.tick()
        self.assertEqual([a['user'] for a in self.lines()], [A, B])
        self.tick()
        self.assertEqual(len(self.lines()), 2)

    def test_a_day_is_closed_also_when_nothing_happened(self):
        self.request(A)
        self.later(days=3)
        self.tick()
        self.assertEqual([(a['day'], a['count']) for a in self.lines() if a['kind'] == 'day'],
                         [('2026-12-23', 1), ('2026-12-24', 0), ('2026-12-25', 0)])
        self.assertEqual(service.verify(), [])
        self.assertEqual(self.mails, [])


class TheChain(Site):
    def setUp(self):
        super().setUp()
        for _ in range(3):
            for n in range(3):
                self.request(A, form={'doctype': 'Item', 'name': f'I{n}'})
            self.later(days=1)
            self.tick()
        self.assertEqual((service.verify(), self.mails), ([], []))

    def told(self):
        self.later(days=1)
        self.tick()
        said = [mail[1] for mail in self.mails]
        self.later(days=1)
        self.tick()
        self.assertEqual(len(self.mails), len(said), 'once')
        return said

    def test_a_line_changed_taken_out_or_put_in(self):
        sealed = self.sqlite.execute(f'SELECT sealed FROM `tab{rules.LINE}` WHERE seq=1').fetchone()[0]
        for query, values in ((f'UPDATE `tab{rules.LINE}` SET sealed=? WHERE seq=6', (sealed,)), (f'DELETE FROM `tab{rules.LINE}` WHERE seq=6', ()),
                              (f"UPDATE `tab{rules.LINE}` SET at='2026-12-20 10:00:00' WHERE seq=6", ()),
                              (f"INSERT INTO `tab{rules.LINE}` (name, seq, at, sealed, chain) VALUES ('x', 6, '2026-12-24 10:00:00', ?, 'y')", (sealed,))):
            self.sqlite.execute('SAVEPOINT here')
            self.sqlite.execute(query, values)
            with mock.patch.object(fake.db, 'commit'):
                self.assertTrue([p for p in service.verify() if p.startswith('changed')], query)
            self.sqlite.execute('ROLLBACK TO here')

    def test_the_owner_is_told_once_by_mail_and_in_the_desk(self):
        self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq=6')
        self.assertEqual(self.told(), [rules.TEXTS['changed']])
        self.assertIn((OWNER, rules.TEXTS['changed']), self.world.notices)

    def test_a_whole_day_taken_away(self):
        self.change(f"DELETE FROM `tab{rules.LINE}` WHERE (at LIKE '2026-12-24%' AND day IS NULL) OR day='2026-12-24'")
        self.assertEqual(self.told(), ['The record of 24 December is missing. Call the person who runs the server.'])

    def test_lines_cut_off_at_the_end_with_the_state_put_back(self):
        old = self.sqlite.execute(f'SELECT sealed FROM `tab{rules.STATE}`').fetchone()[0]
        self.request(A, form={'doctype': 'Item', 'name': 'last'})
        self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq=(SELECT MAX(seq) FROM `tab{rules.LINE}`)')
        self.change(f'UPDATE `tab{rules.STATE}` SET sealed=?', old)
        self.assertEqual(self.told(), [rules.TEXTS['changed']], 'the copy outside the database knows')

    def test_everything_emptied(self):
        self.change(f'DELETE FROM `tab{rules.LINE}`')
        self.change(f'DELETE FROM `tab{rules.STATE}`')
        self.assertTrue(self.told())

    def test_a_mail_that_does_not_go_out_is_sent_later(self):
        self.change(f'DELETE FROM `tab{rules.LINE}` WHERE seq=6')
        self.later(days=1)
        with mock.patch.object(owner_recovery, '_send', return_value=False):
            self.tick()
        self.assertEqual(self.mails, [])
        self.later(minutes=10)
        self.tick()
        self.assertEqual([m[1] for m in self.mails], [rules.TEXTS['changed']])

    def test_old_days_go_and_the_chain_still_fits(self):
        with mock.patch.object(service, 'keep_days', return_value=180):
            self.later(days=182)
            self.tick()
            first = self.sqlite.execute(f'SELECT MIN(day) FROM `tab{rules.LINE}`').fetchone()[0]
            self.assertEqual(first, str((gates.NOW[0] - datetime.timedelta(days=181)).date()))
            self.later(days=1)
            self.tick()
        self.assertEqual((service.verify(), self.mails), ([], []))


class TheGuards(Site):
    def refused(self, call, doc, method='validate'):
        self.mails.clear()
        fake.cache.data.clear()   # as after ten minutes
        self.assertEqual(self.request(A, call=lambda: call(doc, method)), 'server_only', doc)
        self.assertEqual(self.lines()[-1]['kind'], 'tamper')
        self.assertIn('Anna tried to change the records about administrators on Wednesday at ', self.mails[0][1])

    def allowed(self, call, doc, method='validate'):
        self.assertIsNone(self.request(A, call=lambda: call(doc, method)))

    def test_many_tries_are_many_lines_and_one_mail(self):
        for n in range(5):
            self.request(A, call=lambda: guards.log_row(Doc('Version', name=f'v{n}'), 'on_trash'))
        self.assertEqual((len(self.lines()), len(self.mails)), (5, 1))

    def test_a_line_of_a_log_stays(self):
        for log in ('Version', 'Access Log', 'Deleted Document', 'Thin Client Web Log', rules.LINE):
            for event in ('validate', 'on_trash', 'before_rename'):
                self.refused(guards.log_row, Doc(log, name='x'), event)
        self.allowed(guards.log_row, Doc('Version', new=True))
        with self.on_server():
            guards.log_row(Doc('Version', name='x'), 'on_trash')

    def test_nobody_opens_a_log_to_more_people_or_changes_its_kind(self):
        for doc in (Doc('Custom DocPerm', parent='Access Log'), Doc('DocShare', share_doctype='Version'), Doc('Custom Field', dt=rules.STATE),
                    Doc('Property Setter', doc_type='Activity Log'), Doc('DocType', name=rules.LINE)):
            self.refused(guards.about_a_log, doc)
            self.refused(guards.about_a_log, doc, 'on_trash')
        self.allowed(guards.about_a_log, Doc('Custom DocPerm', parent='Item'))

    def test_the_history_of_changes_stays_on(self):
        setter = lambda value: Doc('Property Setter', doc_type='Item', property='track_changes', value=value)
        self.refused(guards.history_stays_on, setter('0'))
        self.allowed(guards.history_stays_on, setter('1'))
        self.refused(guards.history_stays_on, setter('1'), 'on_trash')
        self.allowed(guards.history_stays_on, setter('0'), 'on_trash')
        self.refused(guards.history_stays_on, Doc('DocType', before={'track_changes': 1}, name='Mine', track_changes=0))
        self.allowed(guards.history_stays_on, Doc('DocType', before={'track_changes': 0}, name='Mine', track_changes=0))

    def test_the_days_of_a_log(self):
        settings = lambda days, before=None: Doc('Log Settings', before=before, logs_to_clear=[
            Row(ref_doctype='Activity Log', days=days), Row(ref_doctype='Error Log', days=14)])
        fresh = settings(90)
        self.allowed(guards.log_settings, fresh)
        self.assertEqual([r.days for r in fresh['logs_to_clear']], [180, 14], "Frappe's own 90 days are lifted; faults keep theirs")
        self.refused(guards.log_settings, settings(30, fresh))
        self.refused(guards.log_settings, settings('', fresh))
        self.allowed(guards.log_settings, settings(400, fresh))
        self.allowed(guards.log_settings, settings(200, settings(400)))

    def test_every_guard_is_registered_and_exists(self):
        for log in rules.LOGS - {'Log Settings'}:
            self.assertEqual(set(hooks.doc_events[log]), {'validate', 'before_rename', 'on_trash'}, log)
        paths = [p for events in hooks.doc_events.values() for found in events.values() for p in ([found] if isinstance(found, str) else found)]
        paths += hooks.after_request + hooks.after_job + hooks.after_migrate + hooks.scheduler_events['cron']['*/10 * * * *']
        for path in paths:
            module, name = path.rsplit('.', 1)
            self.assertTrue(callable(getattr(importlib.import_module(module), name)), path)
        for asked in ('select * from `tabAdmin Record Line`', 'SELECT 1 FROM "tabAdmin  Record State"'):
            self.assertTrue(owner_rules.SIGN_IN_TABLES.search(asked), 'not through the console, Insights or a report')

    def test_no_role_has_a_right_on_the_record(self):
        for name in ('admin_record_line', 'admin_record_state'):
            stored = json.loads((ROOT / f'erpnext_drive_integrations/admin_record/doctype/{name}/{name}.json').read_text(encoding='utf-8'))
            self.assertEqual(stored['permissions'], [])


class TheReport(Site):
    def owner(self, call, *args, **kwargs):
        self.act(OWNER)
        with mock.patch.object(access, 'is_owner', return_value=True):
            return call(*args, **kwargs)

    def test_nobody_but_the_owner(self):
        for user in (PERSON, A):
            self.assertEqual(self.request(user, 'GET', '/api/method/erpnext_drive_integrations.admin_record.api.report', call=api.report), 'owner_only')
        self.assertEqual([(a['user'], a['kind'], a['what']) for a in self.lines()], [(A, 'refused', 'owner')])
        self.assertEqual(self.mails, [])
        self.assertEqual(self.request(A, call=lambda: api.switch(0)), 'owner_only')
        self.assertEqual(self.mails[0][1], 'Anna tried to change the records about administrators on Wednesday at 10:00. It was refused.')

    def test_off_until_the_owner_turns_it_on_and_the_first_one_on_monday(self):
        self.assertEqual(self.owner(api.report)['text'], rules.TEXTS['off'])
        self.later(days=5)   # Monday, still off
        self.tick()
        self.assertEqual(self.mails, [])
        self.later(days=1)
        self.owner(api.switch, '1')
        self.assertEqual([m[1] for m in self.mails], ['The weekly report was turned on.'])
        self.mails.clear()
        found = self.owner(api.report)
        self.assertEqual((found['on'], found['text'], found['pages']), (True, rules.TEXTS['on_now'], []))
        self.request(A, form={'doctype': 'Item', 'name': 'I1'})
        self.tick()
        self.assertEqual(self.mails, [])
        for _ in range(6):
            self.later(days=1)
            self.tick()
        (_, subject, body), = self.mails
        self.assertEqual(subject, rules.TEXTS['monday'])
        self.assertEqual(body.count('Check number'), 7)
        self.assertRegex(body, r'Record of 29 December: \d+ actions\. Check number [0-9a-f]{12}\.')
        self.assertNotIn('Anna', body)
        found = self.owner(api.report)
        self.assertEqual((found['text'], found['week'], len(found['weeks'])), (None, '2026-12-28', 11))
        anna = next(p for p in found['pages'] if p['title'].startswith('Anna'))
        self.assertEqual(anna, {'title': 'Anna, 28 December to 3 January', 'nothing': None, 'too_little': rules.TEXTS['too_little'],
                                'parts': [{'heading': 'Normal', 'lines': ['1 record changed.']}]})
        bina = next(p for p in found['pages'] if p['title'].startswith('Bina'))
        self.assertEqual(bina['nothing'], 'Nothing was recorded for Bina this week.')

    def test_a_week_that_is_no_week(self):
        with mock.patch.object(service, 'report_on', return_value=True):
            for asked in ('x', '9999-01-01', '2026-12-16'):
                self.assertIn(self.owner(api.report, asked)['week'], ('2026-12-14',), asked)

    def test_the_agreed_texts(self):
        self.assertEqual(rules.TEXTS, {
            'off': 'The weekly report is off. Tell the administrators in writing first, then turn it on.',
            'ask_on': 'Were all administrators told in writing that their actions are recorded?',
            'on_now': 'The weekly report is on. The first one comes on Monday.',
            'nothing': 'Nothing was recorded for {name} this week.',
            'too_little': 'There is too little to compare with yet.',
            'failed': 'The report could not be opened. Try again.',
            'monday': 'The weekly report on the administrators is ready. Open it in the Desk.',
            'numbers': 'Record of {day}: {count} actions. Check number {number}.',
            'tamper': '{name} tried to change the records about administrators on {moment}. It was refused.',
            'missing': 'The record of {day} is missing. Call the person who runs the server.',
            'changed': 'The records about administrators were changed. Call the person who runs the server.',
            'turned_on': 'The weekly report was turned on.', 'turned_off': 'The weekly report was turned off.'})


class TheCopyOutside(Site):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.sent = Path(folder.name), []
        (self.folder / 'config').write_text(json.dumps({'folder': folder.name, 'alert': {}}))

    def get(self, config, after):
        self.act('Guest')
        fake.local.request = types.SimpleNamespace(method='GET', path='/x', headers={})
        with mock.patch.dict(fake.conf, {'admin_record_copy': {'token_sha256': api.hashlib.sha256(b'token').hexdigest()}}), \
                mock.patch.object(fake, 'get_request_header', create=True, return_value='token'):
            return json.loads(json.dumps(api.copy(str(after))))

    def run_copy(self, get=None):
        with mock.patch('builtins.print'):
            return admin_record_copy.main([str(self.folder / 'config')], get or self.get, lambda _, subject, body: self.sent.append(subject),
                                          gates.NOW[0].replace(tzinfo=datetime.timezone.utc))

    def day(self, copy=True):
        self.request(A, form={'doctype': 'Item', 'name': 'I'})
        self.later(days=1)
        self.tick()
        if copy:
            self.assertEqual(self.run_copy(), 0)

    def test_the_token_is_needed(self):
        for known, sent in ((None, 'token'), ({'token_sha256': 'x'}, 'token'), ({'token_sha256': api.hashlib.sha256(b'token').hexdigest()}, 'other'),
                            ({'token_sha256': api.hashlib.sha256(b'').hexdigest()[:63]}, None)):
            with mock.patch.dict(fake.conf, {'admin_record_copy': known}), \
                    mock.patch.object(fake, 'get_request_header', create=True, return_value=sent), self.assertRaises(fake.PermissionError):
                api.copy()

    def test_all_lines_arrive_sealed_and_nothing_is_told(self):
        for _ in range(3):
            self.day()
        held = [json.loads(line) for f in self.folder.glob('*.jsonl') for line in f.read_text().splitlines() if line]
        self.assertEqual([h['seq'] for h in held], list(range(1, 7)))
        self.assertNotIn(A, str(held))
        self.assertEqual(self.sent, [])

    def test_a_missing_day_is_told_though_the_erp_is_silent(self):
        self.day()
        self.later(days=1, hours=3)

        def silent(config, after):
            raise OSError
        for _ in range(3):
            self.run_copy(silent)
        self.assertEqual(self.sent, ['The record of 24 December is missing. Call the person who runs the server.'])

    def test_the_scheduler_of_the_erp_stands_still(self):
        self.day()
        self.later(days=1, hours=3)
        self.request(A)
        self.run_copy()
        self.assertEqual(self.sent, ['The record of 24 December is missing. Call the person who runs the server.'])

    def test_old_lines_changed_lost_or_fewer(self):
        for damage in (f"UPDATE `tab{rules.LINE}` SET sealed='x' WHERE seq=2", f'DELETE FROM `tab{rules.LINE}` WHERE seq=2'):
            with self.subTest(damage):
                self.sent.clear()
                self.day()
                self.change(damage)
                self.run_copy()
                self.run_copy()
                self.assertEqual(self.sent, [admin_record_copy.CHANGED])
                break
        self.sent.clear()
        answer = self.get({}, 0)
        self.run_copy(lambda config, after: dict(answer, last=1, lines=[]))
        self.assertEqual(self.sent, [admin_record_copy.CHANGED])

    def test_a_mail_that_failed_is_sent_at_the_next_run(self):
        self.day()
        self.later(days=1, hours=3)
        with mock.patch('builtins.print') as said:
            def broken(*_):
                raise OSError('mail.internal')
            self.assertEqual(admin_record_copy.main([str(self.folder / 'config')], self.get, broken,
                                                    gates.NOW[0].replace(tzinfo=datetime.timezone.utc)), 1)
            self.assertNotIn('mail.internal', str(said.call_args))
        self.run_copy()
        self.assertEqual(len(self.sent), 1)

    def test_old_files_go_after_the_days_kept(self):
        (self.folder / '2025-01.jsonl').write_text('')
        self.day()
        self.assertFalse((self.folder / '2025-01.jsonl').exists())

    def test_the_sentences_are_the_same_ones(self):
        self.assertEqual((admin_record_copy.MISSING, admin_record_copy.CHANGED), (rules.TEXTS['missing'], rules.TEXTS['changed']))
        self.assertEqual(admin_record_copy.LEAST_DAYS, rules.LEAST_DAYS)


# A page's elements, as much of them as admin_report.html uses.
DOM = """
class El { constructor(t) { this.tag = t; this.kids = []; this.on = null; this._t = ''; }
  set textContent(t) { this._t = t; } get text() { return this._t + this.kids.map(k => k.text).join(' | '); }
  append(...k) { this.kids.push(...k); } replaceChildren(...k) { this.kids = k; } addEventListener(_, f) { this.on = f; }
  all() { return [this, ...this.kids.flatMap(k => k.all())]; } }
const root = new El('main');
globalThis.document = {getElementById: () => root, createElement: t => new El(t)};
const answers = JSON.parse(process.argv[2]), said = [];
globalThis.fetch = async (url, o) => { const a = answers.shift(); said.push(url.split('api.')[1] + (o.body || '')); if (a === null) throw new Error('down'); return {ok: a.ok, json: async () => a.body}; };
const rest = async () => { for (let i = 0; i < 20; i++) await null; said.push(root.text); };
"""


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class ThePage(unittest.TestCase):
    def play(self, answers, presses=()):
        page = (ROOT / 'erpnext_drive_integrations/www/admin_report.html').read_text(encoding='utf-8')
        script = page.split('<script>')[1].split('</script>')[0].replace('{{ csrf_token | tojson }}', '"t"') \
            .replace('{{ failed | tojson }}', json.dumps(rules.TEXTS['failed']))
        steps = ''.join(f'root.all().find(e => e.on && e._t === {json.dumps(p)}).on(); await rest();\n' for p in presses)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'page.js'
            path.write_text(DOM + script + '\n(async () => { await rest();\n' + steps + 'console.log(JSON.stringify(said)); })();', encoding='utf-8')
            done = subprocess.run(['node', str(path), json.dumps(answers)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_off_turn_on_and_back(self):
        off = {'ok': True, 'body': {'message': {'on': False, 'text': rules.TEXTS['off'], 'ask': rules.TEXTS['ask_on']}}}
        on = {'ok': True, 'body': {'message': {'on': True, 'text': rules.TEXTS['on_now'], 'week': 'w', 'weeks': [{'week': 'x', 'title': 'y'}], 'pages': []}}}
        first, asked, back, _, sent, again, now = self.play([off, {'ok': True, 'body': {}}, on], ['Turn on', 'Go back', 'Turn on', 'Yes, turn on'])[1:]
        self.assertEqual(first, rules.TEXTS['off'] + ' | Turn on')
        self.assertEqual(asked, rules.TEXTS['ask_on'] + ' | Yes, turn on | Go back')
        self.assertEqual((back, sent, again), (first, 'switch{"on":1}', 'report'))
        self.assertEqual(now, rules.TEXTS['on_now'] + ' |  | Turn off')

    def test_a_week_an_earlier_one_and_a_failure(self):
        week = {'ok': True, 'body': {'message': {'on': True, 'text': None, 'week': 'a', 'weeks': [{'week': '2026-12-14', 'title': '14 to 20 December'}], 'pages': [
            {'title': 'MD, 21 to 27 December', 'nothing': None, 'too_little': 'Too little.', 'parts': [{'heading': 'Normal', 'lines': ['<b>1 approval.</b>']}]}]}}}
        shown, asked, failed = self.play([week, None], ['14 to 20 December'])[1:]
        self.assertEqual(shown, 'MD, 21 to 27 December | Normal | <b>1 approval.</b> | Too little. | Earlier weeks | 14 to 20 December | Turn off')
        self.assertEqual((asked, failed), ('report?week=2026-12-14', rules.TEXTS['failed'] + ' | Try again'))

    def test_somebody_else_reads_the_refusal(self):
        text = owner_rules.text('owner_only')
        refusal = {'ok': False, 'body': {'code': 'owner_only', '_server_messages': json.dumps([json.dumps({'message': text})])}}
        self.assertEqual(self.play([refusal])[1:], [text])


if __name__ == '__main__':
    unittest.main()
