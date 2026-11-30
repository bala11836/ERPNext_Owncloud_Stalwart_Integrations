"""Framework-independent rules of face attendance on the phone, offline (P135; MD's decisions, confirmed by the owner
on 30 November 2026). The services (`face_phone.py`, `face_sync.py`) apply them; the tests run them on plain values.

* **Failed attempts and re-registration:** re-registration opens after `reregistration_attempts` failed attendance
  attempts within `reregistration_days`, the last at least `reregistration_min_hours` after the first; tries within
  `attempt_window_minutes` of an attempt's first try are that one attempt. A recognition the server confirms clears
  the count; a confirmed re-registration starts the worker afresh.
* **Picked names** (the supervisor picks the worker when the face was not recognised): the photo against the picked
  worker decides, by the SOP's table: a match is accepted; "resembles" (from `resembles_floor` up to the match line)
  is accepted and counted as a failed attempt; below the floor it goes to the project manager; when the phone or the
  server recognised another registered worker, it goes to the project manager and HR. After `picks_before_block`
  picks for one worker without re-registration, picking that worker is blocked.
* **Mark by hand:** `failed_checks_mark_by_hand` failed checks of one worker within `failed_checks_minutes`.
* **The server's re-check of a synced capture:** "agrees" (recorded) or "disagrees" (to the project manager's face
  queue). A picked name never changes a face; a strong, live match the server confirms is added as a self-update
  template, up to `adaptive_templates`, the oldest replaced first; the registration's templates are never touched.
* **Supervisor watch:** picked names above `supervisor_watch_percent` of the team in a week.
"""
import math
from datetime import timedelta

from erpnext_drive_integrations.custom_hr.domain import CLOCK_TOLERANCE, GPS_FRESHNESS, OFFLINE_LIMIT, RuleError

# The codes every face refusal carries (P135, like attendance's `service.stop` codes), so the app can tell them apart
# without reading the sentence. `face_api.CODES` lists them for the app; API.md says what each one means.
CODES = (
    'face_off', 'engine_off', 'engine_failed', 'no_clear_face', 'not_live', 'live_step_missing', 'live_step_failed',
    'live_step_invalid', 'angles_missing', 'not_same_person', 'duplicate_face', 'face_blocked', 'photos_invalid',
    'agreement_not_accepted', 'identity_not_checked', 'not_allowed', 'not_active_employee', 'limit_reached',
    'phone_not_attested', 'phone_not_registered', 'phone_revoked', 'face_part_not_granted', 'attestation_not_configured',
    'challenge_expired', 'phone_key_unsupported', 'reregistration_not_open', 'reregistration_reason',
    'hr_identity_check_needed', 'pick_blocked', 'mark_by_hand', 'not_your_worker', 'deletion_reason',
    'not_registered', 'sync_too_large', 'capture_invalid', 'file_not_found', 'override_reason', 'decision_invalid',
    'settings_invalid', 'clock_invalid', 'time_needed', 'time_future', 'offline_too_old', 'location_needed',
    'location_old', 'mock_location', 'reregistration_needs_photo', 'attestation_list_stale', 'attempt_too_old',
    'employment_not_ended', 'unblock_reason', 'lift_reason', 'refused',
)
DELETION_REASONS = {'employment_ended': 'Employment ended', 'wrong_face': 'Wrong face found'}

# Kinds of failure on the server's attempt log.
FAILED_CHECK = 'failed_check'   # a face check of a worker that did not reach the match line
PICK = 'pick'                   # a picked name (each one is also counted for the pick block)
PICK_OUTCOMES = ('match', 'resembles', 'no_match', 'other_worker')


def deletion_reason(value):
    """The code of the only two reasons a face is deleted for (owner, 30 November 2026); the label is accepted too."""
    text = str(value or '').strip()
    for code, label in DELETION_REASONS.items():
        if text in (code, label):
            return code
    raise RuleError('A face is deleted only because the employment ended or a wrong face was found: send '
                    '"employment_ended" or "wrong_face".', 'deletion_reason')


