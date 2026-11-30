"""Sync of a field attendance phone's offline face captures, and the rules the server keeps (P135).

* **Sync** (`sync`): the phone sends its offline captures (the photo it matched on, its result: the recognised
  worker and score, or the supervisor's picked name, or a worker marked by hand; the time and the place) and the
  failed face checks it made offline. The server checks every capture again with the same model and the same photo
  preparation (face_offline.recheck): "agrees" is recorded and submitted in the supervisor's name, as a face capture
  the server matched; "disagrees", a pick the SOP sends on, a worker marked by hand and anything older than a day
  wait in the project manager's face queue (Field Face Capture, `face_queue_pending`). A capture keeps its ID, an
  offline attempt its ID, and the whole sync its request ID (request_log.once): a sync sent twice counts nothing
  twice.
* **Re-registration request** (`request_reregistration`): the worker's supervisor or engineer, with a reason, only
  when the rule of three failed attempts is met; the project manager approves the new registration
  (`face_registration_decide`); the old face stays in use until then.
* **Supervisor watch** and **mark by hand**: alerts and notices, without face data.
"""
import hashlib
import re

import frappe
from frappe.utils import add_days, add_to_date, get_datetime, now_datetime

from erpnext_drive_integrations.custom_hr import domain, face, face_attempts, face_crowd, face_offline, face_phone, face_queue
from erpnext_drive_integrations.custom_hr import face_service, request_log, service
from erpnext_drive_integrations.custom_hr.access import require_site, require_user, site_access, supervised_users

QUEUE = 'Field Face Capture'
REREGISTRATION = 'Field Face Reregistration'
MAX_CAPTURES = 20
MAX_ATTEMPTS = 500
ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
refuse = face_service.refuse
REASONS = {
    'server_disagrees': 'The phone and the server disagree.',
    'other_worker_recognised': 'Another registered worker was recognised, and a different name was picked.',
    'does_not_resemble': 'The photo does not resemble the picked worker.',
    'pick_blocked': 'Picking this worker is blocked until the face is registered again.',
    'marked_by_hand': 'Marked by hand on the phone.',
    'older_than_a_day': 'Taken offline more than a day ago.',
    'no_clear_face': 'No single clear face in the photograph.',
    'not_recorded': 'Recognised, but not recorded by the attendance rules.',
}


def sync(device_id, captures=None, attempts=None, request_id=None, complete=True):
    """`complete`: false on every batch of a sync but the last, so the server knows when everything the phone held
    before this sync has arrived (offline attempts must lie after that moment)."""
    face_service.require_enabled()
    user = require_user()
    started = now_datetime()
    phone = face_phone.contact(device_id, user, sync=True)
    face_phone.require_allowed(phone)
    captures = captures if isinstance(captures, list) else [] if captures in (None, '') else None
    attempts = attempts if isinstance(attempts, list) else [] if attempts in (None, '') else None
    if captures is None or attempts is None or len(captures) > MAX_CAPTURES or len(attempts) > MAX_ATTEMPTS:
        refuse(f'Send at most {MAX_CAPTURES} captures and {MAX_ATTEMPTS} attempts in one sync, as lists.',
               'sync_too_large')
    complete = complete not in (False, 0, '0', 'false', 'False')
    return request_log.once('face_sync', request_id, lambda: _sync(phone, user, captures, attempts, started, complete))


def _sync(phone, user, captures, attempts, started=None, complete=True):
    limits = face_service.all_rules()
    touched = set()
    # Offline attempts must lie after the last complete sync (or the phone's registration): a phone cannot date
    # failures back into the past it already reported (review of #218).
    floor = phone.get('synced_up_to') or phone.get('attested_at')
    attempt_results = [_attempt(item, user, limits, touched, floor) for item in attempts]
    room = max(limits['capture_per_hour'] - frappe.db.count(QUEUE, {'captured_by': user, 'source': 'Phone sync',
                                                                    'creation': ['>', add_to_date(now_datetime(), hours=-1)]}),
               0)
    model = face_service.engine() if captures else None
    capture_results = []
    for item in captures:
        if room <= 0 and not _known(item):
            capture_results.append({'capture_id': _cid(item), 'result': 'refused', 'code': 'limit_reached'})
            continue
        result = _guarded(item, user, phone, limits, model, touched)
        room -= 1 if result.get('name') and not result.get('repeated') else 0  # only a stored capture uses the room
        capture_results.append(result)
    standing = [face_attempts.standing(e, limits) for e in sorted(touched)]
    for item in standing:
        face_attempts.note_pick_block(item['employee'], item)
    if complete and started:
        frappe.db.set_value(face_phone.PHONE, phone.name, 'synced_up_to', started, update_modified=False)
    return {'captures': capture_results, 'attempts': attempt_results, 'standing': standing,
            'version': face_phone.current_version(), **face_phone.answer_state(phone, limits)}


