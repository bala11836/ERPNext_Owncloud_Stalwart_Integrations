"""Which records and fields are personal, and who may never be given a right to them from a screen (owner, 27 December
2026: no administrator sees personal data; it replaces decisions 13 and 26 of 1 December). It needs no database.

The record types were read in Frappe HR 16.60.2, ERPNext 16.62.0 and the other apps we install, at the versions we pin (27 December 2026): look
again at every upgrade (docs/upstream-customizations.md, HRMS-6). tools/new_site/records.py asks a real site for those nobody has looked at.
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
# India Payroll: a person's yearly tax paper, the return with everybody's PAN, pay and tax, and what was paid in for it.
TAX_PAPERS = ('Form 16', 'TDS Return', 'TDS Challan')
# ... and those only HR, an approver or payroll opens.
PAY_MORE = ('Gratuity', 'Full and Final Statement', 'Arrear', 'Overtime Slip', 'Employee Advance', 'Payroll Entry',
            'Expense Claim', *TAX_PAPERS)
KINDS = {
    'employees': ('Employee Grievance', 'Appraisal', 'Employee Performance Feedback', 'Goal', 'Exit Interview',
                  'Employee Separation', 'Employee Transfer', 'Employee Referral', 'Employee Skill Map', 'Job Applicant',
                  'Job Offer', 'Appointment Letter', 'Interview', 'Interview Feedback', 'Travel Request', 'Employee Onboarding',
                  'Training Feedback'),
    'leave': ('Leave Application', 'Leave Allocation', 'Leave Ledger Entry', 'Attendance Request', 'Compensatory Leave Request',
              'Attendance', 'Employee Checkin', 'Leave Policy Assignment', 'Leave Adjustment', 'Shift Assignment', 'Shift Request',
              'Shift Schedule Assignment'),
    'pay': PAY_OF_A_PERSON + PAY_MORE}
TYPES = tuple(doctype for kind in KINDS.values() for doctype in kind)
# Personal, but part of other people's daily work: licence and address; what an hour of a person costs (a timesheet's rows carry it too).
# Closed to administrators; whoever has a role of the fleet or of projects works as before, and an administrator still gives those roles.
WORK = ('Driver', 'Activity Cost', 'Timesheet')
KIND_OF = {**{doctype: kind for kind, types in KINDS.items() for doctype in types}, **dict.fromkeys(WORK, 'employees')}
# Our own records with a person's picture, face, face score, place or away-day incident. Their code decides who opens which (permissions.py).
FACE_TYPES = ('Field Face Enrolment', 'Field Face Capture', 'Field Face Attempt', 'Field Face Change', 'Field Face Reregistration',
              'Biometric Consent', 'Blocked Face', 'Field Attendance Entry', 'Field Fence Event', 'Presence Incident')

# Employee. Level 0 is what an administrator sees: name, department, designation, project, work phone and mail, account.
PAY_LEVEL, PERSONAL_LEVEL = 1, 2
EMPLOYEE_PAY_FIELDS = ('ctc', 'salary_mode', 'bank_name', 'bank_ac_no', 'iban', 'ifsc_code', 'micr_code', 'pan_number',
                       'provident_fund_account', 'uan_number', 'pf_name', 'esic_card_no', 'payment_mode', 'account_type')   # the last five: India Payroll's
EMPLOYEE_PERSONAL_FIELDS = (
    'date_of_birth', 'marital_status', 'blood_group', 'health_details', 'health_insurance_provider', 'health_insurance_no',
    'family_background', 'passport_number', 'date_of_issue', 'valid_upto', 'place_of_issue', 'personal_email', 'prefered_email',
    'current_address', 'current_accommodation_type', 'permanent_address', 'permanent_accommodation_type',
    'person_to_be_contacted', 'emergency_phone_number', 'relation', 'reason_for_leaving', 'feedback', 'new_workplace',
    'held_on', 'encashment_date', 'leave_encashed', 'external_work_history', 'documents', 'date_of_retirement', 'education', 'bio',
    'resignation_letter_date')
EMPLOYEE_LEVELS = {**dict.fromkeys(EMPLOYEE_PAY_FIELDS, PAY_LEVEL), **dict.fromkeys(EMPLOYEE_PERSONAL_FIELDS, PERSONAL_LEVEL)}
# Record types everybody reads in part: the fields that are hidden there, with their level.
HIDDEN = {'Employee': EMPLOYEE_LEVELS, 'User': {'birth_date': PERSONAL_LEVEL}, 'Access Log': {'page': PERSONAL_LEVEL}}
# Rows inside a personal record, and Employee's own rows: a query can name their tables directly.
CHILDREN = ('Salary Detail', 'Payroll Employee Detail', 'Salary Slip Leave', 'Salary Slip Timesheet', 'Employee Cost Center',
            'Employee Benefit Detail', 'Employee Benefit Application Detail', 'Employee Tax Exemption Declaration Category',
            'Employee Tax Exemption Proof Submission Detail', 'Salary Withholding Cycle', 'Payroll Correction Child', 'Overtime Details',
            'Full and Final Outstanding Statement', 'Full and Final Asset', 'Employee Property History', 'Employee Feedback Rating',
            'Appraisal KRA', 'Appraisal Goal', 'Employee Skill', 'Employee Training', 'Job Offer Term', 'Job Offer Component',
            'Interview Detail', 'Skill Assessment', 'Travel Itinerary', 'Travel Request Costing', 'Expense Claim Detail',
            'Expense Claim Advance', 'Earned Leave Schedule', 'Employee Education', 'Employee External Work History', 'Employee Document',
            'Employee Profile Section', 'Employee Boarding Activity', 'Timesheet Detail', 'Driving License Category',
            'TDS Return Deductee', 'TDS Return Action')
# Copies and logs about other records (personal_data.KEPT) and the papers.
COPIES = ('Version', 'Deleted Document', 'Comment', 'Communication', 'Email Queue', 'Email Queue Recipient', 'Data Import',
          'Data Import Log', 'Activity Log', 'Document Share Key', 'Error Log', 'Submission Queue', 'Integration Request', 'Milestone',
          'View Log', 'Prepared Report', 'File', 'Notification Log', 'Access Log')
# Bank accounts and bookings: the ones of employees show pay and bank details. Who works with payments has an Accounts role.
MONEY = ('Bank Account', 'GL Entry', 'Payment Ledger Entry', 'Journal Entry', 'Journal Entry Account', 'Payment Entry', 'Payment Order',
         'Payment Order Reference', 'Payment Request')
# Records that may name an employee as the other side (field `party_type`), and that others than Accounts read.
OF_A_PARTY = {'Bank Account': 'party', 'Bank Transaction': 'party', 'Contract': 'party_name', 'Subscription': 'party'}
ACCOUNTS = frozenset({'Accounts Manager', 'Accounts User', 'Auditor'})
# ... and the roles of the two payment apps, which open bank accounts and payments, those to employees among them. An administrator holds
# one of all these only from the owner.
PAYING = ACCOUNTS | {'Online Payments Authorizer', 'Bank Account Manager', 'Bank Account User', 'RazorpayX Integration Manager'}
# Who may open a payment is decided on the server only: these records, and the tools that list the same amounts by person.
MONEY_RIGHTS = frozenset((*MONEY, *OF_A_PARTY, 'Advance Payment Ledger Entry', 'Payment Reconciliation', 'Process Payment Reconciliation',
                          'Unreconcile Payment', 'Bank Reconciliation Tool', 'Bank Clearance'))
# ERPNext's reports about what is owed, which list employees (pay not yet paid out, expenses) unless they are told whom to list, and
# which it opens to roles outside accounting (Purchase User): whom they list for somebody who may not see employees' payments.
OWED = {**dict.fromkeys(('Accounts Payable', 'Accounts Payable Summary', 'Consolidated Accounts Payable', 'Consolidated Accounts Payable Summary'), 'Supplier'),
        **dict.fromkeys(('Accounts Receivable', 'Accounts Receivable Summary', 'Consolidated Accounts Receivable',
                         'Consolidated Accounts Receivable Summary'), 'Customer')}
# Settings of a record type that would show such a field elsewhere: in a title, a search or a picture.
SHOWING = ('title_field', 'search_fields', 'image_field', 'sort_field')

# Settings of a field that show its value elsewhere. Frappe's search index asks for no level at all.
SHOWN = ('in_global_search', 'in_preview', 'in_list_view', 'in_standard_filter', 'fetch_from')

# The rights on these are changed on the server only.
RIGHTS = frozenset((*TYPES, *WORK, *FACE_TYPES, 'Employee', 'Personal Data Case'))
# Roles for daily work that open records of people at a site. An administrator gives them to others, never to himself.
EVERYDAY = frozenset({'Field Supervisor', 'Field Attendance Approver', 'Field Attendance Verifier'})
# A secret that signs somebody in: put on an account, whoever knows it is that person.
SECRETS = ('api_key', 'api_secret', 'new_password', 'reset_password_key')


def hidden_field(doctype, field):
    """Whether this field of a record may be copied nowhere: every field of a personal type, the own levels of Employee, the date
    of birth on an account."""
    return doctype in RIGHTS and doctype != 'Employee' or doctype in COPIES or doctype in CHILDREN \
        or doctype == 'Employee' and field in EMPLOYEE_LEVELS or doctype == 'User' and field == 'birth_date' \
        or doctype == 'Bank Account' and field in ('iban', 'bank_account_no', 'party', 'branch_code')


def fetches_personal(path, link=None):
    """Whether a "fetch from" (`link_field.field`) copies personal data. `link`: the field the path starts with, when known. A link
    that is not known, or that points to whatever another field says, is taken for a personal one."""
    first, dot, _rest = str(path or '').strip().partition('.')
    if not first or not dot:
        return False
    options = link.get('options') if link else None
    if not options or link.get('fieldtype') not in (None, 'Link', 'Table MultiSelect'):
        return True
    return hidden_field(options, str(path).strip().rpartition('.')[2])


# ---------- text of a database query ----------

def _named(types):
    return re.compile(r'tab\s*(' + '|'.join(re.escape(d).replace(r'\ ', r'\s+') for d in sorted(types, key=len, reverse=True)) + r')\b', re.IGNORECASE)


_TABLES = _named((*TYPES, *WORK, *FACE_TYPES, *CHILDREN, *COPIES, 'Bank Account', 'Personal Data Case'))
_MONEY = _named((*MONEY, 'Bank Transaction'))
_EMPLOYEE = re.compile(r'tabEmployee\b', re.IGNORECASE)
_FIELDS = re.compile(r'\*|\b(handler|' + '|'.join(EMPLOYEE_LEVELS) + r')\b', re.IGNORECASE)
_USER = re.compile(r'(?<![`"\w])tabUser\b|[`"]\s*tabUser\s*[`"]', re.IGNORECASE)
_BIRTH = re.compile(r'tabUser\b.*\bbirth_date\b|\bbirth_date\b.*tabUser\b', re.IGNORECASE | re.DOTALL)
_COUNT = re.compile(r'count\s*\(\s*\*\s*\)', re.IGNORECASE)
# A text put together inside the database, or a stored procedure: what it reads cannot be seen here.
_HIDDEN = re.compile(r'^\W*(prepare|execute|call)\b', re.IGNORECASE)


def reads_personal(text, accounts=True):
    """Whether a database query names a personal table, a copy of one or a paper, Employee with a personal field or every field, or
    hides what it reads. Too strict rather than too loose: `*` anywhere beside Employee or User (its birth date) counts, except in `count(*)`.
    `accounts`: off for Frappe's own reading of whole accounts while a text is rendered."""
    text = str(text or '')
    return bool(_HIDDEN.search(text) or _TABLES.search(text) or _BIRTH.search(text)
                or _EMPLOYEE.search(text) and _FIELDS.search(_COUNT.sub('', text))
                or accounts and _USER.search(text) and '*' in _COUNT.sub('', text))


