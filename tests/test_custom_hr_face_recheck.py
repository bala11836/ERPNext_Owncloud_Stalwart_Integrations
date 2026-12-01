"""custom-hr: the server's re-check of a synced face capture runs in the background (P158 point 6(b), the developer's
S11 on #225), with the fixes of its independent review.

face_sync checks every rule that needs no photo, stores each capture as `Checking` and answers at once. One drain
job per site (`drain_site`, frappe.enqueue on the `short` queue after the request commits; no scheduler needed)
takes every capture that is due there, each with its own lock and commit, reads the stored photo with the same model
and the rules in force when the capture arrived, and decides it once. The try is counted and committed before the
photo is read; after `recheck_tries` the capture waits for the project manager (`server_check_failed`) and the admin
is alerted. A full job queue loses nothing: the sweep queues the job again. The services run for real with Frappe and
the records faked (the harness of test_custom_hr_face_rules.py); the live part runs on the test site.
"""
import json
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_custom_hr_face_rules import Base, Doc, NOW, Refused, Row, rules, session_log  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
DRAIN = 'erpnext_drive_integrations.custom_hr.face_sync.drain_site'
QUEUE = 'Field Face Capture'


class Overloaded(Refused):
    pass


class Harness(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import face_phone, face_queue, handshake
        cls.m.phone, cls.m.queue, cls.m.handshake = face_phone, face_queue, handshake

    def setUp(self):
        super().setUp()
        f = self.frappe
        f.local.face_recheck_queued = None
        f.flags = Doc()
        f.set_user = lambda user: setattr(f.session, 'user', user)
        f.session.user = 'sup@x'
        f.db.is_deadlocked = lambda error: getattr(error, 'deadlock', False)
        f.db.is_timedout = lambda error: False
        f.db.delete = lambda *a, **k: self.deleted.append(a)
        self.deleted, self.saved, self.told, self.alerts = [], [], [], []
        self.patch(self.m.fs, 'all_rules', lambda: rules())
        self.patch(self.m.queue, '_save', lambda doc: self.saved.append(dict(doc)) or doc)
        self.patch(self.m.queue, 'tell_approvers', lambda doc, user: self.told.append(user))
        self.patch(self.m.phone, 'alert', lambda key, title, detail, **k: self.alerts.append(key))
        self.patch(self.m.sync, 'add_to_date', lambda d, hours=0, minutes=0, **k: d + timedelta(hours=hours,
                                                                                               minutes=minutes))

    def kept(self, call):
        """The values written with db.set_value (no version row) for the capture, merged."""
        out = {}
        for args in call:
            if args[0] == QUEUE and isinstance(args[2], dict):
                out.update(args[2])
        return out


# ---------- the sync's part: stored as Checking, one job per site ----------

class Arrival(Harness):
    def setUp(self):
        super().setUp()
        s, fs, svc = self.m.sync, self.m.fs, self.m.service
        self.patch(s, 'require_site', lambda name: Row(name=name, latitude=1, longitude=2, radius_m=100))
        self.patch(s, 'site_access', lambda site, role, user: True)
        self.patch(s, 'own_worker', lambda *a, **k: True)
        self.patch(fs, 'live_step_passed', lambda site, step: 0)
        self.patch(fs, 'points_for', lambda *a: [[1.0, 2.0]] * 5)
        self.patch(fs, 'registered', lambda e: True)
        self.patch(svc, 'decode_photo', lambda photo: b'jpeg')
        self.patch(svc, 'fail_rule', lambda fn, *a: (1, 2, 5))
        self.patch(svc, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift',
                                                                       'attendance_date': '2026-12-01'})
        self.patch(self.m.queue, 'keep_photo', lambda doc, photo: doc.__setitem__('photo', '/private/face.jpg'))
        self.log = session_log('sup@x', 'SITE-1', 5, mark_at=NOW - timedelta(hours=1), employee='EMP-1')
        self.patch(self.m.attempts, 'session_rows', lambda ids: [r for r in self.log if r['attempt_id'] in ids])
        self.recorded, self.used, self.reviewed = [], [], []
        self.patch(self.m.attempts, 'record', lambda *a, **k: self.recorded.append((a, k)) or True)
        self.patch(self.m.attempts, 'use_session', lambda ids, employee, key: self.used.append((list(ids), key)))
        self.patch(s, 'hand_review', lambda user, site: self.reviewed.append((user, site)))
        self.frappe.db.exists = lambda doctype, filters=None, **k: doctype == 'Employee'
        names = iter(f'FFC-{i}' for i in range(1, 100))
        self.frappe.get_doc = lambda values, *a: Doc(values, name=next(names))
        self.frappe.handshake_version = None

    def item(self, phone, cid='c', site='SITE-1', session=None):
        taken = NOW - timedelta(hours=1)
        return dict(capture_id=cid * 20, site=site, shift='Day Shift', photo='x', phone=phone,
                    device_captured_at=str(taken), gps_captured_at=str(taken), clock_offset_s=0,
                    session_attempts=session)

    def sync_one(self, item):
        return self.m.sync._guarded(item, 'sup@x', Row(name='PHONE-1', synced_up_to=NOW - timedelta(days=1)),
                                    rules(match_line=0.5), None, set())

    def test_a_hand_mark_is_stored_checking_counted_once_and_its_rules_kept(self):
        ids = [r['attempt_id'] for r in self.log]
        out = self.sync_one(self.item({'by_hand': 'EMP-1'}, session=ids))
        self.assertEqual((out.get('state'), out['result']), ('Checking', None), 'answered at once, decided later')
        self.assertTrue(all(d['state'] == 'Checking' for d in self.saved))
        self.assertEqual(self.saved[0]['next_check_at'], NOW, 'due at once')
        self.assertEqual(self.used, [(ids, self.recorded[0][1]['attempt_id'])], 'the session is used now')
        (args, kw), = self.recorded
        self.assertEqual((args[1], kw['capture'], kw.get('probe'), kw.get('score')), ('hand', 'FFC-1', None, None),
                         'the hand mark counts now; its face numbers follow from the re-check')
        self.assertEqual(self.reviewed, [('sup@x', 'SITE-1')])
        kept = self.kept(self.frappe.set_values)
        claim = json.loads(kept['phone_claim'])
        self.assertEqual((claim['claim']['how'], claim['limits']['match_line']), ('by_hand', 0.5),
                         'G7: the rules in force when it arrived')
        self.assertEqual(json.loads(kept['phone_points']), [[1.0, 2.0]] * 5)
        self.assertTrue(all('phone_claim' not in d for d in self.saved),
                        'never written through the document, so its history keeps no copy')
        (method, kw), = self.frappe.queued
        self.assertEqual((method, kw['site_name'], kw['queue'], kw['enqueue_after_commit'], kw['deduplicate']),
                         (DRAIN, 'SITE-1', 'short', True, True))

    def test_twenty_captures_at_one_site_queue_one_job(self):
        for cid in 'abcdefghij':
            self.assertEqual(self.sync_one(self.item({'recognised': 'EMP-1', 'score': 0.9}, cid=cid))['state'],
                             'Checking')
        self.sync_one(self.item({'recognised': 'EMP-1', 'score': 0.9}, cid='k', site='SITE-2'))
        self.assertEqual(sorted(kw['site_name'] for _, kw in self.frappe.queued), ['SITE-1', 'SITE-2'])

    def test_a_full_job_queue_refuses_nothing(self):
        def full(method, **kw):
            raise Overloaded('Too many queued background jobs')
        self.patch(self.frappe, 'enqueue', full)
        self.patch(self.m.sync, 'OVERLOADED', Overloaded)
        out = self.sync_one(self.item({'recognised': 'EMP-1', 'score': 0.9}))
        self.assertEqual(out['state'], 'Checking', 'left for the sweep, not refused as capture_invalid')

    def test_the_sync_does_not_build_the_face_engine(self):
        s, fs = self.m.sync, self.m.fs
        self.patch(fs, 'engine', lambda: self.fail('built in the request'))
        configured = []
        self.patch(fs, 'engine_configured', lambda: configured.append(1))
        self.patch(s, '_guarded', lambda *a, **k: {'capture_id': 'c' * 20, 'state': 'Checking'})
        self.patch(self.m.phone, 'answer_state', lambda phone, limits: {})
        self.patch(self.m.phone, 'current_version', lambda: 1)
        self.frappe.db.count = lambda *a, **k: 0
        out = s._sync(Row(name='PHONE-1'), 'sup@x', [{'capture_id': 'c' * 20}], [], NOW, False)
        self.assertEqual((out['captures'][0]['state'], configured), ('Checking', [1]))

    def test_the_engine_check_without_building_it(self):
        fs = self.m.fs
        self.patch(fs, 'config', lambda: {})
        self.assertEqual(self.code(fs.engine_configured), 'engine_off')
        self.patch(fs, 'config', lambda: {'engine': 'erpnext_drive_integrations.custom_hr.face_engine.X'})
        self.assertIsNone(self.code(fs.engine_configured))


