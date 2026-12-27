"""P403: no administrator reads salary, tax, bank, identity, health or family data in ANY app we install; tried on the real site.

`look_at` first asks the site itself: which record types with such a field or an employee may the first administrator read? Each must be on
the reviewed list below, with its reason, so one that comes with a new app or version stops the run until somebody has looked at it. Then it
makes tax papers with made-up figures and asks for them over the web by list, form, report, export and link field.
"""
import json
import secrets

HEAD, PAYROLL, SITE = 'head@example.com', 'payroll@example.com', 'new.localhost'
PAN, AMOUNT = 'ABCPX1234Q', '9876543'
PAPERS = ('Form 16', 'TDS Return', 'TDS Challan')

# Read by the first administrator, field by field, looked at on 27 December 2026. A field that is not here stops the run.
REVIEWED = {
    # Who does or keeps something at work.
    'Asset': 'custodian', 'Asset Movement': 'assets.from_employee assets.to_employee', 'Authorization Rule': 'to_emp', 'Call Log': 'call_received_by',
    'Delivery Trip': 'employee', 'Downtime Entry': 'operator', 'Employee Group': 'employee_list.employee', 'Job Card': 'employee.employee time_logs.employee',
    'Sales Person': 'employee', 'Serial No': 'employee', 'Supplier Scorecard': 'employee standings.employee_link', 'Supplier Scorecard Standing': 'employee_link',
    'Vehicle': 'employee', 'Vehicle Log': 'employee', 'Field Assignment Event': 'employee', 'Field Shift Allocation': 'employee',
    'Field Team Request': 'employee', 'Field Worker Assignment': 'employee', 'Phone Number Check': 'employee', 'Field Face Reregistration': 'employee',
    'Field Attendance Exception': 'employee',
    # The company's own settings and amounts; a word that only looks like pay.
    'Cheque Print Template': 'acc_pay_dist_from_top_edge acc_pay_dist_from_left_edge', 'Department': 'payroll_cost_center', 'Gender': 'gender',
    'GSTIN': 'last_pan_used_for_gstr', 'Overtime Type': 'overtime_salary_component applicable_salary_component applicable_salary_component.salary_component',
    'POS Invoice': 'payment_schedule.base_payment_amount', 'Purchase Invoice': 'payment_schedule.base_payment_amount',
    'Purchase Order': 'payment_schedule.base_payment_amount', 'Quotation': 'items.gross_profit payment_schedule.base_payment_amount',
    'Sales Order': 'items.gross_profit payment_schedule.base_payment_amount', 'Packing Slip': 'gross_weight_pkg gross_weight_uom',
    'Payroll Settings': 'payroll_based_on daily_wages_fraction_for_half_day esic_registration_number tds_api_key tds_api_secret tds_api_version '
                        'tds_access_token tds_token_expiry company_payroll_settings.esic_registration_number',
    'Phone App Settings': 'payslips apple_pay_limit pay_resend_after_rollback', 'Project': 'gross_margin per_gross_margin', 'RQ Worker': 'birth_date',
    'Tax Withholding Category': 'tds_section', 'Job Opening': 'salary_per', 'Job Opening Template': 'salary_per',
    # How somebody is addressed, and what an administrator sees of an employee.
    'Contact': 'gender', 'Lead': 'gender', 'User': 'gender', 'Employee': 'gender reports_to salary_currency payroll_cost_center',
    # Open to a question: another firm's or a post's, or somebody's outside the kinds we protect.
    'Appraisal Cycle': 'appraisees.employee', 'Company': 'responsible_person_pan pan default_payroll_payable_account', 'Customer': 'gender pan',
    'Employee Grade': 'default_salary_structure default_base_pay', 'Job Requisition': 'expected_compensation requested_by', 'Lower Deduction Certificate': 'pan_no',
    'PAN': 'pan pan_status', 'Phone Sign-up Request': 'employee', 'Presence Incident': 'employee', 'Supplier': 'gender pan',
    'Vendor Onboarding': 'pan ifsc bank_account_no'}

