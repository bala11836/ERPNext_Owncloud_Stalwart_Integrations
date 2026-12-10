"""P215 (S8; GZ and NP-5 on #225, 10 December 2026): zones per site as admin settings, the walk invitations list and
the people search. `custom_hr.site_zones` runs for real on a small faked Frappe; the geometry and the fence rules
need no Frappe at all.

These checks fail if a point inside any approved zone (polygon or circle, the site's walked boundary among them) is
not inside, if a proposed, rejected or retired zone lets a check-in in, if a check-in outside every zone is not kept
for review by default or not refused where the site says `refuse`, if review mode lets an inaccurate location in, if
anyone but the admin changes a site's zone settings or sees the invitations or the people search, if a zone is
decided by someone the site's setting does not name, if a decided zone can be decided again, if a notice carries a
name or a number, or if the people search reads past ERPNext's permissions (frappe.get_list, not get_all).
"""
import json
import pathlib
import sys
import types
import unittest
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations/custom_hr'

from erpnext_drive_integrations.custom_hr import domain, site_boundary  # noqa: E402
from erpnext_drive_integrations.custom_hr.domain import RuleError  # noqa: E402

# Two zones about 5 km apart near 17.4°N: a square plant of about 220 m, and a camp as a circle of 150 m.
PLANT = [(17.4000, 78.4000), (17.4000, 78.4020), (17.4020, 78.4020), (17.4020, 78.4000)]
CAMP = {'center': (17.4450, 78.4000), 'radius_m': 150.0}
ZONES = [{'points': PLANT}, CAMP]
NOW = datetime(2026, 12, 10, 9, 0)
ADMIN, PM, ENG, OTHER = 'admin@example.com', 'pm@example.com', 'eng@example.com', 'other@example.com'


class Geometry(unittest.TestCase):
    def test_inside_any_zone_polygon_or_circle(self):
        self.assertTrue(site_boundary.inside_any(ZONES, 17.4010, 78.4010))
        self.assertTrue(site_boundary.inside_any(ZONES, 17.4455, 78.4005), 'inside the camp circle')
        self.assertFalse(site_boundary.inside_any(ZONES, 17.4200, 78.4000), 'between the two zones')
        self.assertFalse(site_boundary.inside_any([], 17.4010, 78.4010))

    def test_the_margin_counts_at_a_circle_edge_too(self):
        edge = (17.4450 + 160 / 111_195, 78.4000)  # about 160 m north of the camp's centre
        self.assertFalse(site_boundary.inside_any([CAMP], *edge, margin_m=0))
        self.assertTrue(site_boundary.inside_any([CAMP], *edge, margin_m=25))

    def test_a_circle_is_checked_with_codes(self):
        values = site_boundary.settings()
        lat, lon, radius, area = site_boundary.circle('17.4', '78.4', '150', values)
        self.assertEqual((lat, lon, radius), (17.4, 78.4, 150.0))
        self.assertAlmostEqual(area, 70685.8, delta=1)
        for args, code in ((('x', 78.4, 100), 'circle_invalid'), ((95, 78.4, 100), 'circle_invalid'),
                           ((17.4, 78.4, 0), 'circle_invalid'), ((17.4, 78.4, 3), 'area_too_small'),
                           ((17.4, 78.4, 5000), 'area_too_large')):
            with self.subTest(args=args), self.assertRaises(RuleError) as caught:
                site_boundary.circle(*args, values)
            self.assertEqual(caught.exception.code, code)

    def test_max_zones_is_a_setting_with_a_range(self):
        self.assertEqual(site_boundary.settings()['max_zones'], 20)
        self.assertEqual(site_boundary.settings({'max_zones': 5})['max_zones'], 5)
        with self.assertRaises(RuleError):
            site_boundary.settings({'max_zones': 0})


