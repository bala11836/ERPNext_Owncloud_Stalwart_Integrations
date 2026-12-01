"""Pay records are private (owner, 1 December 2026: decision 13, and decision 26 on who may see them).

Pay records are seen only by the person they are for, the HR Head (role HR Manager) and the admin (System Manager,
Administrator). HR User (the HR Exec) sees none of anyone else's, and nobody can share or assign one to anyone else.
A person still sees their own salary package and bank details (`my_pay_details`).

Why a manager saw them: ERPNext's Employee is a tree on `reports_to`, and a person's User Permission on their own
Employee record also allows every record below it unless "hide descendants" is ticked (Frappe v16
`permissions.has_user_permission` / `get_allowed_docs_for_doctype`). Frappe HR gives the Employee role read (and on
some, write, create and submit) on its pay records, filtered by those User Permissions, so a manager read and could
act on the pay records of everyone reporting to them (found on the test site, 1 December 2026). Ticking "hide
descendants" would also hide the team's Employee records, leave and attendance from managers, so this narrows only
the pay records:

* `query` and `has_permission` (Frappe's permission hooks) for every doctype in PAY_DOCTYPES;
* `share_guard` and `assignment_guard` (DocShare and ToDo `validate`): a pay record is shared or assigned only to
  its person or the HR Head and the admin, never to everyone;
* `make_salary_slip_from_timesheet`: Frappe HR's own call builds a payslip for any timesheet the caller may read;
* `employee_dashboard`: the Payroll and Benefit groups leave a non-pay user's Employee dashboard;
* `setup` (after every migrate): the Employee record's pay fields move to permission level 1, which only the HR Head
  and the admin read. Frappe's permission levels follow roles, not records, so a person's own values come through
  `my_pay_details` instead.

The hooks live in `custom_hr/pay_hooks.py`, which the app loads whether or not field attendance is switched on.
"""
import frappe

# The pay records, checked against Frappe HR v16.60.0 (1 December 2026). Each has an `employee` link and shows or
# changes pay: the Employee role reads (and on several, writes, creates or submits) all of them except Additional
# Salary (kept here so a later role change cannot open it). Left out: Gratuity, Full and Final Statement and Arrear
# (HR roles only), Payroll Entry (no `employee` link), Employee Advance (its Expense Approver, often the manager, must
# read it to approve it) and Overtime Slip (its Leave Approver must).
PAY_DOCTYPES = ('Salary Slip', 'Salary Structure Assignment', 'Additional Salary', 'Employee Tax Exemption Declaration',
                'Employee Tax Exemption Proof Submission', 'Employee Benefit Application', 'Employee Benefit Claim',
                'Employee Benefit Ledger', 'Salary Withholding', 'Employee Incentive', 'Retention Bonus',
                'Leave Encashment', 'Employee Promotion', 'Employee Other Income', 'Payroll Correction',
                'Bank Details Change Request')
# Owner, decision 26: the HR Head and the admin; HR User (the HR Exec) does not see anyone's pay.
SEE_ALL = frozenset({'HR Manager', 'System Manager'})
# The Employee record's pay fields, read and written at permission level 1 by SEE_ALL only.
EMPLOYEE_PAY_FIELDS = ('ctc', 'salary_mode', 'bank_name', 'bank_ac_no', 'iban')
PAY_GROUPS = ('Payroll', 'Benefit')  # the Employee dashboard's groups of pay records (Frappe HR dashboard_overrides)


def sees_all(user):
    return user == 'Administrator' or bool(SEE_ALL & set(frappe.get_roles(user)))


def own_employees(user):
    return frappe.get_all('Employee', filters={'user_id': user}, pluck='name') if user and user != 'Guest' else []


def may_see(employee, user):
    """The person themselves, the HR Head or the admin."""
    if not user or user == 'Guest':
        return False
    return sees_all(user) or (bool(employee) and employee in own_employees(user))


def query(user=None, doctype=None):
    """permission_query_conditions for PAY_DOCTYPES: nothing for the HR Head and the admin; otherwise only one's own."""
    user = user or frappe.session.user
    if sees_all(user):
        return ''
    table = f'`tab{doctype or "Salary Slip"}`'
    mine = own_employees(user)
    if not mine:
        return '1=0'
    return f"{table}.`employee` in ({', '.join(frappe.db.escape(name) for name in mine)})"


