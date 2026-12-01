"""Other approvals in the phone app (P118): payments, purchases, leave, petty cash, the store and any other ERPNext
document under a workflow.

The app shows the actions each workflow has (owner, 28 November 2026). ERPNext's own workflow decides who may act,
by role and by the workflow's conditions; these calls stand in front of it so the app can:

* list what waits for the person, with what its screen shows (`listing`), from the same waiting records as the
  numbers of "what waits for me" (`service.waiting`), so the two never disagree;
* open one item (`read`): its title, who sent it, since when, the amount from the document as it is now (never from
  an alert), the state, the version (`modified`) and the actions this person may take;
* decide it (`decide`) on the version the person saw, once per request ID (the request log of P103), with an answer
  the app can tell apart: `done`, `decided` (someone else decided first: who, when, the state now), `changed` (changed
  since it was opened), `own_document`, `not_allowed`, `refused` (ERPNext's own sentence).

Nobody approves their own document (owner, 1 December 2026): neither the person who made it nor the employee it is
for, whatever the workflow's "allow self approval" says. Attendance, its exceptions and team tasks have calls of
their own (`custom_hr.api`, `team_tasks.api`) and are refused here (`own_screen`). The Desk keeps ERPNext's own
workflow buttons unchanged.
"""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import request_log
from erpnext_drive_integrations.notifications import rules, service

# Decided through their own calls, with their own rules.
OWN_SCREEN = (rules.ATTENDANCE, 'Field Attendance Exception', 'Team Task')


def _me():
    user = frappe.session.user
    if not user or user == 'Guest':
        frappe.throw(_('Please sign in again.'), frappe.AuthenticationError)
    return user


def _workflow(doctype):
    from frappe.model.workflow import get_workflow_name
    return get_workflow_name(doctype)


def _why_not(doctype, name, user):
    """Why this person cannot open this approval here, as (sentence, code, error), or None when they can."""
    if not doctype or not name:
        return _('Choose the document to open.'), 'not_found', None
    if doctype in OWN_SCREEN:
        return _('This is decided in its own screen.'), 'own_screen', None
    if not _workflow(doctype):
        return _('This document has no approval.'), 'no_workflow', None
    if not frappe.db.exists(doctype, name):
        return _('This document no longer exists.'), 'not_found', frappe.DoesNotExistError
    if not frappe.has_permission(doctype, 'read', name, user=user):
        return _('You may not open this document.'), 'not_allowed', frappe.PermissionError
    return None


def _open(doctype, name, user, for_update=False):
    problem = _why_not(doctype, name, user)
    if problem:
        request_log.refuse(*problem)
    return frappe.get_doc(doctype, name, for_update=for_update)


def _state(doc):
    field = frappe.get_cached_value('Workflow', _workflow(doc.doctype), 'workflow_state_field')
    return (doc.get(field) if field else None) or ''


def _own(doc, user):
    employee = doc.get('employee')
    employee_user = employee and frappe.db.get_value('Employee', employee, 'user_id')
    return rules.own_document(user, doc.owner, employee_user)


def _actions(doc, user):
    """The workflow's actions this person may take now, in the workflow's order; none on their own document."""
    if _own(doc, user):
        return []
    from frappe.model.workflow import get_transitions
    try:
        transitions = get_transitions(doc)
    except frappe.ValidationError:
        return []
    actions = []
    for transition in transitions or []:
        action = transition.get('action')
        if action and action not in actions:
            actions.append(action)
    return actions


def _amount(doc):
    field, currency_field = rules.amount_field(doc.doctype)
    if not field or not doc.meta.has_field(field):
        return None, None
    currency = (currency_field and doc.get(currency_field)) or (
        doc.get('company') and frappe.get_cached_value('Company', doc.company, 'default_currency'))
    return rules.amount_text(doc.get(field), doc.precision(field)), currency or None


def _title(doc):
    try:
        title = doc.get_title()
    except Exception:  # noqa: BLE001 - a document type without a title field
        title = None
    return str(title or doc.name)


def _person(user):
    return {'user': user, 'name': frappe.utils.get_fullname(user) if user else None}


def _waiting(doctype, name):
    """Who this thing waits for now: the open records of the notification service."""
    return frappe.get_all(service.RECORD, filters={'kind': rules.DECIDE, 'reference_doctype': doctype,
                                                    'reference_name': name, 'open_key': ['is', 'set']},
                          fields=['user', 'waiting_since'])


