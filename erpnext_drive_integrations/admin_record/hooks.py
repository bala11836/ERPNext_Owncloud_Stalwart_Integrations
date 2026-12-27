"""The record of what administrators do (P398): hook fragment. The app's root hooks.py loads it always, whatever features a site
switches off."""
from erpnext_drive_integrations.admin_record.rules import LOGS

G = 'erpnext_drive_integrations.admin_record.guards.'
S = 'erpnext_drive_integrations.admin_record.service.'

doc_events = {
    **{log: {event: G + 'log_row' for event in ('validate', 'before_rename', 'on_trash')} for log in sorted(LOGS - {'Log Settings'})},
    'Log Settings': {'validate': G + 'log_settings'},
    **{each: {event: G + 'about_a_log' for event in ('validate', 'on_trash')} for each in ('Custom DocPerm', 'DocShare', 'Custom Field')},
    'Property Setter': {event: [G + 'about_a_log', G + 'history_stays_on'] for event in ('validate', 'on_trash')},
    'DocType': {'validate': [G + 'about_a_log', G + 'history_stays_on'],
                **{event: G + 'about_a_log' for event in ('before_rename', 'on_trash')}},
}
after_request = [S + 'after_request']
after_job = [S + 'after_job']
after_install = [S + 'setup']
after_migrate = [S + 'setup']
scheduler_events = {'cron': {'*/10 * * * *': [S + 'tick']}}