def names_personal_field(text):
    """Whether a text names a personal field of Employee, or every field."""
    return bool(_FIELDS.search(str(text or '')))


def names_birth_date(text):
    return bool(re.search(r'\bbirth_date\b', str(text or ''), re.IGNORECASE))


def reads_money(text):
    """Whether a query names bank accounts or bookings, employees' among them."""
    return bool(_MONEY.search(str(text or '')))


# Insights: the record types a query of anybody may name, by their module; every other table is the HR Head's.
OPEN_MODULES = frozenset({'Accounts', 'Assets', 'Buying', 'CRM', 'Selling', 'Stock', 'Manufacturing', 'Subcontracting', 'Projects',
                          'Maintenance', 'Quality Management', 'Support', 'Setup', 'Regional', 'Geo', 'GST India', 'VAT India', 'Team Tasks'})
OPEN_TYPES = frozenset({'User', 'Employee', 'DocType', 'DocField', 'Custom Field'})   # the last three: Insights reads how tables hang together
CLOSED_TYPES = frozenset({'Contract', 'Subscription', 'Employee Group', 'Employee Group Table', 'Transaction Deletion Record'})
# Templates and an administrator's reports may name these too: what a document or a rule is made of. Every other type is closed to
# them, also one that comes with a new version.
OPEN_TEXT = frozenset({
    'Address', 'Address Template', 'Contact', 'Contact Email', 'Contact Phone', 'Dynamic Link', 'Gender', 'Salutation', 'Letter Head',
    'Print Heading', 'Print Settings', 'System Settings', 'Website Settings', 'Website Slideshow', 'Website Slideshow Item', 'Web Page',
    'Web Page Block', 'Web Page View', 'Video', 'Language', 'Translation', 'Color', 'UTM Campaign', 'UTM Medium', 'UTM Source', 'Code List', 'Common Code',
    'Workflow', 'Workflow State', 'Workflow Document State', 'Workflow Transition', 'Workflow Action Master', 'Property Setter',
    'Employee Grade', 'Employment Type', 'Expense Claim Type', 'Grievance Type', 'Interview Type', 'Job Offer Term Template', 'Job Opening',
    'Job Requisition', 'KRA', 'Leave Block List', 'Leave Block List Date', 'Leave Period', 'Leave Policy', 'Leave Policy Detail', 'Leave Type',
    'Offer Term', 'Overtime Type', 'Purpose of Travel', 'Shift Location', 'Shift Schedule', 'Shift Type', 'Skill', 'Staffing Plan',
    'Staffing Plan Detail', 'Training Program', 'Employee Tax Exemption Category', 'Employee Tax Exemption Sub Category', 'Gratuity Rule',
    'Gratuity Rule Slab', 'Income Tax Slab', 'Taxable Salary Slab', 'Payroll Period', 'Salary Component', 'Field Site'})