# ---------- the job's part ----------

class Job(Harness):
    def capture(self, **values):
        claim = values.pop('claim', {'employee': 'EMP-1', 'recognised': 'EMP-1', 'how': 'recognised', 'score': 0.9,
                                     'picked_score': None})
        base = dict(name='FFC-1', capture_id='c' * 20, state='Checking', captured_by='sup@x', site='SITE-1',
                    captured_at=NOW - timedelta(hours=1), claimed_employee=claim['employee'], reason=None, note='',
                    check_tries=1, face_phone='PHONE-1', taken_long_ago=0, entry=None, employee=None, result=None,
                    phone_claim=json.dumps({'claim': claim, 'app_version': '1.4.0',
                                            'limits': {'match_line': 0.5}}), phone_points=None)
        base.update(values)
        return Doc(base)

    def rows(self, state='Checking', tries=0):
        """db.get_value: the capture's row (locked) in order, then None for anything else."""
        calls = []

        def get_value(doctype, name, fields=None, **k):
            calls.append((doctype, name, k.get('for_update')))
            if doctype == QUEUE and isinstance(fields, list):
                return Row(state=state, captured_by='sup@x', check_tries=tries)
            return None
        self.frappe.db.get_value = get_value
        return calls

    def test_the_try_is_counted_and_committed_before_the_photo_is_read(self):
        f, sync = self.frappe, self.m.sync
        self.rows(tries=0)
        order = []
        f.db.commit = lambda: order.append('commit')
        f.db.set_value = lambda *a, **k: order.append(('set', a[2] if len(a) > 2 else None))
        f.get_doc = lambda doctype, name: self.capture()
        self.patch(sync, '_decide', lambda doc, engine: order.append('decide'))
        self.patch(self.m.sync, 'check_capture', self.m.sync.check_capture)
        # the second read sees the try this job counted
        state = {'n': 0}

        def get_value(doctype, name, fields=None, **k):
            state['n'] += 1
            return Row(state='Checking', captured_by='sup@x', check_tries=0 if state['n'] == 1 else 1)
        f.db.get_value = get_value
        self.assertEqual(sync.check_capture('FFC-1'), 'decided')
        counted = order[0][1]
        self.assertEqual((counted['check_tries'], counted['next_check_at']), (1, NOW + timedelta(minutes=5)),
                         'leased for the stale minutes, times the tries')
        self.assertEqual(order[1:], ['commit', 'decide', 'commit'])

    def test_a_capture_decided_or_taken_by_another_job_is_left_alone(self):
        f, sync = self.frappe, self.m.sync
        self.patch(sync, '_decide', lambda doc, engine: self.fail('decided twice'))
        self.rows(state='Matched')
        self.assertEqual(sync.check_capture('FFC-1'), 'done')
        state = {'n': 0}

        def get_value(doctype, name, fields=None, **k):
            state['n'] += 1
            return Row(state='Checking', captured_by='sup@x', check_tries=0 if state['n'] == 1 else 2)
        f.db.get_value = get_value
        self.assertEqual(sync.check_capture('FFC-1'), 'taken', 'another job counted a try since')

    def test_after_the_tries_it_waits_for_the_project_manager_and_the_admin_is_alerted(self):
        f, sync, q = self.frappe, self.m.sync, self.m.queue
        self.rows(tries=3)
        doc = self.capture(check_tries=3)
        f.get_doc = lambda doctype, name: doc
        self.patch(sync, '_decide', lambda doc, engine: self.fail('no fourth try'))
        self.assertEqual(sync.check_capture('FFC-1'), 'to_pm')
        last = self.saved[-1]
        self.assertEqual((last['state'], last['reason'], last['suggested_employee']),
                         ('Needs review', 'server_check_failed', None))
        self.assertIsNone(q.suggestion(Doc(last, source='Phone sync')), 'nothing to approve, only to reject')
        self.assertEqual(self.kept(f.set_values), {'phone_claim': None, 'phone_points': None})
        self.assertEqual((self.told, self.alerts), (['sup@x'], ['face-recheck-failed']))

    def test_a_failure_is_logged_and_retried_later_a_deadlock_goes_to_frappe(self):
        f, sync = self.frappe, self.m.sync
        state = {'n': 0}

        def get_value(doctype, name, fields=None, **k):
            state['n'] += 1
            return Row(state='Checking', captured_by='sup@x', check_tries=(state['n'] - 1) % 2)
        f.db.get_value = get_value
        f.get_doc = lambda doctype, name: self.capture()
        rolled, logged = [], []
        f.db.rollback = lambda **k: rolled.append(1)
        f.log_error = lambda **k: logged.append(k)
        self.patch(sync, '_decide', lambda doc, engine: (_ for _ in ()).throw(RuntimeError('model crashed')))
        self.assertEqual(sync.check_capture('FFC-1'), 'retry')
        self.assertEqual((len(rolled), len(logged)), (1, 1))
        error = RuntimeError('deadlock')
        error.deadlock = True
        self.patch(sync, '_decide', lambda doc, engine: (_ for _ in ()).throw(error))
        with self.assertRaises(RuntimeError):
            sync.check_capture('FFC-1')

    def test_one_job_drains_the_site_and_hands_over_when_its_time_is_up(self):
        f, sync = self.frappe, self.m.sync
        due = ['FFC-1', 'FFC-2']
        f.db.sql = lambda query, values: [[due.pop(0)]] if due else []
        engines, checked = [], []
        self.patch(sync, 'check_capture', lambda name, engine: checked.append(name) or engines.append(id(engine)))
        self.assertEqual(sync.drain_site('SITE-1'), 'drained')
        self.assertEqual((checked, len(set(engines))), (['FFC-1', 'FFC-2'], 1), 'one engine for the whole job')
        clock = iter([0, 10_000])
        self.patch(sync, 'time', types.SimpleNamespace(monotonic=lambda: next(clock)))
        due[:] = ['FFC-3']
        self.assertEqual(sync.drain_site('SITE-1'), 'more')
        (method, kw), = f.queued
        self.assertTrue(kw['job_id'].endswith('-again'))

    def test_the_due_query_skips_captures_another_job_holds(self):
        f, sync = self.frappe, self.m.sync
        seen = []
        f.db.sql = lambda query, values: seen.append((query, values)) or []
        self.assertIsNone(sync._next_due('SITE-1'))
        query, values = seen[0]
        self.assertIn('FOR UPDATE SKIP LOCKED', query)
        self.assertEqual(values, ('SITE-1', 'Checking', NOW))

    def test_the_decision_uses_the_kept_rules_and_one_engine(self):
        f, sync, fs, q = self.frappe, self.m.sync, self.m.fs, self.m.queue
        self.patch(q, '_photo_file', lambda d: Row(get_content=lambda: b'jpeg'))
        built = []
        self.patch(fs, 'engine', lambda: built.append(1) or 'MODEL')
        views, decided = [], []
        self.patch(sync, '_server_view', lambda photo, model, worker, limits, points: views.append(
            (model, limits['match_line'])) or ({'decision': 'none'}, None))
        self.patch(sync, '_no_longer_marks', lambda doc: False)
        self.patch(sync, '_decide_team', lambda d, claim, server, probe, limits: decided.append(limits) or 'ok')
        engine = {}
        sync._decide(self.capture(), engine)
        sync._decide(self.capture(), engine)
        self.assertEqual((views, len(built)), ([('MODEL', 0.5), ('MODEL', 0.5)], 1))
        self.assertEqual(decided[0]['recheck_tries'], 3, 'a setting added since takes its current value')
        self.assertEqual(f.flags.app_version, '1.4.0', 'the entry still says which app made it')
        self.assertEqual(self.kept(f.set_values), {'phone_claim': None, 'phone_points': None}, 'cleared after')

    def test_without_its_photo_the_capture_fails_and_is_tried_again(self):
        self.patch(self.m.queue, '_photo_file', lambda d: None)
        with self.assertRaises(ValueError):
            self.m.sync._decide(self.capture())

    def decide_team(self, claim, server, **values):
        sync, q, a, fs = self.m.sync, self.m.queue, self.m.attempts, self.m.fs
        locks = self.rows()
        self.records, self.cleared, self.adaptive, self.recorded = [], [], [], []
        self.patch(q, '_record', lambda doc, employee, **k: self.records.append((employee, k)) or 'FAE-1')
        self.patch(q, '_drop_photo', lambda doc: None)
        self.patch(a, 'clear', lambda employee, at: self.cleared.append(employee))
        self.patch(a, 'record', lambda *args, **k: self.recorded.append((args[1], args[3])) or True)
        self.patch(a, 'standing', lambda employee, limits: {'pick_blocked': False, 'employee': employee})
        self.patch(a, 'note_pick_block', lambda employee, standing: None)
        self.patch(sync, 'after_pick', lambda *args: None)
        self.patch(fs, 'add_adaptive', lambda *args: self.adaptive.append(args[0]))
        doc = self.capture(claim=claim, **values)
        out = sync._decide_team(doc, claim, server, [0.1] * 4, rules())
        return out, doc, locks

    def test_a_recognition_the_server_agrees_with_is_recorded_with_the_real_rules(self):
        claim = {'employee': 'EMP-1', 'recognised': 'EMP-1', 'how': 'recognised', 'score': 0.9, 'picked_score': None}
        out, doc, locks = self.decide_team(claim, {'decision': 'match', 'employee': 'EMP-1', 'score': 0.9,
                                                   'registration_score': 0.9, 'live': 0.95})
        self.assertEqual((out['state'], out['entry'], out['result']), ('Matched', 'FAE-1', 'agrees'))
        self.assertEqual((self.cleared, self.adaptive), (['EMP-1'], ['EMP-1']))
        self.assertIn(('Field Face Enrolment', 'EMP-1', True), locks, 'M4: the worker is locked first')
        self.assertTrue(all(d.get('phone_claim') for d in self.saved),
                        'L8: never cleared through the document, so its history keeps no copy')

    def test_an_older_recognition_waits_for_the_project_manager(self):
        claim = {'employee': 'EMP-1', 'recognised': 'EMP-1', 'how': 'recognised', 'score': 0.9, 'picked_score': None}
        out, doc, _ = self.decide_team(claim, {'decision': 'match', 'employee': 'EMP-1', 'score': 0.9,
                                               'registration_score': 0.9, 'live': 0.95}, taken_long_ago=1)
        self.assertEqual((out['state'], out['reason']), ('Needs review', 'older_than_a_day'))
        self.assertEqual(self.records, [])

    def test_a_picked_name_counts_its_pick_from_the_servers_verdict(self):
        claim = {'employee': 'EMP-1', 'recognised': None, 'how': 'picked', 'score': None, 'picked_score': 0.35}
        out, doc, _ = self.decide_team(claim, {'decision': 'none', 'employee': None, 'score': 0.35,
                                               'registration_score': 0.35, 'live': 0.95})
        self.assertIn(('pick', True), self.recorded, 'a pick that only resembles counts as a failed attempt')
        self.assertEqual(out['state'], 'Matched', 'accepted, as before the move to the background')

    def test_a_hand_mark_waits_for_the_project_manager_and_gets_its_face_numbers(self):
        f = self.frappe
        claim = {'employee': 'EMP-1', 'recognised': None, 'how': 'by_hand', 'score': None, 'picked_score': None}
        probes = []
        self.patch(self.m.attempts, 'keep_probe', lambda attempt_id, probe: probes.append(attempt_id))
        calls = self.rows()

        def get_value(doctype, name, fields=None, **k):
            if doctype == 'Field Face Attempt':
                return 'FFA-1' if isinstance(name, dict) else 'k:hand'
            return None
        out, doc, _ = self.decide_team(claim, {'decision': 'match', 'employee': 'EMP-1', 'score': 0.7,
                                               'registration_score': 0.7, 'live': 0.9})
        f.db.get_value = get_value
        self.assertEqual((out['state'], out['reason'], out['result']), ('Needs review', 'marked_by_hand', 'by_hand'))
        self.m.sync._complete_hand_row(doc, [0.1], 0.7)
        self.assertEqual(probes, ['k:hand'])

    def test_a_person_who_became_a_project_manager_since_goes_the_g4_way(self):
        sync, f = self.m.sync, self.frappe
        self.patch(sync, 'project_manager_anywhere', lambda user: True)
        f.get_doc = lambda doctype, name: Row(name=name)
        self.patch(self.m.phone, 'role_withdrawn', lambda phone: False)
        self.assertTrue(sync._no_longer_marks(self.capture()))
        self.assertEqual(self.deleted, [('Field Face Attempt', {'capture': 'FFC-1', 'kind': 'hand'})],
                         'its hand mark no longer counts')
        self.patch(sync, 'project_manager_anywhere', lambda user: False)
        self.assertFalse(sync._no_longer_marks(self.capture()))
        self.patch(self.m.phone, 'role_withdrawn', lambda phone: True)
        self.assertTrue(sync._no_longer_marks(self.capture()), 'the phone lost its face part')


