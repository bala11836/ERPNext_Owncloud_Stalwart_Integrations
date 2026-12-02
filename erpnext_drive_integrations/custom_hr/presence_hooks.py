"""Device and presence security hooks (P172; custom_hr/presence.py).

The app's root hooks.py loads this fragment always, whatever features a site switches off: verify, approve and pay
only on the key phone, and the presence rules, are fixed rules in code, not a feature. It imports nothing.
"""
P = "erpnext_drive_integrations.custom_hr.presence."
doc_events = {
    # Every route that saves a document (the Desk, frappe.client, REST v1 and v2, run_doc_method, workflow actions):
    # a workflow state moved by a decision is an approve; a payment document submitted is a pay.
    "*": {"validate": P + "on_save", "before_update_after_submit": P + "on_save", "before_cancel": P + "on_save",
          "before_submit": P + "on_submit"},
    # Work queued for a background job is checked in the request that queues it.
    "Submission Queue": {"before_insert": P + "on_queue"},
    "Auto Repeat": {"validate": P + "on_auto_repeat"},
    "Data Import": {"validate": P + "on_data_import"},
    # The admin's list of promoters exempt from check-in: every change logged and shown to the admin.
    "Promoter Exemption": {"validate": P + "check_exemption", "on_update": P + "exemption_changed",
                           "on_trash": P + "exemption_changed"},
}
# After Frappe has signed the caller in: a suspended person, and a second device's idle time, cap and network rule.
auth_hooks = [P + "check_request"]
override_whitelisted_methods = {"frappe.model.workflow.bulk_workflow_approval": P + "bulk_workflow_approval"}
