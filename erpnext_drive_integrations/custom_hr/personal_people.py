"""Records of people, by person (owner, 27 December 2026).

Frappe HR gives the roles Employee, Leave Approver and Expense Approver read on whole record types: attendance, check-ins, leave,
grievances, appraisals. What keeps them to one's own there are User Permissions, rows that an administrator may not have at all.
So the system gives these roles to an administrator like to everybody, and here they open only:

* one's own records (`employee`, and `OWN` where the person stands in another field);
* those where one is named to decide or to report (`NAMED`);
* for a leader who is no administrator, those of the people below them in the employee tree (`TEAM`; never a grievance or a colleague's
  feedback).

Whoever reads the type through a role that the owner gives (HR User, Interviewer ...) reads as Frappe and its User Permissions say.
Drivers, activity costs and timesheets (`rules.WORK`) stay with whoever works with them; an administrator opens their own only, whatever
other role they hold.
Pay records have their own, stricter rule (pay_privacy.py). `party_*`: employees' bank accounts, contracts and the like.
"""
import frappe

from erpnext_drive_integrations.custom_hr import personal_rules as rules
from erpnext_drive_integrations.custom_hr import personal_window

TYPES = tuple(each for each in rules.TYPES if each not in rules.PAY_OF_A_PERSON)
# Where the person stands in another field than `employee`; None: no field names one, so nothing is one's own.
OWN = {'Employee Grievance': 'raised_by', 'Employee Referral': 'referrer', 'Job Applicant': None, 'Job Offer': None,
       'Appointment Letter': None, 'Interview': None, 'Interview Feedback': None, 'Payroll Entry': None,
       'TDS Return': None, 'TDS Challan': None}
# Who else is named: (field, what it holds).
NAMED = {'Leave Application': ('leave_approver', 'user'), 'Expense Claim': ('expense_approver', 'user'), 'Shift Request': ('approver', 'user'),
         'Interview Feedback': ('interviewer', 'user'), 'Employee Performance Feedback': ('reviewer', 'employee'),
         'Employee Grievance': ('resolved_by', 'user'), 'Driver': ('user', 'user')}
TEAM = frozenset({*rules.KINDS['leave'], 'Goal', 'Appraisal', 'Overtime Slip', 'Expense Claim', 'Travel Request', 'Employee Advance'})
BY_ROW = ('Compensatory Leave Request', 'Attendance Request')   # approver_role.py keeps who decides about whom


def _wide(user, doctype):
    """Whether this person reads the type through a role that counts (personal_roles.opening_roles), on its own level."""
    from erpnext_drive_integrations.custom_hr import personal_roles
    roles = set(frappe.get_roles(user)) - personal_roles.NOT_COUNTED - personal_roles.system_roles()
    for table in ('Custom DocPerm', 'DocPerm'):   # a type with custom rights has only those
        rows = frappe.get_all(table, filters={'parent': doctype, 'permlevel': 0}, fields=['role', 'read']) or []
        if rows:
            return any(row.get('read') and row.get('role') in roles for row in rows)
    return False


def reads_all(user, doctype):
    from erpnext_drive_integrations.custom_hr import access, personal_data
    if personal_data.sees_all(user) or personal_window.live_for(user, doctype):
        return True
    return not access.is_manager(user) if doctype in rules.WORK else _wide(user, doctype)


def _below(user, employees):
    """Everybody under these employees in the tree; nobody for an administrator, who is named where they decide."""
    from erpnext_drive_integrations.custom_hr import access
    found = set()
    if access.is_manager(user):
        return found
    for each in employees:
        left, right = frappe.db.get_value('Employee', each, ['lft', 'rgt']) or (None, None)
        if left and right and right - left > 1:
            found |= set(frappe.get_all('Employee', filters={'lft': ['>', left], 'rgt': ['<', right]}, pluck='name'))
    return found


def _people(user, doctype, own):
    people = set(own)
    if doctype in TEAM:
        people |= _below(user, own)
    if doctype in BY_ROW:
        from erpnext_drive_integrations.custom_hr import approver_role
        people |= approver_role._people(user, doctype)
    return people


def _is_own(user):
    from erpnext_drive_integrations.custom_hr import access, personal_data
    return personal_data.own_employees(user), access.is_manager(user)


def query(user=None, doctype=None):
    user = user or frappe.session.user
    if doctype not in (*TYPES, *rules.WORK) or reads_all(user, doctype):
        return ''
    own, admin = _is_own(user)
    people, parts, table = _people(user, doctype, own), [], f'`tab{doctype}`'

    def among(field, names):
        if field and names:
            parts.append(f"{table}.`{field}` IN ({', '.join(frappe.db.escape(each) for each in sorted(names))})")
    among(OWN.get(doctype, 'employee'), people)
    field, holds = NAMED.get(doctype, (None, None))
    among(field, [user] if holds == 'user' else own)
    if not admin:
        among('owner', [user])
    return f"({' OR '.join(parts)})" if parts else '1=0'


