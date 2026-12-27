"""Chat rooms (P73) hook fragment: rooms follow the sites; a person's chat name is checked; an hourly run heals."""
after_install = "erpnext_drive_integrations.chat_rooms.sync.install"
after_migrate = "erpnext_drive_integrations.chat_rooms.sync.install"
doc_events = {
    "Field Site": {"on_update": "erpnext_drive_integrations.chat_rooms.sync.site_changed"},
    # P159: the rooms follow the approved teams.
    "Field Worker Assignment": {"on_update": "erpnext_drive_integrations.chat_rooms.sync.assignment_changed",
                                "on_trash": "erpnext_drive_integrations.chat_rooms.sync.assignment_changed"},
    "User": {"validate": "erpnext_drive_integrations.chat_rooms.sync.validate_user",
             "on_update": "erpnext_drive_integrations.chat_rooms.sync.user_changed"},
    # Who leaves, moves or is locked: their rooms follow at once, whatever saved it.
    "Employee": {"on_update": "erpnext_drive_integrations.chat_rooms.sync.employee_changed"},
    "Presence Incident": {"on_update": "erpnext_drive_integrations.chat_rooms.sync.incident_changed"},
}
scheduler_events = {"hourly": ["erpnext_drive_integrations.chat_rooms.sync.sync_all"],
                    "cron": {"*/5 * * * *": ["erpnext_drive_integrations.chat_rooms.sync.retry"]}}
