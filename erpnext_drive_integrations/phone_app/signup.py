"""Phone sign-up on the site (P82; owner, 26 November and 2 December 2026). The rules are in `signup_rules.py`, the
sign-in service's calls in `signup_authentik.py`; the phone app's calls are in `mobile_signup.py`.

The flow, in short:
1. The app asks (`request`, open to anyone, rate limited): mail address, mobile number, name, a face photo, the
   confirmation the person gave in the app, and the app's install ID. The person is looked up among active Employees
   and enabled users by mail or mobile. The answer is the same whether or not the person was found: a sign-up ID and a
   check code. Only for a person found is a "Phone Sign-up Request" made, with the photo, and their project managers
   get it in the Inbox (the notification service, `decide`).
2. A project manager of the person's site meets the person, checks an identity document, sees that only the person's
   own fingerprints and face are on the phone, and types in the check code shown on the person's phone
   (`confirm_identity`). The photo is deleted then, or when the request is refused or expires.
3. An admin (System Manager), not the person and not the project manager who confirmed, approves (`approve`). That
   makes a single-use, expiring invitation of the sign-in service for the ERP Mobile enrolment flow.
4. The app polls `status` with its sign-up ID and install ID; once approved it gets the invitation link, once, for
   that install only, and enrols its key. The ERP learns of the enrolment by reading the person's keys in the sign-in
   service (on the app's next `status` and every 5 minutes): a key of the app that was not there at the approval.
5. A replacement phone goes through 1 to 4 again. The keys of the app the person had at the approval are the old
   keys: the enrolment flow removes them when the new key enrols, and the ERP removes any left over (a backstop).
"""
import base64
import hashlib
import io
import json
import secrets
import time
from datetime import datetime, timedelta, timezone

import frappe
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from erpnext_drive_integrations.phone_app import crash
from erpnext_drive_integrations.phone_app import signup_authentik as authentik
from erpnext_drive_integrations.phone_app import signup_rules as rules
from erpnext_drive_integrations.phone_app.signup_rules import SignupError

DOCTYPE = rules.DOCTYPE
CONFIG_KEY = 'cloud_signup_authentik'
ADMIN_ROLE = 'System Manager'
APPROVER_ROLE = 'Field Attendance Approver'   # the project manager (custom_hr.access.APPROVER)
HR_HEAD_ROLE = 'HR Manager'                   # the HR Head (custom_hr.access.HR_HEAD_ROLE)
CHECK_EVERY = 30                              # seconds between two looks at the sign-in service for one request
ALERT_SOURCE = crash.SOURCE
FIELDS = ['name', 'state', 'kind', 'user', 'employee', 'person_name', 'first_name', 'surname', 'email', 'mobile',
          'requested_at', 'expires_at', 'identity_checkers', 'checker_role', 'identity_by', 'identity_at',
          'id_document', 'approved_by', 'approved_at', 'modified']
SUMMARY = ('name', 'state', 'kind', 'employee', 'person_name', 'first_name', 'surname', 'email', 'mobile',
           'requested_at', 'expires_at', 'checker_role', 'identity_by', 'identity_at', 'id_document', 'approved_by',
           'approved_at')


# ---------- small helpers ----------

def refuse(message, code, exc=None):
    crash.refuse(message, code, exc)


def refuse_error(error, exc=None):
    refuse(str(error), error.code, exc)


def _rate_error():
    return getattr(frappe, 'RateLimitExceededError', None) or frappe.ValidationError


def settings():
    values = {}
    if frappe.db.exists('DocType', rules.SETTINGS_DOCTYPE):
        for spec in rules.SETTINGS:
            values[spec['key']] = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, spec['key'])
    return rules.settings_from(values)


def secret():
    return crash.secret()


def _cache_key(key):
    cache = frappe.cache
    return cache.make_key(key) if hasattr(cache, 'make_key') else key


def bump(key, seconds):
    """Add one to a count in the cache that lasts `seconds`; answers the new count (INCR and EXPIRE together)."""
    pipe = frappe.cache.pipeline()
    name = _cache_key(key)
    pipe.incrby(name, 1)
    pipe.expire(name, seconds + 60)
    return int(pipe.execute()[0])


