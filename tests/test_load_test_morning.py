"""The made-up morning of 200 phones (tools/load_test_morning.py): where it may go, that it stops by itself, that it
finds a save done twice, and that every call it makes exists on this server and in the phone app as it is today. It runs
only against the tool's own practice server on this computer."""
import ast
import base64
import contextlib
import functools
import io
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import load_test_morning as tool  # noqa: E402

QUICK = ['--ramp', '0', '--pause', '0', '--quiet', '0', '--map-every', '1']


def practise(*extra, phones=8, fault='', delay=0.002):
    out = io.StringIO()
    with mock.patch.object(tool, 'Practice', functools.partial(tool.Practice, fault, delay)), \
            contextlib.redirect_stdout(out):
        result = tool.main(['--practise', '--phones', str(phones), *QUICK, *extra])
    return result, out.getvalue()


class Where(unittest.TestCase):
    def test_only_this_computer_or_a_named_test_site(self):
        for base in ('http://127.0.0.1:8000', 'http://localhost:8000', 'http://[::1]:8000'):
            self.assertIsNone(tool.allowed(base), base)
        self.assertIsNone(tool.allowed('https://test.erp.example', 'test.erp.example'))
        for base, i_may in (('https://test.erp.example', None), ('https://test.erp.example', 'erp.example'),
                            ('http://test.erp.example', 'test.erp.example'), ('https://erp.example', 'erp.example'),
                            ('https://contest.example', 'contest.example'), ('http://10.0.0.5', '10.0.0.5'),
                            ('http://127.0.0.1@test.erp.example', 'test.erp.example'), ('test.erp.example', None),
                            ('http://127.0.0.1.erp.example', None), ('https://test.erp.example/other', 'test.erp.example')):
            self.assertIsNotNone(tool.allowed(base, i_may), base)

    def test_the_command_refuses_before_anything_is_sent(self):
        with mock.patch.object(tool.Run, 'call', side_effect=AssertionError('sent')), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tool.main(['--base', 'https://erp.example', '--i-may-load', 'erp.example', '--keys', 'none.json'])

    def keys(self, user):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'keys.json'
        path.write_text(json.dumps({'users': [{'user': user, 'api_key': 'someone-else', 'api_secret': 'SECRET-WORD'}]}))
        return str(path)

    def test_a_server_that_does_not_know_the_made_up_account_gets_one_call_only(self):
        server, out, calls = tool.Practice(), io.StringIO(), []
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        call = tool.Run.call
        with mock.patch.object(tool.Run, 'call', lambda *a, **k: calls.append(1) or call(*a, **k)), \
                contextlib.redirect_stdout(out):
            result = tool.main(['--base', server.base, '--keys', self.keys('fake-load-supervisor01' + tool.DOMAIN),
                                '--phones', '1', *QUICK])
        self.assertEqual((result, len(calls)), (2, 1))
        self.assertIn('refused', out.getvalue())
        self.assertNotIn('SECRET-WORD', out.getvalue())

    def test_real_people_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tool.main(['--base', 'http://127.0.0.1:1', '--keys', self.keys('person@company.example'), '--phones', '1'])

    def test_a_redirect_is_never_followed(self):
        self.assertIsNone(tool.NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://elsewhere.example'))


class Morning(unittest.TestCase):
    def test_a_good_morning(self):
        result, out = practise('--parallel', '3')
        self.assertEqual(result, 0, out)
        self.assertIn('DOUBLES MADE BY RETRIES: 0 (proved on 32 request IDs; 0 were', out)
        self.assertIn('site map files fetched: 8', out)
        self.assertIn('32 saves kept', out)
        self.assertLessEqual(int(out.split('at most ')[-1].split()[0]), 3)

    def test_a_save_done_twice_is_found(self):
        result, out = practise(fault='double')
        self.assertEqual(result, 3)
        self.assertIn('DOUBLES MADE BY RETRIES: 32 ', out)

    def test_what_the_rules_refuse_is_no_error_and_no_proof(self):
        result, out = practise(fault='rules')
        self.assertEqual(result, 0, out)
        self.assertIn('errors by kind: none', out)
        self.assertIn('RETRIES: 0 (proved on 8 request IDs; 24 were refused', out)

    def test_it_stops_at_errors(self):
        result, out = practise(phones=60, fault='errors')
        self.assertEqual(result, 2)
        self.assertIn('STOPPED EARLY', out)
        self.assertIn('MadeUpError', out)
        self.assertLess(out.count('\n'), 40)

    def test_it_stops_at_slow_answers(self):
        result, out = practise('--stop-slow', '1', phones=30, fault='slow')
        self.assertEqual(result, 2)
        self.assertIn('took longer than 1 s', out)

    def test_the_accounts_domain_is_the_servers(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/face_phone.py').read_text(encoding='utf-8')
        self.assertIn(f"QA_DOMAIN = '{tool.DOMAIN[1:]}'", text)

    def test_the_built_in_picture_is_a_whole_png_of_a_selfies_size(self):
        raw = base64.b64decode(tool.picture().split(',')[1])
        self.assertEqual(raw[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack('>II', raw[16:24]), (640, 600))
        size = struct.unpack('>I', raw[33:37])[0]
        self.assertEqual(len(zlib.decompress(raw[41:41 + size])), 641 * 600)
        self.assertGreater(len(raw), 300_000)


class Today(unittest.TestCase):
    """Every call exists on this server, takes these arguments with this HTTP method, and is one the app makes."""

    def test_calls(self):
        seen, call = {}, tool.Run.call

        def note(run, account, kind, method, data=None, get=False, request_id=None):
            seen[method] = ('GET' if get else 'POST', set(data or {}))
            return call(run, account, kind, method, data, get, request_id)
        with mock.patch.object(tool.Run, 'call', note):
            practise(phones=1)
        named = {value for name, value in vars(tool).items() if isinstance(value, str) and value.startswith(tool.APP)}
        self.assertEqual(set(seen), named - {tool.APP})
        app = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'mobile-native').rglob('src/main/**/*.kt'))
        for method, (verb, sent) in seen.items():
            module, name = method.rsplit('.', 1)
            tree = ast.parse((ROOT / (module.replace('.', '/') + '.py')).read_text(encoding='utf-8'))
            function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
            rule = next(ast.unparse(d) for d in function.decorator_list if 'whitelist' in ast.unparse(d))
            self.assertIn(f"'{verb}'", rule, method)
            args = [a.arg for a in function.args.args]
            needed = args[:len(args) - len(function.args.defaults)]
            self.assertTrue(set(needed) <= sent <= set(args), (method, sent, args))
            if method != tool.MAP_FILE:  # the app takes this address from the site map's own answer
                self.assertTrue(f'"{method}"' in app or f'"{name}"' in app, method)


if __name__ == '__main__':
    unittest.main()