OPEN = '''
import json, re, frappe
frappe.init(site=%(site)r); frappe.connect()
found = {}
what = re.compile(r"salary|payroll|payslip|(^|_)pay($|_)|wage|(^|_)tds(_|$)|iban|ifsc|account_no|(^|_)pan(_|$)|aadha|health|blood|medical|insurance_no|family|spouse|nominee|birth|marital|religio|passport|(^|_)uan(_|$)|(^|_)esic?(_|$)|gross_|(^|_)ctc(_|$)|compensation|base_pay|gender", re.I)
from erpnext_drive_integrations.custom_hr import personal_rules as rules
conditions, asked = frappe.get_hooks("permission_query_conditions"), frappe.get_hooks("has_permission")
frappe.set_user(%(user)r)
roles = set(frappe.get_roles())
for doctype in frappe.get_all("DocType", filters={"istable": 0}, pluck="name"):
    try:
        meta = frappe.get_meta(doctype)
        if not (frappe.has_permission(doctype, "read") or frappe.has_permission(doctype, "select")):
            continue
        levels = {int(l) for l in meta.get_permlevel_access("read")} | {0}
    except Exception as wrong:
        found[doctype] = [["cannot be looked at: " + str(wrong)[:80]], ""]
        continue
    hits = []
    for where, m in [("", meta)] + [(t.fieldname + ".", frappe.get_meta(t.options)) for t in meta.get_table_fields() if int(t.permlevel or 0) in levels]:
        for f in m.fields:
            if f.fieldtype in ("Section Break", "Column Break", "Tab Break", "HTML", "Check", "Table", "Heading", "Button") or int(f.permlevel or 0) not in levels:
                continue
            if f.options == "Employee" and f.fieldtype == "Link" or what.search(f.fieldname):
                hits.append(where + f.fieldname)
    # Kept row by row by our own code, which the tests of personal data cover: only its presence is checked here.
    if hits and not (doctype in rules.RIGHTS | set(rules.OF_A_PARTY) and conditions.get(doctype) and asked.get(doctype)):
        found[doctype] = [hits, "/".join(sorted({p.role for p in meta.permissions if (p.read or p.select) and p.role in roles}))]
print("LOOK" + json.dumps({"open": found, "roles": sorted(roles)}))
'''

MAKE = '''
import json, frappe
from frappe.utils import now
frappe.init(site=%(site)r); frappe.connect()
company = frappe.get_all("Company", pluck="name")[0]
year = frappe.get_all("Fiscal Year", pluck="name")[0]
def make(**values):
    doc = frappe.get_doc(values)
    doc.flags.ignore_validate = values["doctype"] != "User"   # an account keeps its password in validate
    doc.flags.ignore_mandatory = doc.flags.ignore_links = True
    doc.insert(ignore_permissions=True)
    return doc.name
for user, role in ((%(head)r, "HR Manager"), (%(payroll)r, "Payroll Manager")):
    make(doctype="User", email=user, first_name=user.split("@")[0], send_welcome_email=0, new_password=%(password)r, roles=[{"role": role}])
person = make(doctype="Employee", first_name="Marked", employee_name="Marked", company=company, gender="Female", date_of_birth="1990-01-02",
              date_of_joining="2020-01-02", status="Active", pan_number=%(pan)r, uan_number=%(amount)r, esic_card_no=%(amount)r, bank_ac_no=%(amount)r, bank_name="Bank", salary_mode="Bank")
back = make(doctype="TDS Return", company=company, financial_year=year, quarter="Q4", form_type="24Q", return_type="Original", tan="ABCD12345E", total_amount_paid=%(amount)s,
            deductees=[{"employee": person, "employee_name": "Marked", "pan": %(pan)r, "amount_paid": %(amount)s, "tax_deducted": %(amount)s}])
paper = make(doctype="Form 16", company=company, financial_year=year, employee=person, employee_name="Marked", pan=%(pan)r, tds_return=back, gross_salary=%(amount)s)
paid = make(doctype="TDS Challan", company=company, financial_year=year, quarter="Q4", bsr_code="1234567", challan_serial_no="1", deposit_amount=%(amount)s, tan="ABCD12345E")
request = make(doctype="Integration Request", integration_request_service="Sandbox", request_description="x", reference_doctype="Form 16", reference_docname=paper,
               status="Completed", data=json.dumps({"pan": %(pan)r}))
seen = make(doctype="Access Log", user=%(head)r, method="PDF", file_type="PDF", page="<table><td>%(amount)s</td></table>", timestamp=now())
file = make(doctype="File", file_name="form16.txt", content=%(pan)r, attached_to_doctype="Form 16", attached_to_name=paper, is_private=1)
frappe.db.commit()
rights = {t: {r.role: r.permlevel for r in frappe.get_all("Custom DocPerm", filters={"parent": t, "read": 1}, fields=["role", "permlevel"])} for t in %(papers)r}
print("LOOK" + json.dumps({"Employee": person, "Form 16": paper, "TDS Return": back, "TDS Challan": paid, "Integration Request": request,
                           "Access Log": seen, "File": file, "url": frappe.db.get_value("File", file, "file_url"), "rights": rights}))
'''


