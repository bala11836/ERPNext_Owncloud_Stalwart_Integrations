"""Cockpit cards (owner, 1 December 2026: ERPNext's own Number Cards, read as the person): each role gets its cards,
a card the person may not read is left out, cards the phone cannot read are listed with a reason, and the figure is
always asked from ERPNext's own call. Frappe is faked; the module's own code is imported for real."""
import json
import sys
import types
import unittest

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='pm@example.com')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.ValidationError = type('ValidationError', (Exception,), {})
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.DuplicateEntryError = type('DuplicateEntryError', (Exception,), {})
fake.throw = lambda message, exc=None: (_ for _ in ()).throw((exc or fake.ValidationError)(message))
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: None
utils.add_days = lambda value, days: value
fake.utils = utils
model = types.ModuleType('frappe.model')
document = types.ModuleType('frappe.model.document')
document.Document = object
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.model': model, 'frappe.model.document': document})

from erpnext_drive_integrations.phone_app import api, cockpit, cockpit_rules as rules  # noqa: E402


def card(name, **extra):
    spec = next((s for s in rules.DEFAULT_CARDS if s['label'] == name), None)
    out = {'name': name, 'label': name, 'type': 'Document Type', 'function': (spec or {}).get('function', 'Count'),
           'document_type': spec['document_type'] if spec else 'ToDo',
           'filters_json': json.dumps(spec['filters'] if spec else []), 'dynamic_filters_json': '[]',
           'aggregate_function_based_on': (spec or {}).get('aggregate_function_based_on'),
           'currency': 'INR' if (spec or {}).get('money') else None}
    out.update(extra)
    return out


class Site:
    def __init__(self, roles, readable, cards=None, own=0, table=()):
        self.roles, self.readable, self.own, self.table = roles, readable, own, list(table)
        self.cards = cards or {s['label']: card(s['label']) for s in rules.DEFAULT_CARDS}
        self.made = []

    def install(self):
        fake.get_roles = lambda user=None: list(self.roles)
        fake.has_permission = lambda doctype, ptype='read', user=None: doctype in self.readable
        fake.get_all = lambda doctype, filters=None, fields=None, order_by=None, pluck=None: [
            types.SimpleNamespace(role=r, number_card=c, sequence=s, idx=i) for i, (r, c, s) in enumerate(self.table)]
        fake.db = types.SimpleNamespace(
            exists=self.exists, get_single_value=lambda doctype, field: self.own,
            get_value=lambda doctype, name, fields, as_dict=False: self.cards.get(name),
            get_default=lambda key: 'INR')
        fake.get_doc = lambda values: types.SimpleNamespace(insert=lambda ignore_permissions=False: self.made.append(values))
        fake.session.user = 'pm@example.com'

    def exists(self, doctype, name=None):
        if doctype == 'DocType':
            return name != 'Leave Application'  # a site without HRMS, for the migrate test
        return name in self.cards


class RulesTests(unittest.TestCase):
    def test_every_default_role_card_is_a_default_card(self):
        labels = {s['label'] for s in rules.DEFAULT_CARDS}
        for role, cards in rules.DEFAULT_ROLE_CARDS:
            self.assertTrue(set(cards) <= labels, role)

    def test_defaults_use_only_static_filters_and_known_functions(self):
        for spec in rules.DEFAULT_CARDS:
            self.assertIn(spec['function'], ('Count', 'Sum'))
            if spec['function'] != 'Count':
                self.assertTrue(spec.get('aggregate_function_based_on'))
            for row in spec['filters']:
                self.assertEqual(row[0], spec['document_type'])

    def test_money_only_on_the_paid_card(self):
        self.assertEqual([s['label'] for s in rules.DEFAULT_CARDS if s.get('money')], [rules.PAID_THIS_MONTH])

    def test_cards_for_several_roles_are_listed_once_in_order(self):
        rows = rules.default_rows()
        shown = rules.cards_for([rules.SUPERVISOR, rules.PROJECT_MANAGER], rows)
        self.assertEqual(shown, [rules.WAITING_APPROVAL, rules.WAITING_ENGINEER, rules.FACES_WAITING])
        self.assertEqual(len(shown), len(set(shown)))
        self.assertEqual(rules.cards_for(['Employee'], rows), [])

    def test_at_most_twelve(self):
        rows = [('R', f'card {n}', n) for n in range(30)]
        self.assertEqual(len(rules.cards_for(['R'], rows)), rules.MAX_CARDS)

    def test_the_table_is_checked(self):
        with self.assertRaises(ValueError):
            rules.check_rows([('Guest', 'X', 1)])
        with self.assertRaises(ValueError):
            rules.check_rows([('R', 'X', 1), ('R', 'X', 2)])
        with self.assertRaises(ValueError):
            rules.check_rows([('R', 'X', 1)], existing_roles={'S'}, existing_cards={'X'})
        with self.assertRaises(ValueError):
            rules.check_rows([('R', 'Y', 1)], existing_roles={'R'}, existing_cards={'X'})
        self.assertEqual(rules.check_rows([('R', 'X', 1)], {'R'}, {'X'}), [('R', 'X', 1)])

    def test_report_and_dynamic_cards_are_not_for_the_phone(self):
        self.assertEqual(rules.describe(card('a', type='Report'))[1], 'report_card')
        self.assertEqual(rules.describe(card('a', dynamic_filters_json='[["ToDo","owner","=","frappe.session.user"]]'))[1],
                         'dynamic_filters')
        self.assertEqual(rules.describe(card('a', filters_json='not json'))[1], 'filters_invalid')

    def test_the_figure_is_asked_from_erpnext_s_own_call(self):
        described, reason = rules.describe(card(rules.PAID_THIS_MONTH))
        self.assertIsNone(reason)
        self.assertEqual(described['call'], 'frappe.desk.doctype.number_card.number_card.get_result')
        self.assertEqual(described['args']['doc']['function'], 'Sum')
        self.assertEqual(described['args']['doc']['aggregate_function_based_on'], 'base_paid_amount')
        self.assertTrue(described['money'])
        custom, _ = rules.describe(card('c', type='Custom', method='erpnext.some.method'))
        self.assertEqual(custom['call'], 'erpnext.some.method')
        self.assertEqual(rules.describe(card('c', type='Custom', method=''))[1], 'no_method')


