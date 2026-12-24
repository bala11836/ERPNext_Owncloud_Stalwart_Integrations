"""P144 load test helpers, for the test site only (owner, 1 December 2026, decision 12).

Run through Bench on the test server, never over the web (nothing here is whitelisted):

    bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts \
        --kwargs '{"count": 200, "sites": 10}'
    bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys

`make_accounts` makes (or reuses) `count` made-up supervisors `fake-load-supervisorNN@<QA domain>`, spread evenly over
`sites` made-up sites (owner, 24 December 2026, #225: 200 accounts on ten sites instead of one), each with one made-up
worker in their team, gives each supervisor a fresh API key, and writes the keys to a new file in KEYS_DIR, the folder
the ERP containers bind-mount from the runtime on the host (so the operator reads it there; it is checked before
anything changes in the database). The sites are copies of the seed's QA site (its company, project, shifts and made-up
approver) at a point in the open sea, with a made-up map file of `map_mb` MB. It answers counts only, never a key, and
refuses unless the site's stand-in for the phone hardware check is on (face_phone.test_stand_in_on), which is only
possible on a marked test copy.

**Nobody real is reached.** It refuses while the site's mail is not muted, while a person outside the made-up domain is
at the QA site, and when a made-up account has a phone number or another address; and it takes everything back when its
own work made a notice, an alert or a mail for anyone outside that domain. The keys file carries that result (`proof`),
and tools/load_test_morning.py starts only with it.

`remove_keys` runs on any site, with or without the stand-in, and leaves nothing made-up open: it takes every load
account's key away and disables it, ends its worker (status Left) and their team, switches the load sites off without
members and map, deletes the accounts' alerts addresses and notices, and takes the face part from every phone registered
with the stand-in. It answers what is still open (`still_open`, must be 0) and how many notices the accounts' own calls
made for real people (`real_people_told`, must be 0). The disabled accounts, workers and sites and the request and face
check records stay as records. The keys file is deleted on the host after the run (docs/sop/load-test.md).
"""
import hashlib
import json
import os

import frappe
from frappe.utils import now_datetime, nowdate

from erpnext_drive_integrations.custom_hr import face_phone
from erpnext_drive_integrations.custom_hr.load_test_map import LATITUDE, LONGITUDE, neutral_map

PREFIX = 'fake-load-supervisor'
WORKER = 'Load Worker'
QA_SITE = 'Mobile Attendance QA'  # the private seed tool's site label (tools/seed_mobile_attendance_qa.py)
LOAD_SITE = f'{QA_SITE} load '  # and a number: the made-up sites of the load test
MAX_SITES = 20
KEYS_DIR = '/var/lib/cloud-integration'  # bind-mounted from <runtime>/mounts/erp_configurator_1 (erp.compose.json)
KEYS_FILE = 'p144-load-keys.json'
MAX_ACCOUNTS = 200  # tools/load_test_morning.py plays up to 200 phones; tools/load_test_field.py takes 60
# P220: the domain before; remove_keys also closes load accounts left there, on a marked test copy only.
OLD_QA_DOMAIN = 'attendance-qa.example.invalid'
# Where a notice, an alert or a mail to a person leaves a row, and the field that names the person.
TOLD = (('Notification Log', 'for_user'), ('Notification Record', 'user'), ('Mobile Push Send', 'user'),
        ('Email Queue Recipient', 'recipient'))


def _require_test():
    if not face_phone.test_stand_in_on():
        frappe.throw('Only on the test site, while its stand-in for the phone hardware check is on.')


def account(i):
    return f'{PREFIX}{i:02d}@{face_phone.QA_DOMAIN}'


def _open_keys(keys_path):
    """The keys file, opened new before anything changes: it must be in KEYS_DIR and must not exist yet."""
    path = os.path.realpath(keys_path or os.path.join(KEYS_DIR, KEYS_FILE))
    if os.path.dirname(path) != os.path.realpath(KEYS_DIR) or not os.path.isdir(KEYS_DIR):
        frappe.throw(f'The keys file goes in {KEYS_DIR}, the folder shared with the host.')
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    return path, os.fdopen(descriptor, 'w')


