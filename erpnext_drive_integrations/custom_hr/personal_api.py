"""The calls for one personal record or a window (personal_window.py; owner, 27 December 2026): first the Desk's, then those for
a screen in the owner's phone app. No screen shows them yet: their texts wait for the owner. When the app gets its screen, this
file joins the contract the app knows (`contract.MODULES`); until then no app calls it."""
import frappe

from erpnext_drive_integrations.custom_hr import ownership, personal_roles, personal_window, presence
from erpnext_drive_integrations.custom_hr.owner_api import _once
from erpnext_drive_integrations.custom_hr.computer_changes import limited


@frappe.whitelist(methods=['POST'])
@limited(20, 'POST')
def ask(record_type, record_name, reason):
    """An administrator asks for one record. Refusals: administrator_unknown, reason_needed, record_type_not_personal,
    record_not_found, case_waits_already."""
    return personal_window.ask(record_type, record_name, reason)


@frappe.whitelist(methods=['GET'])
def mine():
    """The administrator's own cases and windows. Refusal: administrator_unknown."""
    return personal_window.mine()


@frappe.whitelist(methods=['POST'])
@limited(120, 'POST')
def read(case):
    """The one record of an open case. POST: every read is written down. Refusals: administrator_unknown, case_closed, record_not_found."""
    return personal_window.read(case)


@frappe.whitelist(methods=['POST'])
def finish(case):
    """The administrator, or the owner, ends it. Refusal: case_unknown."""
    return personal_window.finish(case)


@frappe.whitelist(methods=['GET'])
def waiting():
    """For the owner at a computer. Refusal: owner_only."""
    return personal_window.waiting()


@frappe.whitelist(methods=['POST'])
@limited(30, 'POST')
def question(case=None, user=None, kinds=None, days=None, reason=None):
    """The owner's answer to a case, or a new window, as a QR code for the app they have ("Confirm a change from the computer");
    `computer_change_status` and `computer_change_cancel` follow it. Refusals: computer_only, sign_in_again, not_allowed, owner_only,
    case_closed, administrator_unknown, kinds_needed, days_not_allowed, reason_needed, window_open_already, signature_needed."""
    return personal_window.question(case, user, kinds, days, reason)


# ---------- the owner's phone ----------

@frappe.whitelist(methods=['GET'])
def owner_data_list():
    """For the owner: `waiting` (single cases an administrator asked for), `open` (cases and windows), `roles` (roles that open
    personal data and wait for the owner, by administrator), `kinds`, `days`, `most_days`. Refusals: phone_only, owner_only."""
    ownership.require_app()
    return dict({'code': 'done'}, **personal_window.waiting())


@frappe.whitelist(methods=['POST'])
def owner_data_decide(case, approve, request_id=None):
    """The owner's signed answer to a single case. Refusals: phone_only, signature_*, owner_only, case_unknown, case_closed,
    administrator_unknown, and those of every approval (no_check_in, away_today)."""
    presence.guard('approve')
    approve = str(approve).lower() in ('1', 'true', 'yes')
    return _once('owner_data_decide', request_id, lambda: personal_window.decide(case, approve), case=case, approve=approve)


@frappe.whitelist(methods=['POST'])
def owner_window_open(user, kinds, reason, days=None, request_id=None):
    """The owner opens a window for one administrator; `kinds`: some of employees, leave, pay, with commas. Refusals: phone_only,
    signature_*, owner_only, administrator_unknown, kinds_needed, days_not_allowed, reason_needed, window_open_already, and those of every
    approval (no_check_in, away_today)."""
    presence.guard('approve')
    return _once('owner_window_open', request_id, lambda: personal_window.open_window(user, kinds, days, reason),
                 user=user, kinds=str(kinds), days=str(days or ''), reason=reason)


@frappe.whitelist(methods=['POST'])
def owner_data_end(case, request_id=None):
    """The owner ends a case or a window. No signature: it only takes away. Refusals: phone_only, case_unknown."""
    ownership.require_app()
    return _once('owner_data_end', request_id, lambda: personal_window.finish(case), case=case)


@frappe.whitelist(methods=['POST'])
def owner_role_set(user, role, action, request_id=None):
    """The owner gives (`add`) or takes (`remove`) a role that opens personal data. Refusals: phone_only, signature_*, owner_only,
    role_not_allowed, not_found, person_inactive, role_profile, and those of every approval (no_check_in, away_today)."""
    presence.guard('approve')
    return _once('owner_role_set', request_id, lambda: personal_roles.set_role(user, role, action), user=user, role=role, action=action)