def view(doc, user):
    """What the app's screen shows for one approval, as the person may see it now."""
    actions = _actions(doc, user)
    waiting = _waiting(doc.doctype, doc.name)
    mine = [row.get('waiting_since') for row in waiting if row.get('user') == user]
    amount, currency = _amount(doc)
    return {
        'doctype': doc.doctype, 'name': doc.name, 'about': rules.about(doc.doctype), 'title': _title(doc),
        'state': _state(doc), 'version': rules.stamp(doc.modified), 'sent_by': _person(doc.owner),
        'since': rules.stamp(min(mine)) if mine else None, 'amount': amount, 'currency': currency,
        'actions': actions, 'own': _own(doc, user), 'path': rules.desk_path(doc.doctype, doc.name),
        # Who else may decide it: only for a person who may decide it themselves (P118, point 3).
        'others': [_person(row.get('user')) for row in waiting if actions and row.get('user') != user]}


def listing():
    """The approvals waiting for the signed-in person (other than attendance and tasks), oldest first, each as `view`
    gives it, with the mark its phone alert carried."""
    user = _me()
    rows = frappe.get_all(service.RECORD, filters={'user': user, 'kind': rules.DECIDE, 'open_key': ['is', 'set']},
                          fields=['reference_doctype', 'reference_name', 'waiting_since'],
                          order_by='waiting_since asc')
    items, more = [], False
    for row in rows:
        doctype, name = row.get('reference_doctype'), row.get('reference_name')
        if doctype in OWN_SCREEN or _why_not(doctype, name, user):
            continue  # attendance and tasks have their own calls; a document the person may no longer open is left out
        if len(items) == rules.APPROVALS_LIMIT:
            more = True
            break
        item = view(frappe.get_doc(doctype, name), user)
        item['mark'] = service._mark(user, doctype, name)
        items.append(item)
    return {'items': items, 'more': more}


def read(doctype, name):
    user = _me()
    return view(_open(doctype, name, user), user)


def _now(doctype, name):
    """What the document is now, for a person whose decision came too late."""
    values = frappe.db.get_value(doctype, name, ['modified', 'modified_by'], as_dict=True) or {}
    doc = frappe.get_doc(doctype, name)
    return {'state': _state(doc), 'version': rules.stamp(values.get('modified')),
            'decided_by': _person(values.get('modified_by')), 'decided_at': rules.stamp(values.get('modified'))}


def _too_late(code, doctype, name):
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['now'] = _now(doctype, name)
    sentence = (_('Someone else decided this first. Refresh to see it now.') if code == 'decided'
                else _('This document changed after you opened it. Refresh before deciding.'))
    request_log.refuse(sentence, code, frappe.TimestampMismatchError)


def decide(doctype, name, action, version=None, state=None):
    """Take one of the workflow's actions on the document, as the signed-in person, on the version they saw. The
    caller (`api.approval_decide`) carries it out once per request ID."""
    user = _me()
    action = str(action or '').strip()
    if not action:
        request_log.refuse(_('Choose what to do.'), 'action_missing')
    doc = _open(doctype, name, user, for_update=True)   # a second approver waits here until the first has decided
    late = rules.stale(version, state, rules.stamp(doc.modified), _state(doc))
    if late:
        _too_late(late, doctype, name)
    if _own(doc, user):
        request_log.refuse(_('You cannot approve your own document.'), 'own_document', frappe.PermissionError)
    if action not in _actions(doc, user):
        request_log.refuse(_('You cannot take this action on this document now.'), 'not_allowed',
                           frappe.PermissionError)
    from frappe.model.workflow import apply_workflow
    try:
        done = apply_workflow(doc.as_dict(), action)
    except frappe.TimestampMismatchError:
        _too_late('changed', doctype, name)
    except frappe.PermissionError as error:
        request_log.refuse(str(error) or _('You cannot take this action on this document now.'), 'not_allowed',
                           frappe.PermissionError)
    except frappe.ValidationError as error:
        frappe.clear_messages()
        request_log.refuse(str(error) or _('ERPNext refused this action.'), 'refused')
    return {'code': 'done', 'doctype': doctype, 'name': name, 'action': action, 'state': _state(done),
            'version': rules.stamp(done.modified)}