def _bucket(seconds):
    return str(int(time.time()) // seconds)


def count(what, value, seconds, limit):
    """Count one call of this kind in the current hour or day; True while within the limit."""
    return bump(rules.count_key(secret(), what, value, _bucket(seconds)), seconds) <= limit


def limited(what, value, seconds, limit):
    if not count(what, value, seconds, limit):
        refuse('Too many requests. Try again later.', 'rate_limited', _rate_error())


def config():
    """The sign-in service as the site config names it (`cloud_signup_authentik`: url, token, the app's AAGUID and,
    optionally, the flow), filled from the private deployment profile. Missing or wrong: sign-up cannot be approved."""
    value = frappe.conf.get(CONFIG_KEY) or {}
    url = str(value.get('url') or '').rstrip('/') if isinstance(value, dict) else ''
    token = value.get('token') if isinstance(value, dict) else None
    app = rules.aaguid(value.get('erp_mobile_aaguid')) if isinstance(value, dict) else None
    if not url.startswith('https://') or not isinstance(token, str) or len(token) < 20 or not app:
        refuse('The sign-in service is not set up for phone sign-up. Tell the operator.',
               'signin_service_not_configured')
    return {'url': url, 'token': token, 'aaguid': app, 'flow': value.get('flow') or rules.ENROLMENT_FLOW}


def client(cfg):
    return authentik.Client(cfg['url'], cfg['token'])


def _alerts():
    return crash._alerts()


def alert(key, title, detail, resolved=False):
    alerts = _alerts()
    if not alerts:
        return
    try:
        alerts.upsert(ALERT_SOURCE, alerts.validate({
            'key': 'signup-' + key, 'severity': 'warning', 'state': 'resolved' if resolved else 'open',
            'title': title, 'detail': detail, 'link': '/desk/phone-sign-up-request'}))
    except Exception:  # noqa: BLE001 - the inbox is the admin's; never fails the call
        frappe.log_error(title='Phone sign-up alert not raised')


def _notices():
    if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is False:
        return None, None
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service as notices
    return notices, notice_rules


def tell(users, doc):
    """The people who decide next get the request in their Inbox (a decision waits: `decide`, reason `verify`)."""
    notices, notice_rules = _notices()
    if notices and users:
        notices.notify(users, notice_rules.DECIDE, DOCTYPE, doc.name, reason='verify', state=doc.state)


def settle(doc):
    """The request left the state its Inbox items were made for: close them."""
    notices, _ = _notices()
    if notices:
        notices.resolve(DOCTYPE, doc.name, doc.state if doc.state in rules.OPEN else None)


def save(doc):
    doc.flags.signup_service = True
    doc.save(ignore_permissions=True)


# ---------- the person ----------

def _enabled_user(user):
    if not user or user in ('Administrator', 'Guest'):
        return False
    row = frappe.db.get_value('User', user, ['enabled', 'user_type'], as_dict=True)
    return bool(row and row.enabled and row.user_type == 'System User')


def _user_employee(user):
    return frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name') if user else None


def _candidate(user=None, employee=None):
    """One record found, as the person it belongs to. A user is the person; an employee with a user is that user;
    a disabled user (or an employee whose user is disabled) is nobody."""
    if employee and not user:
        user = frappe.db.get_value('Employee', employee, 'user_id')
        if user and not _enabled_user(user):
            return None
    if user and not _enabled_user(user):
        return None
    employee = employee or _user_employee(user)
    return {'key': rules.person_key(user, employee), 'user': user, 'employee': employee}


def find_person(mail, number):
    """The one active person with this mail address or mobile number, or None."""
    found = []
    users = set(frappe.get_all('User', filters={'name': mail}, pluck='name'))
    users |= set(frappe.get_all('User', filters={'email': mail}, pluck='name'))
    tail = number[-4:]
    for row in frappe.get_all('User', filters={'mobile_no': ['like', f'%{tail}%']}, fields=['name', 'mobile_no']):
        if rules.same_mobile(row.get('mobile_no'), number):
            users.add(row.get('name'))
    for user in sorted(users):
        found.append(_candidate(user=user))
    employees = set()
    for field in ('company_email', 'personal_email', 'prefered_email', 'user_id'):
        employees |= set(frappe.get_all('Employee', filters={field: mail, 'status': 'Active'}, pluck='name'))
    for row in frappe.get_all('Employee', filters={'status': 'Active', 'cell_number': ['like', f'%{tail}%']},
                              fields=['name', 'cell_number']):
        if rules.same_mobile(row.get('cell_number'), number):
            employees.add(row.get('name'))
    for employee in sorted(employees):
        found.append(_candidate(employee=employee))
    return rules.match([row for row in found if row])


def person_users(doc):
    users = {doc.get('user')}
    if doc.get('employee'):
        users.add(frappe.db.get_value('Employee', doc.employee, 'user_id'))
    return {u for u in users if u}


def person_active(doc):
    if doc.get('employee') and frappe.db.get_value('Employee', doc.employee, 'status') != 'Active':
        return False
    user = erp_user(doc)
    return not user or _enabled_user(user)


def erp_user(doc):
    return doc.get('user') or (doc.get('employee') and frappe.db.get_value('Employee', doc.employee, 'user_id'))


def holds_role(user, role):
    """A real person who holds this role (the user Administrator holds none here, as in custom_hr.access)."""
    return bool(user) and user not in ('Administrator', 'Guest') and role in set(frappe.get_roles(user))


def _people_with(role):
    rows = frappe.get_all('Has Role', filters={'role': role, 'parenttype': 'User'}, pluck='parent')
    return sorted({u for u in rows if _enabled_user(u)})


def _sites(user, employee):
    sites = set()
    if user:
        sites |= set(frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'user': user,
                                                                  'enabled': 1}, pluck='parent'))
    if employee:
        sites |= set(frappe.get_all('Field Worker Assignment', filters={'employee': employee}, pluck='site'))
    if not sites:
        return []
    return frappe.get_all('Field Site', filters={'name': ['in', sorted(sites)], 'enabled': 1}, pluck='name')


