"""Team tasks (P121) hook fragment: Frappe's own lists and forms show a person only their slice."""
permission_query_conditions = {"Team Task": "erpnext_drive_integrations.team_tasks.permissions.task_query",
                               # P141 review: the trail rows follow their task
                               "Team Task Step": "erpnext_drive_integrations.team_tasks.permissions.step_query"}
A = "erpnext_drive_integrations.team_tasks.areas."
# Who was let into a department or a project (owner, 27 December 2026): it ends with the person, and follows the area's name.
doc_events = {"User": {"on_update": A + "person_changed", "after_rename": A + "account_gone", "after_delete": A + "account_gone"},
              "Employee": {"on_update": [A + "record_changed", A + "person_changed"]},
              **{name: {"on_update": A + "record_changed"} for name in ("Team Task Level", "Team Task Scope", "Field Site")},
              "Presence Incident": {"on_update": A + "person_changed"},
              "Department": {"on_update": A + "record_changed", "after_rename": A + "area_renamed", "after_delete": A + "area_gone"},
              "Project": {"after_rename": A + "area_renamed", "after_delete": A + "area_gone"}}
scheduler_events = {"hourly": [A + "tidy"]}
admin_record_told = [A + "report_lines"]
person_locked = [A + "locked"]
has_permission = {"Team Task": "erpnext_drive_integrations.team_tasks.permissions.has_permission",
                  "Team Task Step": "erpnext_drive_integrations.team_tasks.permissions.step_has_permission"}
