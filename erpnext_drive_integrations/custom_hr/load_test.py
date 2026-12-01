"""P144 load test helpers, for the test site only (owner, 1 December 2026, decision 12).

Run through Bench on the test server, never over the web (nothing here is whitelisted):

    bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts \
        --kwargs '{"count": 40, "keys_path": "/root/p144-load-keys.json"}'
    bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys

`make_accounts` makes (or reuses) `count` made-up supervisors `fake-load-supervisorNN@<QA domain>` at the seed's QA
site and department, gives each a fresh API key, and writes the keys to `keys_path` (created new, mode 600; it must
not exist yet). It answers counts only, never a key. `remove_keys` takes every load account's key away again.
Both refuse unless the site's test stand-in for the phone hardware check is on (face_phone.test_stand_in_on), which
is only possible on a marked test copy. The keys file stays on the test server or the operator's machine and is
deleted after the run (docs/sop/load-test.md).
"""
import json
import os

import frappe
from frappe.utils.password import set_encrypted_password

from erpnext_drive_integrations.custom_hr import face_phone

PREFIX = 'fake-load-supervisor'
QA_SITE = 'Mobile Attendance QA'  # the private seed tool's site label (tools/seed_mobile_attendance_qa.py)
MAX_ACCOUNTS = 60


def _require_test():
    if not face_phone.test_stand_in_on():
        frappe.throw('Only on the test site, with its stand-in for the phone hardware check switched on.')


def _site_and_department():
    site = frappe.db.get_value('Field Site', {'site_name': QA_SITE}, 'name')
    if not site:
        frappe.throw('Run the seed tool first: the made-up QA site is missing.')
    workers = frappe.get_all('Employee', filters={'user_id': ['like', f'fake-staff%@{face_phone.QA_DOMAIN}']},
                             fields=['department'], limit=1)
    department = workers[0].department if workers and workers[0].department else None
    return site, department


def account(i):
    return f'{PREFIX}{i:02d}@{face_phone.QA_DOMAIN}'


def make_accounts(count=40, keys_path=None):
    _require_test()
    count = int(count)
    if not 1 <= count <= MAX_ACCOUNTS:
        frappe.throw(f'Choose between 1 and {MAX_ACCOUNTS} accounts.')
    if not keys_path:
        frappe.throw('Name the keys file to write (it must not exist yet).')
    site, department = _site_and_department()
    location = frappe.get_doc('Field Site', site)
    members = {(row.user, row.team_role) for row in location.members}
    keys, made = [], 0
    for i in range(1, count + 1):
        user = account(i)
        if not frappe.db.exists('User', user):
            frappe.get_doc(dict(doctype='User', email=user, first_name='Load', last_name=f'Supervisor {i:02d}',
                                enabled=1, send_welcome_email=0, user_type='System User',
                                roles=[{'role': 'Field Supervisor'}])).insert(ignore_permissions=True)
            made += 1
        if (user, 'Supervisor') not in members:
            location.append('members', dict(user=user, team_role='Supervisor', department=department, enabled=1))
        api_key, api_secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
        frappe.db.set_value('User', user, 'api_key', api_key, update_modified=False)
        set_encrypted_password('User', user, api_secret, 'api_secret')
        keys.append({'user': user, 'api_key': api_key, 'api_secret': api_secret})
    location.flags.ignore_permissions = True
    location.save()
    descriptor = os.open(keys_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        json.dump({'site': site, 'users': keys}, handle)
    frappe.db.commit()
    return {'accounts': count, 'made': made, 'site': site, 'department': department or ''}


def remove_keys():
    _require_test()
    users = frappe.get_all('User', filters={'name': ['like', f'{PREFIX}%@{face_phone.QA_DOMAIN}']}, pluck='name')
    for user in users:
        frappe.db.set_value('User', user, 'api_key', None, update_modified=False)
        frappe.db.delete('__Auth', {'doctype': 'User', 'name': user, 'fieldname': 'api_secret'})
    frappe.db.commit()
    return {'keys_removed': len(users)}