def checkers(user, employee, users=None):
    """Who confirms this person's identity now: the project managers of their sites (P159's Field Site membership:
    an enabled Approver row, holding the role), else the HR Head; never the person."""
    sites = _sites(user, employee)
    managers = []
    if sites:
        managers = frappe.get_all('Field Site Member', filters={'parenttype': 'Field Site', 'parent': ['in', sites],
                                                                'team_role': 'Approver', 'enabled': 1},
                                  pluck='user')
        managers = [u for u in set(managers) if _enabled_user(u) and holds_role(u, APPROVER_ROLE)]
    people = users if users is not None else {u for u in (user, employee and frappe.db.get_value(
        'Employee', employee, 'user_id')) if u}
    return rules.identity_checkers(managers, _people_with(HR_HEAD_ROLE), people)


def admins(doc):
    users = person_users(doc)
    return [u for u in _people_with(ADMIN_ROLE) if holds_role(u, ADMIN_ROLE) and u not in users
            and u != doc.get('identity_by')]


# ---------- the photo ----------

def decode_photo(data):
    """The photo as a JPEG of at most 1280 pixels a side, without the camera's metadata (no place, no device)."""
    if not isinstance(data, str) or len(data) > 4_000_000 or ',' not in data:
        raise SignupError('Take the face photo again.', 'photo_invalid')
    prefix, encoded = data.split(',', 1)
    if prefix not in ('data:image/jpeg;base64', 'data:image/png;base64', 'data:image/webp;base64'):
        raise SignupError('Take the face photo again.', 'photo_invalid')
    try:
        raw = base64.b64decode(encoded, validate=True)
        from PIL import Image, ImageOps
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > 20_000_000 or min(image.size) < 100:
            raise ValueError()
        image.load()
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((1280, 1280))
        out = io.BytesIO()
        image.save(out, format='JPEG', quality=82)
        return out.getvalue()
    except Exception:  # noqa: BLE001 - any picture that cannot be read is refused the same way
        raise SignupError('Take the face photo again.', 'photo_invalid')


def keep_photo(doc, raw):
    file = frappe.get_doc({'doctype': 'File', 'file_name': f'signup-{secrets.token_hex(8)}.jpg',
                           'attached_to_doctype': DOCTYPE, 'attached_to_name': doc.name,
                           'attached_to_field': 'photo', 'is_private': 1, 'content': raw})
    file.flags.signup_service = True
    file.insert(ignore_permissions=True)
    frappe.db.set_value(DOCTYPE, doc.name, 'photo', file.file_url, update_modified=False)
    doc.photo = file.file_url


def _photo_files(name):
    return frappe.get_all('File', filters={'attached_to_doctype': DOCTYPE, 'attached_to_name': name}, pluck='name')


def drop_photo(doc):
    """The photo served only the project manager's identity check (owner, 26 November 2026): every copy is deleted
    when the request is decided or expires."""
    for name in _photo_files(doc.name):
        file = frappe.get_doc('File', name)
        file.flags.signup_service = True
        file.delete(ignore_permissions=True)
    doc.photo = None


def photo_url(doc):
    names = _photo_files(doc.name)
    if not names:
        return None
    content = frappe.get_doc('File', names[0]).get_content()
    if isinstance(content, str):
        content = content.encode('latin-1')
    return 'data:image/jpeg;base64,' + base64.b64encode(content).decode()


