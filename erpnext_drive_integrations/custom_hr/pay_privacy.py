"""Pay records are private, also from one's manager (owner, 1 December 2026, decision 13: "all as recommended").

A payslip is seen by the person it is for, HR and the admin, never by a manager through the "reports to" chain.

Why a manager saw them: ERPNext's Employee is a tree on `reports_to`, and a person's User Permission on their own
Employee record also allows every record below it unless "hide descendants" is ticked (Frappe v16
`permissions.has_user_permission` / `get_allowed_docs_for_doctype`). Frappe HR gives the Employee role read on
Salary Slip, filtered by those User Permissions, so a manager read the slips of everyone reporting to them (found on
the test site, 1 December 2026). Ticking "hide descendants" would also hide the team's Employee records, leave and
attendance from managers, so these hooks narrow only the pay records.

For a person without an HR role, the list shows only records whose `employee` is their own Employee record (its
`user_id` is the person), and opening any other one is refused. HR (HR Manager, HR User) and the admin (System
Manager, Administrator) are not narrowed here; Frappe's own role permissions still decide what they may do.
"""
import frappe

# The pay records narrowed to their own person: each has an `employee` link and shows pay figures. Checked against
# Frappe HR v16.60.0 (1 December 2026): the Employee role reads every one of them except Additional Salary (kept here
# so a later role change cannot open it), so they leak through the "reports to" tree the same way. Left out:
# Gratuity and Full and Final Statement (HR roles only), Payroll Entry (no `employee` link), and Employee Advance
# (its Expense Approver, often the manager, must read it to approve it).
PAY_DOCTYPES = ('Salary Slip', 'Salary Structure Assignment', 'Additional Salary', 'Employee Tax Exemption Declaration',
                'Employee Tax Exemption Proof Submission', 'Employee Benefit Application', 'Employee Benefit Claim',
                'Salary Withholding', 'Employee Incentive', 'Retention Bonus', 'Leave Encashment')
# The roles that see every person's pay records (owner: "the person, HR and the admin").
SEE_ALL = frozenset({'HR Manager', 'HR User', 'System Manager'})


def sees_all(user):
    return user == 'Administrator' or bool(SEE_ALL & set(frappe.get_roles(user)))


def own_employees(user):
    return frappe.get_all('Employee', filters={'user_id': user}, pluck='name') if user and user != 'Guest' else []


def query(user=None, doctype=None):
    """permission_query_conditions for PAY_DOCTYPES: nothing for HR and the admin; otherwise only one's own."""
    user = user or frappe.session.user
    if sees_all(user):
        return ''
    table = f'`tab{doctype or "Salary Slip"}`'
    mine = own_employees(user)
    if not mine:
        return '1=0'
    return f"{table}.`employee` in ({', '.join(frappe.db.escape(name) for name in mine)})"


def has_permission(doc, ptype=None, user=None, debug=False):
    """has_permission for PAY_DOCTYPES. Frappe treats any falsy answer as a refusal (v16
    `has_controller_permissions`), so this answers True where it does not object."""
    user = user or frappe.session.user
    if user == 'Guest':
        return False
    if sees_all(user):
        return True
    return bool(doc.get('employee')) and doc.get('employee') in own_employees(user)