def deletion_allowed(code, hr_or_pm, status, relieving_date, today):
    """Who may delete a face for which reason (the SOP): "Wrong face found" only HR, the Field Attendance Manager or
    the project manager of the worker's site; "Employment ended" only when it has: the employee is no longer Active,
    or their relieving date has come."""
    if code == 'wrong_face' and not hr_or_pm:
        raise RuleError('Only HR or the project manager can record a wrong face. Tell them; they check it in person.',
                        'not_allowed')
    if code == 'employment_ended' and status == 'Active' and not (relieving_date and relieving_date <= today):
        raise RuleError('The employment has not ended: the employee is still active and has no relieving date that '
                        'has come.', 'employment_not_ended')


# ---------- which registration an enrolment is ----------

PM_ONLY_KINDS = ('reregistration', 'after_deletion')


def registration_kind(existing_model, current_model, awaiting, pending_kind, open_request, pending_request,
                      deleted_before):
    """(kind, request) of a new face enrolment, or RuleError.

    kind: None (a first registration, or again after the face model changed: used at once), 'reregistration' (only
    with a request; the project manager confirms), 'after_deletion' (a rehire or after a wrong face; HR registers,
    the project manager confirms), 'look_alike' (a twin waiting). A registration that is still waiting keeps its
    kind when it is registered again: a re-registration stays a re-registration with its request and its checks,
    never a plain second registration (review of #218)."""
    if existing_model is None:
        return ('after_deletion' if deleted_before else None), None
    if str(existing_model) != str(current_model):
        return None, None
    if awaiting and pending_kind == 'reregistration':
        if not pending_request:
            raise RuleError('This re-registration has lost its request. Ask for it again.', 'reregistration_not_open')
        return 'reregistration', pending_request
    if awaiting and pending_kind in ('after_deletion', 'look_alike'):
        return pending_kind, None
    if not open_request:
        raise RuleError('This worker’s face is registered. It can be registered again only after three failed '
                        'attendance attempts, when the supervisor or engineer has asked for it.',
                        'reregistration_not_open')
    return 'reregistration', open_request


def reregistration_photos_check(probes, best_score, match_line):
    """A re-registration needs at least one photo of a failed attempt the server checked, and the new face must reach
    the match line against those photos, so the person who failed is the person registered again."""
    if not probes:
        raise RuleError('A re-registration needs a photo of a failed attempt that the server checked. Take the '
                        'worker’s photo at attendance and send it (it goes to the project manager), then ask again.',
                        'reregistration_needs_photo')
    if best_score < match_line:
        raise RuleError('The new face does not look like the photos that failed. Register the worker who failed, '
                        'in person.', 'not_same_person')


# ---------- failed attempts ----------

def after_last_sync(at, floor):
    """An offline attempt must lie after the phone's last complete sync (or its registration): what the phone held
    then it has sent, so it cannot add failures dated before (review of #218)."""
    if floor is not None and at < floor - CLOCK_TOLERANCE:
        raise RuleError('This attempt is dated before the phone’s last complete sync.', 'attempt_too_old')


def list_fresh(fetched_at, now, max_days):
    """Google's revocation list may be used only when it exists and is no older than `max_days` (never fail open)."""
    return fetched_at is not None and now - fetched_at <= timedelta(days=max_days)


def later(moment, current):
    """True when `moment` moves a "cleared at" forward (never back)."""
    return current is None or moment > current


def attempt_starts(times, window_minutes):
    """The start of each attempt: tries within `window_minutes` of an attempt's first try belong to that attempt."""
    window = timedelta(minutes=window_minutes)
    starts = []
    for moment in sorted(times):
        if not starts or moment - starts[-1] >= window:
            starts.append(moment)
    return starts