def _site_and_department():
    site = frappe.db.get_value('Field Site', {'site_name': QA_SITE}, 'name')
    if not site:
        frappe.throw('Run the seed tool first: the made-up QA site is missing.')
    workers = frappe.get_all('Employee', filters={'user_id': ['like', f'fake-staff%@{face_phone.QA_DOMAIN}']},
                             fields=['department', 'company'], limit=1)
    if not workers:
        frappe.throw('Run the seed tool first: the made-up QA workers are missing.')
    return site, workers[0].department, workers[0].company


def _real_people_told(**more):
    """Notices, alerts and mails for anyone outside the made-up domain."""
    return sum(frappe.db.count(doctype, {field: ['not like', f'%@{face_phone.QA_DOMAIN}'], **more})
               for doctype, field in TOLD)


def _nobody_real(site):
    """Before anything is made: no mail leaves this site, and only made-up people are at the site the copies come from
    (its approver is theirs too)."""
    if not frappe.conf.get('mute_emails'):
        frappe.throw('Mute the test site\'s mail first (site config mute_emails): no mail may leave during a load test.')
    location = frappe.get_doc('Field Site', site)
    people = {p for row in location.members for p in (row.user, row.get('verifier')) if p}
    if not all(face_phone.made_up(p) for p in people):
        frappe.throw('A person who is not made up is at the QA site; take them off it first.')
    if not any(row.enabled and row.team_role == 'Approver' for row in location.members):
        frappe.throw('Run the seed tool first: the QA site has no made-up approver.')
    return location


def _no_other_address(users, workers):
    for doctype, names, fields in (('User', users, ('phone', 'mobile_no')),
                                   ('Employee', workers, ('user_id', 'cell_number', 'personal_email', 'company_email',
                                                          'emergency_phone_number'))):
        if any(row.get(f) for row in frappe.get_all(doctype, filters={'name': ['in', names]}, fields=list(fields),
                                                    limit=len(names)) for f in fields):
            frappe.throw(f'A made-up {doctype} has a phone number or another address; remove it first.')


def _load_site(n, location, supervisors, department):
    """One made-up site, a copy of the QA site. Saved without the site's checks and notices (`ignore_validate`): a new
    project manager at a site is told to the HR Head (guards.FieldSiteBase), who is a real person."""
    label = f'{LOAD_SITE}{n:02d}'
    name = frappe.db.get_value('Field Site', {'site_name': label}, 'name')
    doc = frappe.get_doc('Field Site', name) if name else frappe.copy_doc(location)
    doc.update(dict(site_name=label, enabled=1, latitude=LATITUDE, longitude=LONGITUDE, outside_zones='review',
                    site_map_file=None, site_map_version=0, site_map_made_at=None, site_map_info=None))
    doc.set('assets', [])
    doc.set('members', [])
    for row in location.members:
        if row.enabled and row.team_role == 'Approver':
            doc.append('members', dict(user=row.user, team_role='Approver', department=row.get('department'), enabled=1))
    for user in supervisors:
        doc.append('members', dict(user=user, team_role='Supervisor', department=department, enabled=1))
    doc.flags.ignore_validate = True
    return (doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)).name


def _load_sites():
    return frappe.get_all('Field Site', filters={'site_name': ['like', f'{LOAD_SITE}%']}, pluck='name', limit=1000)


def _drop_maps(sites):
    if not sites:
        return
    files = {row.site_map_file for row in frappe.get_all('Field Site', filters={'name': ['in', sites]},
                                                         fields=['site_map_file'], limit=1000) if row.site_map_file}
    for name in sites:
        frappe.db.set_value('Field Site', name, {'site_map_file': None, 'site_map_version': 0, 'site_map_made_at': None,
                                                 'site_map_info': None}, update_modified=False)
    for name in files:
        frappe.delete_doc('File', name, ignore_permissions=True)


