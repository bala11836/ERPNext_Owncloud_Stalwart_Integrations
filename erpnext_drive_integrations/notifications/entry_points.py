"""A document under a workflow is submitted or cancelled through its workflow (P118, decided on the review).

Checked where a person's own request names the document, never on the saves the system makes inside that request:
ERPNext, Frappe HR and the payment apps submit and cancel documents of their own inside a user's request (a gain or
loss Journal Entry, a payroll accrual, Attendance from a leave or shift request, a payout), and those stay untouched.

The rule (`rules.docstatus_change_refused`), on a document type with an active workflow:

* a submission (document status 0 to 1, also a new document inserted already submitted) is refused when the workflow
  has a submitted state: the workflow's action submits it;
* a cancellation (1 to 2) is refused only when the workflow has a transition into a cancelled state (as Frappe's own
  `can_cancel_document`); without one, a plain Cancel is how the document is cancelled.

The entry points: Frappe's whitelisted calls that submit, cancel or save a document (`override_whitelisted_methods`
in `hooks.py`; each checks the document or every document named, then calls Frappe's own), and the
REST routes (`before_request`: `/api/resource`, `/api/v1/resource`, `/api/v2/document`). The workflow's own calls
(`apply_workflow`, `bulk_workflow_approval`) are not entry points here: they are the way. Patches, migrations and the
Administrator are not checked.
"""
import json

import frappe
from frappe import _

from erpnext_drive_integrations.notifications import approvals, rules

REFUSED = 'Submit or cancel this document through its approval.'


def _parse(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _docstatus(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def check(doctype, old_docstatus, new_docstatus):
    """Refuse a change of document status that the workflow of this document type must make."""
    if not doctype or approvals._system_work():
        return
    old, new = _docstatus(old_docstatus), _docstatus(new_docstatus)
    if old == new:
        return
    workflow = approvals.workflow_of(doctype)
    if workflow and rules.docstatus_change_refused(old, new, workflow.get('states'), workflow.get('transitions')):
        approvals._refuse(_(REFUSED), 'not_through_workflow', frappe.PermissionError)


def _stored(doctype, name):
    return _docstatus(frappe.db.get_value(doctype, name, 'docstatus')) if doctype and name else 0


def check_doc(doc, new_docstatus=None):
    """A document as a request sends it (a dict or JSON): its new status against the one stored (0 when new)."""
    doc = _parse(doc) or {}
    if not isinstance(doc, dict):
        return
    new = doc.get('docstatus') if new_docstatus is None else new_docstatus
    if new is None:
        return
    check(doc.get('doctype'), _stored(doc.get('doctype'), doc.get('name')), new)


def check_named(doctype, name, new_docstatus):
    check(doctype, _stored(doctype, name), new_docstatus)


# The whitelisted calls. Each takes what Frappe's own takes, checks, then calls Frappe's own.

@frappe.whitelist(methods=['POST'])
def client_insert(doc=None):
    check_doc(doc)
    from frappe import client
    return client.insert(doc)


@frappe.whitelist(methods=['POST'])
def client_insert_many(docs=None):
    for doc in _parse(docs) or []:
        check_doc(doc)
    from frappe import client
    return client.insert_many(docs)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_save(doc):
    check_doc(doc)
    from frappe import client
    return client.save(doc)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_submit(doc):
    check_doc(doc, 1)
    from frappe import client
    return client.submit(doc)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_cancel(doctype, name):
    check_named(doctype, name, 2)
    from frappe import client
    return client.cancel(doctype, name)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_set_value(doctype, name, fieldname, value=None):
    values = _parse(fieldname)
    new = values.get('docstatus') if isinstance(values, dict) else (value if values == 'docstatus' else None)
    if new is not None:
        check_named(doctype, name, new)
    from frappe import client
    return client.set_value(doctype, name, fieldname, value)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_bulk_update(docs):
    for doc in _parse(docs) or []:
        if isinstance(doc, dict) and doc.get('docstatus') is not None:
            check_named(doc.get('doctype'), doc.get('docname') or doc.get('name'), doc.get('docstatus'))
    from frappe import client
    return client.bulk_update(docs)


@frappe.whitelist(methods=['POST', 'PUT'])
def form_savedocs(doc, action):
    target = {'Submit': 1, 'Cancel': 2}.get(action)
    check_doc(doc, target)
    from frappe.desk.form import save
    return save.savedocs(doc, action)


@frappe.whitelist(methods=['POST', 'PUT'])
def form_cancel(doctype=None, name=None, workflow_state_fieldname=None, workflow_state=None):
    check_named(doctype, name, 2)
    from frappe.desk.form import save
    return save.cancel(doctype, name, workflow_state_fieldname, workflow_state)


@frappe.whitelist(methods=['POST', 'PUT'])
def bulk_submit_cancel_or_update(doctype, docnames, action='submit', data=None, task_id=None):
    """Every document named is checked before Frappe runs or queues any of them."""
    target = {'submit': 1, 'cancel': 2}.get(str(action or '').lower())
    names = _parse(docnames) or []
    values = _parse(data) or {}
    if target is None and isinstance(values, dict) and values.get('docstatus') is not None:
        target = values.get('docstatus')
    if target is not None:
        for name in names:
            check_named(doctype, name, target)
    from frappe.desk.doctype.bulk_update import bulk_update
    return bulk_update.submit_cancel_or_update_docs(doctype, docnames, action, data, task_id)


@frappe.whitelist()
def run_doc_method(method, docs=None, dt=None, dn=None, arg=None, args=None):
    target = {'submit': 1, 'cancel': 2}.get(str(method or ''))
    if target is not None:
        doc = _parse(docs)
        if isinstance(doc, dict):
            check_named(doc.get('doctype'), doc.get('name'), target)
        else:
            check_named(dt, dn, target)
    from frappe import handler
    return handler.run_doc_method(method, docs=docs, dt=dt, dn=dn, arg=arg, args=args)


@frappe.whitelist(methods=['POST'])
def cancel_all_linked_docs(docs, ignore_doctypes_on_cancel_all=None):
    for doc in _parse(docs) or []:
        if isinstance(doc, dict):
            check_named(doc.get('doctype'), doc.get('name'), 2)
    from frappe.desk.form import linked_with
    return linked_with.cancel_all_linked_docs(docs, ignore_doctypes_on_cancel_all=ignore_doctypes_on_cancel_all)


def _body():
    """What the REST call sends: Frappe's form dict (the JSON body), with v1's `data` read as the document."""
    values = dict(frappe.form_dict or {})
    data = _parse(values.get('data'))
    if isinstance(data, dict):
        values.update(data)
    return values


def check_rest():
    """`before_request`: the REST routes that insert, save, submit or cancel one document."""
    request = getattr(frappe, 'request', None)
    if request is None or approvals._system_work():
        return
    target = rules.rest_target(request.method, request.path)
    if not target:
        return
    doctype, name, kind = target
    body = _body()
    if kind == 'insert':
        if body.get('docstatus') is not None:
            check(doctype, 0, body.get('docstatus'))
    elif kind == 'update':
        method = body.get('run_method')
        if method in ('submit', 'cancel'):
            check_named(doctype, name, 1 if method == 'submit' else 2)
        elif body.get('docstatus') is not None:
            check_named(doctype, name, body.get('docstatus'))
    else:
        check_named(doctype, name, 1 if kind == 'submit' else 2)