class Fence(unittest.TestCase):
    """domain: zones replace the boundary and the radius when given; the outside rule is the site's."""

    def test_zones_take_over_from_the_radius(self):
        domain.validate_location(17.4455, 78.4005, 5, 17.4010, 78.4010, 100, 50, zones=ZONES)
        with self.assertRaises(RuleError) as caught:
            domain.validate_location(17.4200, 78.4000, 5, 17.4010, 78.4010, 50_000, 50, zones=ZONES)
        self.assertEqual(caught.exception.code, 'outside_fence', 'a wide radius no longer lets a point in')

    def test_no_zones_keeps_the_radius_rule(self):
        domain.validate_location(17.4001, 78.4001, 5, 17.4, 78.4, 100, 50, zones=None)
        with self.assertRaises(RuleError):
            domain.validate_location(17.41, 78.41, 5, 17.4, 78.4, 100, 50, zones=[])

    def test_outside_every_zone_is_kept_for_review_or_refused(self):
        args = (False, 17.4200, 78.4000, 5, 17.4010, 78.4010, 100, 50)
        lat, lon, acc, missing, outside = domain.own_location_zoned(*args, outside='review', zones=ZONES)
        self.assertEqual((lat, lon, missing, outside), (17.42, 78.4, False, True))
        with self.assertRaises(RuleError) as caught:
            domain.own_location_zoned(*args, outside='refuse', zones=ZONES)
        self.assertEqual(caught.exception.code, 'outside_fence')
        self.assertFalse(domain.own_location_zoned(False, 17.4010, 78.4010, 5, 17.4, 78.4, 100, 50,
                                                   outside='review', zones=ZONES)[4])

    def test_review_never_lets_a_bad_location_in(self):
        for latitude, accuracy, code in ((17.42, 200, 'location_inaccurate'), (95, 5, 'location_invalid')):
            with self.subTest(code=code), self.assertRaises(RuleError) as caught:
                domain.own_location_zoned(False, latitude, 78.4, accuracy, 17.4, 78.4, 100, 50, outside='review',
                                          zones=ZONES)
            self.assertEqual(caught.exception.code, code)

    def test_no_location_stays_no_location(self):
        self.assertEqual(domain.own_location_zoned(True, None, None, None, 17.4, 78.4, 100, 50, outside='review',
                                                   zones=ZONES), (None, None, None, True, False))


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Doc(Bag):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.flags = Bag()
        self.setdefault('points', [])

    def append(self, table, row):
        self[table].append(Bag(row))

    def update(self, values=None, **kw):
        dict.update(self, values or {}, **kw)

    def insert(self, **_):
        assert self.flags.field_service, 'zones change only through the service'
        self.name = f'Z{len(World.zones) + 1}'
        World.zones[self.name] = self
        return self

    def save(self, **_):
        World.saved.append(self.name)
        return self


class World:
    zones, saved, notices, closed, sites, members, roles, tokens, employees, listed = ({}, [], [], [], {}, [], {}, [],
                                                                                       [], [])


def matches(row, filters):
    for key, want in (filters or {}).items():
        have = row.get(key)
        if isinstance(want, list):
            op, value = want
            if op == 'in' and have not in value:
                return False
            if op == '>' and not (have and have > value):
                return False
            if op == 'is' and not have:
                return False
        elif have != want:
            return False
    return True


def fake_frappe():
    f = types.ModuleType('frappe')
    f.whitelist = lambda **_: (lambda fn: fn)
    f.PermissionError = type('PermissionError', (Exception,), {})
    f.session = Bag(user=ADMIN)
    f.local = types.SimpleNamespace(response={})
    f.conf = {}
    f.get_roles = lambda user=None: World.roles.get(user or f.session.user, [])
    f.log_error = lambda **_: None

    def throw(message, exc=Exception):
        raise exc(message)
    f.throw = throw

    def get_value(doctype, name, fields=None, as_dict=False, for_update=False):
        if doctype == 'Field Site':
            site = World.sites.get(name)
            if site is None:
                return None
            if isinstance(fields, list):
                return Bag({k: site.get(k) for k in fields})
            return site.get(fields) if fields != 'name' else name
        if doctype == 'User':
            return name != 'disabled@example.com'
        return None

    def exists(doctype, filters=None):
        if doctype == 'Field Site':
            return filters in World.sites
        if doctype == 'Field Site Member':
            return any(matches(m, filters) for m in World.members)
        return False

    f.db = types.SimpleNamespace(get_value=get_value, exists=exists)

    def get_all(doctype, filters=None, fields=None, pluck=None, order_by=None, limit_page_length=None, **_):
        if doctype == 'Field Site Zone':
            rows = [Bag(z) for z in World.zones.values() if matches(z, filters)]
        elif doctype == 'Field Site Boundary Point':
            zone = World.zones.get(filters['parent'])
            rows = list(zone.points) if zone else []
        elif doctype == 'Field Site Member':
            rows = [Bag(m) for m in World.members if matches(m, filters)]
        elif doctype == 'Has Role':
            rows = [Bag(parent=u) for u, roles in World.roles.items() if filters['role'] in roles]
        elif doctype == 'Field Site Boundary Token':
            rows = [Bag(t) for t in World.tokens if matches(t, filters)]
        else:
            rows = []
        if fields and doctype != 'Field Site Boundary Point':  # the fields asked for, as Frappe answers
            rows = [Bag({k: r.get(k) for k in fields}) for r in rows]
        return [r[pluck] for r in rows] if pluck else rows
    f.get_all = get_all

    def get_list(doctype, filters=None, or_filters=None, fields=None, order_by=None, limit_page_length=None):
        World.listed.append((doctype, f.session.user))
        assert doctype == 'Employee'
        text = or_filters[0][2].strip('%').lower()
        rows = [Bag(e) for e in World.employees if matches(e, filters) and
                (text in e['employee_name'].lower() or text in e['user_id'])]
        return rows[:limit_page_length]
    f.get_list = get_list

    def get_doc(doctype, name=None, for_update=False):
        if isinstance(doctype, dict):
            return Doc(doctype)
        if doctype == 'Field Site':
            return World.sites[name]
        return World.zones[name]
    f.get_doc = get_doc
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    f.utils = utils
    return f, utils


