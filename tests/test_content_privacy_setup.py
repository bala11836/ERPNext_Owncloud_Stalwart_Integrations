"""What we install lets no administrator open somebody else's documents, chat or files by itself.

These fail if Paperless gets a superuser from its environment or from our set-up again; if chat gets an administrator, an admin
listener or a route to Synapse's admin interface; if Drive makes somebody its Admin by itself. The emergency account's behaviour runs
in a real Django: integrations/dms/test_native.py.
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integrations.chat import configure  # noqa: E402

read = lambda name: (ROOT / name).read_text(encoding='utf-8')
INPUTS = json.loads(read('deployment/stacks/inputs.json'))


class Documents(unittest.TestCase):
    def test_a_restart_makes_no_superuser(self):
        service = json.loads(read('deployment/stacks/dms.compose.json'))['services']['paperless']
        self.assertEqual([k for k in service['environment'] if k.startswith('PAPERLESS_ADMIN')], [])
        self.assertEqual([k for k in INPUTS if 'PAPERLESS_ADMIN' in k], [])
        self.assertIn('cloud_session.apps.CloudSessionConfig', INPUTS['CI_DMS_PAPERLESS_PAPERLESS_APPS']['default'])
        self.assertIn('emergency.install()', read('integrations/dms/cloud_session/apps.py'))

    def test_our_set_up_makes_nobody_one(self):
        for path in list((ROOT / 'integrations/dms').rglob('*.py')) + [ROOT / 'tools/enroll_worker.py']:
            if path.name in ('emergency.py', 'test_native.py'):
                continue
            self.assertIsNone(re.search(r'is_superuser\s*=\s*True\s*[;)]|create_superuser', path.read_text(encoding='utf-8')
                                        .replace('filter(is_superuser=True)', '')), path.name)

    def test_the_page_is_asked_for_before_the_portals_own_rule(self):
        code = read('integrations/dms/cloud_session/middleware.py')
        self.assertLess(code.index('emergency.respond(request)'), code.index("request.COOKIES.get('cloud_logout_epoch'"))


class Chat(unittest.TestCase):
    ENV = None

    def setUp(self):
        import test_chat_stack
        self.values = configure.settings(test_chat_stack.ENV)

    def test_nobody_administers_chat(self):
        mas, synapse = configure.mas(self.values), configure.homeserver(self.values)
        self.assertNotIn('adminapi', [r['name'] for listener in mas['http']['listeners'] for r in listener['resources']])
        for text in (json.dumps(mas), json.dumps(synapse)):
            for word in ('admin_users', 'admin_clients', 'can_request_admin', 'urn:synapse:admin', 'urn:mas:admin', 'registration_shared_secret'):
                self.assertNotIn(word, text)

    def test_no_route_leads_to_the_admin_interface(self):
        """Every rule for the chat host names its paths, and none of them takes in `/_synapse/admin`."""
        found = 0
        for name in ('deployment/production/chat.traefik.yaml', 'tools/prepare_ingress.py'):
            for path in re.findall(r'PathPrefix\(`(/[^`]*)`\)|PathRegexp\(`([^`]*)`\)', read(name)):
                found += 1
                prefix, pattern = path
                self.assertFalse(prefix and prefix != '/' and '/_synapse/admin/v1/users'.startswith(prefix), (name, prefix))
                self.assertFalse(pattern and re.match(pattern, '/_synapse/admin/v1/users'), (name, pattern))
        self.assertGreater(found, 3)


class Drive(unittest.TestCase):
    def test_nobody_becomes_admin_by_signing_in(self):
        self.assertEqual(INPUTS['CI_DRIVE_OCIS_PROXY_ROLE_ASSIGNMENT_DRIVER']['default'], 'default')
        self.assertEqual(INPUTS['CI_DRIVE_OCIS_GRAPH_ASSIGN_DEFAULT_USER_ROLE']['default'], 'true')
        self.assertEqual(INPUTS['CI_DRIVE_OCIS_PROXY_ENABLE_BASIC_AUTH']['default'], 'false')
        graph = json.loads(read('integrations/authentik/configuration.json'))['entries']
        for entry in graph:
            text = str(entry['attrs'].get('expression') or '')
            self.assertNotIn('ocisAdmin', text)


if __name__ == '__main__':
    unittest.main()
