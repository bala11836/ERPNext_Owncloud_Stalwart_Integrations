"""Device and presence security on a site (P172; owner's decision of 2 December 2026). The rules are in
`presence_rules.py`; the SOPs are `docs/sop/second-devices.md`, `docs/sop/app-key-enrolment-and-rekey.md`,
`docs/sop/promoters-check-in-exemption.md` and `docs/sop/work-from-home.md`; the guide is
`docs/guides/device-and-presence.md`.

**Where it is checked.** Like P118, where a person's own request acts, never on the system's own work (installs,
migrations, patches, the Administrator, background jobs and the scheduler):

* `guard(action)` at the start of every verify, approve and pay call of our own modules (attendance verify, review,
  review_many, hr_confirm, the attendance exception review, face registration confirm, the face queue, team requests,
  phone sign-up, P118's approval_decide, the incident decision), and at every submit of our own (attendance submit);
* the document hooks (`presence_hooks.py`), for every route at once (the Desk, `frappe.client`, REST v1 and v2,
  `run_doc_method`, workflow actions by mail, bulk actions run in the request): a workflow state moved by a decision
  is an approve, a move by a transition marked "Sends for approval" or "Withdraws the request" is a submit; a
  payment document submitted is a pay (`PAY_DOCTYPES`); any other submit is a submit;
* the calls that queue such work for a background job are checked in the request that queues it: Frappe's bulk
  workflow approval, its submission queue, P118's bulk submit and document methods (`entry_points.py`), Data Import
  of payment documents, and an Auto Repeat that would submit payments;
* every request (`check_request`, an `auth_hooks` entry): a suspended person is signed out; a second device's idle
  time, hard cap and the network rule.

**Refusal codes:** `phone_only` (verify, approve and pay only on the key phone), `no_check_in` (no check-in today
after the grace window), `away_today` (absent or on leave: an incident is opened), `key_suspended`, `session_idle`,
`session_expired`, `network_mismatch`, and the check-in's own (`cue_*`, `signature_*`, `key_*`).
"""
import datetime
import json
import time

import frappe

_ = getattr(frappe, '_', None) or (lambda text: text)
# The small fake Frappe of some tests has no whitelist; the real one always has.
_whitelist = getattr(frappe, 'whitelist', None) or (lambda **_kwargs: (lambda function: function))

from erpnext_drive_integrations.custom_hr import presence_rules as rules

INCIDENT = 'Presence Incident'
EXEMPTION = 'Promoter Exemption'
# An incident (owner, D2 of 2 December 2026): Open (the person's sessions ended, the day flagged); HR (or the admin)
# confirms it, Suspended (the key is suspended now), or clears it, Cleared; a suspension is Lifted by HR or the admin.
OPEN, SUSPENDED, CLEARED, LIFTED = 'Open', 'Suspended', 'Cleared', 'Lifted'
# Payment documents: submitting one pays (owner: "pay only on the phone"). A Journal Entry pays when it is a bank or
# cash entry.
PAY_DOCTYPES = ('Payment Entry', 'Payment Order', 'Payroll Entry', 'Salary Slip')
PAYING_JOURNALS = ('Bank Entry', 'Cash Entry')
# Document methods that pay (called through run_doc_method or REST v2), per document type.
PAY_METHODS = {'Payroll Entry': ('submit_salary_slips', 'make_bank_entry', 'make_payment_entry'),
               'Payment Order': ('make_payment_records',)}
# Requests that are not a person's use of a second device (the Desk's own polling): they do not reset the idle time.
IDLE_IGNORED = ('erpnext_drive_integrations.portal.sso.session_status', 'frappe.auth.get_logged_user',
                'erpnext_drive_integrations.portal.hub.context')
SUSPENDED_CACHE_SECONDS = 300


# ---------- answers ----------

def refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    frappe.clear_messages()
    request_log.refuse(message, code, exc or frappe.PermissionError)


def _local(name, default=None):
    return getattr(getattr(frappe, 'local', None), name, default)


def _set_local(name, value):
    try:
        setattr(frappe.local, name, value)
    except AttributeError:
        pass


# ---------- when the rules apply ----------

def in_request():
    return _local('request') is not None


def system_work():
    flags = frappe.flags
    return bool(flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch')
                or flags.get('in_setup_wizard') or frappe.session.user in (None, '', 'Guest', 'Administrator'))


def applies():
    """The rules check a person's own request, never the system's work."""
    return in_request() and not system_work()


# ---------- the device of this request ----------

