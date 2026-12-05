"""Outside communication through the company's Telegram bot (P178) hook fragment. Loaded only where
`cloud_features.outside_chat` is true: unlike the other features, this one is off unless switched on."""
scheduler_events = {
    # The rooms follow the admin's list (also right after the list changes).
    "hourly": ["erpnext_drive_integrations.outside_chat.rooms.sync"],
    # What members wrote in the outside rooms is read and sent; what failed is tried again.
    "cron": {"* * * * *": ["erpnext_drive_integrations.outside_chat.rooms.pull",
                           "erpnext_drive_integrations.outside_chat.service.heal"]},
}