# ---------- 1. the request (open to anyone) ----------

def _forget_photo():
    """The photo never reaches a log: it is taken out of the request's arguments before anything else runs, so an
    error report of this request cannot hold it."""
    form = getattr(frappe.local, 'form_dict', None)
    if isinstance(form, dict):
        form.pop('photo', None)


def _epoch_text(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def receive(email=None, mobile=None, first_name=None, surname=None, photo=None, install_id=None,
            confirmation_version=None, request_id=None):
    """Answers {signup_id, check_code, state: pending_identity, expires_at} for everyone alike."""
    _forget_photo()
    crash.require_feature()
    from erpnext_drive_integrations.custom_hr import handshake, request_log
    values = settings()
    try:
        install = rules.install_id(install_id)
    except SignupError as error:
        refuse_error(error)
    request_id = request_log.clean(request_log.given(request_id))
    if not request_id:
        refuse(request_log.NEEDED, 'request_id_needed')
    install_digest = rules.install_hash(install)
    limited('address', getattr(frappe.local, 'request_ip', None) or '', 3600, values['requests_per_address_hour'])
    digest = rules.content_digest({'email': email, 'mobile': mobile, 'first_name': first_name, 'surname': surname,
                                   'confirmation_version': confirmation_version,
                                   'photo': hashlib.sha256(str(photo or '').encode()).hexdigest()})
    key = rules.repeat_key(secret(), install_digest, request_id)
    kept = frappe.cache.get_value(key)
    if kept:
        kept = json.loads(kept) if isinstance(kept, str) else kept
        if kept.get('digest') != digest:
            refuse(request_log.MISMATCH, 'request_id_mismatch')
        return dict(kept['answer'], repeated=True)
    limited('install', install_digest, 86400, values['requests_per_install_day'])
    try:
        mail, number = rules.email(email), rules.mobile(mobile)
        first, last = rules.name(first_name, True), rules.name(surname, False)
        version = rules.confirmation(confirmation_version)
        raw = decode_photo(photo)
    except SignupError as error:
        refuse_error(error)
    hours = values['request_expiry_hours']
    expires_epoch = int(time.time()) + hours * 3600
    signup_id = rules.make_signup_id(secret(), install_digest, expires_epoch)
    code = rules.check_code(secret(), signup_id)
    person = find_person(mail, number)
    if person and count('person', person['key'], 86400, values['requests_per_person_day']):
        make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours,
             handshake.app_version())
    # A person not found, or asked for too often today, gets the same answer and nothing is made.
    answer = {'signup_id': signup_id, 'check_code': code, 'state': rules.APP_STATE[rules.PENDING],
              'expires_at': _epoch_text(expires_epoch)}
    frappe.cache.set_value(key, json.dumps({'digest': digest, 'answer': answer}), expires_in_sec=hours * 3600)
    return answer


def make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours, app_version):
    """The request of a person found, with its photo, in the Inbox of whoever confirms the identity. A failure here
    is logged and the app is answered as for anyone else, so an error cannot tell that the person exists."""
    frappe.db.savepoint('phone_signup_make')
    try:
        return _make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours,
                     app_version)
    except Exception:  # noqa: BLE001
        frappe.db.rollback(save_point='phone_signup_make')
        frappe.clear_messages()
        frappe.log_error(title='Phone sign-up: a request could not be made')
        alert('make-failed', 'A phone sign-up request could not be made',
              'A sign-up request from the app failed on the server. See the error log (Phone sign-up).')
        return None


def _make(person, signup_id, code, install_digest, mail, number, first, last, version, raw, hours, app_version):
    users = {person['user']} if person['user'] else set()
    if person['employee']:
        users |= {frappe.db.get_value('Employee', person['employee'], 'user_id')} - {None, ''}
    found, role = checkers(person['user'], person['employee'], users)
    now = now_datetime()
    doc = frappe.get_doc({
        'doctype': DOCTYPE, 'state': rules.PENDING, 'user': person['user'], 'employee': person['employee'],
        'person_name': ' '.join(p for p in (first, last) if p), 'first_name': first, 'surname': last,
        'email': mail, 'mobile': number, 'requested_at': now, 'expires_at': add_to_date(now, hours=hours),
        'signup_hash': rules.signup_hash(signup_id), 'install_hash': install_digest,
        'check_code_digest': rules.code_digest(secret(), code),
        'identity_checkers': '\n'.join(found), 'checker_role': role, 'confirmation_version': version,
        'app_version': app_version, 'code_misses': 0})
    doc.flags.signup_service = True
    doc.insert(ignore_permissions=True)
    keep_photo(doc, raw)
    if found:
        tell(found, doc)
    else:
        alert(doc.name, 'A phone sign-up has nobody to confirm the identity',
              f'Sign-up request {doc.name} has no project manager and no HR Head who is not the person. Name one, '
              'or refuse the request.')
    return doc