def look_at(first, user, check, in_the_site, browser):
    found = in_the_site(OPEN % {'site': SITE, 'user': user})
    new = {}
    for each, (fields, roles) in sorted(found['open'].items()):
        if left := set(fields) - set(REVIEWED.get(each, '').split()):
            new[each] = sorted(left)
            print('    OPEN', each, '|', ', '.join(sorted(left))[:300], '| by', roles[:200])
    check('every record type with such data that the administrator reads was looked at', not new, sorted(new))
    gone = {'Payroll Manager', 'Online Payments Authorizer', 'Bank Account Manager', 'Bank Account User', 'RazorpayX Integration Manager', 'Accounts User',
            'Accounts Manager', 'HR Manager', 'HR User', 'Field Supervisor', 'Leave Approver', 'Expense Approver'} & set(found['roles'])
    check('the first administrator holds no role that opens pay, payments or people', not gone, sorted(gone))

    password = secrets.token_hex(12) + 'Aa!'
    made = in_the_site(MAKE % {'site': SITE, 'head': HEAD, 'payroll': PAYROLL, 'password': password, 'pan': PAN, 'amount': AMOUNT, 'papers': PAPERS})
    print('    who reads the tax papers:', json.dumps(made['rights']))
    head, payroll = browser(HEAD, password), browser(PAYROLL, password)

    def told(answer):
        """Whether an answer carries a marked value, or the name of a paper it was not asked for."""
        return PAN in answer.text or AMOUNT in answer.text or 'F16-' in answer.text or 'ABCD12345E' in answer.text

    check('the administrator is signed in while asking', first.who() == user, first.who())
    for kind in PAPERS:
        field = {'Form 16': 'gross_salary', 'TDS Return': 'total_amount_paid', 'TDS Challan': 'deposit_amount'}[kind]
        fields = json.dumps(['name', field])
        ways = {
            'list': lambda b: b.http.get(f'{b.web}/api/resource/{kind}', params={'fields': fields}, timeout=60),
            'form': lambda b: b.http.get(f'{b.web}/api/method/frappe.desk.form.load.getdoc', params={'doctype': kind, 'name': made[kind]}, timeout=60),
            'one value': lambda b: b.post('/api/method/frappe.client.get_value', doctype=kind, fieldname=field, filters='{}'),
            'report view': lambda b: b.post('/api/method/frappe.desk.reportview.get', doctype=kind, fields=json.dumps([f'`tab{kind}`.`name`', f'`tab{kind}`.`{field}`'])),
            'export': lambda b: b.post('/api/method/frappe.desk.reportview.export_query', doctype=kind, file_format_type='CSV', title=kind,
                                       fields=json.dumps([f'`tab{kind}`.`name`', f'`tab{kind}`.`{field}`'])),
            'link field': lambda b: b.post('/api/method/frappe.desk.search.search_link', doctype=kind, txt='', reference_doctype='ToDo')}
        for way, ask in ways.items():
            answer = ask(first)
            # The question itself comes back in a refusal; only what the site adds counts.
            text = answer.text.replace(made[kind], '') if way == 'form' and answer.status_code >= 400 else answer.text
            answer = type('Answer', (), {'text': text, 'status_code': answer.status_code})
            check(f'{kind}, {way}: nothing for the administrator', not told(answer) and made[kind] not in text, (answer.status_code, text[:400]))
        for who, b in (('HR Head', head), ('Payroll Manager', payroll)):
            answer = ways['form'](b)
            check(f'{kind}, form: the {who} reads it', answer.status_code == 200 and AMOUNT in answer.text, (answer.status_code, answer.text[-300:]))
            answer = ways['list'](b)
            check(f'{kind}, list: the {who} reads it', AMOUNT in answer.text, (answer.status_code, answer.text[-300:]))

    rows = first.http.get(f'{first.web}/api/resource/TDS Return Deductee', params={'parent': 'TDS Return', 'fields': '["pan"]'}, timeout=60)
    check('the rows of a TDS Return: nothing for the administrator', PAN not in rows.text, rows.text[:300])
    for report in ('ESIC Register', 'Employee Provident Fund Register', 'Bank Mandate Report', 'Income Tax Deductions', 'Salary Register'):
        answer = first.post('/api/method/frappe.desk.query_report.run', report_name=report, filters='{}')
        check(f'report {report}: refused to the administrator', answer.status_code == 403, (answer.status_code, answer.text[:300]))
    for kind in ('Employee', 'Integration Request', 'Access Log', 'File'):
        for path in (f'{kind}/{made[kind]}', kind):
            answer = first.http.get(f'{first.web}/api/resource/{path}', params={} if '/' in path else {'fields': '["*"]'}, timeout=60)
            check(f'{path.split("/")[0]}{", list" if path == kind else ""}: no tax or bank value for the administrator', not told(answer), answer.text[:600])
    check('a tax paper as a file: refused to the administrator', first.get(made['url']).status_code in (403, 404), made['url'])
    check('and was still signed in at the end', first.who() == user, first.who())
    answer = first.http.get(f'{first.web}/api/resource/Employee/{made["Employee"]}', timeout=60)
    check('the administrator reads the name on the employee', answer.status_code == 200 and 'Marked' in answer.text, answer.text[-300:])
    answer = head.http.get(f'{head.web}/api/resource/Employee/{made["Employee"]}', timeout=60)
    check('the HR Head sees them on the employee', PAN in answer.text and AMOUNT in answer.text, answer.text[-600:])
