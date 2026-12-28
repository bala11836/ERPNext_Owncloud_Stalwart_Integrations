"""The name of an account (P409; owner, 28 December 2026): HR's name for an employee, the mail address for everybody else.

These checks fail if somebody types a name into an account; if an account without a staff record shows anything but its mail address; if a
correction by HR does not reach the account; or if an ordinary save of an account is refused.
"""
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Refused(Exception):
    pass


class User(dict):
    __getattr__ = dict.get

    def get_doc_before_save(self):
        return self.get('_before')


class Names(unittest.TestCase):
    def setUp(self):
        self.staff = [{'user_id': 'asha@x', 'employee_name': 'Asha  Devi Rao', 'status': 'Active'}, {'user_id': 'asha@x', 'employee_name': 'Old', 'status': 'Left'},
                      {'user_id': 'gone@x', 'employee_name': 'Ravi', 'status': 'Left'}]
        self.users = {user: 'typed' for user in ('asha@x', 'gone@x', 'out@x', 'Administrator')}
        self.wrote = {}
        frappe = types.ModuleType('frappe')
        frappe.PermissionError, frappe.local = Refused, types.SimpleNamespace(response={})

        def throw(text, error):
            raise error(text)

        def get_all(kind, filters=None, fields=None, pluck=None):
            if kind == 'Employee':
                return [row for row in self.staff if row['user_id'] == filters['user_id']]
            return [user for user in self.users if user not in filters['name'][1]]

        def write(kind, user, values, **_):
            self.wrote[user] = values
            self.users[user] = values['full_name']
        frappe.throw, frappe.get_all, frappe.clear_cache = throw, get_all, lambda **_: None
        frappe.db = types.SimpleNamespace(exists=lambda kind, user: user in self.users, get_value=lambda kind, user, field: self.users[user], set_value=write)
        patch = mock.patch.dict(sys.modules, {'frappe': frappe})
        patch.start()
        self.addCleanup(patch.stop)
        sys.modules.pop('erpnext_drive_integrations.custom_hr.account_names', None)
        self.names = importlib.import_module('erpnext_drive_integrations.custom_hr.account_names')
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.account_names', None)
        self.frappe = frappe

    def save(self, user, first, last=None, before='same'):
        doc = User(name=user, first_name=first, last_name=last, full_name=' '.join(filter(None, (first, last))))
        doc['_before'] = None if before is None else User(first_name=first, last_name=last) if before == 'same' else User(first_name=before)
        self.names.guard(doc)
        return doc.full_name

    def test_nobody_types_a_name(self):
        for user, was in (('asha@x', 'Asha Devi Rao'), ('out@x', 'out@x'), ('gone@x', 'Ravi')):
            for typed in ('.', 'Ravi Kumar', 'Asha'):
                with self.assertRaises(Refused):
                    self.save(user, typed, before=was)
                self.assertEqual(self.frappe.local.response['code'], 'name_fixed')

    def test_what_a_save_leaves(self):
        for before in ('same', None):       # an ordinary save of an account from before the rule, and a new account
            self.assertEqual(self.save('out@x', 'Ravi', 'Kumar', before), 'out@x')
            self.assertEqual(self.save('asha@x', 'Ravi', 'Kumar', before), 'Asha Devi Rao')
        self.assertEqual(self.save('asha@x', 'Asha', 'Devi Rao', before='asha@x'), 'Asha Devi Rao', 'the name in the staff record may be written')
        self.assertEqual(self.save('Administrator', 'Anything', before='x'), 'Anything')

    def test_the_account_follows_hr(self):
        self.staff[0]['employee_name'] = 'Asha Naidu'
        self.names.follow({'user_id': 'asha@x'})
        self.assertEqual(self.wrote['asha@x'], {'first_name': 'Asha', 'middle_name': None, 'last_name': 'Naidu', 'full_name': 'Asha Naidu'})
        self.names.follow({'user_id': None})
        self.names.follow({'user_id': 'nobody@x'})
        self.assertEqual(list(self.wrote), ['asha@x'])

    def test_accounts_from_before_the_rule(self):
        self.assertEqual(self.names.settle(), 3)
        self.assertEqual(self.users, {'asha@x': 'Asha Devi Rao', 'gone@x': 'Ravi', 'out@x': 'out@x', 'Administrator': 'typed'})
        self.assertEqual(self.names.settle(), 0)


if __name__ == '__main__':
    unittest.main()