# ---------- 2. the app's status ----------

def _unknown_answer(signup_id, expires_epoch):
    state = rules.PENDING if time.time() <= expires_epoch else rules.EXPIRED
    return {'signup_id': signup_id, 'state': rules.APP_STATE[state],
            'check_code': rules.check_code(secret(), signup_id), 'expires_at': _epoch_text(expires_epoch)}


def status(signup_id=None, install_id=None):
    """What happened to the request; the invitation link once, after the approval, to the install that asked."""
    crash.require_feature()
    values = settings()
    try:
        install = rules.install_id(install_id)
    except SignupError as error:
        refuse_error(error)
    install_digest = rules.install_hash(install)
    limited('status', install_digest, 3600, values['status_per_install_hour'])
    expires_epoch = rules.read_signup_id(secret(), signup_id, install_digest)
    if expires_epoch is None:
        refuse('This sign-up request was not found. Ask for access again.', 'not_found', frappe.DoesNotExistError)
    name = frappe.db.get_value(DOCTYPE, {'signup_hash': rules.signup_hash(signup_id)}, 'name')
    if not name:
        return _unknown_answer(signup_id, expires_epoch)
    doc = lock(name)
    if not secrets.compare_digest(str(doc.install_hash or ''), install_digest):
        return _unknown_answer(signup_id, expires_epoch)  # cannot happen with a valid ID; answered as unknown
    refresh(doc)
    answer = {'signup_id': signup_id, 'state': rules.APP_STATE[doc.state],
              'check_code': rules.check_code(secret(), signup_id),
              'expires_at': _epoch_text(expires_epoch)}
    if doc.state == rules.APPROVED:
        answer['expires_at'] = doc.invitation_expires_utc
        if not doc.link_handed_at:
            answer['invitation_url'] = hand_link(doc)
    return answer


def hand_link(doc):
    """The invitation link, once: the request row is locked, so two status calls at once cannot both get it."""
    cfg = config()
    link = rules.invitation_link(cfg['url'], doc.get_password('invitation'), cfg['flow'])
    doc.link_handed_at = now_datetime()
    save(doc)
    return link


# ---------- keeping a request current ----------

def lock(name):
    if not name or not frappe.db.exists(DOCTYPE, name):
        refuse('This sign-up request was not found.', 'not_found', frappe.DoesNotExistError)
    return frappe.get_doc(DOCTYPE, name, for_update=True)


def close(doc, state, why=None):
    """Close a request as Expired (or Refused by the service): its photo, Inbox items and invitation go."""
    doc.state = state
    if state == rules.EXPIRED:
        doc.expired_at = now_datetime()
        doc.closed_because = why
    drop_photo(doc)
    remove_invitation(doc)
    save(doc)
    settle(doc)


def remove_invitation(doc, strict=False):
    """The approved invitation is removed from the sign-in service and forgotten here."""
    pk = None
    if doc.get('invitation'):
        try:
            pk = doc.get_password('invitation', raise_exception=False)
        except Exception:  # noqa: BLE001 - nothing stored
            pk = None
    if pk:
        try:
            client(config()).delete_invitation(pk)
        except (authentik.SigninServiceError, frappe.ValidationError):
            if strict:
                raise
            frappe.clear_messages()
            frappe.log_error(title='Phone sign-up: an invitation could not be removed')
            alert(doc.name + '-invitation', 'A phone sign-up invitation could not be removed',
                  f'Remove the invitation of sign-up request {doc.name} in the sign-in service; it expires by itself '
                  'at its end.')
    forget_invitation(doc)


def forget_invitation(doc):
    doc.invitation = None
    try:
        from frappe.utils.password import remove_encrypted_password
        remove_encrypted_password(DOCTYPE, doc.name, 'invitation')
    except Exception:  # noqa: BLE001 - nothing stored
        pass


