"""Admin alert inbox (P72, P53) hook fragment: the /admin-alerts page, the daily summary mail, and the reminder of a numbered problem nobody took."""
website_route_rules = [{"from_route": "/admin-alerts", "to_route": "admin_alerts"}]
scheduler_events = {"cron": {"*/5 * * * *": ["erpnext_drive_integrations.admin_alerts.problems.remind"]},
                    "daily": ["erpnext_drive_integrations.admin_alerts.api.daily_digest"]}