class CallTests(unittest.TestCase):
    def test_a_project_manager_sees_their_default_cards(self):
        Site([rules.PROJECT_MANAGER], {'Field Attendance Entry', 'Field Face Capture'}).install()
        answer = api.cockpit_cards()
        self.assertEqual([c['name'] for c in answer['cards']], [rules.WAITING_APPROVAL, rules.FACES_WAITING])
        self.assertEqual(answer['skipped'], [])

    def test_a_card_the_person_may_not_read_is_left_out(self):
        Site([rules.ADMIN], {'System Alert', 'App Crash Report', 'Field Attendance Exception'}).install()
        names = [c['name'] for c in api.cockpit_cards()['cards']]
        self.assertNotIn(rules.PAID_THIS_MONTH, names)  # no read on Payment Entry
        self.assertIn(rules.ALERTS_OPEN, names)

    def test_the_admin_s_own_table(self):
        site = Site([rules.SUPERVISOR], {'ToDo', 'Field Attendance Entry'}, own=1,
                    table=[(rules.SUPERVISOR, 'Mine', 2), (rules.SUPERVISOR, rules.WAITING_APPROVAL, 1),
                           (rules.SUPERVISOR, 'Gone', 3), ('Accounts Manager', rules.PAID_THIS_MONTH, 1)])
        site.cards['Mine'] = card('Mine')
        site.cards['Dynamic'] = card('Dynamic')
        site.install()
        answer = api.cockpit_cards()
        self.assertEqual([c['name'] for c in answer['cards']], [rules.WAITING_APPROVAL, 'Mine'])
        self.assertEqual(answer['skipped'], [{'name': 'Gone', 'reason': 'no_card'}])

    def test_signed_in_only(self):
        Site([], set()).install()
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.cockpit_cards()

    def test_migrate_makes_missing_default_cards_and_changes_none(self):
        site = Site([], set(), cards={rules.WAITING_APPROVAL: card(rules.WAITING_APPROVAL)})
        site.install()
        made = cockpit.ensure_default_cards()
        self.assertNotIn(rules.WAITING_APPROVAL, made)  # it exists: left as the admin keeps it
        self.assertNotIn(rules.LEAVE_OPEN, made)  # no Leave Application on this site
        self.assertIn(rules.PAID_THIS_MONTH, made)
        paid = next(v for v in site.made if v['label'] == rules.PAID_THIS_MONTH)
        self.assertEqual(paid['currency'], 'INR')
        self.assertEqual(paid['dynamic_filters_json'], '[]')
        alerts = next(v for v in site.made if v['label'] == rules.ALERTS_OPEN)
        self.assertIsNone(alerts['currency'])


class RecordTests(unittest.TestCase):
    def test_settings_record(self):
        import pathlib
        base = pathlib.Path(rules.__file__).parent / 'doctype'
        settings = json.loads((base / 'cockpit_settings' / 'cockpit_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(settings['issingle'], 1)
        self.assertEqual(settings['track_changes'], 1)
        self.assertEqual([p['role'] for p in settings['permissions']], ['System Manager'])
        fields = {f['fieldname']: f for f in settings['fields']}
        self.assertEqual(fields['use_own_cards']['default'], '0')
        self.assertEqual(fields['cards']['options'], rules.ROW_DOCTYPE)


if __name__ == '__main__':
    unittest.main()
