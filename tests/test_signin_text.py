"""P206 (owner, 10 December 2026): the sign-in screen shows one line, "Log in to continue", with no app's name; the
browser tab carries the deployment's own name. The parts of integrations/authentik/signin-text/signin_text.py that
need no authentik are tested here; plan, apply, check and rollback were run on the test site (README)."""
import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'integrations/authentik/signin-text/signin_text.py'
spec = importlib.util.spec_from_file_location('signin_text', SCRIPT)
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

PROFILE = {'brand_domain': 'authentik-default', 'brand_name': 'Acme',
           'flows': {'acme-login': 'authentication', 'acme-setup': 'enrollment', 'acme-replace': 'recovery'}}


class Profile(unittest.TestCase):
    def test_the_texts_are_generic(self):
        self.assertEqual(st.TEXTS, {'authentication': 'Log in to continue', 'enrollment': 'Set up your passkey',
                                    'recovery': 'Replace your passkeys'})
        for text in st.TEXTS.values():
            self.assertNotRegex(text.lower(), r'unformat|erp|cloud|workspace|authentik')

    def test_what_the_profile_asks_for(self):
        w = st.wanted(PROFILE)
        self.assertEqual(w['brand'], {'domain': 'authentik-default', 'title': 'Acme', 'hide': True})
        self.assertEqual(w['flows'], {'acme-login': 'Log in to continue', 'acme-replace': 'Replace your passkeys',
                                      'acme-setup': 'Set up your passkey'})
        w = st.wanted(PROFILE | {'texts': {'authentication': 'Sign in'}, 'hide_application_line': False})
        self.assertEqual(w['flows']['acme-login'], 'Sign in')
        self.assertFalse(w['brand']['hide'])

    def test_a_bad_profile_is_refused_with_every_problem(self):
        for bad in ({'brand_name': 'quote"'}, {'brand_name': 'x' * 33}, {'brand_name': ''}, {'brand_domain': ''},
                    {'flows': {}}, {'flows': {'Bad Slug': 'authentication'}}, {'flows': {'a': 'login'}},
                    {'texts': {'login': 'x'}}, {'texts': {'authentication': '<b>'}},
                    {'texts': {'authentication': ''}}, {'hide_application_line': 'yes'}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                st.checked(PROFILE | bad)

    def test_one_rule_for_the_name_as_the_thin_clients_boot_name(self):
        # read as text: the thin-client module is not imported from the sign-in module's tests
        thin = (ROOT / 'integrations/thinclient/thinclient.py').read_text(encoding='utf-8')
        self.assertIn("BRAND_NAME = re.compile(r'" + st.BRAND_NAME.pattern + "')", thin)


class StyleSheet(unittest.TestCase):
    def test_the_block_is_added_once_and_the_rest_is_kept(self):
        css = '/* ours */\n.a { color: red; }'
        once = st.css_with_block(css, True)
        self.assertTrue(once.startswith('/* ours */\n.a { color: red; }\n'))
        self.assertEqual(once.count(st.CSS_BEGIN), 1)
        self.assertIn(st.CSS_RULE, once)
        self.assertEqual(st.css_with_block(once, True), once, 'a second apply changes nothing')
        self.assertEqual(st.css_with_block(once, False), css + '\n', 'taken out again, only our block goes')
        self.assertEqual(st.css_with_block('', True), st.CSS_BEGIN + '\n' + st.CSS_RULE + '\n' + st.CSS_END + '\n')
        self.assertEqual(st.css_with_block(None, False), '')

    def test_the_rule_hides_only_the_application_line_of_the_identification_screen(self):
        self.assertTrue(st.CSS_RULE.startswith(':host(ak-stage-identification) form.pf-c-form > p:first-child'))
        self.assertIn('display: none', st.CSS_RULE)

    def test_the_fresh_install_graph_carries_the_same_title_and_block(self):
        graph = json.loads((ROOT / 'integrations/authentik/configuration.json').read_text(encoding='utf-8'))
        brand = next(e for e in graph['entries'] if e['model'] == 'authentik_brands.brand')
        css = brand['attrs']['branding_custom_css']
        self.assertEqual(st.css_with_block(css, True), css, 'the graph already has the block, exactly once')
        login = next(e for e in graph['entries'] if e['model'] == 'authentik_flows.flow'
                     and e['identifiers'].get('slug') == 'cloud-passkey-login')
        self.assertEqual(login['attrs']['title'], st.TEXTS['authentication'])
        recovery = (ROOT / 'integrations/authentik/invite-recovery/install_native.py').read_text(encoding='utf-8')
        self.assertIn('"title": "' + st.TEXTS['recovery'] + '"', recovery)

    def test_the_register_and_the_guide_name_it(self):
        register = (ROOT / 'docs/upstream-customizations.md').read_text(encoding='utf-8')
        self.assertIn('### AUTHENTIK-19 One line on the sign-in screen', register)
        self.assertIn('AUTHENTIK-19', SCRIPT.read_text(encoding='utf-8'))
        guide = (ROOT / 'docs/guides/sign-in.md').read_text(encoding='utf-8')
        self.assertIn('signin_text.py', guide)
        self.assertTrue(re.search(r'Log in to continue', guide))


if __name__ == '__main__':
    unittest.main()