def _cid(item):
    value = item.get('capture_id') if isinstance(item, dict) else None
    return value if isinstance(value, str) and ID.fullmatch(value) else None


def _known(item):
    cid = _cid(item)
    return bool(cid and frappe.db.exists(QUEUE, {'capture_id': cid}))


def _guarded(item, user, phone, limits, model, touched):
    """One capture; a refusal of this one capture does not undo the others (savepoint)."""
    frappe.db.savepoint('face_sync_capture')
    try:
        return _capture(item, user, phone, limits, model, touched)
    except (frappe.ValidationError, frappe.PermissionError) as error:
        frappe.db.rollback(save_point='face_sync_capture')
        response = getattr(frappe.local, 'response', {})
        code = response.pop('code', None) or 'capture_invalid'
        frappe.clear_messages()
        return {'capture_id': _cid(item), 'result': 'refused', 'code': code, 'message': str(error)[:300]}


def own_worker(site, user, employee, shift=None):
    """The worker is one this person may record at this site, as online (face_service.recordable): their own team or
    the team they verify. Checked before anything of the worker is counted or answered (review of #218)."""
    return bool(site and employee and employee in face_service.recordable(site, user, [employee], shift))


def _attempt(item, user, limits, touched, floor=None):
    """One failed face check the phone made offline: {attempt_id, employee, device_at, clock_offset_s}. It counts
    towards "mark by hand" only: with no photo the server could check, it never counts towards re-registration
    (review of #218)."""
    if not isinstance(item, dict) or not isinstance(item.get('attempt_id'), str) or not ID.fullmatch(item['attempt_id']):
        return {'attempt_id': None, 'result': 'refused', 'code': 'capture_invalid'}
    attempt_id, employee = item['attempt_id'], item.get('employee')
    site = face_service.worker_site(employee) if isinstance(employee, str) else None
    if not own_worker(site, user, employee):
        return {'attempt_id': attempt_id, 'result': 'refused', 'code': 'not_your_worker'}
    try:
        device_at = get_datetime(item.get('device_at')) if item.get('device_at') else None
        at, _, _ = face_offline.offline_time(now_datetime(), device_at, item.get('clock_offset_s', 0), device_at,
                                             limits['days_without_contact_wipe'] + 1)
        face_offline.after_last_sync(at, get_datetime(floor) if floor else None)
    except (domain.RuleError, ValueError, TypeError) as error:
        return {'attempt_id': attempt_id, 'result': 'refused', 'code': getattr(error, 'code', 'capture_invalid')}
    written = face_attempts.record(employee, face_offline.FAILED_CHECK, at, False, 'Phone sync', user, site=site,
                                   attempt_id=attempt_id)
    touched.add(employee)
    if written:
        _mark_by_hand_notice(employee, site, user, limits)
    return {'attempt_id': attempt_id, 'result': 'counted' if written else 'already counted'}


