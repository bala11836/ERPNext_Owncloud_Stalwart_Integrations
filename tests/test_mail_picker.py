"""DRIVE-2: Mail's Files picker bridge (integrations/drive/mail-picker.js) takes its one-time code from the address
or, when Web's sign-in dropped the address, from the window's name; a name never restarts the 10-minute limit.
Runs the script in Node with stand-ins for the browser; skipped where Node is missing."""
import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'integrations/drive/mail-picker.js'
NONCE = '0b7c2a8e-3f1d-4c6b-9a2e-5d4f8e1c7b30'
OTHER = '9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c6b'
KEY = 'office-mail-picker.pending'

HARNESS = r"""
const vm = require('vm'); const fs = require('fs');
const [script, caseJson] = process.argv.slice(1);
const c = JSON.parse(caseJson);
const store = new Map(Object.entries(c.stored || {}));
const listeners = [];
const window = { name: c.name || '', opener: c.opener === false ? null : { postMessage() {} },
  addEventListener: (type) => listeners.push(type) };
const context = { window, location: { search: c.search || '', origin: 'https://drive.example.com' },
  sessionStorage: { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)),
    removeItem: k => store.delete(k) },
  localStorage: { getItem: () => null }, URLSearchParams, Date, JSON, Number, Error, URL, fetch: async () => ({}) };
vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
console.log(JSON.stringify({ stored: Object.fromEntries(store), armed: listeners.includes('message') }));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class MailPicker(unittest.TestCase):
    def run_case(self, **case):
        out = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps(case)], capture_output=True, text=True,
                             check=True, timeout=30).stdout
        result = json.loads(out)
        pending = json.loads(result['stored'][KEY]) if KEY in result['stored'] else None
        return pending, result['armed']

    def test_the_code_in_the_address_arms_the_picker(self):
        pending, armed = self.run_case(search='?embed=true&office-mail-picker=' + NONCE)
        self.assertEqual(pending['nonce'], NONCE)
        self.assertTrue(armed)

    def test_the_window_name_arms_the_picker_when_the_address_lost_the_code(self):
        pending, armed = self.run_case(search='?embed=true', name='office-file-picker-' + NONCE)
        self.assertIsNotNone(pending, 'the code in the window name was not taken')
        self.assertEqual(pending['nonce'], NONCE)
        self.assertTrue(armed)

    def test_a_name_never_restarts_the_ten_minute_limit(self):
        old = json.dumps({'nonce': NONCE, 'at': 0})
        pending, armed = self.run_case(name='office-file-picker-' + NONCE, stored={KEY: old})
        self.assertEqual(pending['at'], 0)
        self.assertFalse(armed)

    def test_a_new_code_in_the_address_replaces_an_old_one(self):
        old = json.dumps({'nonce': OTHER, 'at': 0})
        pending, armed = self.run_case(search='?office-mail-picker=' + NONCE, stored={KEY: old})
        self.assertEqual(pending['nonce'], NONCE)
        self.assertTrue(armed)

    def test_other_window_names_and_bad_codes_are_ignored(self):
        for name in ('', 'some-window', 'office-file-picker-not-a-code', 'office-file-picker-' + NONCE + 'x'):
            pending, armed = self.run_case(name=name)
            self.assertIsNone(pending, name)
            self.assertFalse(armed, name)

    def test_without_the_mail_window_nothing_is_armed(self):
        _, armed = self.run_case(name='office-file-picker-' + NONCE, opener=False)
        self.assertFalse(armed)


if __name__ == '__main__':
    unittest.main()
