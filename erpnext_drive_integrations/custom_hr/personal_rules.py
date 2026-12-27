"""Which records and fields are personal, and who may never be given a right to them from a screen (owner, 27 December
2026: no administrator sees personal data; it replaces decisions 13 and 26 of 1 December). It needs no database.

The record types were read in Frappe HR 16.60.0 and ERPNext 16.60.0 (27 December 2026): look again at every upgrade
(docs/upstream-customizations.md, HRMS-6).
"""
import re

ADMIN_ROLE = 'System Manager'
HEAD = 'HR Manager'
# What the owner's own account could open as an administrator before this rule, and nothing else. Only the system gives it
# (personal_data.sync_owner): nothing is taken from the owner without the owner's word.
OWNER_ROLE = 'Owner Records'

# Pay: the types with an `employee` link that the Employee role reads (pay_privacy.PAY_DOCTYPES has their row rule) ...
PAY_OF_A_PERSON = ('Salary Slip', 'Salary Structure Assignment', 'Additional Salary', 'Employee Tax Exemption Declaration',
                   'Employee Tax Exemption Proof Submission', 'Employee Benefit Application', 'Employee Benefit Claim',
                   'Employee Benefit Ledger', 'Salary Withholding', 'Employee Incentive', 'Retention Bonus', 'Leave Encashment',
                   'Employee Promotion', 'Employee Other Income', 'Payroll Correction', 'Bank Details Change Request')
# ... and those only HR, an approver or payroll opens.
PAY_MORE = ('Gratuity', 'Full and Final Statement', 'Arrear', 'Overtime Slip', 'Employee Advance', 'Payroll Entry')
KINDS = {
    'employees': ('Employee Grievance', 'Appraisal', 'Employee Performance Feedback', 'Goal', 'Exit Interview',
                  'Employee Separation', 'Employee Transfer', 'Employee Referral', 'Employee Skill Map', 'Job Applicant',
                  'Job Offer', 'Appointment Letter', 'Interview', 'Interview Feedback', 'Travel Request'),
    'leave': ('Leave Application', 'Leave Allocation', 'Leave Ledger Entry', 'Attendance Request', 'Compensatory Leave Request',
              'Attendance', 'Employee Checkin'),
    'pay': PAY_OF_A_PERSON + PAY_MORE}
TYPES = tuple(doctype for kind in KINDS.values() for doctype in kind)
KIND_OF = {doctype: kind for kind, types in KINDS.items() for doctype in types}
# Our own records with a person's picture, face, face score or place. Their code decides who opens which (permissions.py).
FACE_TYPES = ('Field Face Enrolment', 'Field Face Capture', 'Field Face Attempt', 'Field Face Change', 'Biometric Consent',
              'Blocked Face', 'Field Attendance Entry', 'Field Fence Event')

# Employee. Level 0 is what an administrator sees: name, department, designation, project, work phone and mail, account.
PAY_LEVEL, PERSONAL_LEVEL = 1, 2
EMPLOYEE_PAY_FIELDS = ('ctc', 'salary_mode', 'bank_name', 'bank_ac_no', 'iban', 'ifsc_code', 'micr_code', 'pan_number',
                       'provident_fund_account')
EMPLOYEE_PERSONAL_FIELDS = (
    'date_of_birth', 'marital_status', 'blood_group', 'health_details', 'health_insurance_provider', 'health_insurance_no',
    'family_background', 'passport_number', 'date_of_issue', 'valid_upto', 'place_of_issue', 'personal_email', 'prefered_email',
    'current_address', 'current_accommodation_type', 'permanent_address', 'permanent_accommodation_type',
    'person_to_be_contacted', 'emergency_phone_number', 'relation', 'reason_for_leaving', 'feedback', 'new_workplace',
    'held_on', 'encashment_date', 'leave_encashed', 'external_work_history', 'documents')
EMPLOYEE_LEVELS = {**dict.fromkeys(EMPLOYEE_PAY_FIELDS, PAY_LEVEL), **dict.fromkeys(EMPLOYEE_PERSONAL_FIELDS, PERSONAL_LEVEL)}
# Settings of a record type that would show such a field elsewhere: in a title, a search or a picture.
SHOWING = ('title_field', 'search_fields', 'image_field', 'sort_field')

# The rights on these are changed on the server only.
RIGHTS = frozenset((*TYPES, *FACE_TYPES, 'Employee', 'Personal Data Case'))
# Roles for daily work that open records of people at a site. An administrator gives them to others, never to himself.
EVERYDAY = frozenset({'Field Supervisor', 'Field Attendance Approver', 'Field Attendance Verifier'})
# A secret that signs somebody in: put on an account, whoever knows it is that person.
SECRETS = ('api_key', 'api_secret', 'new_password', 'reset_password_key')


def fetches_personal(path, first_link=None):
    """Whether a "fetch from" (`link_field.field`) copies a personal Employee field into another record. `first_link`: the
    record type the link field points to, when known."""
    link, _dot, field = str(path or '').strip().rpartition('.')
    return bool(link) and field in EMPLOYEE_LEVELS and first_link in (None, 'Employee')


# ---------- text of a database query ----------

_TABLES = re.compile(r'tab\s*(' + '|'.join(re.escape(d).replace(r'\ ', r'\s+') for d in sorted(
    (*TYPES, *FACE_TYPES, 'Employee Document', 'Employee Profile Section', 'Version', 'Deleted Document'), key=len, reverse=True)) + r')\b',
    re.IGNORECASE)
_EMPLOYEE = re.compile(r'tabEmployee\b', re.IGNORECASE)
_FIELDS = re.compile(r'\*|\b(handler|' + '|'.join(EMPLOYEE_LEVELS) + r')\b', re.IGNORECASE)
_COUNT = re.compile(r'count\s*\(\s*\*\s*\)', re.IGNORECASE)
# A text put together inside the database, or a stored procedure: what it reads cannot be seen here.
_HIDDEN = re.compile(r'^\W*(prepare|execute|call)\b', re.IGNORECASE)


def reads_personal(text):
    """Whether a database query names a personal table, or Employee with a personal field or every field, or hides what it
    reads. Too strict rather than too loose: `*` anywhere beside Employee counts, except in `count(*)`."""
    text = str(text or '')
    return bool(_HIDDEN.search(text) or _TABLES.search(text) or _EMPLOYEE.search(text) and _FIELDS.search(_COUNT.sub('', text)))


def _plain(name):
    return re.sub(r'[^a-z0-9]+', '_', str(name or '').lower())


_STORED = re.compile(r'tab(' + '|'.join(_plain(d) for d in (
    *TYPES, *FACE_TYPES, 'Employee', 'Employee Document', 'Employee Profile Section', 'Version', 'Deleted Document'))
    + r')(?![a-z]|_[a-z]{4,})')


def is_personal_table(name):
    """Whether a table of Insights' data store is a copy of a personal table: `tabsalary_slip`, also behind a schema's
    name."""
    return bool(_STORED.search(_plain(name)))


def has_personal_columns(columns):
    """For a stored table whose name says nothing: whether it has a column only personal tables have."""
    return bool({str(c).lower() for c in columns} & {'employee', 'job_applicant', 'applicant_name', *EMPLOYEE_LEVELS}
                or {'docname', 'data'} <= {str(c).lower() for c in columns})