def _capture(item, user, phone, limits, model, touched):
    if not isinstance(item, dict):
        refuse('A capture is not valid.', 'capture_invalid')
    capture_id = _cid(item)
    if not capture_id:
        refuse('Missing capture identifier.', 'capture_invalid')
    known = frappe.db.get_value(QUEUE, {'capture_id': capture_id}, ['name', 'captured_by'], as_dict=True)
    if known:  # the same capture sent again
        if known.captured_by != user:
            refuse('This capture identifier is already used.', 'capture_invalid', frappe.PermissionError)
        return dict(_result(frappe.get_doc(QUEUE, known.name)), repeated=True)
    claim = face_service.checked(face_offline.phone_claim, item)
    if not frappe.db.exists('Employee', claim['employee']) or (
            claim['recognised'] and not frappe.db.exists('Employee', claim['recognised'])):
        refuse('The capture names an employee who does not exist.', 'capture_invalid')
    site = require_site(item.get('site'))
    if not (site_access(site.name, 'Supervisor', user) or supervised_users(site.name, user)):
        refuse('You cannot record attendance at this site.', 'not_allowed', frappe.PermissionError)
    if domain.flag(item.get('mock_location')):
        return made_up_location(site, claim, capture_id, user)
    if not own_worker(site.name, user, claim['employee'], item.get('shift')):
        # Nothing of another team's worker is counted or answered (review of #218).
        refuse('You cannot record this worker here.', 'not_your_worker', frappe.PermissionError)
    passed = face_service.live_step_passed(site.name, item.get('live_step'))
    photo = service.decode_photo(item.get('photo'))
    points = face_service.points_for(item.get('photo'), photo, item.get('points'))
    lat, lon, accuracy = service.fail_rule(
        domain.validate_location, item.get('latitude'), item.get('longitude'), item.get('accuracy_m'),
        site.latitude, site.longitude, float(site.radius_m or 0), float(site.maximum_accuracy_m or 200))
    offline = bool(item.get('offline', True))
    now = now_datetime()
    device_at = moment_of(item.get('device_captured_at')) if offline else None
    if offline:
        captured_at, gps_time, old = face_service.checked(
            face_offline.offline_time, now, device_at, item.get('clock_offset_s', 0),
            moment_of(item.get('gps_captured_at')), limits['days_without_sync_stop'] + 1)
    else:
        captured_at, gps_time = service.moment(item, with_gps=True)
        old = False
    details = service.shift_details(site, item.get('shift'), captured_at)
    doc = frappe.get_doc(dict(doctype=QUEUE, state='Needs review', source='Phone sync', face_phone=phone.name,
                              site=site.name, shift=details['name'], attendance_date=details['attendance_date'],
                              captured_by=user, captured_at=captured_at, capture_id=capture_id, latitude=lat,
                              longitude=lon, accuracy_m=accuracy, gps_captured_at=gps_time, live_step_passed=passed,
                              captured_offline=1 if offline else 0,
                              device_captured_at=device_at,
                              clock_offset_s=int(item.get('clock_offset_s') or 0) if offline else 0,
                              claimed_employee=claim['employee'], phone_how=claim['how'],
                              phone_score=claim['picked_score'] if claim['how'] == 'picked' else claim['score']))
    face_queue._save(doc)
    face_queue.keep_photo(doc, photo)

    server, probe = _server_view(photo, model, claim['employee'], limits, points)
    doc.alignment = server.get('alignment')  # which points the re-check lined the face up on (P135)
    before = face_attempts.standing(claim['employee'], limits) if claim['how'] == 'picked' else None
    verdict = face_offline.recheck(claim, server, limits, pick_blocked=bool(before and before['pick_blocked']))
    if old and verdict['record']:
        verdict.update(record=False, to_pm=True, reason='older_than_a_day')
    if server.get('note') and not verdict['record']:
        verdict['reason'] = server['note']
    doc.decision, doc.server_score, doc.result = server.get('decision'), server.get('score'), verdict['result']
    doc.employee = None
    doc.candidates = '[]'
    doc.hr_told = 1 if verdict['hr'] else 0

    if verdict['pick']:
        face_attempts.record(claim['employee'], face_offline.PICK, captured_at, verdict['failed_attempt'], 'Phone sync',
                             user, site=site.name, attempt_id=f'{capture_id}:pick', capture=doc.name, probe=probe,
                             outcome=verdict['outcome'], score=server.get('score'))
        if verdict['failed_attempt']:
            face_attempts.record(claim['employee'], face_offline.FAILED_CHECK, captured_at, True, 'Phone sync', user,
                                 site=site.name, attempt_id=f'{capture_id}:check', capture=doc.name,
                                 outcome=verdict['outcome'], score=server.get('score'))
    touched.add(claim['employee'])

    if verdict['record']:
        frappe.db.savepoint('face_sync_record')
        try:
            doc.entry = face_queue._record(doc, claim['employee'], matched=verdict['chosen_by'] == 'matched',
                                           choice=(verdict['chosen_by'], server.get('score')))
            doc.state, doc.employee = 'Matched', claim['employee']
            if verdict['clears']:  # only a recognition that was recorded clears the failed attempts
                face_attempts.clear(claim['employee'], captured_at)
            face_queue._drop_photo(doc)
            if verdict['adaptive'] and probe is not None:
                face_service.add_adaptive(claim['employee'], probe, captured_at, limits)
        except (frappe.ValidationError, frappe.PermissionError) as error:
            frappe.db.rollback(save_point='face_sync_record')
            getattr(frappe.local, 'response', {}).pop('code', None)
            frappe.clear_messages()
            verdict.update(to_pm=True, reason='not_recorded')
            doc.note = face_queue.rules.join_notes(f'Recognised, but not recorded: {error}')
    doc.reason = verdict['reason'] if doc.state == 'Needs review' else None
    doc.note = face_queue.rules.join_notes(doc.note or '', REASONS.get(doc.reason or '', '') if doc.state ==
                                           'Needs review' else '')
    face_queue._save(doc)
    if doc.state == 'Needs review':
        face_queue.tell_approvers(doc, user)
    if verdict['hr']:
        face_service.tell(face_service.hr_managers(), 'A face capture needs HR: another worker was recognised',
                          QUEUE, doc.name, skip=user)
    if verdict['pick']:
        after_pick(user, site.name, claim['employee'], face_attempts.standing(claim['employee'], limits), False)
    return _result(doc)


