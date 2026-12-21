"""P298: each site's map file (`custom_hr.site_map`), run for real on a small faked Frappe.

These checks fail if a map can be uploaded without the upload token or with a wrong one, if the token check works
without a kept token hash, if a file that is not PMTiles, one without the Copernicus Sentinel credit, one that does not
cover the site or one above the size limit is kept, if the file is not private or not attached to its site, if the
version does not go up or the old file stays, or if anyone but the admin and the site's people can read the map's
details or its bytes. The map file is made by the real map-maker's writer (tools/site_map/make_site_map.py), so the
tool's output and the server's reading of it cannot drift apart.
"""
import gzip
import hashlib
import importlib
import importlib.util
import json
import pathlib
import struct
import sys
import types
import unittest
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TOKEN = 'u' * 40
ADMIN, PM, OTHER = 'admin@example.com', 'pm@example.com', 'other@example.com'
NOW = datetime(2026, 12, 19, 9, 0)
BOX = (78.39, 17.43, 78.41, 17.45)  # around the site's point 17.44, 78.40


def _tool():
    spec = importlib.util.spec_from_file_location('make_site_map', ROOT / 'tools/site_map/make_site_map.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = _tool()


def a_map(bbox=BOX, credit=True):
    meta = {'attribution': 'Contains modified Copernicus Sentinel data 2026' if credit else 'Somebody',
            'scene_id': 'S2A_TEST', 'scene_date': '2026-12-01', 'cloud_cover': 3.5}
    return TOOL.write_pmtiles({(16, 46810, 29972): b'\xff\xd8jpeg\xff\xd9'}, meta, bbox, 16, 16)


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class World:
    sites, files, members, roles, deleted = {}, {}, [], {}, []
    header, body = None, b''


class File(Bag):
    def __init__(self, values):
        super().__init__(values)
        self.flags = Bag()

    def insert(self, **_):
        self.owner = World.frappe.session.user  # as Frappe: the inserting session's user
        self.name = f'FILE-{len(World.files) + 1}'
        World.files[self.name] = self
        return self

    def get_content(self):
        return self.content


def fake_frappe():
    f = types.ModuleType('frappe')
    f.whitelist = lambda **_: (lambda fn: fn)
    f.PermissionError = type('PermissionError', (Exception,), {})
    f.session = Bag(user='Guest')
    World.frappe = f
    f.set_user = lambda user: setattr(f.session, 'user', user)
    f.local = types.SimpleNamespace(response=Bag())
    f.conf = {'custom_hr_site_map': {'upload_token_sha256': hashlib.sha256(TOKEN.encode()).hexdigest()}}
    f.get_roles = lambda user=None: World.roles.get(user, [])
    f.get_request_header = lambda key, default=None: World.header if key == 'X-Site-Map-Token' else default
    f.request = types.SimpleNamespace(get_data=lambda: World.body)

    def throw(message, exc=Exception):
        raise exc(message)
    f.throw = throw

    def exists(doctype, filters=None):
        if doctype == 'Field Site':
            return filters in World.sites
        if doctype == 'File':
            return filters in World.files
        if doctype == 'Field Site Member':
            return any(all(m.get(k) == v for k, v in filters.items()) for m in World.members)
        return False

    def get_value(doctype, name, fields=None, as_dict=False, for_update=False):
        site = World.sites.get(name)
        if site is None:
            return None
        if isinstance(fields, list):
            return Bag({k: site.get(k) for k in fields})
        return name if fields == 'name' else site.get(fields)

    def set_value(doctype, name, values, update_modified=True):
        World.sites[name].update(values)

    f.db = types.SimpleNamespace(exists=exists, get_value=get_value, set_value=set_value)
    f.get_doc = lambda values, name=None: File(values) if isinstance(values, dict) else World.files[name]

    def delete_doc(doctype, name, ignore_permissions=False):
        World.deleted.append(name)
        World.files.pop(name)
    f.delete_doc = delete_doc
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    f.utils = utils
    return f, utils


class Response:
    """werkzeug's Response, as far as the download uses it."""
    def __init__(self, body, status=200, mimetype=None):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}


class SiteMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils', 'werkzeug', 'werkzeug.wrappers')}
        cls.frappe, utils = fake_frappe()
        werkzeug, wrappers = types.ModuleType('werkzeug'), types.ModuleType('werkzeug.wrappers')
        wrappers.Response = Response
        werkzeug.wrappers = wrappers
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils, 'werkzeug': werkzeug,
                            'werkzeug.wrappers': wrappers})
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_map', None)
        cls.m = importlib.import_module('erpnext_drive_integrations.custom_hr.site_map')

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module

    def setUp(self):
        World.sites.clear()
        World.sites.update({'S1': Bag(name='S1', latitude=17.44, longitude=78.40), 'S2': Bag(name='S2')})
        World.files.clear()
        World.deleted.clear()
        World.members[:] = [dict(parent='S1', user=PM, enabled=1)]
        World.roles.clear()
        World.roles[ADMIN] = ['System Manager']
        World.header, World.body = TOKEN, a_map()
        self.as_user('Guest')

    def as_user(self, user):
        self.frappe.session.user = user
        self.frappe.local.response = Bag()

    def refused(self, answer, code, status=409):
        self.assertEqual((answer.get('ok'), answer.get('code')), (False, code), answer)
        self.assertEqual(self.frappe.local.response.get('http_status_code'), status)

    def upload(self, site='S1'):
        self.frappe.local.response = Bag()
        return self.m.upload(site)

    def test_the_tool_s_file_is_kept_private_on_its_site_and_replaces_the_last(self):
        first = self.upload()
        self.assertEqual((first['ok'], first['version'], first['size_bytes']), (True, 1, len(World.body)), first)
        self.assertEqual(first['sha256'], hashlib.sha256(World.body).hexdigest())
        kept = World.files['FILE-1']
        self.assertEqual((kept.is_private, kept.attached_to_doctype, kept.attached_to_name, kept.owner),
                         (1, None, None, 'Administrator'), 'private, attached to nothing, owned by Administrator')
        self.assertEqual(self.frappe.session.user, 'Guest', 'the upload goes back to its own session')
        info = json.loads(World.sites['S1'].site_map_info)
        self.assertEqual((info['scene_date'], info['min_zoom'], info['max_zoom']), ('2026-12-01', 16, 16))
        self.assertAlmostEqual(info['bounds'][0], 78.39, places=6)
        self.assertIn('Copernicus Sentinel data 2026', info['credit'])
        second = self.upload()
        self.assertEqual(second['version'], 2)
        self.assertEqual((World.deleted, list(World.files)), (['FILE-1'], ['FILE-2']), 'the old file goes')
        self.assertEqual(World.sites['S1'].site_map_file, 'FILE-2')

    def test_only_the_upload_token_uploads(self):
        for header in (None, '', 'w' * 40, TOKEN + 'x'):
            World.header = header
            with self.subTest(header=header):
                self.refused(self.upload(), 'not_allowed', 403)
        World.header = TOKEN
        self.as_user(ADMIN)
        self.frappe.conf['custom_hr_site_map'] = {}
        try:
            self.refused(self.upload(), 'not_allowed', 403)  # no token hash kept: no upload, not even for the admin
        finally:
            self.frappe.conf['custom_hr_site_map'] = {
                'upload_token_sha256': hashlib.sha256(TOKEN.encode()).hexdigest()}
        self.assertEqual(World.files, {})

    def test_a_wrong_file_is_refused_and_nothing_is_kept(self):
        for body, code, status in ((b'not a map at all' * 10, 'map_invalid', 409),
                                   (a_map(credit=False), 'map_credit_missing', 409),
                                   (a_map(bbox=(79.0, 18.0, 79.02, 18.02)), 'map_wrong_place', 409),
                                   (b'P' * (33 * 1024 * 1024), 'map_too_large', 413)):
            World.body = body
            with self.subTest(code=code):
                self.refused(self.upload(), code, status)
        World.body = a_map()
        self.refused(self.upload('NOPE'), 'site_unknown')
        self.assertEqual((World.files, World.sites['S1'].get('site_map_version')), ({}, None))
        self.assertTrue(self.upload('S2')['ok'], 'a site without a point takes any place')

    def test_the_header_is_read_as_the_specification_says(self):
        data = bytearray(a_map())
        info = self.m.read_pmtiles(bytes(data))
        self.assertEqual(info['metadata']['scene_id'], 'S2A_TEST')
        offset, length = struct.unpack_from('<2Q', data, 24)
        self.assertEqual(json.loads(gzip.decompress(data[offset:offset + length]))['scene_id'], 'S2A_TEST')
        data[7] = 2
        with self.assertRaises(Exception) as caught:
            self.m.read_pmtiles(bytes(data))
        self.assertEqual(caught.exception.code, 'map_invalid')

    def test_only_the_admin_and_the_site_s_people_read_the_map(self):
        self.upload()
        self.as_user(OTHER)
        self.refused(self.m.site_map('S1'), 'not_allowed', 403)
        self.refused(self.m.site_map_file('S1'), 'not_allowed', 403)
        self.assertNotIn('filecontent', self.frappe.local.response)
        self.as_user('Guest')
        with self.assertRaises(self.frappe.PermissionError):
            self.m.site_map('S1')
        for user in (PM, ADMIN):
            self.as_user(user)
            answer = self.m.site_map('S1')
            self.assertEqual((answer['map']['version'], answer['map']['sha256']),
                             (1, hashlib.sha256(World.body).hexdigest()))
            self.assertIn('site_map.site_map_file?site=S1', answer['map']['url'])
            got = self.m.site_map_file('S1')
            self.assertEqual((got.body, got.status, got.mimetype), (World.body, 200, 'application/octet-stream'))
            # The audit of 21 December 2026: no-store and nosniff, as every other private download.
            self.assertEqual(got.headers, {'Content-Disposition': 'attachment; filename="site-map-1.pmtiles"',
                                           'Cache-Control': 'no-store, private', 'Pragma': 'no-cache',
                                           'X-Content-Type-Options': 'nosniff'})
        self.as_user(ADMIN)
        self.assertEqual(self.m.site_map('S2'), {'ok': True, 'site': 'S2', 'map': None}, 'no map yet: walk the edge')
        self.refused(self.m.site_map_file('S2'), 'map_missing')
        self.refused(self.m.site_map('NOPE'), 'site_unknown')

    def test_no_gateway_route_opens_the_upload(self):
        # The audit of 21 December 2026 (proposal I): the upload goes only to the ERP's own address on the private side;
        # on the public address the sign-in gateway stops it (the map-maker never follows its redirect). A route that
        # lets it through is the owner's decision: this fails until it is made on purpose.
        import yaml
        rules = []
        for path in sorted((ROOT / 'deployment').rglob('*.y*ml')):
            for doc in yaml.safe_load_all(path.read_text(encoding='utf-8')):
                http = (doc or {}).get('http') if isinstance(doc, dict) else None
                rules += [str(r.get('rule')) for r in ((http or {}).get('routers') or {}).values() if isinstance(r, dict)]
        self.assertTrue(rules)
        self.assertEqual([r for r in rules if 'site_map' in r or 'X-Site-Map-Token' in r], [])

    def test_no_public_file_and_no_guest_read(self):
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/site_map.py').read_text(encoding='utf-8')
        self.assertNotIn('is_private=0', source)
        self.assertEqual(source.count('allow_guest=True'), 1, 'only the token-checked upload')


if __name__ == '__main__':
    unittest.main()