def request_device():
    """`phone`, `tablet`, `qr`, `apple` or None: from our native app's checked token (its sign-in's device), or from
    the cookie session's sign-in. A request with any other Authorization (an API key, another OAuth client) is no
    device, whatever cookie it carries."""
    if _local('p172_device', False) is not False:
        return _local('p172_device')
    from erpnext_drive_integrations.portal import mobile, sso
    binding = mobile.token_binding_now()
    if binding is not None:
        device = mobile.binding_device(binding)
    elif frappe.get_request_header('Authorization'):
        device = None
    else:
        device = sso.session_device()
    _set_local('p172_device', device)
    return device


APPLE_SIGNIN = 'apple-signin'


def apple_counts():
    """Owner, 2 December 2026: until the ERP Mobile iPhone app exists, a member of the Apple exception group signed
    in with Apple (`unformat_device` `apple`, and the group in the verified ID token) counts as their key phone, while
    the owner's switch `apple_signin_approvals` is on. An Apple Passwords key syncs to the person's iPad and Mac, so
    this means "the person's Apple devices" (the risk the owner accepted for the Apple group on 30 November 2026)."""
    if request_device() != rules.APPLE or setting('apple_signin_approvals') != 'yes':
        return False
    from erpnext_drive_integrations.portal import sso
    return sso.session_apple_member()


def record_apple(action, doctype=None, name=None):
    """Every verify, approve or pay through an Apple sign-in is written down as `apple-signin` (Frappe's Activity
    Log, with the document when there is one)."""
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{APPLE_SIGNIN}: {action}',
                        'status': 'Success', 'user': frappe.session.user, 'reference_doctype': doctype,
                        'reference_name': name}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001 - the record never stops the action; the error log keeps that it failed
        frappe.log_error(title=f'{APPLE_SIGNIN} not recorded')


def require_phone(action, doctype=None, name=None):
    if not rules.phone_only_refused(action, request_device()):
        return
    if apple_counts():
        record_apple(action, doctype, name)
        return
    refuse(_(rules.PHONE_ONLY_TEXT[action]) + ' ' + _('It cannot be done on this device.'), rules.PHONE_ONLY)


# ---------- settings ----------

def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


# ---------- the person's day ----------