def moment_of(value):
    """A time the phone sent, or None; text that is no time refuses this one capture with a code (review of #218),
    never the whole sync."""
    if value in (None, ''):
        return None
    try:
        return get_datetime(value)
    except Exception:
        refuse('A time in this capture is not valid.', 'capture_invalid')


def made_up_location(site, claim, capture_id, user):
    """A capture whose phone marked the location as made up (P136, the same rule as every team mark): not stored, not
    recorded, and nothing of it counts (attempts, picks, self-update). The site's approvers and the attendance
    managers get the team path's note from the same background job, queued now (not after a commit) and once per
    capture ID, so a sync sent again does not repeat it. Only this capture is refused; the rest of the sync goes on."""
    key = f'custom_hr:face-sync-mock:{capture_id}'
    if not frappe.cache.get_value(key):
        frappe.cache.set_value(key, 1, expires_in_sec=7 * 24 * 3600)
        frappe.enqueue('erpnext_drive_integrations.custom_hr.service.note_made_up_location', queue='short',
                       enqueue_after_commit=False, site=site.name, employee=claim['employee'], user=user, team=True)
    try:
        domain.refuse_made_up(True)
    except domain.RuleError as error:
        return {'capture_id': capture_id, 'result': 'refused', 'code': error.code, 'message': str(error)[:300]}
    return {'capture_id': capture_id, 'result': 'refused', 'code': 'mock_location'}


def _server_view(photo, model, worker, limits, points=None):
    """The server's own reading of the photo against every registered worker (the phone's search), and against the
    capture's worker. Never raises for the photo itself: a photo the engine cannot read waits for a person. With the
    phone's five points, the face is lined up on them when they are usable (`alignment` says which were used); the
    decision is still the server's reading, never the phone's score."""
    try:
        probe, live, alignment = face_service.examine_aligned(model, photo, points)
    except ValueError:
        return {'decision': 'none', 'employee': None, 'score': None, 'note': 'no_clear_face'}, None
    except Exception:
        frappe.log_error(title='Face re-check of a synced capture failed')
        return {'decision': 'none', 'employee': None, 'score': None, 'note': 'no_clear_face'}, None
    model_id = str(model.model_id)
    active = face_service.active_templates(model_id)
    roster = {e: t['registration'] + t['adaptive'] for e, t in active.items()}
    if not roster:
        return ({'decision': 'none', 'employee': None, 'score': None, 'live': live, 'alignment': alignment},
                face.normalise(probe))
    unit = face.normalise(probe, len(next(iter(roster.values()))[0]))
    # The margin over the next worker and over the synthetic strangers, as the phone measures it (owner, 1 December).
    result = face.identify(unit, roster, limits, live=live, strangers=face_crowd.strangers(unit, model_id))
    theirs = active.get(worker)
    return {'decision': result['decision'], 'employee': result['employee'], 'live': result.get('live'),
            'alignment': alignment,
            'score': round(face.worker_score(unit, roster[worker]), 4) if theirs else None,
            'registration_score': round(face.worker_score(unit, theirs['registration']), 4) if theirs else None}, unit


def _result(doc):
    return {'capture_id': doc.capture_id, 'name': doc.name, 'result': doc.result, 'state': doc.state,
            'entry': doc.entry, 'employee': doc.employee, 'reason': doc.reason}


# ---------- after a pick: the pick block, the supervisor watch ----------

def after_pick(user, site, employee, standing_now, hr_told):
    """The notices that follow a picked name (online or synced): the project manager when picking that worker is
    now blocked, and the supervisor watch."""
    if standing_now['pick_blocked'] and standing_now['picks'] == standing_now['picks_limit']:
        face_service.tell(face_service.site_approvers(site), 'Picking a worker by name is now blocked until the face is '
                          'registered again', 'Employee', employee, skip=user)
    watch(user, site)


