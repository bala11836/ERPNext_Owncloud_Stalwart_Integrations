"""Approving a thin client from the phone app (P234; owner, 13 December 2026): the call the app makes.

`approve_thinclient(qr, request_id)`: the app scanned a thin client's QR code, showed its name, and the person signed
with the phone key. Checked in this order, each refusal with its code:

1. the role "Approves Thin Clients", given by the admin (`not_allowed`); never the built-in Administrator;
2. the phone path is set up on this site (`not_available`);
3. the presence guard of an approval (P172, P217 S10), as every approve: the key phone (`phone_only`), the phone key's
   signature over this very request (`signature_needed`, `signature_invalid`, `signature_mismatch`,
   `signature_expired`, `signature_used`, `key_check_unavailable`), a check-in today (`no_check_in`), not away
   today, the key not suspended;
4. the QR code is a thin client's (`not_a_thin_client`), drawn within `thinclient_code_minutes` (`code_expired`), by
   a clock not ahead of the server's (`code_time_wrong`);
5. fewer than `thinclient_approvals_per_day` approvals today (`daily_limit`), counted under a database lock;
6. the approval service approves it (`unknown_code`, `key_mismatch`, `not_a_thin_client`, `daily_limit`,
   `approval_service_error`).

Every attempt is written to the Activity Log (subject "Thin client approval: <result>: <name>", the person, the time,
the result; Success or Failed), a refused one too, and an approval also to the admin alert inbox. Settings (Phone App
Settings, the admin): `thinclient_code_minutes` 10 (2 to 30), `thinclient_approvals_per_day` 10 (1 to 100).
"""
import json
import time

import frappe

from erpnext_drive_integrations.private_network import thinclient_approval as rules

_ = getattr(frappe, '_', None) or (lambda text: text)
_whitelist = getattr(frappe, 'whitelist', None) or (lambda **_kwargs: (lambda function: function))
LOCK = 'p234-thinclient-approval'
LOCK_SECONDS = 10


def ensure_role():
    """The role exists on the site (after every migrate); the admin gives it to people in the admin panel. It gives
    nothing in the Desk."""
    if not frappe.db.exists('Role', rules.ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': rules.ROLE, 'desk_access': 0}).insert(ignore_permissions=True)


def _refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(_(message), code, exc or frappe.ValidationError)


def _setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value(key))


def _service(config):
    return rules.Service(config)


def _day_start():
    return frappe.utils.today() + ' 00:00:00'


def approved_today():
    return frappe.db.count('Activity Log', {'subject': ['like', f'{rules.LOG_SUBJECT}: approved: %'],
                                            'status': 'Success', 'creation': ['>=', _day_start()]})


def _log(result, name, ok, detail):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': rules.log_subject(result, name),
                    'content': json.dumps(detail, sort_keys=True)[:2000], 'user': frappe.session.user,
                    'status': 'Success' if ok else 'Failed'}).insert(ignore_permissions=True)


def _require_role():
    """The role, given by the admin; never the built-in Administrator, which the presence rule skips as system work."""
    user = frappe.session.user
    if user in (None, '', 'Guest', 'Administrator') or rules.ROLE not in set(frappe.get_roles(user)):
        _refuse(f'Only people with the role "{rules.ROLE}" can approve a thin client. Ask the admin.', 'not_allowed',
                frappe.PermissionError)


def _config():
    try:
        config = rules.service_config(frappe.conf.get('cloud_thinclient_approval'))
    except rules.RuleError:
        config = None
    if not config:
        _refuse('Approving thin clients from the phone is not set up here. Ask the admin to approve with the typed '
                'code.', 'not_available')
    return config


def _approve(qr):
    from erpnext_drive_integrations.custom_hr import presence
    _require_role()
    config = _config()
    presence.guard('approve')
    try:
        parsed = rules.parse_qr(qr)
        age = rules.check_age(parsed, time.time(), _setting('thinclient_code_minutes'))
    except rules.RuleError as error:
        _refuse(str(error), error.code)
    frappe.local.p234_name = parsed['name']
    limit = _setting('thinclient_approvals_per_day')
    if not frappe.db.sql('SELECT GET_LOCK(%s, %s)', (LOCK, LOCK_SECONDS))[0][0]:
        _refuse('Another approval is being carried out. Try again in a moment.', 'busy')
    try:
        done = approved_today()
        if done >= limit:
            _refuse(f'{limit} thin clients were approved from the phone today, the most allowed. The admin can still '
                    'approve with the typed code.', 'daily_limit')
        try:
            result = _service(config).approve(parsed)
        except rules.RuleError as error:
            _refuse(str(error), error.code)
        _log('approved', result['name'], True, {'result': 'approved', 'name': result['name'],
                                               'node_id': result['node_id'], 'until': result['until'],
                                               'machine_key': parsed['machine_key'][:16], 'code_age_s': age})
    finally:
        frappe.db.sql('SELECT RELEASE_LOCK(%s)', (LOCK,))
    try:
        from erpnext_drive_integrations.private_network import api
        api._record('approved from the phone', result['name'],
                    f'Thin client {result["name"]} (device {result["node_id"]}) was approved from the phone app and '
                    f'is on the network until {result["until"] or "its expiry"}.')
    except Exception:  # noqa: BLE001 - the approval is done and logged; the inbox entry must not undo it
        pass
    return {'ok': True, 'name': result['name'], 'node_id': result['node_id'], 'until': result['until'],
            'approved_today': done + 1, 'per_day': limit}


def _log_refusal(qr):
    """A refused attempt is kept too: the request's own work is rolled back first (so nothing half-done stays, and
    the signature's one-use mark is released as for any refused decision, S10), then the log row is committed."""
    code = (getattr(frappe.local, 'response', None) or {}).get('code') or 'error'
    name = getattr(frappe.local, 'p234_name', None)
    if not name:
        try:
            name = rules.parse_qr(qr)['name']
        except rules.RuleError:
            name = None
    try:
        frappe.db.rollback()
        _log(code, name, False, {'result': code, 'name': name})
        frappe.db.commit()
    except Exception:  # noqa: BLE001 - the refusal itself must reach the app
        frappe.log_error(title='P234: a refused thin-client approval could not be logged')


@_whitelist(methods=['POST'])
def approve_thinclient(qr=None, request_id=None):
    """Approve the thin client whose QR code the app scanned. From the key phone's app only, signed with the phone
    key (`X-Signed-Decision`); once per `request_id`, a resend answers the first answer."""
    from erpnext_drive_integrations.custom_hr import request_log
    frappe.local.p234_name = None
    try:
        return request_log.once(rules.METHOD, request_id, lambda: _approve(qr), content={'qr': qr})
    except Exception:
        _log_refusal(qr)
        raise