def refresh(doc):
    """Bring a request up to date: expired requests close; an approved one is checked for its enrolment."""
    now = now_datetime()
    if doc.state in rules.OPEN:
        if now > get_datetime(doc.expires_at):
            close(doc, rules.EXPIRED, 'Not decided in time')
        elif not person_active(doc):
            close(doc, rules.EXPIRED, 'The person is no longer active')
        return
    if doc.state != rules.APPROVED:
        return
    if not person_active(doc):
        close(doc, rules.EXPIRED, 'The person is no longer active')
        return
    late = now > get_datetime(doc.invitation_expires_at)
    last = get_datetime(doc.last_checked_at) if doc.get('last_checked_at') else None
    if doc.link_handed_at and (late or not last or (now - last).total_seconds() >= CHECK_EVERY):
        if check_enrolment(doc):
            return
    if late:
        close(doc, rules.EXPIRED, 'The invitation was not used in time')


def check_enrolment(doc):
    """Whether the phone enrolled: the sign-in service lists a key of the app for the person that was not there at
    the approval. Then the old keys (a replacement) are removed if the enrolment flow left any."""
    frappe.db.set_value(DOCTYPE, doc.name, 'last_checked_at', now_datetime(), update_modified=False)
    try:
        cfg = config()
        service = client(cfg)
        account = service.user(username(doc))
        if not account:
            return False
        current = rules.mobile_keys(service.keys(account['pk']), account['pk'], cfg['aaguid'])
    except (authentik.SigninServiceError, SignupError, frappe.ValidationError):
        frappe.clear_messages()
        frappe.log_error(title='Phone sign-up: the enrolment could not be checked')
        return False
    before = json.loads(doc.get('keys_before') or '[]')
    new = rules.new_keys(current, before)
    if not new:
        return False
    left, failed = [k for k in before if k in current], []
    for key in left:
        try:
            service.delete_key(key)
        except authentik.SigninServiceError:
            failed.append(key)
    doc.state, doc.enrolled_at, doc.new_key = rules.ENROLLED, now_datetime(), new[-1]
    if doc.kind == rules.REPLACEMENT:
        doc.old_keys_removed = ('by the enrolment flow' if not left else
                                'by the ERP (left by the enrolment flow)' if not failed else 'NOT removed')
    remove_invitation(doc)
    save(doc)
    settle(doc)
    if failed:
        alert(doc.name + '-old-key', 'An old phone key could not be removed',
              f'Sign-up request {doc.name} enrolled a new phone, but {len(failed)} old key(s) of the app are still '
              'on the account in the sign-in service. Remove them there.')
    return True


def username(doc):
    """The user name in the sign-in service: the full mail address (owner, 27 November 2026)."""
    user = erp_user(doc)
    return str(user or '').lower()


def sweep():
    """Every 5 minutes (and on each `status`, since a test site runs no scheduler): expire what waited too long, and
    find enrolments. It runs while the feature is switched off too, so a waiting photo is still deleted on time."""
    names = frappe.get_all(DOCTYPE, filters={'state': ['in', list(rules.OPEN) + [rules.APPROVED]]}, pluck='name')
    for name in names:
        try:
            refresh(lock(name))
            frappe.db.commit()
        except Exception:  # noqa: BLE001 - one request never stops the others
            frappe.db.rollback()
            frappe.log_error(title='Phone sign-up: a request could not be brought up to date')
    return len(names)


# ---------- 3. the project manager and the admin ----------

def require_user():
    return crash.require_user()


def _employee_of(user):
    return frappe.db.get_value('Employee', {'user_id': user}, 'name')


def _too_late(code, doc):
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['now'] = {'state': doc.state, 'version': rules.stamp(doc.modified)}
    sentence = ('Someone else decided this request first.' if code == 'decided'
                else 'This request changed after you opened it. Open it again.')
    refuse(sentence, code, frappe.TimestampMismatchError)


def _current(doc, version, states):
    if version in (None, ''):
        refuse('Open the request again before deciding.', 'version_needed')
    if doc.state not in states:
        _too_late('decided', doc)
    late = rules.stale(version, None, rules.stamp(doc.modified), doc.state)
    if late:
        _too_late(late, doc)


def _not_own(doc, user):
    if rules.own(user, person_users(doc), _employee_of(user), doc.get('employee')):
        refuse('Nobody decides their own sign-up.', 'own_request', frappe.PermissionError)


def actions(doc, user):
    """What this person may do with this request now; nothing on their own."""
    if rules.own(user, person_users(doc), _employee_of(user), doc.get('employee')):
        return []
    if doc.state == rules.PENDING:
        return ['confirm_identity', 'refuse'] if user in checkers(doc.get('user'), doc.get('employee'),
                                                                  person_users(doc))[0] else (
            ['refuse'] if holds_role(user, ADMIN_ROLE) else [])
    if doc.state == rules.CONFIRMED and holds_role(user, ADMIN_ROLE):
        return ['refuse'] if user == doc.get('identity_by') else ['approve', 'refuse']
    if doc.state == rules.APPROVED and holds_role(user, ADMIN_ROLE):
        return ['refuse'] if user == doc.get('identity_by') else ['approve', 'refuse']  # approve again: a new link
    return []