def has_permission(doc, ptype=None, user=None, debug=False, **kwargs):
    """has_permission for PAY_DOCTYPES, for every kind of access. Frappe treats any falsy answer as a refusal (v16
    `has_controller_permissions`), so this answers True where it does not object."""
    user = user or frappe.session.user
    return may_see(doc.get('employee'), user)


def _pay_employee(doctype, name):
    if doctype not in PAY_DOCTYPES or not name:
        return None, False
    return frappe.db.get_value(doctype, name, 'employee'), True


def share_guard(doc, method=None):
    """DocShare.validate: a pay record is never shared with everyone, nor with anyone but its person, the HR Head or
    the admin."""
    employee, pay = _pay_employee(doc.get('share_doctype'), doc.get('share_name'))
    if not pay:
        return
    if doc.get('everyone') or not may_see(employee, doc.get('user')):
        frappe.throw('A pay record is shared only with its person, the HR Head or the admin.', frappe.PermissionError)


def assignment_guard(doc, method=None):
    """ToDo.validate (Assign To and Assignment Rules make ToDos and share the record): a pay record is assigned only to
    its person, the HR Head or the admin."""
    employee, pay = _pay_employee(doc.get('reference_type'), doc.get('reference_name'))
    if pay and doc.get('allocated_to') and not may_see(employee, doc.get('allocated_to')):
        frappe.throw('A pay record is assigned only to its person, the HR Head or the admin.', frappe.PermissionError)


@frappe.whitelist()
def make_salary_slip_from_timesheet(source_name, target_doc=None):
    """Frappe HR's call, with the pay rule first: it builds a payslip (pay figures) for any timesheet the caller may
    read, and a manager reads their reports' timesheets."""
    employee = frappe.db.get_value('Timesheet', source_name, 'employee')
    if not may_see(employee, frappe.session.user):
        frappe.throw('Only the person, the HR Head or the admin may see this pay.', frappe.PermissionError)
    from hrms.payroll.doctype.salary_slip.salary_slip import make_salary_slip_from_timesheet as original
    return original(source_name, target_doc)


def employee_dashboard(data):
    """override_doctype_dashboards for Employee, after Frappe HR's own: a non-pay user's dashboard has no pay groups."""
    if not sees_all(frappe.session.user):
        data['transactions'] = [group for group in data.get('transactions') or []
                                if group.get('label') not in PAY_GROUPS]
    return data


def setup():
    """After every migrate: the Employee record's pay fields at permission level 1, read and written by the HR Head
    and the admin only. Safe to run again. Frappe copies Employee's standard permissions into custom ones the first
    time a custom rule is added (register HRMS-6: re-check at every upgrade)."""
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    from frappe.permissions import add_permission, update_permission_property
    meta = frappe.get_meta('Employee')
    for field in EMPLOYEE_PAY_FIELDS:
        if meta.has_field(field) and int(meta.get_field(field).permlevel or 0) != 1:
            make_property_setter('Employee', field, 'permlevel', 1, 'Int', validate_fields_for_doctype=False)
    for role in sorted(SEE_ALL):
        add_permission('Employee', role, 1)
        update_permission_property('Employee', role, 1, 'read', 1, validate=False)
        update_permission_property('Employee', role, 1, 'write', 1, validate=False)
    frappe.clear_cache(doctype='Employee')


@frappe.whitelist(methods=['GET'])
def my_pay_details():
    """The signed-in person's own salary package and bank details, read-only (owner, decision 26: a person still sees
    their own). For the app's My HR and the Desk; never anyone else's."""
    user = frappe.session.user
    if not user or user == 'Guest':
        frappe.throw('Sign in first.', frappe.PermissionError)
    fields = ['name', 'employee_name', 'salary_currency', *EMPLOYEE_PAY_FIELDS]
    rows = frappe.get_all('Employee', filters={'user_id': user}, fields=fields, ignore_permissions=True, limit=5)
    return {'employees': [{('employee' if key == 'name' else key): row.get(key) for key in fields} for row in rows]}
