"""A busy document must not stop the Desk: the editor's address asks the browser for a process of its own, on test and in production.

The browser part uses small pages at the three addresses, not the editor; with the real editor:
integrations/onlyoffice/own-process-test/trial.py."""
import sys
import time
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tests')]
import prepare_ingress  # noqa: E402
import test_desk_windows_client as wc  # noqa: E402

HEADER = {'Origin-Agent-Cluster': '?1'}


def production():
    return yaml.safe_load((ROOT / 'deployment/production/office-onlyoffice.traefik.yaml').read_text(encoding='utf-8'))['http']


def headers_of(http, name):
    """What the proxy adds to every answer of a route, in the order of its rules."""
    out = {}
    for ware in reversed(http['routers'][name].get('middlewares') or []):
        out.update((http['middlewares'][ware].get('headers') or {}).get('customResponseHeaders') or {})
    return out


def office_headers():
    return headers_of(production(), 'office-onlyoffice')


class TheRoutes(unittest.TestCase):
    def every_route(self, http, service):
        """Each https route to the editor sends the header: the first page of the address decides for the whole window."""
        names = [n for n, r in http['routers'].items() if r['service'] == service and 'https' in r['entryPoints']]
        self.assertTrue(names)
        for name in names:
            with self.subTest(name):
                self.assertEqual({k: v for k, v in headers_of(http, name).items() if k in HEADER}, HEADER)
                rules = [http['middlewares'][w] for w in http['routers'][name]['middlewares']]
                first = next(n for n, r in enumerate(rules) if HEADER.items() <= ((r.get('headers') or {}).get('customResponseHeaders') or {}).items())
                self.assertTrue(all(set(r) == {'headers'} for r in rules[:first]), 'a rule that may answer by itself stands before the header')

    def test_production(self):
        self.every_route(production(), 'office-onlyoffice')

    def test_a_site_from_the_templates(self):
        hosts = {name: f'{name}.example.test' for name in ('erp', 'drive', 'office', 'mail', 'dms', 'sso', 'respond')}
        http = prepare_ingress.prepare(ROOT, {'hosts': hosts})['http']
        office = next(r['service'] for n, r in http['routers'].items() if n.endswith('office'))
        self.every_route(http, office)
        for name, route in http['routers'].items():      # nobody else: each address more is a process more
            if route['service'] != office:
                self.assertNotIn('Origin-Agent-Cluster', headers_of(http, name), name)

    def test_no_other_file_sends_the_address_elsewhere_with_a_page(self):
        """The two others for this address in production are a redirect and the certificate check."""
        for path in (ROOT / 'deployment/config/proxy').glob('*.y*ml'):
            for name, route in ((yaml.safe_load(path.read_text(encoding='utf-8')) or {}).get('http') or {}).get('routers', {}).items():
                if 'office.example.com' in route['rule']:
                    self.assertIn(route['service'], ('noop@internal', 'acme-http@internal'), name)


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(unittest.TestCase):
    def setUp(self):
        self.play = wc.sync_playwright().start()
        self.addCleanup(self.play.stop)
        self.browser = self.play.chromium.launch(executable_path=wc.CHROME, headless=True)
        self.addCleanup(self.browser.close)

    def desk(self, document, headers, then=None):
        """The three addresses in one another, the document does its worst after 0.8 seconds; seconds until a click in the Desk counts."""
        frame = '<!doctype html><button style="position:fixed;top:0;left:0;width:200px;height:40px" onclick="window.pressed=true">x</button><iframe src="https://%s/"></iframe>'
        pages = {'erp.example.com': (frame % 'drive.example.com', {}), 'drive.example.com': (frame % 'office.example.com', {}),
                 'office.example.com': ('<!doctype html><script>setTimeout(()=>{%s},800)</script>' % document, headers)}

        def answer(route):
            if not route.request.url.endswith('/never'):
                body, more = pages[route.request.url.split('/')[2]]
                route.fulfill(status=200, body=body, headers={'content-type': 'text/html', **more})
        page = self.browser.new_page()
        page.route('**/*', answer)
        page.goto('https://erp.example.com/')
        if then is None:
            return self.press(page)
        first = self.press(page)        # the release comes while this window and its document are open; then the page is loaded again
        pages['office.example.com'] = (pages['office.example.com'][0], then)
        page.wait_for_timeout(4500)
        page.reload()
        return first, self.press(page)

    def press(self, page):
        page.wait_for_timeout(1300)
        start = time.monotonic()
        page.mouse.click(50, 20)
        page.wait_for_function('window.pressed', polling=20)
        return time.monotonic() - start

    def test_the_desk_answers_beside_a_document_that_works_or_waits(self):
        """Not a cure for alert() or confirm() in a document: the browser stops the whole window for those, whatever the process."""
        for name, document in (('works', 'const end=performance.now()+4000;while(performance.now()<end);'),
                               ('waits for an answer that never comes', "const x=new XMLHttpRequest();x.open('GET','/never',false);x.send();")):
            with self.subTest(name):
                self.assertLess(self.desk(document, office_headers()), 1.5, 'the Desk stood still with the document')

    def test_loading_the_desk_again_is_enough_after_the_release(self):
        before, after = self.desk('const end=performance.now()+4000;while(performance.now()<end);', {}, office_headers())
        self.assertGreater(before, 1.5, 'without the header the document holds up the Desk')
        self.assertLess(after, 1.5, 'the window kept its first choice')

    def test_coming_back_quickly_asks_the_server_once(self):
        """session.js: the browser's focus came back many times a second while people changed tabs, each time one question."""
        asked = []
        script = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')

        def answer(route):
            url = route.request.url
            if 'session_status' in url:
                asked.append(url)
                return route.fulfill(status=200, content_type='application/json', body='{"message": {"authenticated": true}}')
            if url.endswith('/session.js'):
                return route.fulfill(status=200, content_type='text/javascript', body=script)
            if url.endswith('/app'):
                return route.fulfill(status=200, content_type='text/html', body='<!doctype html><body><script src="/session.js"></script>')
            return route.fulfill(status=200, content_type='text/html', body='<!doctype html>')
        page = self.browser.new_page()
        page.route('**/*', answer)
        page.clock.install()
        page.goto('https://erp.example.com/app')
        page.wait_for_timeout(300)

        def back(times):
            before = len(asked)
            for _ in range(times):
                page.evaluate("dispatchEvent(new Event('focus'));document.dispatchEvent(new Event('visibilitychange'))")
                page.wait_for_timeout(20)
            return len(asked) - before
        page.clock.run_for(5100)      # the page's own question every 5 seconds
        page.wait_for_timeout(100)
        self.assertGreaterEqual(len(asked), 1)
        self.assertEqual(back(10), 0, 'it was asked a moment ago')
        page.clock.run_for(3100)
        self.assertEqual(back(10), 1, 'after 3 seconds coming back asks again, once')
        before = len(asked)
        page.clock.run_for(5100)
        page.wait_for_timeout(100)
        self.assertGreater(len(asked), before, 'the clock goes on')


if __name__ == '__main__':
    unittest.main()