def standing(now, failures, picks, checks, rules, cleared_at=None, reset_at=None, requested=False):
    """Where one worker stands, for the supervisor's screen and the server's rules.

    `failures`: times of failed attempts (failed checks and picks that did not match); `picks`: times of picked
    names; `checks`: times of failed face checks (for "mark by hand"); `cleared_at`: the last recognition the server
    confirmed; `reset_at`: the last confirmed (re-)registration. Times are on the server's clock."""
    since = now - timedelta(days=rules['reregistration_days'])
    for moment in (cleared_at, reset_at):
        if moment and moment > since:
            since = moment
    counted = [t for t in failures if since < t <= now + CLOCK_TOLERANCE]
    starts = attempt_starts(counted, rules['attempt_window_minutes'])
    window = timedelta(minutes=rules['attempt_window_minutes'])
    span = timedelta(hours=rules['reregistration_min_hours'])
    needed = rules['reregistration_attempts']
    opened = len(starts) >= needed and starts[-1] - starts[0] >= span
    next_counts_at = starts[-1] + window if starts and now < starts[-1] + window else None
    earliest = None
    if not opened and starts:
        # The attempt that could open it: it must count as a new attempt and come late enough after the first.
        earliest = max(next_counts_at or now, starts[0] + span)
    picked = [t for t in picks if not reset_at or t > reset_at]
    recent = [t for t in checks if now - timedelta(minutes=rules['failed_checks_minutes']) <= t <= now + CLOCK_TOLERANCE]
    return {
        'attempts': len(starts), 'attempts_needed': needed, 'reregistration_open': opened,
        'next_counts_at': next_counts_at, 'next_counts_in_minutes': minutes_until(now, next_counts_at),
        'reregistration_earliest_at': None if opened else earliest,
        'first_attempt_at': starts[0] if starts else None,
        'picks': len(picked), 'picks_limit': rules['picks_before_block'],
        'pick_blocked': len(picked) >= rules['picks_before_block'],
        'failed_checks_recent': len(recent), 'failed_checks_limit': rules['failed_checks_mark_by_hand'],
        'mark_by_hand': len(recent) >= rules['failed_checks_mark_by_hand'],
        'reregistration_requested': bool(requested),
    }


def minutes_until(now, moment):
    if not moment or moment <= now:
        return 0
    return int(math.ceil((moment - now).total_seconds() / 60))


# ---------- picked names ----------

def pick_outcome(score, rules, other_worker=False):
    """The SOP's table for a picked name: 'match', 'resembles', 'no_match' or 'other_worker'."""
    if other_worker:
        return 'other_worker'
    if score is not None and score >= rules['match_line']:
        return 'match'
    if score is not None and score >= rules['resembles_floor']:
        return 'resembles'
    return 'no_match'


# THE ONE PLACE for the open question to the owner (P135, 30 November 2026): the SOP's list says "every picked name
# counts as a failed attempt", its table says a pick that matches is simply accepted. Built: a pick that matches is
# NOT a failed attempt (it still counts towards the pick block, like every pick). Set True to count it too.
MATCHING_PICK_IS_A_FAILED_ATTEMPT = False


def pick_effect(outcome):
    """(accepted, to the project manager, HR told too, counted as a failed attempt)."""
    return {'match': (True, False, False, MATCHING_PICK_IS_A_FAILED_ATTEMPT), 'resembles': (True, False, False, True),
            'no_match': (False, True, False, True), 'other_worker': (False, True, True, False)}[outcome]


def score_number(value, what='score'):
    """A phone's score: None, or a finite number from -1 to 1."""
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        raise RuleError(f'The phone\'s {what} is invalid.', 'capture_invalid')
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise RuleError(f'The phone\'s {what} is invalid.', 'capture_invalid')
    if not math.isfinite(number) or not -1.0 <= number <= 1.0:
        raise RuleError(f'The phone\'s {what} is invalid.', 'capture_invalid')
    return round(number, 4)


def face_state(face, waiting):
    """The phone's face state of a worker: 'registered' (a face in use), 'waiting' (a registration waits for its
    confirmation, whether or not an older face is still in use) or 'none'."""
    if waiting:
        return 'waiting'
    return 'registered' if face == 'enrolled' else 'none'


def phone_points(value):
    """The five points the phone aligned the face on (P135), as [[x, y] x 5] in the pixels of the photo as sent (after
    its EXIF orientation): the eye on the picture's left, the other eye, the nose tip, the mouth corners left and
    right. None when not sent; anything else malformed is refused. Whether they are used is the server's decision
    (face_auraface.phone_points_usable)."""
    if value in (None, ''):
        return None
    if isinstance(value, str):
        import json
        try:
            value = json.loads(value)
        except ValueError:
            raise RuleError('The face points are not valid.', 'capture_invalid')
    try:
        points = [[float(x), float(y)] for x, y in value]
    except (TypeError, ValueError):
        raise RuleError('The face points are not valid.', 'capture_invalid')
    if len(points) != 5 or not all(math.isfinite(v) and 0 <= v <= 20000 for p in points for v in p):
        raise RuleError('The face points are not valid.', 'capture_invalid')
    return points