# ---------- the sweep, the state call, and the counts that see captures still being checked ----------

class Around(Harness):
    def test_the_sweep_queues_sites_overdue_by_the_set_minutes_and_never_fails(self):
        f, sync = self.frappe, self.m.sync
        asked = []
        f.get_all = lambda doctype, **k: asked.append(k) or [Row(site='SITE-1'), Row(site='SITE-1'), Row(site='S2')]
        self.assertEqual(sync.sweep_checking('sup@x', 20), 2)
        filters = asked[0]['filters']
        self.assertEqual((filters['state'], filters['captured_by'], filters['next_check_at'][0]),
                         ('Checking', 'sup@x', '<='))
        f.get_all = lambda doctype, **k: (_ for _ in ()).throw(RuntimeError('database gone'))
        self.assertEqual(sync.sweep_checking('sup@x'), 0, 'a sync is never failed by its sweep')
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('"*/5 * * * *": ["erpnext_drive_integrations.custom_hr.face_sync.sweep_checking"]', hooks)

    def test_the_states_answer_only_the_persons_own_and_standing_only_for_their_workers(self):
        f, sync = self.frappe, self.m.sync
        self.patch(sync, 'require_user', lambda: 'sup@x')
        self.patch(sync, 'sweep_checking', lambda user, limit: 0)
        mine = {'flag': True}
        self.patch(sync, 'own_worker', lambda site, user, employee: mine['flag'])
        self.patch(self.m.attempts, 'standing', lambda employee, limits: {'employee': employee})
        asked = []
        f.get_all = lambda doctype, **k: asked.append(k['filters']) or [Row(name='FFC-1', capture_id='a' * 20)]
        f.get_doc = lambda doctype, name: Doc(name='FFC-1', capture_id='a' * 20, state='Matched', site='SITE-1',
                                              claimed_employee='EMP-1', result='agrees', entry='FAE-1')
        out = sync.capture_states(json.dumps(['a' * 20, 'b' * 20]))
        self.assertEqual(asked[0]['captured_by'], 'sup@x')
        self.assertEqual([(c['capture_id'], c['state']) for c in out['captures']],
                         [('a' * 20, 'Matched'), ('b' * 20, 'unknown')])
        self.assertEqual(out['captures'][0]['standing'], {'employee': 'EMP-1'})
        mine['flag'] = False
        self.assertNotIn('standing', sync.capture_states(['a' * 20])['captures'][0], 'moved to another team')
        for bad in ('not json', json.dumps(['x'] * 101), json.dumps([1])):
            with self.assertRaises(Refused):
                sync.capture_states(bad)

    def test_the_state_call_is_post_only(self):
        text = (HR / 'face_api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef face_capture_states(", text)

    def test_a_recognition_still_being_checked_ends_the_run_of_failed_checks(self):
        a, f = self.m.attempts, self.frappe
        asked = []
        self.patch(a, '_enrolment', lambda employee: Row())
        self.patch(a, '_latest', lambda doctype, filters, field: asked.append((doctype, filters)) or (
            NOW - timedelta(minutes=3) if doctype == QUEUE else None))
        self.assertEqual(a.last_recognition('EMP-1', 'sup@x', 'SITE-1', NOW), NOW - timedelta(minutes=3))
        doctype, filters = next(x for x in asked if x[0] == QUEUE)
        self.assertEqual((filters['captured_by'], filters['site'], filters['state'], filters['phone_how']),
                         ('sup@x', 'SITE-1', 'Checking', 'recognised'))

    def test_the_supervisor_review_counts_captures_still_being_checked_as_marks(self):
        f, sync = self.frappe, self.m.sync
        counted = []
        f.db.count = lambda doctype, filters=None: counted.append(doctype) or (18 if doctype == QUEUE else 2)
        self.patch(self.m.attempts, 'hand_count', lambda user, since: 2)
        due = []
        self.patch(sync, 'supervisor_review_due', lambda *a: due.append(a) or True)
        sync.hand_review('sup@x', 'SITE-1')
        self.assertIn(QUEUE, counted)
        self.assertEqual(due[0][3], 20, '2 entries + 18 captures still being checked')
        f.db.count = lambda doctype, filters=None: 0 if doctype == QUEUE else 2
        due.clear()
        sync.hand_review('sup@x', 'SITE-1')
        self.assertEqual(due[0][3], 2, 'without them 2 of 2 would put the supervisor on review')

    def test_the_two_numbers_are_admin_settings_with_ranges(self):
        s = self.m.settings
        for key, expected in (('recheck_tries', (3, 1, 5)), ('recheck_stale_minutes', (5, 2, 30))):
            setting = s.BY_KEY[key]
            self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only), expected + (False,))
        for stored in ({'recheck_tries': 0}, {'recheck_tries': 6}, {'recheck_stale_minutes': 1},
                       {'recheck_stale_minutes': 31}):
            with self.assertRaises(s.SettingError, msg=stored):
                s.resolve(stored)

    def test_the_app_version_reaches_an_entry_saved_by_the_job(self):
        h, f = self.m.handshake, self.frappe
        f.flags = Doc(app_version='1.4.0')
        f.get_request_header = lambda name: (_ for _ in ()).throw(RuntimeError('no request'))
        try:
            self.assertEqual(h.app_version(), '1.4.0')
        finally:
            del f.get_request_header

    def test_the_record_and_the_promotion_step(self):
        definition = json.loads((HR / 'doctype' / 'field_face_capture' / 'field_face_capture.json')
                                .read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in definition['fields']}
        self.assertEqual(fields['state']['options'].split('\n')[0], 'Checking')
        for name in ('phone_claim', 'phone_points'):
            self.assertTrue(fields[name]['hidden'] and fields[name]['read_only'], name)
        self.assertEqual(fields['next_check_at']['fieldtype'], 'Datetime')
        steps = json.loads((ROOT / 'deployment' / 'promotion-map.json').read_text(encoding='utf-8'))['rules'][0]
        self.assertIn('bench migrate with the new image', steps['steps'][0])


if __name__ == '__main__':
    unittest.main()
