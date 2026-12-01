"""Phone app server parts (P150 crash reports, Cockpit cards). Feature switch `phone_app` in cloud_features."""
scheduler_events = {
    "hourly": ["erpnext_drive_integrations.phone_app.crash.check_rising"],
    "daily": ["erpnext_drive_integrations.phone_app.crash.clean_up"],
}
after_migrate = ["erpnext_drive_integrations.phone_app.cockpit.ensure_default_cards"]