def view(doc, user, with_photo=False):
    out = {key: (str(doc.get(key)) if doc.get(key) is not None and key.endswith('_at') else doc.get(key))
           for key in SUMMARY}
    out['employee_name'] = doc.get('employee') and frappe.db.get_value('Employee', doc.employee, 'employee_name')
    out['version'] = rules.stamp(doc.modified)
    out['actions'] = actions(doc, user)
    out['link_handed'] = bool(doc.get('link_handed_at'))
    if with_photo and doc.state == rules.PENDING and 'confirm_identity' in out['actions']:
        out['photo'] = photo_url(doc)
    return out


def pending():
    """The sign-up requests waiting for this person: a project manager's identity checks, an admin's approvals (and
    approved requests not yet enrolled, which an admin may re-issue or refuse). Never their own."""
    user = require_user()
    admin = holds_role(user, ADMIN_ROLE)
    states = [rules.PENDING] + ([rules.CONFIRMED, rules.APPROVED] if admin else [])
    rows = frappe.get_all(DOCTYPE, filters={'state': ['in', states]}, pluck='name', order_by='requested_at asc',
                          limit=200)
    items = []
    for name in rows:
        doc = frappe.get_doc(DOCTYPE, name)
        if doc.state == rules.PENDING and not admin and user not in (doc.identity_checkers or '').split('\n'):
            continue
        item = view(doc, user)
        if item['actions']:
            items.append(item)
    return {'items': items}


def detail(name):
    user = require_user()
    if not name or not frappe.db.exists(DOCTYPE, name):
        refuse('This sign-up request was not found.', 'not_found', frappe.DoesNotExistError)
    doc = frappe.get_doc(DOCTYPE, name)
    item = view(doc, user, with_photo=True)
    if not item['actions'] and not holds_role(user, ADMIN_ROLE):  # the admin may read the request in the Desk anyway
        refuse('This sign-up request is not for you to decide.', 'not_allowed', frappe.PermissionError)
    return item


def confirm_identity(name, check_code, id_document, phone_list_seen, version):
    """The project manager met the person, checked an original identity document, saw the phone's list of
    fingerprints and faces with the person (only their own), and typed in the code the person's phone shows."""
    user = require_user()
    doc = lock(name)
    _current(doc, version, (rules.PENDING,))
    _not_own(doc, user)
    allowed, _ = checkers(doc.get('user'), doc.get('employee'), person_users(doc))
    if user not in allowed:
        refuse('Only the person\'s project manager confirms their identity.', 'not_allowed', frappe.PermissionError)
    if now_datetime() > get_datetime(doc.expires_at):
        refuse('This request has expired. The person asks again.', 'expired')
    if not person_active(doc):
        refuse('This person is no longer active.', 'person_inactive')
    try:
        document = rules.id_document(id_document)
    except SignupError as error:
        refuse_error(error)
    if not cint(phone_list_seen):
        refuse('Check the phone\'s fingerprints and faces with the person first.', 'phone_list_needed')
    if not rules.same_code(secret(), check_code, doc.check_code_digest):
        # Counted in the cache, so a refused call keeps nothing in the database (the request log's promise, P157).
        # The last allowed miss refuses the request: that call is then answered, not refused.
        hours = settings()['request_expiry_hours']
        misses = bump(rules.count_key(secret(), 'code', doc.name, 'request'), hours * 3600)
        if misses < settings()['check_code_tries']:
            refuse('The check code is not the one on the person\'s phone.', 'check_code_wrong')
        doc.state, doc.refused_by, doc.refused_at, doc.code_misses = rules.REFUSED, user, now_datetime(), misses
        doc.refused_in_state, doc.refusal_reason = rules.PENDING, 'Wrong check code entered too often'
        drop_photo(doc)
        save(doc)
        settle(doc)
        return {'code': 'check_code_wrong', 'name': doc.name, 'state': doc.state, 'version': rules.stamp(doc.modified)}
    doc.state, doc.identity_by, doc.identity_at = rules.CONFIRMED, user, now_datetime()
    doc.id_document, doc.phone_list_seen = document, 1
    drop_photo(doc)
    save(doc)
    settle(doc)
    tell(admins(doc), doc)
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'version': rules.stamp(doc.modified)}