def watch(user, site):
    """Picked names above the setting's percent of the supervisor's team in the last 7 days: HR, the project manager
    and the admin are alerted, once a week per supervisor. No face data and no worker in the text."""
    limits = face_service.all_rules()
    since = add_days(now_datetime(), -7)
    picks = frappe.db.count(face_attempts.LOG, {'recorded_by': user, 'kind': face_offline.PICK, 'at': ['>=', since]})
    team = frappe.db.count('Field Worker Assignment', {'supervisor': user})
    if not team:
        team = len(set(frappe.get_all('Field Worker Assignment', filters={'supervisor': ['in', supervised_users(site, user)
                                                                                         or ['']]}, pluck='employee')))
    if not face_offline.watch_exceeded(picks, team, limits['supervisor_watch_percent']):
        return False
    week = face_offline.week_key(now_datetime())
    key = f'custom_hr:face-watch:{user}:{week}'
    if frappe.cache.get_value(key):
        return False
    frappe.cache.set_value(key, 1, expires_in_sec=8 * 24 * 3600)
    percent = round(picks * 100 / team)
    text = (f'Supervisor {user} picked names for {picks} face captures in the last 7 days, {percent} % of a team of '
            f'{team} (the watch line is {limits["supervisor_watch_percent"]} %). Look into it this week.')
    face_service.tell(face_service.hr_managers() + face_service.site_approvers(site),
                      'Supervisor watch: many picked names this week', 'User', user, skip=user)
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({
                'key': f'face-watch:{week}:{hashlib.sha256(user.encode()).hexdigest()[:12]}', 'severity': 'warning',
                'title': 'Supervisor watch: many picked names this week', 'detail': text,
                'link': '/app/field-face-attempt?kind=pick'}))
    except Exception:  # the inbox is the admin's; the notices above already reached HR and the project manager
        frappe.log_error(title='Supervisor watch alert not raised')
    return True


def _mark_by_hand_notice(employee, site, user, limits):
    standing_now = face_attempts.standing(employee, limits)
    if standing_now['mark_by_hand'] and standing_now['failed_checks_recent'] == standing_now['failed_checks_limit']:
        face_service.tell(face_service.site_approvers(site), 'A worker is marked by hand after failed face checks',
                          'Employee', employee, skip=user)


# ---------- re-registration ----------

def request_reregistration(employee, reason, request_id=None):
    face_service.require_enabled()
    return request_log.once('face_reregistration_request', request_id, lambda: _request(employee, reason))


def _request(employee, reason):
    user = require_user()
    site, supervisor = face_service.worker_site(employee), face_service.worker_supervisor(employee)
    own = bool(site and supervisor and ((supervisor == user and site_access(site, 'Supervisor', user))
                                        or supervisor in supervised_users(site, user)))
    if not own:
        refuse('Only the worker’s own supervisor or engineer can ask for a re-registration.', 'not_your_worker',
               frappe.PermissionError)
    reason = str(reason or '').strip()
    if not 10 <= len(reason) <= 300:
        refuse('Give the reason for the re-registration in 10 to 300 characters.', 'reregistration_reason')
    if not frappe.db.exists(face_service.ENROLMENT, {'employee': employee, 'templates': ['is', 'set']}):
        refuse('This worker has no registered face to register again.', 'not_registered')
    known = frappe.db.get_value(REREGISTRATION, {'employee': employee, 'state': ['in', ['Open', 'Registered']]},
                                ['name', 'state'], as_dict=True)
    if known:
        return {'request': known.name, 'state': known.state, 'already_asked': True}
    limits = face_service.all_rules()
    standing_now = face_attempts.standing(employee, limits)
    if not standing_now['reregistration_open']:
        frappe.local.response['standing'] = standing_now
        refuse(f'Re-registration opens after {limits["reregistration_attempts"]} failed attendance attempts within '
               f'{limits["reregistration_days"]} days, the last at least {limits["reregistration_min_hours"]} hour(s) '
               f'after the first. So far: {standing_now["attempts"]}.', 'reregistration_not_open')
    doc = frappe.get_doc(dict(doctype=REREGISTRATION, employee=employee, site=site, state='Open', requested_by=user,
                              requested_at=now_datetime(), reason=reason, attempts=standing_now['attempts'],
                              employee_name=frappe.db.get_value('Employee', employee, 'employee_name')))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    face_service.tell(face_service.site_approvers(site), 'A face re-registration was asked for', REREGISTRATION,
                      doc.name, skip=user)
    return {'request': doc.name, 'state': doc.state, 'standing': standing_now}


def worker_standing(employee):
    """Where one worker stands, for their supervisor, engineer, project manager, HR or the manager."""
    face_service.require_enabled()
    user = require_user()
    site, supervisor = face_service.worker_site(employee), face_service.worker_supervisor(employee)
    if not (face_service.is_manager(user) or face_service.is_hr(user) or face_service.may_enrol(user, site, supervisor)):
        refuse('You cannot see this worker.', 'not_your_worker', frappe.PermissionError)
    return face_attempts.standing(employee, face_service.all_rules())
