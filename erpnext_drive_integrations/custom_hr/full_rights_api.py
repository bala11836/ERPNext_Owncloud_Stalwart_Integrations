"""The calls for full rights in the sign-in service (full_rights.py; owner, 27 December 2026): first the Desk's, then those for a screen in
the owner's phone app. No screen shows them yet; their texts are agreed. When the app gets its screen, this file joins the
contract the app knows (`contract.MODULES`); until then no app calls it."""
import frappe

from erpnext_drive_integrations.custom_hr import full_rights, ownership, presence
from erpnext_drive_integrations.custom_hr.computer_changes import limited
from erpnext_drive_integrations.custom_hr.owner_api import _once


@frappe.whitelist(methods=['POST'])
@limited(20, 'POST')
def ask(reason):
    """An administrator asks for full rights, on their own computer. Refusals: administrator_unknown, computer_only, sign_in_again, not_allowed, reason_needed, case_waits_already."""
    return full_rights.ask(reason)


@frappe.whitelist(methods=['GET'])
def mine():
    """The administrator's own questions and windows. Refusal: administrator_unknown."""
    return full_rights.mine()


@frappe.whitelist(methods=['GET'])
def waiting():
    """For the owner on their own computer, signed in there with the key phone: `waiting`, `open`, `ended` (with what was done in each), `minutes`.
    Refusals: computer_only, sign_in_again, not_allowed, owner_only. The phone has `owner_full_rights_list`."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    computer_changes.require_admin_computer(owner=True)
    return full_rights.waiting()


@frappe.whitelist(methods=['POST'])
@limited(30, 'POST')
def question(case):
    """The owner's yes as a QR code for the app they have ("Confirm a change from the computer"); `computer_change_status` and
    `computer_change_cancel` follow it. Refusals: computer_only, sign_in_again, not_allowed, owner_only, case_unknown, case_closed,
    administrator_unknown, signature_needed; at the yes itself also window_open_already, signin_unavailable."""
    return full_rights.question(case)


@frappe.whitelist(methods=['POST'])
def finish(case):
    """The administrator, or the owner, ends it; the owner refuses a question so. No signature: it only takes away. Refusals: case_unknown, signin_unavailable."""
    return full_rights.finish(case)


@frappe.whitelist(methods=['POST'])
def space(case):
    """The Desk in the Windows client, while the sign-in service stands in its own window: whether it goes on, and the seconds left. Refusal: case_unknown."""
    return full_rights.space(case)


# ---------- the owner's phone ----------

@frappe.whitelist(methods=['GET'])
def owner_full_rights_list():
    """As `waiting`. Refusals: phone_only, owner_only."""
    ownership.require_app()
    return dict({'code': 'done'}, **full_rights.waiting())


@frappe.whitelist(methods=['POST'])
def owner_full_rights_decide(case, approve, request_id=None):
    """The owner's signed answer. Refusals: phone_only, signature_*, owner_only, case_unknown, case_closed, administrator_unknown,
    window_open_already, signin_unavailable, and those of every approval (no_check_in, away_today)."""
    presence.guard('approve')
    approve = str(approve).lower() in ('1', 'true', 'yes')
    return _once('owner_full_rights_decide', request_id, lambda: full_rights.decide(case, approve), case=case, approve=approve)


@frappe.whitelist(methods=['POST'])
def owner_full_rights_end(case, request_id=None):
    """The owner ends a window from the phone. No signature. Refusals: phone_only, case_unknown, signin_unavailable."""
    ownership.require_app()
    return _once('owner_full_rights_end', request_id, lambda: full_rights.finish(case), case=case)