class Service(unittest.TestCase):
    keys = ('frappe', 'frappe.utils', 'erpnext_drive_integrations.notifications.service',
            'erpnext_drive_integrations.custom_hr.site_boundary_service', 'erpnext_drive_integrations.custom_hr.service',
            'erpnext_drive_integrations.custom_hr.access')

    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in cls.keys + ('erpnext_drive_integrations.custom_hr.site_zones',)}
        cls.frappe, utils = fake_frappe()
        notices = types.ModuleType('erpnext_drive_integrations.notifications.service')
        notices.notify = lambda users, kind, doctype, name, **kw: World.notices.append((list(users), kind, doctype,
                                                                                         name, kw))
        notices.resolve = lambda doctype, name, state=None: World.closed.append((name, state))
        boundary = types.ModuleType('erpnext_drive_integrations.custom_hr.site_boundary_service')
        boundary.points_for = lambda site: [(17.5, 78.5), (17.5, 78.502), (17.502, 78.502)] if site == 'OLD' else None
        service = types.ModuleType('erpnext_drive_integrations.custom_hr.service')
        service.person_name = lambda user: {PM: 'Asha Rao', ENG: 'Ravi Kumar'}.get(user)
        access = types.ModuleType('erpnext_drive_integrations.custom_hr.access')
        access.APPROVER = 'Field Attendance Approver'
        access.has_membership = lambda site, user, role, user_role: (
            user_role in World.roles.get(user, []) and
            any(matches(m, {'parent': site, 'user': user, 'team_role': role, 'enabled': 1}) for m in World.members))
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils, notices.__name__: notices,
                            boundary.__name__: boundary, service.__name__: service, access.__name__: access})
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_zones', None)
        from erpnext_drive_integrations.custom_hr import site_zones
        cls.z = site_zones

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module

    def setUp(self):
        World.zones.clear()
        for bag in (World.saved, World.notices, World.closed, World.members, World.tokens, World.employees,
                    World.listed):
            bag.clear()
        World.sites.clear()
        World.sites.update({'S1': Doc(name='S1', site_name='North works'), 'OLD': Doc(name='OLD', site_name='Old')})
        World.roles.clear()
        World.roles.update({ADMIN: ['System Manager'], PM: ['Field Attendance Approver'], ENG: ['Field Supervisor']})
        World.members.extend([dict(parent='S1', parenttype='Field Site', user=PM, team_role='Approver', enabled=1),
                              dict(parent='S1', parenttype='Field Site', user=ENG, team_role='Supervisor', enabled=1)])
        self.as_user(ADMIN)

    def as_user(self, user):
        self.frappe.session.user = user
        self.frappe.local.response = {}

    def refused(self, answer, code):
        self.assertEqual((answer.get('ok'), answer.get('code')), (False, code), answer)
        self.assertEqual(self.frappe.local.response.get('http_status_code'), 409)

    def test_defaults_for_a_site_saved_before_zones(self):
        self.assertEqual(self.z.site_settings('S1'), {'zone_approver': 'project_manager', 'outside_zones': 'review'})

    def test_only_the_admin_changes_the_settings_and_only_what_is_sent(self):
        self.as_user(PM)
        with self.assertRaises(self.frappe.PermissionError):
            self.z.zone_settings('S1', outside_zones='refuse')
        self.as_user(ADMIN)
        self.assertEqual(self.z.zone_settings('S1', outside_zones='refuse')['outside_zones'], 'refuse')
        self.assertEqual(self.z.site_settings('S1')['zone_approver'], 'project_manager')
        self.refused(self.z.zone_settings('S1', zone_approver='anyone'), 'setting_invalid')
        self.refused(self.z.zone_settings('S1', outside_zones='maybe'), 'setting_invalid')
        self.refused(self.z.zone_settings('NOPE', outside_zones='refuse'), 'site_unknown')

    def test_a_project_manager_s_circle_is_approved_at_once_by_default(self):
        self.as_user(PM)
        answer = self.z.propose_circle('S1', ' Camp ', 17.445, 78.4, 150)
        self.assertEqual((answer['status'], answer['label']), ('Approved', 'Camp'))
        self.assertEqual(World.notices, [], 'nothing waits, so nobody is told')

    def test_where_the_admin_approves_a_project_manager_s_zone_waits_and_admins_are_told(self):
        World.sites['S1'].zone_approver = 'admin'
        self.as_user(PM)
        answer = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150)
        self.assertEqual(answer['status'], 'Proposed')
        users, kind, doctype, name, extra = World.notices[0]
        self.assertEqual((users, kind, doctype, name), ([ADMIN], 'decide', 'Field Site Zone', answer['zone']))
        self.assertNotIn('text', extra, 'a decision carries no sentence, so no name and no number')
        self.assertEqual(self.z.zones_for('S1'), [], 'a proposed zone lets nobody in')
        self.refused(self.z.decide_zone(answer['zone'], 'approve'), 'not_allowed')
        self.as_user(ADMIN)
        self.assertEqual(self.z.decide_zone(answer['zone'], 'approve')['status'], 'Approved')
        self.assertEqual(World.closed[-1], (answer['zone'], 'Approved'))
        self.refused(self.z.decide_zone(answer['zone'], 'reject'), 'zone_not_open')
        self.assertEqual(self.z.zones_for('S1'), [{'center': (17.445, 78.4), 'radius_m': 150.0}])

    def test_who_may_add_and_decide(self):
        self.as_user(ENG)
        self.refused(self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150), 'not_allowed')
        self.as_user(ADMIN)
        World.sites['S1'].zone_approver = 'admin'
        self.as_user(PM)
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150)['zone']
        self.refused(self.z.decide_zone(zone, 'approve'), 'not_allowed')
        self.as_user(ADMIN)
        self.refused(self.z.decide_zone(zone, 'yes'), 'decision_invalid')
        self.refused(self.z.decide_zone(zone, 'reject', 'x' * 501), 'remarks_too_long')
        self.assertEqual(self.z.decide_zone(zone, 'reject', 'wrong place')['status'], 'Rejected')
        self.refused(self.z.retire_zone(zone), 'zone_not_open')

    def test_labels_and_the_zone_limit(self):
        self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150)
        self.refused(self.z.propose_circle('S1', 'camp', 17.446, 78.4, 150), 'zone_label_used')
        self.refused(self.z.propose_circle('S1', '  ', 17.446, 78.4, 150), 'zone_label_invalid')
        self.refused(self.z.propose_circle('S1', 'x' * 61, 17.446, 78.4, 150), 'zone_label_invalid')
        self.refused(self.z.propose_circle('S1', 'Tiny', 17.446, 78.4, 2), 'area_too_small')
        self.frappe.conf['custom_hr_boundary'] = {'max_zones': 1}
        try:
            self.refused(self.z.propose_circle('S1', 'Portal', 17.446, 78.4, 150), 'too_many_zones')
        finally:
            self.frappe.conf.pop('custom_hr_boundary')

    def test_a_retired_zone_lets_nobody_in_and_frees_its_name(self):
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150)['zone']
        self.assertEqual(self.z.retire_zone(zone, 'moved')['status'], 'Retired')
        self.assertEqual(self.z.zones_for('S1'), [])
        self.assertEqual(self.z.propose_circle('S1', 'Camp', 17.446, 78.4, 150)['status'], 'Approved')

    def test_a_walked_zone_and_the_old_boundary_both_count(self):
        self.as_user(ENG)  # an invited walker: the zone waits for the project manager
        zone = self.z.add_zone('OLD', 'Portal', ENG, 'Polygon',
                               points=[(17.6, 78.6, 5), (17.6, 78.602, 5), (17.602, 78.602, 5)], area=40000)
        self.assertEqual(zone.status, 'Proposed')
        self.assertEqual(self.z.zones_for('OLD'), [{'points': [(17.5, 78.5), (17.5, 78.502), (17.502, 78.502)]}])
        self.as_user(ADMIN)
        self.z.decide_zone(zone.name, 'approve')
        self.assertEqual(len(self.z.zones_for('OLD')), 2, 'the walked boundary is one approved zone among them')

    def test_the_zone_list_carries_names_and_role_words(self):
        self.as_user(PM)
        self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150)
        answer = self.z.zones('S1')
        row = answer['zones'][0]
        self.assertEqual((row['proposed_by_name'], row['proposed_by_role_word']), ('Asha Rao', 'Project Manager'))
        self.assertTrue(answer['may_decide'])
        self.assertEqual(answer['outside_zones'], 'review')
        self.as_user(OTHER)
        with self.assertRaises(self.frappe.PermissionError):
            self.z.zones('S1')

    def test_open_invitations_for_the_admin_only(self):
        World.tokens.extend([
            dict(name='T1', site='S1', issued_to=ENG, issued_by=ADMIN, status='Issued',
                 expires_at=NOW + timedelta(hours=3), token_hash='h1'),
            dict(name='T2', site='S1', issued_to=PM, issued_by=ADMIN, status='Issued',
                 expires_at=NOW - timedelta(hours=1)),
            dict(name='T3', site='S1', issued_to=PM, issued_by=ADMIN, status='Used',
                 expires_at=NOW + timedelta(hours=1))])
        rows = self.z.invitations()['invitations']
        self.assertEqual([r['name'] for r in rows], ['T1'])
        self.assertEqual((rows[0]['issued_to_name'], rows[0]['issued_to_role_word'], rows[0]['site_label']),
                         ('Ravi Kumar', 'Supervisor', 'North works'))
        self.assertNotIn('token_hash', rows[0])
        self.as_user(PM)
        with self.assertRaises(self.frappe.PermissionError):
            self.z.invitations()

    def test_people_search_as_the_signed_in_admin_through_erpnext_permissions(self):
        World.employees.extend([
            dict(user_id=ENG, employee_name='Ravi Kumar', status='Active'),
            dict(user_id='disabled@example.com', employee_name='Ravi Old', status='Active'),
            dict(user_id=PM, employee_name='Asha Rao', status='Left')])
        answer = self.z.people('ravi', site='S1')
        self.assertEqual(answer['people'], [{'user': ENG, 'name': 'Ravi Kumar', 'role_word': 'Supervisor'}])
        self.assertEqual(World.listed, [('Employee', ADMIN)], 'frappe.get_list: the caller’s own permissions')
        self.refused(self.z.people(' r '), 'query_too_short')
        self.as_user(PM)
        with self.assertRaises(self.frappe.PermissionError):
            self.z.people('ravi')


