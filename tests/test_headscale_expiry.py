"""P194 (owner, 7 December 2026): thin-client nodes get an expiry (30 days by default, 1 to 365), and an administrator
approves a moved or expired stick with one command."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'headscale'
spec = importlib.util.spec_from_file_location('expire_thinclients', MODULE / 'expire_thinclients.py')
expire = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(expire)


class Expiry(unittest.TestCase):
    def test_setting_default_and_range(self):
        self.assertEqual(expire.DEFAULT_DAYS, 30)
        self.assertEqual(expire.days_setting('30'), 30)
        for bad in ('0', '366', 'x', None, '-1'):
            with self.assertRaises(ValueError, msg=bad):
                expire.days_setting(bad)

    def test_only_thin_clients_without_an_expiry(self):
        nodes = [{'id': 1, 'tags': ['tag:thinclient'], 'expiry': None},
                 {'id': 2, 'tags': ['tag:thinclient'], 'expiry': '2026-12-30T00:00:00Z'},
                 {'id': 3, 'tags': ['tag:admin'], 'expiry': None},
                 {'id': 4, 'valid_tags': ['tag:thinclient'], 'expiry': '0001-01-01T00:00:00Z'},
                 {'id': 5, 'forced_tags': ['tag:thinclient'], 'expiry': {'seconds': 0}}]
        self.assertEqual([n['id'] for n in expire.pending(nodes, 'tag:thinclient')], [1, 4, 5])

    def test_sets_the_expiry_by_command(self):
        listed = mock.Mock(returncode=0, stdout=json.dumps([{'id': 7, 'tags': ['tag:thinclient']}]))
        done = mock.Mock(returncode=0, stdout='')
        with mock.patch.object(expire.subprocess, 'run', side_effect=[listed, done]) as run:
            self.assertEqual(expire.main(['--days', '30', '--container', 'hs']), 0)
        args = run.call_args_list[1].args[0]
        self.assertEqual(args[:6], ['docker', 'exec', 'hs', 'headscale', 'nodes', 'expire'])
        self.assertIn('--expiry', args)
        self.assertRegex(args[args.index('--expiry') + 1], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')


class Approve(unittest.TestCase):
    def test_one_command_registers_and_tags(self):
        text = (MODULE / 'approve-thinclient.sh').read_text(encoding='utf-8')
        self.assertIn('auth register --auth-id "hskey-authreq-$code"', text)
        self.assertIn('nodes tag -i "$id" -t tag:thinclient', text)
        self.assertIn("*[!A-Za-z0-9_-]*", text, 'the code is checked before it reaches the command')

    def test_the_timer_runs_the_job(self):
        unit = (MODULE / 'systemd' / 'headscale-thinclient-expiry.service').read_text(encoding='utf-8')
        self.assertIn('expire_thinclients.py', unit)
        self.assertIn('OnUnitActiveSec=1h', (MODULE / 'systemd' / 'headscale-thinclient-expiry.timer').read_text(encoding='utf-8'))
        self.assertIn('HEADSCALE_THINCLIENT_EXPIRY_DAYS', (MODULE / 'README.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