OPEN_REPORTS = OPEN_TEXT | {'DocShare', 'App Request Trace', 'Mailbox Administration'}   # what the apps' own reports for administrators are about
_QUOTED = re.compile(r'[`"]\s*tab([^`"]+)[`"]', re.IGNORECASE)
_BARE = re.compile(r'(?<![`"\w])tab(\w+)', re.IGNORECASE)
_INSIDE = re.compile(r'(?<![\w`.])[`"]?__\w+|\b(mysql|performance_schema|sys)[`"]?\s*\.', re.IGNORECASE)
_ALL_SPACE = re.compile(r'\s+')


def tables_named(text, tables=None):
    """The record types whose tables a query names, in lower case. `tables`: the names of the tables there are; without quotes a word that
    starts with "tab" and is none of them (`tabular`) is a word."""
    text = str(text or '')
    there = None if tables is None else {str(each).lower() for each in tables}
    bare = [name for name in _BARE.findall(text) if there is None or f'tab{name.lower()}' in there]
    return {_ALL_SPACE.sub(' ', name).strip().lower() for name in (*_QUOTED.findall(text), *bare)}


def reads_inside(text):
    """Whether a query names a table of Frappe's or the database's own (`__Auth`, `__global_search`)."""
    return bool(_INSIDE.search(str(text or '')))


def _plain(name):
    return re.sub(r'[^a-z0-9]+', '_', str(name or '').lower())


_STORED = re.compile(r'tab(' + '|'.join(_plain(d) for d in (
    *TYPES, *WORK, *FACE_TYPES, *CHILDREN, *COPIES, *MONEY, 'Employee', 'Bank Transaction'))
    + r')(?![a-z]|_[a-z]{4,})')


def is_personal_table(name):
    """Whether a table of Insights' data store is a copy of a personal table: `tabsalary_slip`, also behind a schema's
    name."""
    return bool(_STORED.search(_plain(name)))


def has_personal_columns(columns):
    """For a stored table whose name says nothing: whether it has a column only personal tables have."""
    return bool({str(c).lower() for c in columns} & {'employee', 'job_applicant', 'applicant_name', *EMPLOYEE_LEVELS}
                or {'docname', 'data'} <= {str(c).lower() for c in columns})
