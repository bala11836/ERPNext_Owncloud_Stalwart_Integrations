"""The Windows client (P198): what must hold for every file of the module, whatever part it belongs to.
Written with AI assistance (Claude)."""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = 'integrations/desktop-client'
# WebView2 is closed source and was set aside (decision log, 24 December 2026): no reference to its package or loader.
WEBVIEW2 = re.compile(r'Microsoft\.Web\.WebView2|WebView2Loader|CoreWebView2')
# A pre-authentication key of the control server, or a private key.
SECRET = re.compile(r'hskey-auth-[A-Za-z0-9_-]{12,}|tskey-[a-z]+-[A-Za-z0-9]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----')


def problems(text):
    return [name for name, pattern in (('WebView2', WEBVIEW2), ('a key', SECRET)) if pattern.search(text)]


def module_texts():
    out = subprocess.run(['git', 'ls-files', MODULE], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    for name in out.splitlines():
        try:
            yield name, (ROOT / name).read_text(encoding='utf-8')
        except (UnicodeDecodeError, FileNotFoundError):
            continue   # a picture, or a file deleted but not committed yet


class DesktopClient(unittest.TestCase):
    def test_no_webview2_and_no_key_in_the_module(self):
        self.assertEqual([(name, found) for name, text in module_texts() if (found := problems(text))], [])

    def test_the_check_finds_what_it_looks_for(self):
        self.assertEqual(problems('<PackageReference Include="Microsoft.Web.WebView2" />'), ['WebView2'])
        self.assertEqual(problems('hskey-auth-' + 'a' * 20), ['a key'])
        self.assertEqual(problems('WebView2 was set aside'), [])

    def test_no_package_of_a_real_channel_trusts_the_example_s_keys(self):
        tool = ROOT / MODULE / 'app/tools/package.py'
        spec = importlib.util.spec_from_file_location('wc_package', tool)
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        example = json.loads((ROOT / MODULE / 'app/config.example.json').read_text(encoding='utf-8'))
        phones = example['trusted_phones']
        own = {**phones, 'owner': 'one', 'admin': 'two'}
        for name, more, refused in (
                ('as it is', {}, True), ('stable by name', {'update_channel': 'stable'}, True), ('another real one', {'update_channel': 'early'}, True),
                ('only the owner replaced', {'trusted_phones': {**phones, 'owner': 'one'}}, True), ('only the administrator replaced', {'trusted_phones': {**phones, 'admin': 'two'}}, True),
                ('a test site with a real list', {'update_channel': 'test'}, True), ('own keys', {'trusted_phones': own}, False), ('no list', {'trusted_phones': None}, False),
                ('a test site', {'update_channel': 'test', 'trusted_phones': {**phones, 'channel': 'test'}}, False), ('a trial', {'update_channel': 'trial', 'trusted_phones': {**phones, 'channel': 'trial'}}, False)):
            with self.subTest(name):
                self.assertEqual('example_keys' in package.own_keys({**example, **more}), refused)
        with tempfile.TemporaryDirectory() as work:      # before anything is downloaded or written
            said = subprocess.run([sys.executable, str(tool), '--work', work + '/w', '--config', str(ROOT / MODULE / 'app/config.example.json')], capture_output=True, text=True, timeout=60)
            self.assertNotEqual(said.returncode, 0)
            self.assertIn('example_keys', said.stderr)
            self.assertFalse(Path(work, 'w').exists())


if __name__ == '__main__':
    unittest.main()