def scale_points(points, sent_size, used_size):
    """The phone's points moved from the photo as sent to the photo the server reads (decode_photo makes it at most
    1280 pixels on the long side)."""
    if not points or not sent_size or not used_size or not sent_size[0] or not sent_size[1]:
        return None
    sx, sy = used_size[0] / sent_size[0], used_size[1] / sent_size[1]
    return [[x * sx, y * sy] for x, y in points]


def phone_claim(item):
    """What the phone says about one synced capture, checked: how the worker was chosen and who.

    `phone`: {"recognised": employee or null, "score": number, "picked": employee or null, "picked_score": number,
    "by_hand": employee or null, "live": number or null, "model_id": text}. Exactly one of recognised (without a
    pick), picked or by_hand names the worker the attendance is for."""
    phone = item.get('phone') if isinstance(item, dict) else None
    if not isinstance(phone, dict):
        raise RuleError('Each capture needs the phone\'s result.', 'capture_invalid')
    allowed = {'recognised', 'score', 'picked', 'picked_score', 'by_hand', 'live', 'model_id'}
    if set(phone) - allowed:
        raise RuleError('The phone\'s result has unknown fields.', 'capture_invalid')

    def employee(key):
        value = phone.get(key)
        if value in (None, ''):
            return None
        if not isinstance(value, str) or len(value) > 140:
            raise RuleError('The phone\'s result names an invalid employee.', 'capture_invalid')
        return value

    recognised, picked, by_hand = employee('recognised'), employee('picked'), employee('by_hand')
    if picked and by_hand:
        raise RuleError('A capture is either a picked name or marked by hand.', 'capture_invalid')
    if not (recognised or picked or by_hand):
        raise RuleError('Say which worker the capture is for.', 'capture_invalid')
    model_id = str(phone.get('model_id') or '')[:140]
    how = 'by_hand' if by_hand else 'picked' if picked else 'recognised'
    return {'how': how, 'employee': by_hand or picked or recognised, 'recognised': recognised,
            'score': score_number(phone.get('score')), 'picked_score': score_number(phone.get('picked_score'), 'pick score'),
            'live': score_number(phone.get('live'), 'live-face reading') if phone.get('live') is not None else None,
            'model_id': model_id}


def recheck(claim, server, rules, pick_blocked=False):
    """The server's verdict on one synced capture.

    `server`: {"decision": 'match'|'uncertain'|'none', "employee": the server's match or None, "score": the server's
    score of the photo against the capture's worker, "registration_score": the same against the registration's
    templates only, "live": the live-face chance or None}.

    Returns {result: 'agrees'|'disagrees'|'by_hand', record: bool, chosen_by, score, to_pm, hr, reason, failed_attempt,
    pick, clears, adaptive}. `record` means the attendance is recorded without the project manager."""
    worker, score = claim['employee'], server.get('score')
    out = {'result': 'disagrees', 'record': False, 'chosen_by': None, 'score': score, 'to_pm': True, 'hr': False,
           'reason': 'server_disagrees', 'failed_attempt': False, 'pick': False, 'clears': False, 'adaptive': False,
           'outcome': None}
    server_other = server.get('decision') == 'match' and server.get('employee') not in (None, worker)
    if claim['how'] == 'by_hand':
        out.update(result='by_hand', chosen_by='by_hand', reason='marked_by_hand', hr=server_other)
        return out
    if claim['how'] == 'recognised':
        if server.get('decision') == 'match' and server.get('employee') == worker:
            # Strong and live: above the match line plus the margin, a measured live face, and above the match line
            # against the registration's own templates too, so self-updates can never drift away from the person
            # who was registered.
            live = server.get('live')
            strong = (score is not None and score >= rules['match_line'] + rules['match_margin']
                      and live is not None and live >= rules['live_ok']
                      and (server.get('registration_score') or -1) >= rules['match_line'])
            out.update(result='agrees', record=True, chosen_by='matched', to_pm=False, reason=None, clears=True,
                       adaptive=bool(strong))
        else:
            out.update(hr=server_other, reason='other_worker_recognised' if server_other else 'server_disagrees')
        return out
    # A picked name.
    out.update(pick=True, chosen_by='picked')
    other = server_other or bool(claim['recognised'] and claim['recognised'] != worker)
    outcome = pick_outcome(score, rules, other)
    accepted, to_pm, hr, failed = pick_effect(outcome)
    phone_outcome = pick_outcome(claim['picked_score'], rules, bool(claim['recognised'] and claim['recognised'] != worker))
    phone_accepted = pick_effect(phone_outcome)[0]
    out.update(outcome=outcome, failed_attempt=failed, hr=hr)
    if pick_blocked:
        out.update(reason='pick_blocked', failed_attempt=False)
        return out
    if accepted and phone_accepted:
        out.update(result='agrees', record=True, to_pm=False, reason=None)
    elif not accepted and not phone_accepted:
        out.update(result='agrees', reason={'no_match': 'does_not_resemble', 'other_worker': 'other_worker_recognised'}
                   [outcome])
    else:
        out.update(reason='server_disagrees' if accepted else {'no_match': 'does_not_resemble',
                                                                'other_worker': 'other_worker_recognised'}[outcome])
    return out