def _map(sites, mb):
    """One made-up map file for all made-up sites, through the server's own checks; never the QA site's own map."""
    from erpnext_drive_integrations.custom_hr import site_map
    data = neutral_map(mb)
    if len(data) > site_map.max_bytes():
        frappe.throw('The made-up map is larger than this server takes.')
    info = site_map.read_pmtiles(data)
    for site in sites:
        site_map.check_map(site, info)
    saved = frappe.get_doc(dict(doctype='File', file_name=f'{site_map.FILE_PREFIX}load-test.pmtiles', content=data,
                                is_private=1)).insert(ignore_permissions=True).name
    details = json.dumps({'bounds': info['bounds'], 'min_zoom': info['min_zoom'], 'max_zoom': info['max_zoom'],
                          'credit': info['metadata']['attribution'], 'size_bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()})
    for site in sites:
        frappe.db.set_value('Field Site', site, {'site_map_file': saved, 'site_map_version': 1,
                                                 'site_map_made_at': now_datetime(), 'site_map_info': details},
                            update_modified=False)


def _worker(i, supervisor, site, department, company):
    """One made-up worker in the load supervisor's team (no login), so `team` answers a worker to mark. Its team is
    written directly, not through a team request and its approval: made-up data on the test site only (the SOP
    says so); and the record is made without the Employee checks (`ignore_validate`), which ask for that first team and
    would tell its approver. It has no registered face, so the load test's team mark ends at the face rules."""
    from erpnext_drive_integrations.custom_hr import service
    number = f'{face_phone.LOAD_WORKER_NUMBER}{i:02d}'  # the marker face_phone.made_up_employee_ids reads
    name = frappe.db.get_value('Employee', {'employee_number': number, 'company': company}, 'name')
    if name:
        frappe.db.set_value('Employee', name, {'status': 'Active', 'relieving_date': None}, update_modified=False)
    else:
        worker = frappe.get_doc(dict(doctype='Employee', first_name=WORKER, last_name=f'{i:02d}',
                                     employee_name=f'{WORKER} {i:02d}', company=company,
                                     employee_number=number, department=department, gender='Other',
                                     date_of_birth='1990-01-01', date_of_joining=nowdate(), status='Active'))
        worker.flags.ignore_validate = True
        name = worker.insert(ignore_permissions=True).name
    assigned = frappe.db.get_value('Field Worker Assignment', {'employee': name}, 'name')
    if assigned:
        frappe.db.set_value('Field Worker Assignment', assigned, {'site': site, 'supervisor': supervisor},
                            update_modified=False)
    else:
        service.save(frappe.get_doc(dict(doctype='Field Worker Assignment', employee=name, site=site,
                                         supervisor=supervisor, assigned_by='Administrator',
                                         effective_at=now_datetime())))
    return name


def make_accounts(count=40, sites=10, map_mb=5, keys_path=None):
    _require_test()
    count, sites, map_mb = int(count), int(sites), float(map_mb)
    if not 1 <= count <= MAX_ACCOUNTS:
        frappe.throw(f'Choose between 1 and {MAX_ACCOUNTS} accounts.')
    if not 1 <= sites <= MAX_SITES:
        frappe.throw(f'Choose between 1 and {MAX_SITES} sites.')
    if not 1 <= map_mb <= 256:
        frappe.throw('Choose a map file of 1 to 256 MB.')
    site, department, company = _site_and_department()
    location = _nobody_real(site)
    path, handle = _open_keys(keys_path)
    limit = frappe.conf.get('throttle_user_limit')
    # Frappe refuses more than 60 new users an hour (User.throttle_user_creation): only this command makes more.
    frappe.conf['throttle_user_limit'] = 10 * MAX_ACCOUNTS
    try:
        return _make(count, min(sites, count), map_mb, location, department, company, path, handle)
    except BaseException:
        handle.close()
        os.remove(path)  # nothing half-written is left behind; the database work rolls back with the request
        raise
    finally:
        if limit is None:
            frappe.conf.pop('throttle_user_limit', None)
        else:
            frappe.conf['throttle_user_limit'] = limit


def _make(count, sites, map_mb, location, department, company, path, handle):
    from frappe.utils.password import set_encrypted_password
    with handle:
        before = _real_people_told()  # of this transaction's view: other people's later work is not in it
        keys, made = [], 0
        for i in range(1, count + 1):
            user = account(i)
            if not frappe.db.exists('User', user):
                frappe.get_doc(dict(doctype='User', email=user, first_name='Load', last_name=f'Supervisor {i:02d}',
                                    enabled=1, send_welcome_email=0, user_type='System User',
                                    roles=[{'role': 'Field Supervisor'}])).insert(ignore_permissions=True)
                made += 1
            else:
                frappe.db.set_value('User', user, 'enabled', 1, update_modified=False)
            api_key, api_secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
            frappe.db.set_value('User', user, 'api_key', api_key, update_modified=False)
            set_encrypted_password('User', user, api_secret, 'api_secret')
            keys.append({'user': user, 'api_key': api_key, 'api_secret': api_secret})
        _drop_maps(_load_sites())
        names = [_load_site(n + 1, location, [k['user'] for k in keys[n::sites]], department) for n in range(sites)]
        _map(names, map_mb)
        workers = []
        for i, row in enumerate(keys):
            row['site'] = names[i % sites]
            workers.append(_worker(i + 1, row['user'], row['site'], department, company))
        _no_other_address([row['user'] for row in keys], workers)
        told = _real_people_told() - before
        if told:
            frappe.throw(f'{told} notices, alerts or mails would go to real people. Nothing was kept.')
        json.dump({'proof': {'mail_muted': True, 'real_people_told': 0, 'made_at': str(now_datetime())},
                   'sites': names, 'users': keys}, handle)
    frappe.db.commit()
    return {'accounts': count, 'made': made, 'sites': sites, 'map_mb': map_mb, 'real_people_told': 0,
            'department': department or '', 'keys_file': path}


def _open(users, workers, sites):
    """What of the load test is still open, counted from the database after the clean-up."""
    questions = []
    if users:
        questions += [('User', {'name': ['in', users], 'enabled': 1}), ('Mobile Device', {'user': ['in', users]}),
                      ('Field Site Member', {'user': ['in', users]}), ('Notification Record', {'user': ['in', users]}),
                      ('Field Worker Assignment', {'supervisor': ['in', users]})]
    if workers:
        questions += [('Employee', {'name': ['in', workers], 'status': ['!=', 'Left']}),
                      ('Field Worker Assignment', {'employee': ['in', workers]})]
    if sites:
        questions += [('Field Site', {'name': ['in', sites], 'enabled': 1}), ('Field Site Member', {'parent': ['in', sites]}),
                      ('Field Site', {'name': ['in', sites], 'site_map_file': ['is', 'set']})]
    return sum(frappe.db.count(doctype, filters) for doctype, filters in questions)


def remove_keys():
    """After the run, on any site and with or without the stand-in: no load account keeps a key or stays enabled, no
    made-up worker, team or site stays open, and no stand-in phone keeps its face part. Written directly, without the
    records' own hooks: closing a site or a worker the usual way tells its people."""
    from frappe.utils.password import remove_encrypted_password
    users = frappe.get_all('User', filters={'name': ['like', f'{PREFIX}%@{face_phone.QA_DOMAIN}']}, pluck='name',
                           limit=1000)
    if face_phone.test_copy():  # P220: load accounts left at the old domain, on a marked test copy only
        users += frappe.get_all('User', filters={'name': ['like', f'{PREFIX}%@{OLD_QA_DOMAIN}']}, pluck='name',
                                limit=1000)
    for user in users:
        frappe.db.set_value('User', user, {'api_key': None, 'enabled': 0}, update_modified=False)
        remove_encrypted_password('User', user, 'api_secret')
    workers = frappe.get_all('Employee', filters={'employee_number': ['like', f'{face_phone.LOAD_WORKER_NUMBER}%']},
                             pluck='name', limit=1000)
    if workers:
        frappe.db.delete('Field Worker Assignment', {'employee': ['in', workers]})
    for name in workers:
        frappe.db.set_value('Employee', name, {'status': 'Left', 'relieving_date': nowdate()}, update_modified=False)
    sites = _load_sites()
    _drop_maps(sites)
    if sites:
        frappe.db.delete('Field Site Member', {'parenttype': 'Field Site', 'parent': ['in', sites]})
    for name in sites:
        frappe.db.set_value('Field Site', name, 'enabled', 0, update_modified=False)
    if users:
        # An earlier version of this tool put the accounts at the QA site itself.
        others = frappe.get_all('Field Site Member', filters={'user': ['in', users]}, pluck='parent', limit=10000)
        for doctype, field in (('Field Site Member', 'user'), ('Mobile Device', 'user'), ('Mobile Push Send', 'user'),
                               ('Notification Record', 'user'), ('Notification Log', 'for_user')):
            frappe.db.delete(doctype, {field: ['in', users]})
        for name in set(others):
            frappe.clear_document_cache('Field Site', name)
    phones = face_phone.end_stand_in_phones()
    told, still_open = _real_people_told(owner=['like', f'{PREFIX}%']), _open(users, workers, sites)
    frappe.db.commit()
    return {'accounts_closed': len(users), 'workers_closed': len(workers), 'sites_closed': len(sites),
            'stand_in_phones_ended': phones, 'still_open': still_open, 'real_people_told': told}