def has_permission(doc, ptype=None, user=None, **_kwargs):
    """Answers True where it does not object: Frappe asks every hook, and any other answer refuses."""
    user, doctype = user or frappe.session.user, doc.get('doctype')
    if doctype not in (*TYPES, *rules.WORK) or reads_all(user, doctype):
        return True
    own, admin = _is_own(user)
    where = OWN.get(doctype, 'employee')
    if where and doc.get(where) in _people(user, doctype, own):
        return True
    field, holds = NAMED.get(doctype, (None, None))
    if field and doc.get(field) and doc.get(field) in ([user] if holds == 'user' else own):
        return True
    if doc.get('__islocal') or not doc.get('creation'):
        return ptype == 'create' and (not where or not doc.get(where))   # a form just opened names nobody yet
    return not admin and doc.get('owner') == user


# ---------- the other side of a payment or a contract is an employee ----------

def _sees_parties(user):
    from erpnext_drive_integrations.custom_hr import personal_data
    return personal_data.sees_all(user) or bool(set(frappe.get_roles(user)) & rules.ACCOUNTS) or personal_window.live(user, 'pay')


def party_query(user=None, doctype=None):
    user = user or frappe.session.user
    if doctype not in rules.OF_A_PARTY or _sees_parties(user):
        return ''
    from erpnext_drive_integrations.custom_hr import personal_data
    mine = ', '.join(frappe.db.escape(each) for each in personal_data.own_employees(user)) or "''"
    return f"(IFNULL(`tab{doctype}`.`party_type`, '') != 'Employee' OR `tab{doctype}`.`{rules.OF_A_PARTY[doctype]}` IN ({mine}))"


def party_permission(doc, ptype=None, user=None, **_kwargs):
    user = user or frappe.session.user
    if doc.get('party_type') != 'Employee' or _sees_parties(user):
        return True
    from erpnext_drive_integrations.custom_hr import personal_data
    return doc.get(rules.OF_A_PARTY.get(doc.get('doctype'), 'party')) in personal_data.own_employees(user)


# ---------- reports ----------

OWN_REPORT = ('Employee CTC Break-up',)   # Frappe HR itself keeps it to the person who asks


class ReportGuard:
    """Mixed into Frappe's Report (`extend_doctype_class`). A script or a query reads past the rights on records, and Frappe asks
    only for a role on the report: the Employee role opens birthdays, HR User the salary register."""

    def execute_script_report(self, filters=None, *args, **kwargs):
        guard_run(self)
        return super().execute_script_report(without_employees(self, filters), *args, **kwargs)

    def execute_query_report(self, *args, **kwargs):
        guard_run(self)
        return super().execute_query_report(*args, **kwargs)


def without_employees(report, filters):
    """What is owed, for somebody who may not see employees' payments: suppliers or customers, as they asked, and suppliers when they
    did not say."""
    others = rules.OWED.get(report.get('name'))
    if not others or _sees_parties(frappe.session.user):
        return filters
    filters = frappe._dict(filters or {})
    asked = filters.get('party_type') or others
    if asked not in ('Supplier', 'Customer'):
        from erpnext_drive_integrations.custom_hr import administrators
        administrators.refuse('server_only')
    filters['party_type'] = asked
    return filters


def may_run(report, user):
    from erpnext_drive_integrations.custom_hr import access, personal_data
    about = report.get('ref_doctype')
    if personal_data.sees_all(user):
        return True
    if about in rules.KINDS['pay']:
        return personal_window.live(user, 'pay') or about in rules.PAY_MORE and _wide(user, about) \
            or report.get('name') in OWN_REPORT and not set(frappe.get_roles(user)) & {'HR User', rules.ADMIN_ROLE}
    if not access.is_manager(user):
        return True
    if about in rules.KIND_OF or about == 'Employee':
        return reads_all(user, about)
    from erpnext_drive_integrations.custom_hr import personal_insights
    if about in rules.RIGHTS or about in rules.COPIES or about not in personal_insights.open_types() | rules.OPEN_REPORTS:
        return False
    # A query the company wrote may read other tables than the type it is filed under.
    return report.get('is_standard') == 'Yes' or not report.get('query') or personal_insights.only_open(report.get('query'), rules.OPEN_REPORTS)


def guard_run(report):
    from erpnext_drive_integrations.custom_hr import administrators
    if not may_run(report, frappe.session.user):
        administrators.refuse('server_only')
