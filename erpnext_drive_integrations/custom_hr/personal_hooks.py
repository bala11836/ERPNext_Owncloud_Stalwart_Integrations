"""Personal records (owner, 27 December 2026; personal_data.py, personal_roles.py, personal_insights.py): the registrations.

The app's root hooks.py loads this fragment always, whatever features a site switches off, and joins the lists of a record type
that has more than one rule. It imports nothing.
"""
D = "erpnext_drive_integrations.custom_hr.personal_data."
P = "erpnext_drive_integrations.custom_hr.permissions."
# Copies and logs about other records (the same names as personal_data.KEPT; a test keeps them equal).
KEPT = ("Version", "Deleted Document", "Comment", "Communication", "Email Queue", "Data Import", "Activity Log",
        "Document Share Key", "Error Log", "Submission Queue", "Integration Request", "Milestone", "View Log", "Prepared Report")
# Our own records with a face, a score or a place that had no rule of their own.
FACES = ("Field Face Enrolment", "Field Face Attempt", "Field Face Change", "Biometric Consent", "Blocked Face", "Field Fence Event")


def _on(handler, *events):
    return {event: handler for event in events}


joined_query_conditions = {**dict.fromkeys(KEPT, D + "kept_query"), **dict.fromkeys(FACES, P + "record_query"), "File": D + "file_query"}
joined_has_permission = {**dict.fromkeys(KEPT, D + "kept_permission"), **dict.fromkeys(FACES, P + "record_permission"),
                         "File": D + "file_permission"}
extend_doctype_class = {"File": D + "FileGuard"}
doc_events = {**{kind: _on(D + "guard_about", "validate") for kind in ("Notification", "Webhook", "Print Format", "Auto Email Report")},
              **{kind: _on(D + "guard_script", "validate") for kind in ("Client Script", "Custom HTML Block")}}
auth_hooks = [D + "watch_forms"]
after_migrate = [D + "setup"]
