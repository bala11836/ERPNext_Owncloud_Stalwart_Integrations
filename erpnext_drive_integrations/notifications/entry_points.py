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
in `hooks.py`; each checks the document or every document named, then calls Frappe's own with the same arguments),
and the REST routes, checked in an `auth_hooks` entry, after Frappe has signed the caller in: `/api/resource` and
`/api/v1/resource` (the body read as Frappe reads it, and `run_method`), `/api/v2/document` (with `/method/submit`
and `/method/cancel`; a name may hold "/"), v2's fixed `/api/v2/method/run_doc_method`, and the MCP endpoint
`/api/v2/mcp` (`call_document_method` submit or cancel; `create_document` and `update_document` carrying
`docstatus`). The workflow's own calls (`apply_workflow`, `bulk_workflow_approval`) are not entry points here: they
are the way. Patches, migrations and the Administrator are not checked; a caller who is not signed in is answered
`not_allowed`.

Two tools that would submit documents for a person are held to the same rule (owner, 1 December 2026, "all as
recommended"):

* **The Bank Reconciliation Tool** makes its Journal and Payment Entries as **drafts** when their document type has
  an active workflow with a submitted state: ERPNext's own code runs, and only its submit is held back
  (`hold_submit`); the entry then goes through its approval, and the bank transaction is matched once it is
  approved. The answer says which entry was made and that it waits for approval (`waits_for_approval`).
* **Data Import's "Submit after import"** is refused for such a document type (`check_data_import`): the imported
  documents stay drafts and go through their approval.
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

@frappe.whitelist(methods=['POST', 'PUT'])
def client_insert(doc=None):
    check_doc(doc)
    from frappe import client
    return client.insert(doc)


@frappe.whitelist(methods=['POST', 'PUT'])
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
    # Frappe's own map: "Update" on a draft submits it.
    target = {'Save': 0, 'Submit': 1, 'Update': 1, 'Cancel': 2}.get(action)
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


@frappe.whitelist(allow_guest=True)
def run_doc_method(method, docs=None, dt=None, dn=None, arg=None, args=None):
    """As Frappe's own, which a guest may call: Frappe's inner call still checks the document method's own whitelist
    and guest flag."""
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
def cancel_all_linked_docs(docs=None, ignore_doctypes_on_cancel_all=None, root_doctype=None, root_name=None):
    """Every document Frappe would cancel (the linked ones and the root), checked before Frappe cancels any of them
    or queues the job that does."""
    if root_doctype and root_name:
        check_named(root_doctype, root_name, 2)
    for doc in _parse(docs) or []:
        if isinstance(doc, dict):
            check_named(doc.get('doctype'), doc.get('name'), 2)
    from frappe.desk.form import linked_with
    return linked_with.cancel_all_linked_docs(docs=docs, ignore_doctypes_on_cancel_all=ignore_doctypes_on_cancel_all,
                                              root_doctype=root_doctype, root_name=root_name)


# The Bank Reconciliation Tool (ERPNext). Its whitelisted calls that make and submit an entry; the bulk ones run once
# per bank transaction, so one held entry does not stop the others.
BANK_TOOL = 'erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool'
WAITS = 'The entry was made as a draft and waits for its approval. Match the bank transaction once it is approved.'


class HeldForApproval(Exception):
    """Raised in `before_submit` while a bank tool call runs, for a document its workflow must submit. Nothing of the
    submission is written; the draft the tool inserted stays."""


def hold_submit(doc, method=None):
    """`before_submit`, on every document: while the Bank Reconciliation Tool runs for the person, a document whose
    type has an active workflow with a submitted state is not submitted: it stays a draft for its approval."""
    held = getattr(frappe.flags, 'approval_held_entries', None)
    if held is None:
        return
    workflow = approvals.workflow_of(doc.doctype)
    if workflow and rules.docstatus_change_refused(0, 1, workflow.get('states'), workflow.get('transitions')):
        held.append({'doctype': doc.doctype, 'name': doc.name})
        raise HeldForApproval(doc.name)


def _bank_tool():
    import importlib
    return importlib.import_module(BANK_TOOL)


def _held(call):
    """Run one bank tool call; when its entry is held for approval, answer which entry and that it waits."""
    frappe.flags.approval_held_entries = []
    try:
        return call()
    except HeldForApproval:
        entries = list(getattr(frappe.flags, 'approval_held_entries', None) or [])
        return {'waits_for_approval': True, 'entry': entries[0] if entries else None, 'message': _(WAITS)}
    finally:
        frappe.flags.approval_held_entries = None


def _each(names, call):
    """A bulk bank tool call, one bank transaction at a time, with ERPNext's own code for each."""
    out = []
    for name in _parse(names) or []:
        answer = _held(lambda name=name: call([name]))
        if isinstance(answer, list):
            out.extend(answer)
        else:
            out.append(dict(answer, bank_transaction=name))
    return out


@frappe.whitelist(methods=['POST'])
def bank_journal_entry(bank_transaction_name, reference_number=None, reference_date=None, posting_date=None,
                       entry_type=None, second_account=None, mode_of_payment=None, party_type=None, party=None,
                       allow_edit=None):
    return _held(lambda: _bank_tool().create_journal_entry_bts(
        bank_transaction_name, reference_number=reference_number, reference_date=reference_date,
        posting_date=posting_date, entry_type=entry_type, second_account=second_account,
        mode_of_payment=mode_of_payment, party_type=party_type, party=party, allow_edit=allow_edit))


@frappe.whitelist(methods=['POST'])
def bank_payment_entry(bank_transaction_name, reference_number=None, reference_date=None, party_type=None,
                       party=None, posting_date=None, mode_of_payment=None, project=None, cost_center=None,
                       allow_edit=None):
    return _held(lambda: _bank_tool().create_payment_entry_bts(
        bank_transaction_name, reference_number=reference_number, reference_date=reference_date,
        party_type=party_type, party=party, posting_date=posting_date, mode_of_payment=mode_of_payment,
        project=project, cost_center=cost_center, allow_edit=allow_edit))


@frappe.whitelist(methods=['POST'])
def bank_internal_transfer(bank_transaction_name, posting_date, reference_date, reference_no, paid_from, paid_to,
                           custom_remarks=False, remarks=None, mirror_transaction_name=None, dimensions=None):
    return _held(lambda: _bank_tool().create_internal_transfer(
        bank_transaction_name, posting_date, reference_date, reference_no, paid_from, paid_to,
        custom_remarks=custom_remarks, remarks=remarks, mirror_transaction_name=mirror_transaction_name,
        dimensions=dimensions))


@frappe.whitelist(methods=['POST'])
def bank_bulk_internal_transfer(bank_transaction_names, bank_account):
    return _each(bank_transaction_names,
                 lambda names: _bank_tool().create_bulk_internal_transfer(names, bank_account))


@frappe.whitelist(methods=['POST'])
def bank_entry_and_reconcile(bank_transaction_name, cheque_date, posting_date, cheque_no, entries, user_remark=None,
                             voucher_type='Bank Entry', dimensions=None):
    return _held(lambda: _bank_tool().create_bank_entry_and_reconcile(
        bank_transaction_name, cheque_date, posting_date, cheque_no, entries, user_remark=user_remark,
        voucher_type=voucher_type, dimensions=dimensions))


@frappe.whitelist(methods=['POST'])
def bank_bulk_entry_and_reconcile(bank_transactions, account):
    return _each(bank_transactions, lambda names: _bank_tool().create_bulk_bank_entry_and_reconcile(names, account))


@frappe.whitelist(methods=['POST'])
def bank_payment_entry_and_reconcile(bank_transaction_name, payment_entry_doc):
    return _held(lambda: _bank_tool().create_payment_entry_and_reconcile(bank_transaction_name, payment_entry_doc))


@frappe.whitelist(methods=['POST'])
def bank_bulk_payment_entry_and_reconcile(bank_transaction_names, party_type, party, account, mode_of_payment=None):
    return _each(bank_transaction_names, lambda names: _bank_tool().create_bulk_payment_entry_and_reconcile(
        names, party_type, party, account, mode_of_payment=mode_of_payment))


# Data Import (Frappe): "Submit after import" is off for a document type its workflow submits.
DATA_IMPORT_REFUSED = ('"Submit after import" is off for {0}: its documents are submitted through their approval. '
                       'Untick it; the imported documents stay drafts.')


def check_data_import(doc, method=None):
    """Data Import, on save: refuse "Submit after import" for a document type with an active workflow that has a
    submitted state (owner, 1 December 2026)."""
    if not doc.get('submit_after_import') or not doc.get('reference_doctype'):
        return
    workflow = approvals.workflow_of(doc.reference_doctype)
    if workflow and rules.docstatus_change_refused(0, 1, workflow.get('states'), workflow.get('transitions')):
        approvals._refuse(_(DATA_IMPORT_REFUSED).format(_(doc.reference_doctype)), 'not_through_workflow',
                          frappe.PermissionError)


@frappe.whitelist(methods=['POST'])
def data_import_start(data_import):
    """Frappe's "Start Import", checked again for an import saved before this rule."""
    check_data_import(frappe.get_doc('Data Import', data_import))
    from frappe.core.doctype.data_import import data_import as module
    return module.form_start_import(data_import)


def _json_body():
    request = getattr(frappe, 'request', None)
    try:
        body = request.get_json(silent=True) if request is not None else None
    except Exception:  # noqa: BLE001
        body = None
    return body if body is not None else dict(frappe.form_dict or {})


def _v1_body():
    """v1's body as Frappe reads it (`frappe.api.v1.get_request_form_data`: the JSON body or the `data` field, also
    for other content types), with the query's fields beside it (`run_method`)."""
    values = dict(frappe.form_dict or {})
    try:
        from frappe.api.v1 import get_request_form_data
        data = get_request_form_data()
    except Exception:  # noqa: BLE001 - not a v1 request body
        data = _parse(values.get('data'))
    if isinstance(data, dict):
        values.update(data)
    return values


def _doc_method_intent(method, docs=None, dt=None, dn=None):
    target = {'submit': 1, 'cancel': 2}.get(str(method or ''))
    if target is None:
        return []
    doc = _parse(docs)
    if isinstance(doc, dict):
        return [(doc.get('doctype'), doc.get('name'), target)]
    return [(dt, dn, target)]


MCP_DOCUMENT_TOOLS = ('call_document_method', 'create_document', 'update_document')


def _mcp_intents(body):
    """Frappe's MCP endpoint: JSON-RPC `tools/call` of `call_document_method` (submit, cancel), and of
    `create_document` / `update_document` carrying `docstatus`. A batch is a list."""
    intents = []
    for message in body if isinstance(body, list) else [body]:
        if not isinstance(message, dict) or message.get('method') != 'tools/call':
            continue
        params = message.get('params') or {}
        tool, arguments = params.get('name'), params.get('arguments') or {}
        if tool not in MCP_DOCUMENT_TOOLS or not isinstance(arguments, dict):
            continue
        doctype, name = arguments.get('doctype'), arguments.get('name') or arguments.get('docname')
        if tool == 'call_document_method':
            intents += _doc_method_intent(arguments.get('method'), dt=doctype, dn=name)
            continue
        fields = _parse(arguments.get('data') or arguments.get('doc') or arguments.get('values')) or arguments
        if isinstance(fields, dict) and fields.get('docstatus') is not None:
            intents.append((doctype, name if tool == 'update_document' else None, fields.get('docstatus')))
    return intents


def rest_intents(method, path):
    """What a REST call would do to a document's status: (document type, name or None for a new one, new status)."""
    path = str(path or '').split('?', 1)[0].rstrip('/')
    if str(method or '').upper() == 'POST' and path == '/api/v2/method/run_doc_method':
        body = _json_body()
        return _doc_method_intent(body.get('method'), body.get('docs'), body.get('dt'), body.get('dn'))
    if str(method or '').upper() == 'POST' and path == '/api/v2/mcp':
        return _mcp_intents(_json_body())
    target = rules.rest_target(method, path)
    if not target:
        return []
    doctype, name, kind, version = target
    if kind in ('submit', 'cancel'):
        return [(doctype, name, 1 if kind == 'submit' else 2)]
    body = _v1_body() if version == 'v1' else _json_body()
    if not isinstance(body, dict):
        return []
    if kind in ('read', 'update') and version == 'v1' and body.get('run_method') in ('submit', 'cancel'):
        return [(doctype, name, 1 if body.get('run_method') == 'submit' else 2)]
    if kind in ('insert', 'update') and body.get('docstatus') is not None:
        return [(doctype, name, body.get('docstatus'))]
    return []


def check_rest():
    """An `auth_hooks` entry, so it runs after Frappe has signed the caller in by token, API key or cookie: the REST
    routes and v2's fixed `run_doc_method` and MCP routes that insert, save, submit or cancel a document. A caller who
    is not signed in learns nothing about the document (`not_allowed`); the Administrator is not checked."""
    request = getattr(frappe, 'request', None)
    if request is None:
        return
    intents = rest_intents(request.method, request.path)
    if not intents:
        return
    if frappe.session.user in (None, '', 'Guest'):
        approvals._refuse(_('Please sign in again.'), 'not_allowed', frappe.PermissionError)
    for doctype, name, new in intents:
        if name:
            check_named(doctype, name, new)
        else:
            check(doctype, 0, new)
