"""custom-hr: the server's re-check of a synced face capture runs in the background (P158 point 6(b), the developer's
S11 on #225).

face_sync answers at once: each capture is stored as `Checking` and one background job (frappe.enqueue on the
`short` queue, after the request commits; no scheduler needed) reads the stored photo with the same model and rules
and decides it once. A failed job is tried again; after RECHECK_TRIES the capture waits for the project manager with
no suggestion (`server_check_failed`) and the admin is alerted. Captures whose job was lost are queued again by a
five-minute sweep and at the person's own syncs. The services run for real with Frappe and the records faked (the
harness of test_custom_hr_face_rules.py); the live part runs on the test site.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_custom_hr_face_rules import Base, Doc, NOW, Refused, Row, rules  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
JOB = 'erpnext_drive_integrations.custom_hr.face_sync.recheck_capture'


class Recheck(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import face_phone, face_queue, handshake
        cls.m.phone, cls.m.queue, cls.m.handshake = face_phone, face_queue, handshake

    def capture(self, state='Checking', **values):
        claim = {'employee': 'EMP-1', 'recognised': 'EMP-1', 'how': 'recognised', 'score': 0.7, 'picked_score': None}
        return Doc(dict(name='FFC-1', capture_id='c' * 20, state=state, captured_by='sup@x', site='SITE-1',
                        captured_at=NOW, claimed_employee='EMP-1', reason=None, note='', check_tries=0,
                        phone_claim=json.dumps({'claim': claim, 'app_version': '1.4.0'}), phone_points=None,
                        taken_long_ago=0, entry=None, employee=None, result=None), **values)

    def test_one_job_per_capture_and_try_after_the_request_commits(self):
        self.m.sync.queue_recheck('FFC-1')
        self.m.sync.queue_recheck('FFC-1', 2)
        (m1, kw1), (m2, kw2) = self.frappe.queued
        self.assertEqual((m1, kw1['name'], kw1['queue'], kw1['enqueue_after_commit'], kw1['deduplicate']),
                         (JOB, 'FFC-1', 'short', True, True))
        self.assertEqual((kw1['job_id'], kw2['job_id']), ('face-recheck-FFC-1-0', 'face-recheck-FFC-1-2'))

    def test_a_capture_already_decided_is_not_touched_again(self):
        f, sync = self.frappe, self.m.sync
        f.db.get_value = lambda *a, **k: Row(state='Matched', captured_by='sup@x', check_tries=0)
        self.patch(sync, '_decide', lambda doc: self.fail('decided twice'))
        self.assertEqual(sync.recheck_capture('FFC-1'), 'done')
        f.db.get_value = lambda *a, **k: None
        self.assertEqual(sync.recheck_capture('FFC-1'), 'done', 'a capture that is gone')

    def test_the_job_locks_the_capture_and_decides_it_in_the_supervisors_name(self):
        f, sync = self.frappe, self.m.sync
        seen, users = [], []
        f.db.get_value = lambda doctype, name, fields, **k: seen.append(k.get('for_update')) or Row(
            state='Checking', captured_by='other@x', check_tries=0)
        f.set_user = users.append
        f.get_doc = lambda doctype, name: self.capture()
        self.patch(sync, '_decide', lambda doc: doc)
        self.assertEqual(sync.recheck_capture('FFC-1'), 'decided')
        self.assertEqual((seen, users), ([True], ['other@x']))

    def test_a_failure_is_tried_again_then_goes_to_the_project_manager_with_an_alert(self):
        f, sync, q = self.frappe, self.m.sync, self.m.queue
        tries = {'n': 0}
        f.db.get_value = lambda *a, **k: Row(state='Checking', captured_by='sup@x', check_tries=tries['n'])
        f.set_user = lambda user: None
        doc = self.capture()
        f.get_doc = lambda doctype, name: doc
        self.patch(sync, '_decide', lambda doc: (_ for _ in ()).throw(RuntimeError('model crashed')))
        saved, told, alerts = [], [], []
        self.patch(q, '_save', lambda d: saved.append(dict(d)) or d)
        self.patch(q, 'tell_approvers', lambda d, user: told.append(user))
        self.patch(self.m.phone, 'alert', lambda key, title, detail, **k: alerts.append(key))
        for expected in ('retry', 'retry'):
            self.assertEqual(sync.recheck_capture('FFC-1'), expected)
            tries['n'] += 1
        self.assertEqual([kw['job_id'] for _, kw in f.queued], ['face-recheck-FFC-1-1', 'face-recheck-FFC-1-2'])
        self.assertEqual(saved, [], 'still Checking while it is tried again')
        self.assertEqual(sync.recheck_capture('FFC-1'), 'to_pm')
        last = saved[-1]
        self.assertEqual((last['state'], last['reason'], last['suggested_employee'], last['check_tries']),
                         ('Needs review', 'server_check_failed', None, sync.RECHECK_TRIES))
        self.assertIsNone(q.suggestion(Doc(last, source='Phone sync')), 'nothing to approve, only to reject')
        self.assertEqual((last['phone_claim'], last['phone_points']), (None, None), 'kept only until decided')
        self.assertEqual((told, alerts), (['sup@x'], ['face-recheck-failed']))

    def test_the_decision_uses_what_the_sync_kept_and_the_same_rules(self):
        f, sync, fs, q = self.frappe, self.m.sync, self.m.fs, self.m.queue
        doc = self.capture(taken_long_ago=1, phone_points=json.dumps([[1, 2]] * 5))
        file = Row(get_content=lambda: b'jpeg')
        self.patch(q, '_photo_file', lambda d: file)
        self.patch(fs, 'all_rules', lambda: rules())
        self.patch(fs, 'engine', lambda: 'MODEL')
        views = []
        self.patch(sync, '_server_view', lambda photo, model, worker, limits, points: views.append(
            (photo, model, worker, points)) or ({'decision': 'match', 'employee': 'EMP-1', 'score': 0.8}, None))
        decided = []
        self.patch(sync, '_decide_team', lambda d, claim, server, probe, limits: decided.append((claim, server)) or 'ok')
        f.flags = Doc()
        self.assertEqual(sync._decide(doc), 'ok')
        self.assertEqual(views, [(b'jpeg', 'MODEL', 'EMP-1', [[1, 2]] * 5)])
        self.assertEqual(decided[0][0]['how'], 'recognised')
        self.assertEqual(f.flags.get('app_version'), '1.4.0', 'the entry still says which app made it')

    def test_an_older_capture_still_waits_for_the_project_manager(self):
        body = (HR / 'face_sync.py').read_text(encoding='utf-8')
        self.assertIn("if doc.taken_long_ago and verdict['record']:", body)
        self.assertIn("verdict = face_offline.recheck(claim, server, limits, pick_blocked=", body)

    def test_a_capture_without_its_photo_or_claim_fails_and_is_tried_again(self):
        sync, q = self.m.sync, self.m.queue
        self.patch(q, '_photo_file', lambda d: None)
        self.patch(self.m.fs, 'all_rules', lambda: rules())
        with self.assertRaises(ValueError):
            sync._decide(self.capture())

    def test_the_sweep_queues_only_captures_still_checking_after_the_set_minutes(self):
        f, sync = self.frappe, self.m.sync
        asked = []
        f.get_all = lambda doctype, **k: asked.append(k) or [Row(name='FFC-1', check_tries=1)]
        self.assertEqual(sync.sweep_checking('sup@x', 20), 1)
        filters = asked[0]['filters']
        self.assertEqual((filters['state'], filters['captured_by'], filters['modified'][0], asked[0]['limit']),
                         ('Checking', 'sup@x', '<', 20))
        self.assertEqual([kw['job_id'] for _, kw in f.queued], ['face-recheck-FFC-1-1'])
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('"*/5 * * * *": ["erpnext_drive_integrations.custom_hr.face_sync.sweep_checking"]', hooks)
        self.assertIn('sweep_checking(user, 20)', (HR / 'face_sync.py').read_text(encoding='utf-8'),
                      'at every sync too: the test site runs no scheduler')

    def test_the_states_answer_only_the_persons_own_captures(self):
        f, sync = self.frappe, self.m.sync
        self.patch(sync, 'require_user', lambda: 'sup@x')
        self.patch(sync, 'sweep_checking', lambda user, limit: 0)
        self.patch(self.m.fs, 'all_rules', lambda: rules())
        asked = []

        def get_all(doctype, **k):
            asked.append(k['filters'])
            return [Row(name='FFC-1', capture_id='a' * 20)]
        f.get_all = get_all
        f.get_doc = lambda doctype, name: self.capture(capture_id='a' * 20)
        out = sync.capture_states(json.dumps(['a' * 20, 'b' * 20]))
        self.assertEqual(asked[0]['captured_by'], 'sup@x')
        self.assertEqual([(c['capture_id'], c['state']) for c in out['captures']],
                         [('a' * 20, 'Checking'), ('b' * 20, 'unknown')])
        self.assertNotIn('standing', out['captures'][0], 'no standing before the re-check has decided')
        for bad in ('not json', json.dumps(['x'] * 101), json.dumps([1])):
            f.local.response.clear()
            with self.assertRaises(Refused):
                sync.capture_states(bad)

    def test_the_app_version_reaches_an_entry_saved_by_the_job(self):
        h, f = self.m.handshake, self.frappe
        f.flags = Doc(app_version='1.4.0')
        f.get_request_header = lambda name: (_ for _ in ()).throw(RuntimeError('no request'))
        try:
            self.assertEqual(h.app_version(), '1.4.0')
        finally:
            del f.get_request_header
            f.flags = Doc()

    def test_the_capture_record_has_the_checking_state_and_the_kept_fields(self):
        definition = json.loads((HR / 'doctype' / 'field_face_capture' / 'field_face_capture.json')
                                .read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in definition['fields']}
        self.assertEqual(fields['state']['options'].split('\n')[0], 'Checking')
        for name in ('phone_claim', 'phone_points'):
            self.assertTrue(fields[name]['hidden'] and fields[name]['read_only'], name)
        self.assertEqual(fields['check_tries']['fieldtype'], 'Int')
        self.assertIn("'face_capture_states'", (HR / 'face_api.py').read_text(encoding='utf-8').replace(
            'def face_capture_states', "'face_capture_states'"))


if __name__ == '__main__':
    unittest.main()
