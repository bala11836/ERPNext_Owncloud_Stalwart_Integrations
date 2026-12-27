"""Personal records (owner, 27 December 2026; personal_data.py, personal_roles.py, personal_insights.py): the registrations.

The app's root hooks.py loads this fragment always, whatever features a site switches off, and joins the lists of a record type
that has more than one rule. It imports nothing.
"""
D = "erpnext_drive_integrations.custom_hr.personal_data."
P = "erpnext_drive_integrations.custom_hr.permissions."
W = "erpnext_drive_integrations.custom_hr.personal_window."
# Copies and logs about other records (the same names as personal_data.KEPT; a test keeps them equal).
KEPT = ("Version", "Deleted Document", "Comment", "Communication", "Email Queue", "Data Import", "Activity Log",
        "Document Share Key", "Error Log", "Submission Queue", "Integration Request", "Milestone", "View Log", "Prepared Report")
# Our own records with a face, a score or a place that had no rule of their own.
FACES = ("Field Face Enrolment", "Field Face Attempt", "Field Face Change", "Biometric Consent", "Blocked Face", "Field Fence Event")

TYPES = ("Additional Salary", "Appointment Letter", "Appraisal", "Arrear", "Attendance", "Attendance Request",
         "Bank Details Change Request", "Compensatory Leave Request", "Employee", "Employee Advance",
         "Employee Benefit Application", "Employee Benefit Claim", "Employee Benefit Ledger", "Employee Checkin",
         "Employee Grievance", "Employee Incentive", "Employee Other Income", "Employee Performance Feedback",
         "Employee Promotion", "Employee Referral", "Employee Separation", "Employee Skill Map",
         "Employee Tax Exemption Declaration", "Employee Tax Exemption Proof Submission", "Employee Transfer",
         "Exit Interview", "Full and Final Statement", "Goal", "Gratuity", "Interview", "Interview Feedback",
         "Job Applicant", "Job Offer", "Leave Allocation", "Leave Application", "Leave Encashment", "Leave Ledger Entry",
         "Overtime Slip", "Payroll Correction", "Payroll Entry", "Retention Bonus", "Salary Slip",
         "Salary Structure Assignment", "Salary Withholding", "Travel Request")


def _on(handler, *events):
    return {event: handler for event in events}


joined_query_conditions = {**dict.fromkeys(KEPT, D + "kept_query"), **dict.fromkeys(FACES, P + "record_query"), "File": D + "file_query"}
joined_has_permission = {**dict.fromkeys(KEPT, D + "kept_permission"), **dict.fromkeys(FACES, P + "record_permission"),
                         "File": D + "file_permission"}
extend_doctype_class = {"File": D + "FileGuard"}
doc_events = {**{kind: _on(D + "guard_about", "validate") for kind in ("Notification", "Webhook", "Print Format", "Auto Email Report")},
              **{kind: _on(D + "guard_script", "validate") for kind in ("Client Script", "Custom HTML Block")},
              # Every personal type and Employee (the same names as personal_rules; a test keeps them equal).
              **{each: {"before_insert": W + "guard_new_site", "validate": W + "guard_import"} for each in TYPES},
              "Data Import": {"before_insert": W + "guard_new_site"}}
auth_hooks = [W + "before_work", D + "watch_forms"]
before_job = [W + "before_job"]
after_migrate = [D + "setup", W + "setup"]
scheduler_events = {"cron": {"*/10 * * * *": [W + "tick"]}}
admin_record_window = [W + "window_of"]
override_whitelisted_methods = {"frappe.core.doctype.data_import.data_import.download_template": W + "download_template"}
