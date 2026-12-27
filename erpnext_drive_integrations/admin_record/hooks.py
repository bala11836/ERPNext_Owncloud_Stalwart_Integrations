"""The record of what administrators do (P398): hook fragment. The app's root hooks.py loads it always, whatever features a site
switches off."""
from erpnext_drive_integrations.admin_record.rules import LOGS

G = 'erpnext_drive_integrations.admin_record.guards.'
S = 'erpnext_drive_integrations.admin_record.service.'

doc_events = {
    **{log: {event: G + 'log_row' for event in ('validate', 'before_rename', 'on_trash')} for log in sorted(LOGS - {'Log Settings'})},
    'Log Settings': {'validate': G + 'log_settings'},
    **{each: {event: G + 'about_a_log' for event in ('validate', 'on_trash')} for each in ('Custom DocPerm', 'DocShare', 'Custom Field')},
    'Property Setter': {event: [G + 'about_a_log', G + 'history_stays_on', G + 'tools_stay_out'] for event in ('validate', 'on_trash')},
    'DocType': {'validate': [G + 'about_a_log', G + 'history_stays_on'],
                **{event: G + 'about_a_log' for event in ('before_rename', 'on_trash')}},
    'Scheduled Job Type': {event: G + 'scheduled_job' for event in ('validate', 'before_rename', 'on_trash')},
    'System Settings': {'validate': [G + 'scheduler_stays_on', G + 'tools_stay_out']},
}
# The root hooks.py puts `after_request` before every other one and `before_request` after every other auth hook.
after_request = [S + 'after_request']
before_job = [S + 'before_job']
after_job = [S + 'after_job']
admin_record_told = ['erpnext_drive_integrations.admin_record.sources.passes', 'erpnext_drive_integrations.admin_record.sources.installed_changes']
after_install = [S + 'setup']
after_migrate = [S + 'setup']
scheduler_events = {'cron': {'*/10 * * * *': [S + 'tick']}}
