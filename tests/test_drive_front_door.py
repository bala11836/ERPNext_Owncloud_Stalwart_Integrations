"""Drive's own address refuses an app token, made or used, on every route that reaches Drive (P198). Traefik's rules are read here
as Traefik reads them: the route with the highest priority answers; HeaderRegexp looks at every header of that name.
Made with AI assistance. Nothing here needs a server.
"""
import base64
import importlib.util
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import drive_direct  # noqa: E402
import prepare_ingress  # noqa: E402
import render_host_checks  # noqa: E402

CLOSED = ['127.0.0.1/32']
PATHS = ('/', '/auth-app/tokens', '/graph/v1.0/me/drives', '/dav/spaces/x/a.pdf', '/remote.php/webdav/a.pdf', '/dav/public-files/t/a.pdf',
         '/files/spaces/personal', '/f/x', '/app/list', '/archiver', '/ocs/v2.php/cloud/user', '/data/x')


def basic(text, word='Basic'):
    return f'{word} ' + base64.b64encode(text.encode()).decode()


def matches(rule, host, method, path, headers):
    """Whether a Traefik rule takes this request. An unknown matcher fails the test."""
    values = lambda name: [v for k, v in headers if k.lower() == name.lower()]  # noqa: E731
    know = {
        'Host': lambda h: h == host, 'Method': lambda m: m == method, 'Path': lambda p: p == path,
        'PathPrefix': path.startswith, 'PathRegexp': lambda r: bool(re.search(r, path)),
        'Header': lambda n, v: v in values(n), 'HeaderRegexp': lambda n, r: any(re.search(r, v) for v in values(n)),
        'Query': lambda *a: False, 'QueryRegexp': lambda *a: False}
    out, left = [], re.sub(r'"([^"`]*)"', r'`\1`', rule)      # both kinds of quotes stand in the files
    while left:
        found = re.match(r'\s*(?:(&&)|(\|\|)|(!)|([()])|([A-Za-z]+)\(((?:`[^`]*`(?:,\s*)?)+)\))\s*', left)
        assert found, left[:80]
        both, either, no, bracket, name, args = found.groups()
        out.append('and' if both else 'or' if either else 'not' if no else bracket or str(bool(know[name](*re.findall('`([^`]*)`', args)))))
        left = left[found.end():]
    return eval(' '.join(out), {'__builtins__': {}})  # noqa: S307 - only and, or, not, brackets, True, False