def approve(name, version):
    """The admin approves: a single-use, expiring invitation for the ERP Mobile enrolment flow is made for the
    person. Approving an approved request again (its link was lost) replaces the invitation."""
    user = require_user()
    doc = lock(name)
    _current(doc, version, (rules.CONFIRMED, rules.APPROVED))
    problem = rules.may_approve(user, holds_role(user, ADMIN_ROLE), person_users(doc), doc.get('identity_by'),
                                _employee_of(user), doc.get('employee'))
    if problem:
        refuse(problem[0], problem[1], frappe.PermissionError)
    if doc.state == rules.CONFIRMED and now_datetime() > get_datetime(doc.expires_at):
        refuse('This request has expired. The person asks again.', 'expired')
    if not person_active(doc):
        refuse('This person is no longer active.', 'person_inactive')
    account = erp_user(doc)
    if not account or not _enabled_user(account):
        refuse('This person has no account in the business system yet. Make one (the full mail address), then '
               'approve.', 'no_erp_user')
    mail = frappe.db.get_value('User', account, 'email') or account
    cfg = config()
    hours = settings()['invitation_valid_hours']
    service = client(cfg)
    try:
        flow = service.flow_pk(cfg['flow'])
        existing = service.user(account.lower())
        before = rules.mobile_keys(service.keys(existing['pk']), existing['pk'], cfg['aaguid']) if existing else []
        if doc.state == rules.APPROVED:
            remove_invitation(doc, strict=True)
        expires = (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')
        pk = service.create_invitation(rules.invitation_name(doc.name), flow, expires,
                                       rules.fixed_data(account.lower(), mail, doc.name))
    except authentik.SigninServiceError as error:
        refuse(f'The sign-in service did not make the invitation: {error}', 'signin_service_error')
    except SignupError as error:
        refuse_error(error)
    earlier = frappe.db.exists(DOCTYPE, {'name': ['!=', doc.name], 'state': rules.ENROLLED,
                                         'user': account}) if account else None
    doc.kind = rules.REPLACEMENT if before or earlier else rules.FIRST
    doc.keys_before = json.dumps(before)
    doc.state, doc.approved_by, doc.approved_at = rules.APPROVED, user, now_datetime()
    doc.invitation = pk
    doc.invitation_expires_at = add_to_date(now_datetime(), hours=hours)
    doc.invitation_expires_utc = expires
    doc.link_handed_at = None
    doc.last_checked_at = None
    save(doc)
    settle(doc)
    supersede(doc)
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'kind': doc.kind,
            'version': rules.stamp(doc.modified), 'invitation_expires_at': str(doc.invitation_expires_at)}


def supersede(doc):
    """One phone per person: the person's other open or approved requests close when one is approved."""
    users = person_users(doc)
    filters = {'name': ['!=', doc.name], 'state': ['in', list(rules.OPEN) + [rules.APPROVED]]}
    names = set()
    if doc.get('employee'):
        names |= set(frappe.get_all(DOCTYPE, filters=dict(filters, employee=doc.employee), pluck='name'))
    for user in users:
        names |= set(frappe.get_all(DOCTYPE, filters=dict(filters, user=user), pluck='name'))
    for name in sorted(names):
        close(lock(name), rules.EXPIRED, f'Replaced by {doc.name}')


def refuse_request(name, reason, version):
    """A project manager refuses at the identity check; an admin at any step until the phone enrolled (an approved
    invitation is removed from the sign-in service first)."""
    user = require_user()
    doc = lock(name)
    _current(doc, version, (rules.PENDING, rules.CONFIRMED, rules.APPROVED))
    _not_own(doc, user)
    if 'refuse' not in actions(doc, user):
        refuse('This sign-up request is not for you to refuse.', 'not_allowed', frappe.PermissionError)
    try:
        why = rules.reason(reason)
    except SignupError as error:
        refuse_error(error)
    if doc.state == rules.APPROVED:
        try:
            remove_invitation(doc, strict=True)
        except authentik.SigninServiceError as error:
            refuse(f'The invitation could not be removed from the sign-in service, so nothing was refused: {error}',
                   'signin_service_error')
    doc.refused_in_state = doc.state
    doc.state, doc.refused_by, doc.refused_at, doc.refusal_reason = rules.REFUSED, user, now_datetime(), why
    drop_photo(doc)
    save(doc)
    settle(doc)
    return {'code': 'done', 'name': doc.name, 'state': doc.state, 'version': rules.stamp(doc.modified)}
