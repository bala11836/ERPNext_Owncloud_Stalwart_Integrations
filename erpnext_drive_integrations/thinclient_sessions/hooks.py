"""Thin clients' profiles and session log (P236) hook fragment: the daily retention job and the hourly job that closes
sessions no longer heard from. The admin page is www/thin-client-sessions.html."""
scheduler_events = {
    "daily": ["erpnext_drive_integrations.thinclient_sessions.api.purge"],
    "hourly": ["erpnext_drive_integrations.thinclient_sessions.api.close_stale"],
}