def employee_of(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')


def exempt(user):
    """A promoter whose exemption is on (Promoter Exemption, kept by the admin): no daily check-in, no "no check-in,
    no work", no absent-day suspension."""
    return bool(frappe.db.get_value(EXEMPTION, {'user': user, 'exempt': 1}, 'name'))


def _shift_type(employee, day):
    assigned = frappe.get_all('Shift Assignment', filters={
        'employee': employee, 'docstatus': 1, 'status': 'Active', 'start_date': ['<=', day]},
        or_filters=[['end_date', 'is', 'not set'], ['end_date', '>=', day]], pluck='shift_type', limit=1)
    if assigned:
        return assigned[0]
    default = frappe.db.get_value('Employee', employee, 'default_shift')
    if default:
        return default
    user = frappe.db.get_value('Employee', employee, 'user_id')
    from erpnext_drive_integrations.custom_hr.access import self_sites
    for site in self_sites(user) if user else []:
        shift = frappe.db.get_value('Field Site', site, 'day_shift')
        if shift:
            return shift
    return None


def day_started_at(employee, now):
    """When the person's day started: their shift's start (Shift Assignment, else the employee's default shift, else
    their check-in site's day shift), or the fallback hour (`presence_day_start_hour`)."""
    day = now.date()
    shift = _shift_type(employee, day)
    start = frappe.db.get_value('Shift Type', shift, 'start_time') if shift else None
    return day, rules.day_start(day, start, setting('presence_day_start_hour'))


def checked_in(employee, day):
    """A check-in that day (owner, D1 of 2 December 2026: counted by its capture time once it arrives): the person's
    own, also one waiting for an approver (a Poor GPS site, an offline one), or a supervisor's mark of Present; not
    rejected. And one still waiting to sync on the key phone, which the phone shows with its request
    (`pending_check_in`)."""
    if frappe.db.exists('Field Attendance Entry', {
            'employee': employee, 'attendance_date': day, 'attendance_status': 'Present',
            'state': ['not in', ['Rejected', 'Draft']]}):
        return True
    return pending_check_in(day)


PENDING_HEADER = 'X-Unformat-Pending-Check-In'


def pending_check_in(day):
    """An own check-in taken on the key phone and not yet arrived (no signal at the time), shown with this request as
    `<signed>.<signature>` in the header `X-Unformat-Pending-Check-In`: the same signed document the check-in will
    carry. It counts when the key phone sends it, the key's signature holds, it names this person, it was taken
    without signal, and its capture time is on this day and not in the future. Anything else counts as nothing (the
    request is then judged without it)."""
    value = str(frappe.get_request_header(PENDING_HEADER) or '').strip()
    if not value or '.' not in value or request_device() != rules.PHONE:
        return False
    signed, signature = value.rsplit('.', 1)
    user = frappe.session.user
    try:
        raw, document = rules.signed_document(signed)
        from erpnext_drive_integrations.custom_hr import signin_service
        if not rules.verify_signature(signin_service.phone_public_key(user), rules.CHECK_IN, raw, signature):
            return False
    except (rules.RuleError, Exception):  # noqa: BLE001 - evidence that cannot be checked is no evidence
        return False
    if document.get('user') != user or not document.get('offline') or not document.get('device_captured_at'):
        return False
    try:
        captured = frappe.utils.get_datetime(document['device_captured_at'])
    except Exception:  # noqa: BLE001
        return False
    now = frappe.utils.now_datetime()
    return captured.date() == day and captured <= now + datetime.timedelta(minutes=5)


def work_from_home(employee, day):
    """Approved work from home that day (P174, asked and approved with the leave application). Until P174's module is
    on this site, nobody has it."""
    try:
        from erpnext_drive_integrations.custom_hr import work_from_home as wfh
    except ImportError:
        return False
    approved = getattr(wfh, 'approved_on', None)
    return bool(approved and approved(employee, day))


def away_today(employee, day):
    """Why the person counts as away today (rules.absence), or None. A check-in of the day (also one waiting to sync,
    D1) means the person is not absent; an approved leave still counts unless the day is approved work from home."""
    statuses = frappe.get_all('Attendance', filters={'employee': employee, 'attendance_date': day, 'docstatus': 1},
                              pluck='status')
    leaves = frappe.get_all('Leave Application', filters={
        'employee': employee, 'status': 'Approved', 'docstatus': 1, 'from_date': ['<=', day], 'to_date': ['>=', day]},
        fields=['half_day', 'half_day_date'])
    on_leave = any(not (row.get('half_day') and str(row.get('half_day_date')) == str(day)) for row in leaves)
    team_absent = bool(frappe.db.exists('Field Attendance Entry', {
        'employee': employee, 'attendance_date': day, 'attendance_status': 'Absent', 'state': ['!=', 'Rejected']}))
    if not (statuses or on_leave or team_absent):
        return None
    if not on_leave and 'On Leave' not in statuses and checked_in(employee, day):
        return None  # marked absent, but checked in: present
    return rules.absence(statuses, on_leave, team_absent, work_from_home(employee, day))


def cleared_today(user, day):
    """HR or the admin found the day's activity legitimate (Cleared, or a suspension Lifted): the rest of the day
    passes."""
    return bool(frappe.db.get_value(INCIDENT, {'user': user, 'day': day, 'state': ['in', [CLEARED, LIFTED]]}, 'name'))


# ---------- the guard ----------

def guard(action, doctype=None, name=None):
    """Every verify, approve, pay and submit of a person's request: the key not suspended; not away today (else the
    day is flagged and their sessions end); the key phone for verify, approve and pay; a check-in today after the
    grace window. Each action is checked once per request."""
    if not applies():
        return
    done = _local('p172_passed') or set()
    if action in done:
        return
    user = frappe.session.user
    if suspended(user):
        refuse(_('Your sign-in key is suspended. HR or the admin will contact you.'), 'key_suspended',
               frappe.AuthenticationError)
    if not exempt(user):
        employee = employee_of(user)
        now = frappe.utils.now_datetime()
        if employee:
            why = away_today(employee, now.date())
            if why and not cleared_today(user, now.date()):
                open_incident(user, employee, now.date(), why, action, doctype, name)
                refuse(_('You are marked absent or on leave today, so you cannot work in the system. Your sessions '
                         'were ended, and HR and your project manager have been told.'), 'away_today',
                       frappe.AuthenticationError)
        require_phone(action, doctype, name)
        if employee:
            day, started = day_started_at(employee, now)
        else:  # nobody to check in as: the fallback hour, and never a check-in (HR links the employee record)
            day = now.date()
            started = rules.day_start(day, None, setting('presence_day_start_hour'))
        if rules.grace_over(started, now, setting('check_in_grace_minutes')) and not (
                employee and checked_in(employee, day)):
            refuse(_('Check in with your phone first: without a check-in today you cannot submit, verify, approve '
                     'or pay.') if employee else _('Your user has no active employee record to check in with, so '
                                                   'after the start of the day you cannot submit, verify, approve or '
                                                   'pay. Ask HR.'), 'no_check_in')
    else:
        require_phone(action, doctype, name)
    done.add(action)
    _set_local('p172_passed', done)


# ---------- the document hooks ----------

def _workflow(doctype):
    try:
        from frappe.model.workflow import get_workflow_name
        name = get_workflow_name(doctype)
    except Exception:  # noqa: BLE001 - no workflow machinery: nothing to classify
        return None
    return frappe.get_cached_doc('Workflow', name) if name else None


def _marked(transition):
    from erpnext_drive_integrations.notifications import rules as notice_rules
    return any(str(transition.get(mark) or '').strip().lower() in ('1', 'true', 'yes')
               for mark in (notice_rules.SENDS, notice_rules.WITHDRAWS))


def workflow_action(doc):
    """What a save does to a document's workflow state: `approve` for a move by a decision (also a new document made
    in a later state than the first), `submit` for a move by a transition marked "Sends for approval" or "Withdraws
    the request", None when the state does not move or there is no workflow."""
    workflow = _workflow(doc.doctype)
    field = workflow and workflow.get('workflow_state_field')
    if not field:
        return None
    states = workflow.get('states') or []
    first = states[0].get('state') if states else None
    new = doc.get(field) or ''
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if before is None:
        return rules.APPROVE if new and first and new != first and doc.is_new() else None
    old = before.get(field) or ''
    if not old or old == new:
        return None
    between = [t for t in workflow.get('transitions') or [] if t.get('state') == old and t.get('next_state') == new]
    if any(_marked(t) for t in between):
        return rules.SUBMIT
    return rules.APPROVE


def pays(doc):
    if doc.doctype in PAY_DOCTYPES:
        return True
    return doc.doctype == 'Journal Entry' and doc.get('voucher_type') in PAYING_JOURNALS


def on_save(doc, method=None):
    """validate, before_update_after_submit, before_cancel: a workflow state moved by this save."""
    if not applies():
        return
    action = workflow_action(doc)
    if action:
        guard(action, doc.doctype, doc.name)


def on_submit(doc, method=None):
    """before_submit: a payment document pays; any other document is submitted; and its workflow move, if any."""
    if not applies():
        return
    action = workflow_action(doc)
    if action:
        guard(action, doc.doctype, doc.name)
    guard(rules.PAY if pays(doc) else rules.SUBMIT, doc.doctype, doc.name)


def on_queue(doc, method=None):
    """Submission Queue, before_insert: the background submit of a document is checked in the request that queues
    it, as its own submit would be."""
    if not applies():
        return
    doctype = doc.get('ref_doctype')
    if doctype in PAY_DOCTYPES or doctype == 'Journal Entry':
        guard(rules.PAY, doctype, doc.get('ref_docname'))
    elif _workflow(doctype):
        guard(rules.APPROVE, doctype, doc.get('ref_docname'))
    else:
        guard(rules.SUBMIT, doctype, doc.get('ref_docname'))


def on_auto_repeat(doc, method=None):
    """Auto Repeat, validate: one that submits each new payment document pays every time without anyone's phone, so
    it is set up only from the key phone (the person who sets it up stands behind every payment it makes)."""
    if applies() and doc.get('submit_on_creation') and (
            doc.get('reference_doctype') in PAY_DOCTYPES or doc.get('reference_doctype') == 'Journal Entry'):
        guard(rules.PAY, doc.doctype, doc.name)


def on_data_import(doc, method=None):
    """Data Import, validate: importing payment documents (which a "Document Status" column may submit) is a pay."""
    if applies() and (doc.get('reference_doctype') in PAY_DOCTYPES or doc.get('reference_doctype') == 'Journal Entry'):
        guard(rules.PAY, doc.doctype, doc.name)


def pay_method(doctype, method):
    return str(method or '') in PAY_METHODS.get(doctype, ())


@_whitelist(methods=['POST'])
def bulk_workflow_approval(docnames, doctype, action):
    """Frappe's bulk workflow approval, which queues more than 19 documents for a background job: checked here, in
    the request, as an approve."""
    guard(rules.APPROVE, doctype)
    from frappe.model import workflow
    return workflow.bulk_workflow_approval(docnames, doctype, action)


# ---------- suspension and incidents ----------

def _suspended_key(user):
    return 'p172:suspended:' + str(user)


def suspended(user):
    """The person's key is suspended (an incident HR confirmed: Suspended, not yet Lifted). Cached for a few minutes;
    a decision forgets it."""
    try:
        found = frappe.cache.get_value(_suspended_key(user))
    except Exception:  # noqa: BLE001
        found = None
    if found in ('1', '0', 1, 0):
        return str(found) == '1'
    value = bool(frappe.db.exists(INCIDENT, {'user': user, 'state': SUSPENDED}))
    try:
        frappe.cache.set_value(_suspended_key(user), '1' if value else '0', expires_in_sec=SUSPENDED_CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return value


def forget_suspended(user):
    try:
        frappe.cache.delete_value(_suspended_key(user))
    except Exception:  # noqa: BLE001
        pass


def documents_of_the_day(user, day):
    """The documents the person changed that day (Frappe's versions), for the review: at most 200."""
    rows = frappe.get_all('Version', filters={'owner': user, 'creation': ['between', [str(day), str(day)]]},
                          fields=['ref_doctype', 'docname'], order_by='creation asc', limit=1000)
    seen, out = set(), []
    for row in rows:
        key = (row.get('ref_doctype'), row.get('docname'))
        if key not in seen:
            seen.add(key)
            out.append({'doctype': key[0], 'name': key[1]})
        if len(out) == 200:
            break
    return out


def site_of(user, employee):
    from erpnext_drive_integrations.custom_hr.access import self_sites
    sites = self_sites(user)
    if sites:
        return sites[0]
    return frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'site')


def told(site):
    """Who is told: the project managers of the person's site, the HR Head and the site's HR Exec."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import HR_EXEC
    people = set(teams.hr_heads())
    if site:
        people |= set(teams.site_project_managers(site))
        people |= set(frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site',
                                                                    'team_role': HR_EXEC, 'enabled': 1}, pluck='user'))
    return sorted(people - {'Administrator', 'Guest'})


def end_all_sessions(user):
    """Every ERP session of the person ends: browsers, the phone app's tokens, Frappe's own sessions."""
    from erpnext_drive_integrations.portal import mobile, sso
    try:
        sso.end_sessions(user)
    except Exception:  # noqa: BLE001 - no registry on this site: Frappe's own sessions still end
        pass
    mobile.end_tokens(user)
    from frappe.sessions import clear_sessions
    clear_sessions(user, keep_current=False, force=True)


def open_incident(user, employee, day, why, action, doctype=None, name=None):
    """A person away today acted (owner, D2 of 2 December 2026): the incident is written and kept (whatever the
    refused request does), the day's work is listed on it, every session of the person ends now (their second
    devices at the sign-in service too, and the phone's ERP sessions), and the project manager and HR are told
    (Inbox, phone). The key is suspended only when HR confirms (`decide_incident`)."""
    from erpnext_drive_integrations.custom_hr import signin_service
    frappe.db.rollback()  # nothing of the refused request is kept; the incident is
    line = f'{frappe.utils.now_datetime():%H:%M:%S} {action} {doctype or ""} {name or ""} on {request_device() or "no device"}'
    existing = frappe.db.get_value(INCIDENT, {'user': user, 'day': day}, 'name')
    if existing:
        doc = frappe.get_doc(INCIDENT, existing)
        doc.actions = ((doc.actions or '') + '\n' + line).strip()[-5000:]
    else:
        doc = frappe.get_doc(dict(doctype=INCIDENT, user=user, employee=employee, site=site_of(user, employee),
                                  day=day, why=why, state=OPEN, actions=line))
    doc.documents = json.dumps(documents_of_the_day(user, day))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
    frappe.db.commit()
    try:
        signin_service.end_second_device_sessions(user)
        result = 'end_second_device_sessions: done'
    except signin_service.Unavailable as error:
        result = f'end_second_device_sessions: failed ({error})'
    end_all_sessions(user)
    doc.reload()
    doc.signin_result = ((doc.signin_result or '') + '\n' + result).strip()[-2000:]
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    if not existing:
        tell(doc, failed='failed' in result)
    frappe.db.commit()
    return doc.name


def tell(doc, failed=False):
    try:
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify(told(doc.site), notice_rules.DECIDE, INCIDENT, doc.name, reason='presence', state=doc.state,
                       site=doc.site)
    except Exception:  # noqa: BLE001 - the notification service may be switched off; the admin alert still goes
        frappe.log_error(title='A presence incident could not be sent to the Inbox')
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.alert('presence-incident-' + doc.name, 'Someone away today acted in the system',
                       'An incident waits for HR: confirm it (the key is suspended) or clear it.' + (
                           ' The sign-in service could not end the second devices\' sessions.' if failed else ''),
                       severity='critical' if failed else 'warning')


def may_decide_incident(doc, user):
    """HR (the HR Head; the HR Exec of the person's site) or the admin; never the person themselves."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import is_manager
    if user == doc.user:
        return False
    return bool(is_manager(user) or teams.is_hr_head(user) or (doc.site and teams.is_hr_exec(doc.site, user)))


# decision: (the states it may be taken from, the state it leads to)
DECISIONS = {'Suspend': ((OPEN,), SUSPENDED), 'Clear': ((OPEN,), CLEARED), 'Lift': ((SUSPENDED,), LIFTED)}


def decide_incident(name, decision, reason, version=None):
    """HR's or the admin's decision on an incident, with a reason (owner, D2): Suspend (HR confirms: the key is
    suspended at the sign-in service now) or Clear (the activity was legitimate, for example work from home that was
    not asked for; the rest of the day passes); a suspension is later Lifted (the key is restored). Taken on the key
    phone, after the day's check-in."""
    user = frappe.session.user
    if decision not in DECISIONS:
        refuse(_('Choose Suspend, Clear or Lift.'), 'decision_invalid', frappe.ValidationError)
    reason = str(reason or '').strip()
    if not 5 <= len(reason) <= 1000:
        refuse(_('Give the reason in 5 to 1,000 characters.'), 'reason_needed', frappe.ValidationError)
    if not name or not frappe.db.exists(INCIDENT, name):
        refuse(_('There is no such incident.'), 'not_found', frappe.DoesNotExistError)
    doc = frappe.get_doc(INCIDENT, name, for_update=True)
    if not may_decide_incident(doc, user):
        refuse(_('Only HR or the admin decides this.'), 'not_allowed')
    if version not in (None, '') and str(version) != str(doc.modified):
        refuse(_('This incident changed after you opened it. Refresh before deciding.'), 'changed',
               frappe.TimestampMismatchError)
    sources, target = DECISIONS[decision]
    if doc.state not in sources:
        refuse(_('This incident is already decided.'), 'decided', frappe.ValidationError)
    guard(rules.APPROVE, INCIDENT, name)
    from erpnext_drive_integrations.custom_hr import signin_service
    result = None
    try:
        if decision == 'Suspend':
            signin_service.suspend_key(doc.user, f'{doc.why} on {doc.day}: {INCIDENT} {doc.name}: {reason}')
            result = 'suspend_key: done'
        elif decision == 'Lift':
            signin_service.lift_suspension(doc.user, f'{INCIDENT} {doc.name}: {reason}')
            result = 'lift_suspension: done'
    except signin_service.Unavailable as error:
        refuse(_('The sign-in service could not do it: {0}. Nothing was changed.').format(error),
               'signin_service_error', frappe.ValidationError)
    doc.state, doc.decided_by, doc.decided_at, doc.decision_reason = (
        target, user, frappe.utils.now_datetime(), reason)
    doc.suspended = int(target == SUSPENDED)
    if result:
        doc.signin_result = ((doc.signin_result or '') + '\n' + result).strip()[-2000:]
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    forget_suspended(doc.user)
    if target == SUSPENDED:
        end_all_sessions(doc.user)
    try:
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(INCIDENT, doc.name, doc.state)
    except Exception:  # noqa: BLE001
        pass
    return {'name': doc.name, 'state': doc.state, 'version': str(doc.modified)}


def incidents(state=None):
    """The incidents this person may decide (HR, the admin), newest first."""
    user = frappe.session.user
    filters = {'state': state} if state in (OPEN, SUSPENDED, CLEARED, LIFTED) else {}
    rows = frappe.get_all(INCIDENT, filters=filters, fields=[
        'name', 'user', 'employee', 'site', 'day', 'why', 'state', 'suspended', 'actions', 'decided_by', 'decided_at',
        'decision_reason', 'modified'], order_by='creation desc', limit=200)
    out = []
    for row in rows:
        if may_decide_incident(frappe._dict(row), user):
            row['version'] = str(row.pop('modified'))
            out.append(row)
    return out


# ---------- every request: suspension and second devices ----------

def _method():
    from erpnext_drive_integrations.portal import mobile
    return mobile.method_path(_local('request').path) if in_request() else None


def check_request():
    """`auth_hooks`: after Frappe has signed the caller in (cookie, token or key). A suspended person is signed out
    and refused; a second device's session ends after its idle time and its hard cap, and (with the network rule on)
    when it is not on the phone's network."""
    if not applies():
        return
    user = frappe.session.user
    if suspended(user):
        end_all_sessions(user)
        frappe.db.commit()  # the ended sessions stay ended, whatever the refused request does
        refuse(_('Your sign-in key is suspended. HR or the admin will contact you.'), 'key_suspended',
               frappe.AuthenticationError)
    device = request_device()
    if rules.is_second_device(device):
        second_device(user, device)


def _session():
    """This request's second-device session: ('cookie', registry row) or ('token', native binding)."""
    from erpnext_drive_integrations.portal import mobile, sso
    binding = mobile.token_binding_now()
    if binding is not None:
        return 'token', binding
    return 'cookie', sso.current_record()


def end_this_session(kind, row):
    from erpnext_drive_integrations.portal import sso
    if kind == 'token':
        header = frappe.get_request_header('Authorization', '').split()
        if len(header) == 2:
            frappe.db.set_value('OAuth Bearer Token', header[1], 'status', 'Revoked', update_modified=False)
    elif row is not None:
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=1 WHERE id=?', (row['browser'],))
        frappe.local.login_manager.logout()
    frappe.db.commit()


def end_second_devices(user, why):
    """End the person's second-device sessions: here and at the sign-in service."""
    from erpnext_drive_integrations.custom_hr import signin_service
    from erpnext_drive_integrations.portal import mobile, sso
    ended = sso.end_sessions(user, rules.SECOND_DEVICES) + mobile.end_tokens(user, rules.SECOND_DEVICES)
    frappe.db.commit()
    try:
        signin_service.end_second_device_sessions(user)
    except signin_service.Unavailable:
        frappe.log_error(title=f'Second-device sessions not ended at the sign-in service ({why})')
    return ended


def second_device(user, device):
    from erpnext_drive_integrations.portal import mobile, sso
    kind, row = _session()
    if row is None:
        return
    now = int(time.time())
    created = mobile.signed_in_at(row) if kind == 'token' else int(row['created'])
    last_seen = row['last_seen'] if 'last_seen' in row.keys() else None
    problem = rules.session_problem(created, last_seen, now, setting('second_device_idle_minutes'),
                                    setting('second_device_max_hours'))
    if problem:
        end_this_session(kind, row)
        refuse(_('This device was signed out after a time without use, or after its longest sign-in. Sign in again '
                 'with your phone.'), problem, frappe.AuthenticationError)
    address = str(_local('request_ip') or '')
    if _method() not in IDLE_IGNORED:
        (mobile.touch(row) if kind == 'token' else sso.touch(row, address))
    if setting('same_network_rule') == 'yes':
        beat = phone_beat(user)
        if not (beat and rules.heartbeat_fresh(beat['at'], now, setting('same_network_check_minutes'))
                and rules.same_network(beat['address'], address)):
            end_second_devices(user, 'network rule')
            refuse(_('This device works only while your phone is on the same network (a phone hotspot counts). '
                     'Sign in again when they are together.'), 'network_mismatch', frappe.AuthenticationError)


# ---------- the phone's heartbeat (the network rule) ----------

def phone_beat(user):
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        return db.execute('SELECT * FROM phone_beats WHERE site=? AND user=?', (frappe.local.site, user)).fetchone()


def _key_of(user):
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        return signin_service.phone_public_key(user)
    except signin_service.Unavailable:
        refuse(_('The phone\'s key cannot be checked right now. Try again in a moment.'), 'key_check_unavailable',
               frappe.ValidationError)


def verified(kind, user, signed, signature):
    """The document the key phone signed, after its signature is checked against the person's enrolled phone key."""
    try:
        raw, document = rules.signed_document(signed)
        ok = rules.verify_signature(_key_of(user), kind, raw, signature)
    except rules.RuleError as error:
        refuse(str(error), error.code, frappe.ValidationError)
    if not ok:
        refuse(_('The phone\'s key did not sign this. Sign in again on your phone.'), 'signature_invalid',
               frappe.ValidationError)
    return document


def heartbeat(signed, signature):
    """The key phone says it is here, signed by its key: where the server sees it, and the app's network
    fingerprint. Each second device of the person is compared at once; one on another network is ended."""
    user = frappe.session.user
    if request_device() != rules.PHONE:
        refuse(_('Only your phone sends this.'), rules.PHONE_ONLY)
    document = verified(rules.HEARTBEAT, user, signed, signature)
    now = int(time.time())
    problem = rules.heartbeat_problem(document, user, now)
    if problem:
        refuse(_(problem[0]), problem[1], frappe.ValidationError)
    try:
        network = rules.network_text(document.get('network'))
    except rules.RuleError as error:
        refuse(str(error), error.code, frappe.ValidationError)
    beat = phone_beat(user)
    if beat and int(document['at']) <= int(beat['at']):
        refuse(_('This heartbeat was sent before.'), 'heartbeat_stale', frappe.ValidationError)
    address = str(_local('request_ip') or '')
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('INSERT OR REPLACE INTO phone_beats(site,user,address,network,at) VALUES(?,?,?,?,?)',
                   (frappe.local.site, user, address, network, int(document['at'])))
    ended = 0
    rule_on = setting('same_network_rule') == 'yes'
    if rule_on:
        away = [row for row in sso.second_sessions(user, rules.SECOND_DEVICES)
                if row['last_address'] and not rules.same_network(address, row['last_address'])]
        if away:
            ended = end_second_devices(user, 'heartbeat')
    return {'rule_on': rule_on, 'check_minutes': setting('same_network_check_minutes'), 'ended': ended}


# ---------- the check-in from the key phone ----------

def _cue_key(cue_id):
    return 'p172:cue:' + str(cue_id)


def issue_cue():
    """One random cue for the person's next check-in, from the key phone; valid for `check_in_cue_seconds`."""
    user = frappe.session.user
    if request_device() != rules.PHONE:
        refuse(_('Check in with the phone that holds your key.'), rules.PHONE_ONLY)
    window = int(setting('check_in_cue_seconds'))
    cue_id, cue = rules.new_cue()
    frappe.cache.set_value(_cue_key(cue_id), {'user': user, 'cue': cue, 'at': int(time.time())},
                           expires_in_sec=window + 60)
    return {'cue_id': cue_id, 'cue': cue, 'expires_in_s': window}


def take_cue(cue_id):
    """The cue as the server gave it, once: a second use finds nothing."""
    if not isinstance(cue_id, str) or not 16 <= len(cue_id) <= 64:
        return None
    key = _cue_key(cue_id)
    issued = frappe.cache.get_value(key)
    if not issued:
        return None
    used = frappe.cache.set(frappe.cache.make_key(key + ':used'), 1, ex=600, nx=True) if hasattr(
        frappe.cache, 'make_key') else True
    frappe.cache.delete_value(key)
    return issued if used else None


def check_in_proof(data, photo_bytes):
    """A check-in from the key phone, signed by its key, with the cue: the fields it leaves on the entry. Online, the
    server's cue (given by `issue_cue`, once, in time, done); offline (no signal at the photo), the app's own cue and
    its result, signed, recorded for the approver, and the entry always goes to an approver."""
    if not applies():
        return {}  # not a person's own request (an install, a patch, the Administrator, who has no employee record)
    user = frappe.session.user
    if request_device() != rules.PHONE:
        refuse(_('Check in with the phone that holds your key.'), rules.PHONE_ONLY)
    document = verified(rules.CHECK_IN, user, data.get('signed'), data.get('signature'))
    sent = {key: data.get(key) for key in rules.CHECK_IN_SIGNED}
    sent.update(user=user, photo_sha256=rules.photo_digest(photo_bytes) if photo_bytes else None)
    wrong = rules.check_in_mismatch(document, sent)
    if wrong:
        refuse(_('What was sent differs from what the phone signed ({0}). Take the check-in again.').format(wrong),
               'signature_mismatch', frappe.ValidationError)
    offline = bool(data.get('offline'))
    if offline:
        if setting('check_in_offline_allowed') != 'yes':
            refuse(_('A check-in without signal is not taken here. Check in when the phone is online.'),
                   'offline_check_in_off', frappe.ValidationError)
        try:
            cue, result = rules.offline_cue(data.get('cue'), data.get('cue_result'))
        except rules.RuleError as error:
            refuse(str(error), error.code, frappe.ValidationError)
        return dict(key_signed=1, check_in_device=rules.PHONE, cue_offline=1, cue=cue, cue_result=result,
                    cue_id=None)
    issued = take_cue(data.get('cue_id'))
    problem = rules.cue_problem(issued, user, data.get('cue'), data.get('cue_result'), int(time.time()),
                                int(setting('check_in_cue_seconds')))
    if problem:
        refuse(_(problem[0]), problem[1], frappe.ValidationError)
    return dict(key_signed=1, check_in_device=rules.PHONE, cue_offline=0, cue=data.get('cue'),
                cue_result=data.get('cue_result'), cue_id=data.get('cue_id'))


# ---------- promoters ----------

def exemption_changed(doc, method=None):
    """Every change to a promoter's exemption is logged (Frappe's versions: who, whom, when) and shown on the admin's
    dashboard (the alert inbox)."""
    from erpnext_drive_integrations.custom_hr import app_settings
    state = 'deleted' if method == 'on_trash' else ('on' if doc.get('exempt') else 'off')
    if method != 'on_trash':
        doc.add_comment('Info', f'Exemption {state} for {doc.user} by {frappe.session.user}')
    app_settings.alert('promoter-exemption-' + str(doc.name), 'A promoter\'s check-in exemption changed',
                       f'An exemption was turned {state}. Review the list of promoters (owner, every quarter).')


def check_exemption(doc, method=None):
    """Promoter Exemption, validate: a reason is given; only the admin keeps the list."""
    from erpnext_drive_integrations.custom_hr.access import is_manager
    if not is_manager(frappe.session.user):
        frappe.throw(_('Only the admin keeps the list of promoters.'), frappe.PermissionError)
    if len(str(doc.get('reason') or '').strip()) < 5:
        frappe.throw(_('Give the reason (at least 5 characters).'))

