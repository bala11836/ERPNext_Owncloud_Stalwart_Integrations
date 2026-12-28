"""The calls for one personal record or a window (personal_window.py; owner, 27 December 2026): first the Desk's, then those for
the phone app's page "Read one personal record". This file joins the contract the app knows (`contract.MODULES`), with a new number, in
the change that brings that page into the app: a new number before it would switch features of today's apps off. Arguments and answers: API.md, "One personal record"."""
import frappe

from erpnext_drive_integrations.custom_hr import ownership, personal_roles, personal_told, personal_window, presence
from erpnext_drive_integrations.custom_hr.owner_api import _once
from erpnext_drive_integrations.custom_hr.computer_changes import limited


@frappe.whitelist(methods=['POST'])
@limited(20, 'POST')
def ask(record_type, record_name, reason):
    """An administrator asks for one record, on their own computer. Refusals: administrator_unknown, computer_only, sign_in_again,
    answers_not_ready (the phone app has no page yet on which an HR Head answers), reason_needed, record_type_not_personal,
    record_not_found, case_waits_already (also while it is open), no_hr_head, no_owner, own_request (the owner asks for what only the owner answers),
    signin_service_error, server_only."""
    return personal_window.ask(record_type, record_name, reason)


@frappe.whitelist(methods=['GET'])
def mine():
    """The administrator's own cases and windows, on their own computer. Refusals: administrator_unknown, computer_only, sign_in_again."""
    return personal_window.mine()


@frappe.whitelist(methods=['POST'])
@limited(120, 'POST')
def read(case):
    """The one record of an open case. POST: every read is written down. Only on the own computer. Refusals: administrator_unknown, computer_only, sign_in_again,
    record_not_found, case_closed (also when the record is now one that only the owner answers for, and an HR Head said yes)."""
    return personal_window.read(case)


@frappe.whitelist(methods=['POST'])
def finish(case):
    """The administrator, who answers for the record, or the owner ends it. Refusal: case_unknown."""
    return personal_window.finish(case)


@frappe.whitelist(methods=['GET'])
def waiting():
    """For the owner or an HR Head on their own computer, signed in there with the key phone. Refusals: computer_only, sign_in_again, not_allowed,
    owner_only, administrator_no_approval."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    computer_changes.require_admin_computer(heads=True, owner=True)
    return personal_window.waiting()


@frappe.whitelist(methods=['POST'])
@limited(30, 'POST')
def question(case=None, user=None, kinds=None, days=None, reason=None):
    """The answer to a case by who may give it, or the owner's new window, as a QR code for the app they have ("Confirm a change from the
    computer"); `computer_change_status` and `computer_change_cancel` follow it. Refusals: computer_only, sign_in_again, not_allowed,
    owner_only, hr_head_only, own_request, administrator_no_approval, record_not_found,
    case_closed, administrator_unknown, kinds_needed, days_not_allowed, reason_needed, window_open_already, signature_needed."""
    return personal_window.question(case, user, kinds, days, reason)


@frappe.whitelist(methods=['GET'])
@limited(120, 'GET')
def window_choices():
    """For the owner's page /data-window on their computer: `administrators` (`user`, `full_name`), `kinds`, `days`, `most_days`, `open`
    (`case`, `user`, `until`). Refusals: computer_only, sign_in_again, not_allowed, owner_only, server_only."""
    return personal_window.choices()


# ---------- the phone of the owner and of the HR Head ----------

@frappe.whitelist(methods=['GET'])
def owner_data_list():
    """For the owner and an HR Head: `waiting` (the single cases this person answers), `open` (cases, for the owner windows too), each row with
    `whose` (the person's name; null for several people, and in a row somebody else answers), in `waiting` `person_is` (`left` or `asker`: nobody will be told; else null) and in `open`
    `may_end` (whether `owner_data_end` of this person works), `minutes` (how long a record opens), and for
    the owner only `roles` (roles that open personal data and wait, by administrator), `kinds`, `days`, `most_days` (else empty).
    Refusals: phone_only, owner_only, administrator_no_approval."""
    ownership.require_app()
    return dict({'code': 'done'}, **personal_window.waiting())


@frappe.whitelist(methods=['POST'])
def owner_data_decide(case, approve, request_id=None, hold_back=None):
    """`hold_back`: why the person should not be told yet (message_hold). The signed answer to a single case: an HR Head's, or the owner's for a record about the owner or an HR Head. Refusals: phone_only,
    signature_*, hr_head_only, owner_only, own_request, administrator_no_approval, case_unknown, case_closed, record_not_found,
    administrator_unknown, signin_service_error, server_only, and those of every approval (no_check_in, away_today)."""
    presence.guard('approve')
    approve = str(approve).lower() in ('1', 'true', 'yes')
    return _once('owner_data_decide', request_id, lambda: personal_window.decide(case, approve, hold_back), case=case, approve=approve,
                 hold_back=str(hold_back or ''))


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
    """The owner ends a case or a window, an HR Head a case. No signature: it only takes away. Refusals: phone_only, case_unknown."""
    ownership.require_app()
    return _once('owner_data_end', request_id, lambda: personal_window.finish(case), case=case)


@frappe.whitelist(methods=['POST'])
def message_hold(case, reason, request_id=None):
    """The HR Head who answers for the record asks the owner to hold back the message to the person; the owner's own word counts at once.
    Refusals: phone_only, signature_*, hr_head_only, owner_only, own_request, administrator_no_approval, reason_needed, case_unknown,
    case_closed (the person was told, or it is held already), signin_service_error, and those of every approval."""
    presence.guard('approve')
    return _once('message_hold', request_id, lambda: personal_told.ask(case, reason), case=case, reason=reason)


@frappe.whitelist(methods=['POST'])
def message_decide(case, hold, request_id=None):
    """The owner alone. `hold` 1: the person is not told for `mailbox_hold_days` (14), then the owner is asked again every day, and told after 7 days without an answer; 0: they are told. Answers `until`.
    Refusals: phone_only, signature_*, owner_only, case_unknown, case_closed, and those of every approval."""
    presence.guard('approve')
    hold = str(hold).lower() in ('1', 'true', 'yes')
    return _once('message_decide', request_id, lambda: personal_told.decide(case, hold), case=case, hold=hold)


@frappe.whitelist(methods=['POST'])
def owner_role_set(user, role, action, request_id=None):
    """The owner gives (`add`) or takes (`remove`) a role that opens personal data. Refusals: phone_only, signature_*, owner_only,
    role_not_allowed, not_found, person_inactive, role_profile, and those of every approval (no_check_in, away_today)."""
    presence.guard('approve')
    return _once('owner_role_set', request_id, lambda: personal_roles.set_role(user, role, action), user=user, role=role, action=action)
