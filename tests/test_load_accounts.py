"""The load test's 200 made-up accounts on ten made-up sites (custom_hr/load_test.py; owner, 24 December 2026, #225): made,
spread evenly, refused outside a marked test copy, nobody real told, and nothing made-up left open afterwards.

The module runs for real against a small database made here. It keeps the rules that matter: a new user above the
hourly limit is refused, a worker or a site saved with its usual checks is refused or tells the HR Head, a failed run
rolls back. Frappe itself (saving, links, the count's SQL) is checked by the first run on the test site."""
import copy
import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_custom_hr_face_rules import NOW, Doc, Refused  # noqa: E402
from test_custom_hr_load_and_payslips import QA, Harness  # noqa: E402

HEAD = 'hr.head@company.example'


class Record(Doc):
    """A made-up Frappe record: `append`, `set`, `save`, `insert`; child rows are records of their own table."""
    world = None

    @property
    def flags(self):
        return self.__dict__.setdefault('_flags', Doc())

    def set(self, key, value):
        self[key] = value

    def append(self, key, row):
        self.setdefault(key, []).append(Doc(row))

    def is_new(self):
        return not self.get('name')

    def insert(self, ignore_permissions=None):
        return self.world.store(self, True)

    def save(self, ignore_permissions=None):
        return self.world.store(self, False)


class World:
    def __init__(self, conf):
        self.conf, self.tables, self.number, self.kept = conf, {}, 0, None

    def table(self, doctype):
        return self.tables.setdefault(doctype, {})

    def add(self, doctype, **row):
        self.number += 1
        row.setdefault('name', f'{doctype[:3]}-{self.number}')
        row.setdefault('owner', 'Administrator')
        self.table(doctype)[row['name']] = row
        return row['name']

    def commit(self):
        self.kept = copy.deepcopy(self.tables)

    def rollback(self):
        self.tables = copy.deepcopy(self.kept)

    def store(self, doc, new):
        kind, usual = doc['doctype'], not doc.flags.ignore_validate
        if kind == 'User':
            doc['name'] = doc['email']
            if len(self.table('User')) > self.conf.get('throttle_user_limit', 60):
                raise Refused('Throttled')
        if kind == 'Employee' and usual:
            raise Refused('needs a first team, and tells its approver')
        if kind == 'Field Site' and usual:
            self.add('Notification Log', for_user=HEAD)
        row = {k: copy.deepcopy(v) for k, v in doc.items() if k not in ('members', 'assets', 'roles', 'doctype')}
        if new:
            row['name'] = doc['name'] = self.add(kind, **{k: v for k, v in row.items() if k != 'name' or v})
        else:
            self.table(kind)[doc['name']].update(row)
        if kind == 'Field Site':
            self.delete('Field Site Member', {'parent': doc['name']})
            for member in doc['members']:
                self.add('Field Site Member', parent=doc['name'], parenttype='Field Site', **member)
        return doc

    @staticmethod
    def like(pattern, value):
        value = str(value or '').casefold()
        parts = pattern.casefold().split('%')
        return (value.startswith(parts[0]) and value.endswith(parts[-1])) if len(parts) == 2 else parts[1] in value

    def match(self, row, filters):
        for field, wanted in filters.items():
            value, (how, what) = row.get(field), wanted if isinstance(wanted, list) else ('=', wanted)
            if not {'=': lambda: value == what, '!=': lambda: value != what, 'in': lambda: value in what,
                    'like': lambda: self.like(what, value), 'not like': lambda: not self.like(what, value),
                    'is': lambda: bool(value) == (what == 'set')}[how]():
                return False
        return True

    def rows(self, doctype, filters):
        filters = {'name': filters} if isinstance(filters, str) else filters or {}
        return [row for row in self.table(doctype).values() if self.match(row, filters)]

    def get_all(self, doctype, filters=None, fields=(), pluck=None, limit=None, **kw):
        found = self.rows(doctype, filters)[:limit]
        return [row.get(pluck) for row in found] if pluck else [Doc({f: row.get(f) for f in fields}) for row in found]

    def get_value(self, doctype, filters, field='name', as_dict=False, **kw):
        row = next(iter(self.rows(doctype, filters)), None)
        if isinstance(field, list):
            return row and Doc({f: row.get(f) for f in field})
        return row and row.get(field)

    def set_value(self, doctype, name, field, value=None, **kw):
        self.table(doctype)[name].update(field if isinstance(field, dict) else {field: value})

    def delete(self, doctype, filters):
        for row in self.rows(doctype, filters):
            del self.table(doctype)[row['name']]

    def count(self, doctype, filters=None):
        return len(self.rows(doctype, filters))

    def exists(self, doctype, filters):
        return self.get_value(doctype, filters)

    def get_doc(self, values, name=None):
        if name is None:
            return Record(values)
        members = [Doc(row) for row in self.rows('Field Site Member', {'parent': name})]
        return Record(copy.deepcopy(self.table(values)[name]), doctype=values, members=members)