# ---------- self-update templates ----------

def add_adaptive(adaptive, template, at, limit):
    """The self-update templates with one more: at most `limit`, the oldest replaced first. `adaptive` is a list of
    {"at": text, "template": [numbers]}; the registration's templates are not in it and never change here."""
    if limit <= 0:
        return []
    items = sorted(list(adaptive or []), key=lambda row: str(row.get('at')))
    items.append({'at': str(at), 'template': list(template)})
    return items[-limit:]


# ---------- supervisor watch ----------

def watch_exceeded(picks, team_size, percent):
    """True when a supervisor's picked names in a week pass `percent` of their team."""
    return team_size > 0 and picks * 100 > percent * team_size


def week_key(moment):
    year, week, _ = moment.isocalendar()
    return f'{year}-w{week:02d}'


# ---------- time of an offline capture ----------

def offline_time(now, device_time, clock_offset_s, gps_time, max_days):
    """(captured_at, gps_time, older_than_a_day) on the server's clock, for a capture synced later.

    The same correction as an offline team capture (domain.corrected_time), but accepted up to `max_days` (the
    phone stops face marking after `days_without_sync_stop` days): a capture older than the usual one day is never
    recorded alone, it goes to the project manager."""
    if isinstance(clock_offset_s, bool) or not isinstance(clock_offset_s, (int, float)) or \
            not math.isfinite(clock_offset_s) or abs(clock_offset_s) > timedelta(days=max_days).total_seconds():
        raise RuleError('The phone clock difference is invalid. Connect once and try again.', 'clock_invalid')
    if device_time is None:
        raise RuleError('An offline capture needs the time it was taken.', 'time_needed')
    captured_at = device_time + timedelta(seconds=clock_offset_s)
    if captured_at > now + CLOCK_TOLERANCE:
        raise RuleError('The capture time is in the future. Check the phone clock and try again.', 'time_future')
    if captured_at < now - timedelta(days=max_days):
        raise RuleError(f'Offline captures older than {max_days} days are no longer accepted.', 'offline_too_old')
    if gps_time is None:
        raise RuleError('Capture a fresh GPS location.', 'location_needed')
    gps_time = gps_time + timedelta(seconds=clock_offset_s)
    if abs(captured_at - gps_time) > GPS_FRESHNESS:
        raise RuleError('The location is older than five minutes. Fetch it again.', 'location_old')
    return captured_at, gps_time, captured_at < now - OFFLINE_LIMIT


# ---------- what the phone is told ----------

def phone_limits(rules):
    """The numbers the phone applies offline, from the settings (one match line for phone and server)."""
    keys = ('match_line', 'match_margin', 'resembles_floor', 'reregistration_attempts', 'reregistration_days',
            'reregistration_min_hours', 'attempt_window_minutes', 'picks_before_block', 'failed_checks_mark_by_hand',
            'failed_checks_minutes', 'days_without_sync_stop', 'days_without_contact_wipe', 'capture_per_hour',
            'identify_per_hour')
    out = {key: rules[key] for key in keys}
    out.update(live_ok=rules['live_ok'], live_floor=rules['live_floor'])
    return out


def phone_state(granted, revoked, last_contact, now, rules):
    """{face_part, wipe, ...} for every answer to a field attendance phone. A phone whose face part was taken away
    (the role ended, the phone revoked) wipes at this contact."""
    return {'face_part': bool(granted and not revoked), 'wipe': bool(revoked or not granted),
            'stop_marking_after_days': rules['days_without_sync_stop'],
            'wipe_after_days': rules['days_without_contact_wipe'], 'server_now': str(now),
            'last_contact': str(last_contact) if last_contact else None}