class Records(unittest.TestCase):
    def test_the_zone_doctype_is_custom_hr_and_controlled(self):
        meta = json.loads((HR / 'doctype/field_site_zone/field_site_zone.json').read_text(encoding='utf-8'))
        self.assertEqual(meta['module'], 'Custom HR')
        self.assertEqual([f['fieldname'] for f in meta['fields']], meta['field_order'])
        self.assertIn('ControlledDocument', (HR / 'doctype/field_site_zone/field_site_zone.py').read_text(
            encoding='utf-8'))
        self.assertFalse(any(p.get('write') or p.get('create') or p.get('delete') for p in meta['permissions']))

    def test_the_site_settings_default_to_the_project_manager_and_review(self):
        fields = {f['fieldname']: f for f in json.loads((HR / 'doctype/field_site/field_site.json').read_text(
            encoding='utf-8'))['fields']}
        self.assertEqual((fields['zone_approver']['default'], fields['outside_zones']['default']),
                         ('project_manager', 'review'))
        self.assertEqual(fields['outside_zones']['options'].split('\n'), ['review', 'refuse'])

    def test_a_check_in_outside_every_zone_is_never_approved_without_review(self):
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(
            encoding='utf-8'))
        self.assertIn('outside_zones', entry['field_order'])
        source = (HR / 'service.py').read_text(encoding='utf-8')
        rule = source[source.index('def approve_without_review'):source.index('def review_entry')]
        self.assertIn("if doc.get('outside_zones'):\n        return False", rule)
        self.assertEqual(source.count('own_fenced(data,site)'), 3, 'the definition, the check-in, the correction')

    def test_the_walk_takes_a_zone_and_the_fence_uses_the_zones(self):
        source = (HR / 'site_boundary_service.py').read_text(encoding='utf-8')
        self.assertIn('def start(site, token=None, zone=None):', source)
        self.assertIn("if doc.get('zone_label'):\n        return _close_zone(doc, kept, area)", source)
        self.assertIn("'zones': site_zones.zones_for(site) or None", source)


if __name__ == '__main__':
    unittest.main()