class Accounts(Harness):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import load_test, load_test_map, site_map
        cls.load, cls.map, cls.site_map = load_test, load_test_map, site_map

    def setUp(self):
        super().setUp()
        f, self.world, self.secrets = self.frappe, World(self.frappe.conf), {}
        Record.world = f.db = self.world
        password = sys.modules['frappe.utils.password']
        for name, value in dict(get_all=self.world.get_all, get_doc=self.world.get_doc, generate_hash=os.urandom,
                                copy_doc=lambda doc: Record(copy.deepcopy(dict(doc)), name=None),
                                delete_doc=lambda doctype, name, **kw: self.world.delete(doctype, name),
                                clear_document_cache=lambda *a: None).items():
            self.addCleanup(setattr, f, name, getattr(f, name, None))
            setattr(f, name, value)
        f.generate_hash = lambda length: os.urandom(8).hex()
        password.set_encrypted_password = lambda d, name, value, field: self.secrets.__setitem__((d, name), value)
        password.remove_encrypted_password = lambda d, name, field: self.secrets.pop((d, name), None)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.patch(self.load, 'KEYS_DIR', folder.name)
        self.patch(self.load.face_phone, 'end_stand_in_phones', lambda: 0)
        w = self.world
        for user in (f'fake-approver@{QA}', f'fake-staff1@{QA}', HEAD):
            w.add('User', name=user, enabled=1)
        w.add('Employee', user_id=f'fake-staff1@{QA}', department='QA - X', company='X', status='Active')
        self.seed = w.add('Field Site', site_name='Mobile Attendance QA', company='X', project='P', enabled=1,
                          latitude=17.1, longitude=78.1, site_map_file='FILE-OF-THE-SEED')
        w.add('Field Site Member', parent=self.seed, parenttype='Field Site', user=f'fake-approver@{QA}',
              team_role='Approver', enabled=1)
        w.add('Notification Log', for_user=HEAD)  # somebody else's notice, before
        w.commit()

    def test_site(self, until=2):
        super().test_site(until)
        self.frappe.conf['mute_emails'] = True

    def make(self, count=200, **kw):
        out = self.load.make_accounts(count, map_mb=1, **kw)
        path = self.folder / 'p144-load-keys.json'
        keys = json.loads(path.read_text(encoding='utf-8'))
        path.unlink()
        return out, keys

    def refused(self, *words, **kw):
        before = copy.deepcopy(self.world.tables)
        with self.assertRaises(Refused) as caught:
            self.load.make_accounts(**dict(dict(count=20, map_mb=1), **kw))
        self.world.rollback()  # bench ends the connection without a commit
        self.assertEqual(self.world.tables, before)
        self.assertEqual(list(self.folder.iterdir()), [], 'no keys file is left')
        for word in words:
            self.assertIn(word, str(caught.exception))

    def test_two_hundred_accounts_are_spread_evenly_over_ten_sites(self):
        self.test_site()
        out, keys = self.make()
        w = self.world
        self.assertEqual((out['accounts'], out['made'], out['sites'], out['real_people_told']), (200, 200, 10, 0))
        self.assertEqual(set(Counter(k['site'] for k in keys['users']).values()), {20})
        self.assertEqual(len(keys['sites']), 10)
        self.assertNotIn(self.seed, keys['sites'])
        for site in keys['sites']:
            team = [k['user'] for k in keys['users'] if k['site'] == site]
            rows = w.rows('Field Site Member', {'parent': site})
            self.assertEqual(sorted(r['user'] for r in rows if r['team_role'] == 'Supervisor'), sorted(team))
            self.assertEqual([r['user'] for r in rows if r['team_role'] == 'Approver'], [f'fake-approver@{QA}'])
            self.assertEqual(sorted(r['supervisor'] for r in w.rows('Field Worker Assignment', {'site': site})), sorted(team))
        self.assertEqual(w.count('Field Worker Assignment'), 200)
        self.assertEqual(keys['proof']['real_people_told'], 0)
        self.assertIs(keys['proof']['mail_muted'], True)
        self.assertNotIn('throttle_user_limit', self.frappe.conf, 'Frappe\'s own limit is back')
        self.assertEqual(w.count('Field Site Member', {'parent': self.seed}), 1, 'nobody is added at the QA site')

    def test_a_number_that_does_not_divide_is_spread_to_within_one(self):
        self.test_site()
        out, keys = self.make(23)
        self.assertEqual(sorted(Counter(k['site'] for k in keys['users']).values()), [2] * 7 + [3] * 3)
        out, keys = self.make(4)
        self.assertEqual((out['sites'], out['made']), (4, 0))

    def test_the_clean_up_leaves_nothing_open_and_a_second_run_works(self):
        self.test_site()
        w, untouched = self.world, copy.deepcopy(self.world.tables)
        _, keys = self.make()
        first = keys['users'][0]['user']
        w.add('Mobile Device', user=first)
        w.add('Notification Record', user=first)
        w.add('Field Site Member', parent=self.seed, parenttype='Field Site', user=first, team_role='Supervisor')  # as before
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'  # the clean-up works anywhere
        self.frappe.conf.clear()
        out = self.load.remove_keys()
        self.assertEqual(out, {'accounts_closed': 200, 'workers_closed': 200, 'sites_closed': 10,
                               'stand_in_phones_ended': 0, 'still_open': 0, 'real_people_told': 0})
        self.assertEqual(self.secrets, {})
        for doctype in ('Field Worker Assignment', 'Mobile Device', 'Notification Record', 'File'):
            self.assertEqual(w.count(doctype), 0, doctype)
        self.assertEqual(w.count('User', {'enabled': 1}), 3)
        self.assertEqual(w.count('User', {'api_key': ['is', 'set']}), 0)
        self.assertEqual(w.count('Employee', {'status': 'Active'}), 1)
        self.assertEqual([r['name'] for r in w.rows('Field Site', {'enabled': 1})], [self.seed])
        for doctype in ('Field Site', 'Field Site Member', 'Notification Log'):  # nobody else's record is touched
            for name, row in untouched[doctype].items():
                self.assertEqual(w.table(doctype)[name], row)
        self.assertEqual(w.count('Field Site Member'), 1)
        self.test_site()
        out, keys = self.make()
        self.assertEqual((out['made'], w.count('Field Site'), w.count('Employee')), (0, 11, 201))
        self.assertEqual(w.count('Employee', {'status': 'Active'}), 201)
        self.assertEqual(self.load.remove_keys()['still_open'], 0)

    def test_what_is_left_open_is_counted(self):
        self.test_site()
        self.make(10)
        self.patch(self.world, 'delete', lambda *a: None)
        self.assertGreater(self.load.remove_keys()['still_open'], 0)

    def test_refused_outside_a_marked_test_copy(self):
        self.refused('Only on the test site')
        self.test_site()
        self.frappe.conf['cloud_test_copy'] = False
        self.refused('Only on the test site')
        self.test_site()
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.refused('Only on the test site')
        self.test_site()
        for wrong in (dict(count=0), dict(count=201), dict(sites=0), dict(sites=21), dict(map_mb=0), dict(map_mb=300)):
            self.refused('Choose', **wrong)

    def test_refused_while_mail_could_leave(self):
        self.test_site()
        del self.frappe.conf['mute_emails']
        self.refused('Mute the test site')

    def test_refused_while_a_real_person_is_at_the_qa_site(self):
        self.test_site()
        self.world.add('Field Site Member', parent=self.seed, parenttype='Field Site', user='pm@company.example',
                       team_role='Approver', enabled=1)
        self.world.commit()
        self.refused('not made up')

    def test_refused_when_a_made_up_account_has_a_phone_number(self):
        self.test_site()
        self.world.add('User', name=f'fake-load-supervisor03@{QA}', enabled=0, mobile_no='000')
        self.world.commit()
        self.refused('phone number')

    def test_refused_and_rolled_back_when_a_real_person_would_be_told(self):
        self.test_site()
        for doctype, field in self.load.TOLD:
            real, asked = self.load._worker, []

            def telling(*args):
                asked.append(self.world.add(doctype, **{field: HEAD}))
                return real(*args)
            self.patch(self.load, '_worker', telling)
            self.refused('would go to real people')
            self.assertEqual(len(asked), 20)
            self.load._worker = real

    def test_a_notice_a_made_up_account_caused_is_counted_at_the_clean_up(self):
        self.test_site()
        self.make(10)
        self.world.add('Notification Log', for_user=HEAD, owner=f'fake-load-supervisor01@{QA}')
        self.assertEqual(self.load.remove_keys()['real_people_told'], 1)

    def test_the_made_up_map_passes_the_servers_own_checks_and_only_the_made_up_sites_have_it(self):
        self.test_site()
        _, keys = self.make(10)
        files = self.world.rows('File', {})
        self.assertEqual((len(files), len(files[0]['content']), files[0]['is_private']), (1, 1 << 20, 1))
        info = self.site_map.read_pmtiles(files[0]['content'])
        self.site_map.check_map(keys['sites'][0], info)
        for name in keys['sites']:
            row = self.world.table('Field Site')[name]
            self.assertEqual((row['site_map_file'], row['latitude'], row['site_map_version']), (files[0]['name'], .01, 1))
        self.assertEqual(self.world.table('Field Site')[self.seed]['site_map_file'], 'FILE-OF-THE-SEED')
        self.frappe.conf['custom_hr_site_map'] = {'max_mb': 1}
        self.refused('larger', map_mb=2)


if __name__ == '__main__':
    unittest.main()
