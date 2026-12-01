"""Notification service (P108) hook fragment (feature switch `notifications` in cloud_features)."""
_events = "erpnext_drive_integrations.notifications.events."
_service = "erpnext_drive_integrations.notifications.service."
_approvals = "erpnext_drive_integrations.notifications.approvals."
doc_events = {
    "Notification Log": {"after_insert": _events + "on_notification"},
    "Workflow Action": {"after_insert": _events + "on_workflow_action"},
    "User": {"on_update": _events + "on_user_update"},
    "*": {"on_update": _events + "on_document_update", "on_trash": _events + "on_document_trash",
          # Nobody approves their own document (owner, 1 December 2026), however the state is moved (P118).
          "validate": _approvals + "guard_own_approval",
          "before_update_after_submit": _approvals + "guard_own_approval",
          "before_cancel": _approvals + "guard_own_approval"},
}
# HRMS's own blocks on approving one's own leave and expense claims, switched on at every migrate (P118).
after_migrate = "erpnext_drive_integrations.notifications.setup.install"
scheduler_events = {"hourly": [_service + "remind", _service + "mail_notices"], "daily": [_service + "purge"]}