class TheRoutes(unittest.TestCase):
    def sites(self):
        """(name, routers, middlewares, services, Drive's host) of production's files together and of a site from the templates."""
        routers, wares, services = {}, {}, {}
        for path in [*sorted((ROOT / 'deployment/config/proxy').glob('*.y*ml')), *sorted((ROOT / 'deployment/production').glob('*.y*ml'))]:
            http = (yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('http') or {}
            routers.update({f'{path.name}:{k}': v for k, v in (http.get('routers') or {}).items()})
            wares.update(http.get('middlewares') or {})
            services.update(http.get('services') or {})
        yield 'production', routers, wares, services, 'drive.example.com'
        hosts = {name: f'{name}.example.test' for name in ('erp', 'drive', 'office', 'mail', 'dms', 'sso', 'respond')}
        for more in ({}, {'relay_target': 'x', 'proxy_protocol_trusted_ips': ['192.0.2.9']}):
            http = prepare_ingress.prepare(ROOT, {'hosts': hosts, **more})['http']
            yield 'templates', http['routers'], http['middlewares'], http['services'], hosts['drive']

    def answer(self, site, path, headers=(), method='GET'):
        """'closed', 'drive', or where else the request goes."""
        _, routers, wares, services, host = site
        taking = [r for r in routers.values() if 'https' in r['entryPoints'] and matches(r['rule'], host, method, path, headers)]
        self.assertTrue(taking, path)
        first = max(taking, key=lambda r: r.get('priority', len(r['rule'])))
        for name in first.get('middlewares') or []:
            ware = wares.get(name) or next((w for k, w in wares.items() if k.endswith(name.partition('@')[0])), {})
            if (ware.get('ipAllowList') or {}).get('sourceRange') == CLOSED:
                return 'closed'
        service = services.get(first['service']) or {}
        return 'drive' if 'ocis' in json.dumps(service) else first['service']

    def test_every_route_to_drive_refuses_an_app_token(self):
        seen = 0
        for site in self.sites():
            for path in PATHS:
                for method in ('GET', 'POST', 'PROPFIND'):
                    for value in (basic('pm@x:token'), basic('pm@x:token', 'basic'), basic('publi:x'), basic('publicx:x'), basic('public'), 'BASIC', 'Basic ', 'Basic  x'):
                        for headers in ([('Authorization', value)], [('Authorization', value), ('Authorization', basic('public:x'))],
                                        [('authorization', basic('public:x')), ('Authorization', value)], [('Authorization', value), ('Sec-Fetch-Dest', 'document')]):
                            self.assertEqual(self.answer(site, path, headers, method), 'closed', (site[0], path, method, value))
                            seen += 1
        self.assertGreater(seen, 1000)

    def test_nobody_makes_one_there(self):
        for site in self.sites():
            for path in ('/auth-app/tokens', '/auth-app', '/Auth-App/tokens', '//auth-app/tokens'):
                for method in ('GET', 'POST', 'DELETE'):
                    self.assertEqual(self.answer(site, path, [('Authorization', 'Bearer x')], method), 'closed', path)

    def test_everything_else_goes_on(self):
        for site in self.sites():
            for path in PATHS:
                if 'auth-app' in path:
                    continue
                for headers in ([], [('Authorization', 'Bearer Basic')], [('Authorization', basic('public:a password'))], [('Authorization', basic('public:', 'basic'))]):
                    self.assertEqual(self.answer(site, path, headers), 'drive', (path, headers))
            self.assertNotEqual(self.answer(site, '/f/x', [('Sec-Fetch-Dest', 'document')]), 'closed', 'a page visit still opens the Desk')

    def test_no_route_beside_these_reaches_drive(self):
        """Every route whose service is Drive stands on Drive's own host, or on the port that only sends people to https."""
        for name, routers, _, services, host in self.sites():
            for key, route in routers.items():
                if 'ocis' in json.dumps(services.get(route['service']) or {}):
                    self.assertIn(f'Host(`{host}`)', route['rule'], key)
                    self.assertTrue('https' in route['entryPoints'] or 'drive-repository-https' in route['middlewares'], (name, key))

    def test_production_has_the_same_rule(self):
        rule = yaml.safe_load((ROOT / 'deployment/production/drive.traefik.yaml').read_text(encoding='utf-8'))['http']['routers']['drive-app-tokens']['rule']
        self.assertEqual(rule, 'Host(`drive.example.com`) && ' + prepare_ingress.DRIVE_CLOSED)


class OurOwnPrograms(unittest.TestCase):
    """What signs in to Drive with an app token never goes through that address."""

    def test_the_document_worker(self):
        with tempfile.TemporaryDirectory() as state, mock.patch.dict(os.environ, STATE_DIR=state), \
                mock.patch.dict(sys.modules, {'fcntl': types.ModuleType('fcntl')}):
            spec = importlib.util.spec_from_file_location('document_worker', ROOT / 'integrations/document-worker/document-worker.py')
            worker = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(worker)
            asked = []

            def opened(request, timeout):
                asked.append(request.full_url)
                return mock.MagicMock(__enter__=lambda s: types.SimpleNamespace(read=lambda n: b'{}'))
            example = json.loads((ROOT / 'integrations/document-worker/config.example.json').read_text(encoding='utf-8'))
            with mock.patch.object(worker.urllib.request, 'urlopen', opened):
                for config in (example, {**example, 'files_api_url': None}):
                    with mock.patch.object(worker, 'files_credential', side_effect=KeyError('stop')), self.assertRaises(KeyError):
                        worker.cycle(config)
                    for url in ('https://drive.example.com/dav/spaces/x', 'http://dms-paperless:8000/api/', 'https://drive.example.com.evil/x'):
                        worker.raw('GET', url, 'Basic x')
            worker.DB.close()
        self.assertEqual(asked, ['http://drive-ocis:9200/dav/spaces/x', 'http://dms-paperless:8000/api/', 'https://drive.example.com.evil/x',
                                 'https://drive.example.com/dav/spaces/x', 'http://dms-paperless:8000/api/', 'https://drive.example.com.evil/x'])

    def test_the_tools_on_the_server(self):
        profile = {'files_url': 'https://d.example/', 'files_host_url': 'http://127.0.0.1:9200/'}
        self.assertEqual(drive_direct.direct('https://d.example/graph', profile), 'http://127.0.0.1:9200/graph')
        self.assertEqual(drive_direct.direct('https://d.example.evil/graph', profile), 'https://d.example.evil/graph')
        self.assertEqual(drive_direct.direct('https://d.example/graph', {'files_url': 'https://d.example'}), 'https://d.example/graph')
        for name in ('enroll_worker', 'retarget_worker', 'verify_test_collaboration', 'verify_test_processing'):
            self.assertIn('direct(', (ROOT / f'tools/{name}.py').read_text(encoding='utf-8'), name)

    def test_the_editor_check(self):
        made = render_host_checks.editor_config({'drive': 'drive.example.com'}, {}, True)
        self.assertEqual(made['url'], 'http://localhost:9200')
        with self.assertRaises(ValueError):
            render_host_checks.editor_config({}, {'editor': {'url': 'https://drive.example.com'}}, True)


if __name__ == '__main__':
    unittest.main()
