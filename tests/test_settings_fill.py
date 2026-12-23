"""After an update no settings page has an empty box whose setting has a default (settings_fill).

The real step and the real readers of every page run here, on a small fake Frappe that reads and writes a Single as
Frappe 16 does: a missing row is 0 for a number read with get_single_value, a page without any row loads the defaults
of its record type, and a page with one row no longer does. Nothing here needs a live site.
"""
import importlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
PHONE = 'Phone App Settings'
# These two have a step of their own (custom_hr.face_settings.materialise, thinclient_sessions.setup.store_defaults).
OWN_STEP = {'Field Face Settings', 'Thin Client Profile Settings'}


class Row(dict):
    __getattr__ = dict.get


def record_types():
    """Every settings page (Single) of the app: {name: [its fields]}."""
    found = {}
    for path in (ROOT / APP).glob('**/doctype/*/*.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('issingle'):
            found[data['name']] = [Row(f) for f in data['fields']]
    return found


PAGES = record_types()


def number(value):
    return int(float(value or 0))


class Fill(unittest.TestCase):
    def setUp(self):
        self.singles, self.writes, self.logged, self.versions = {}, [], [], []
        self.missing_types = set()
        frappe = mock.MagicMock(name='frappe')
        frappe.whitelist = lambda *a, **k: (lambda fn: fn)
        frappe.conf = {}
        for error in ('ValidationError', 'PermissionError', 'AuthenticationError', 'DuplicateEntryError',
                      'DoesNotExistError'):
            setattr(frappe, error, type(error, (Exception,), {}))
        frappe.local = type('Local', (), {})()
        frappe.log_error = lambda message=None, title=None, **k: self.logged.append(title or message)
        frappe.get_meta = lambda doctype: Row(fields=PAGES[doctype])
        frappe.get_cached_doc = self.document
        frappe.get_all = self.get_all
        frappe.db.exists = lambda doctype, name=None: name in PAGES and name not in self.missing_types
        frappe.db.get_singles_dict = lambda doctype, **k: Row(self.singles.get(doctype, {}))
        frappe.db.get_single_value = self.single_value
        frappe.db.set_single_value = self.write
        self.frappe = frappe
        names = ('frappe', 'frappe.utils', 'frappe.model', 'frappe.model.document', 'frappe.rate_limiter',
                 'frappe.utils.password')
        fakes = {name: mock.MagicMock(name=name) for name in names[1:]}
        kept = {name: module for name, module in sys.modules.items() if name == APP or name.startswith(APP + '.')}
        for name in kept:
            del sys.modules[name]

        def restore():
            for name in [n for n in sys.modules if n == APP or n.startswith(APP + '.')]:
                del sys.modules[name]
            sys.modules.update(kept)
        self.addCleanup(restore)
        patch = mock.patch.dict(sys.modules, {'frappe': frappe, **fakes, APP + '.portal.sso': mock.MagicMock()})
        patch.start()
        self.addCleanup(patch.stop)
        self.fill = importlib.import_module(APP + '.settings_fill')

    # ---------- Frappe 16's reads and writes of a Single ----------

    def single_value(self, doctype, field, **k):
        [kind] = [f.fieldtype for f in PAGES[doctype] if f.fieldname == field]
        value = self.singles.get(doctype, {}).get(field)
        return number(value) if kind in ('Int', 'Check') else value

    def document(self, doctype, *a):
        stored = self.singles.get(doctype)
        doc = Row(stored or {f.fieldname: f.default for f in PAGES[doctype]})
        for f in PAGES[doctype]:
            if f.fieldtype == 'Check' or (f.fieldtype == 'Int' and doc.get(f.fieldname) is not None):
                doc[f.fieldname] = number(doc.get(f.fieldname))
        return doc

    def write(self, doctype, values, value=None):
        values = values if isinstance(values, dict) else {values: value}
        for value in values.values():
            self.assertIsInstance(value, (str, int), 'what a Single can hold')
            self.assertNotIsInstance(value, bool)
        self.writes.append((doctype, dict(values)))
        self.singles.setdefault(doctype, {}).update({k: str(v) for k, v in values.items()})

    def get_all(self, doctype, **k):
        if doctype == PHONE + ' Version':
            return [Row(version=n, settings=text) for n, text in self.versions[-1:]]
        return []

    def in_force(self):
        return {doctype: reader() for doctype, reader in self.fill.PAGES.items()}

    def empty(self, doctype):
        return [f.fieldname for f in PAGES[doctype] if f.default not in (None, '')
                and self.singles.get(doctype, {}).get(f.fieldname) in (None, '')]

    # ---------- the rules ----------

    def test_every_settings_page_with_a_default_is_filled_here_or_by_its_own_step(self):
        """A later page, or a later setting its page's reader does not know, fails here and not on a site."""
        for doctype, fields in PAGES.items():
            if doctype in OWN_STEP:
                continue
            # An empty tick box whose default is "off" already is off, and saves.
            wanted = {f.fieldname for f in fields if f.default not in (None, '')
                      and (f.fieldtype, f.default) != ('Check', '0')}
            if wanted:
                self.assertIn(doctype, self.fill.PAGES)
                self.assertEqual(wanted - set(self.fill.PAGES[doctype]()), set(), doctype)

    def test_no_box_is_empty_after_an_update_and_nothing_that_applies_changes(self):
        for name in self.fill.PAGES:
            self.singles[name] = {'modified': '2026-12-01 09:00:00'}  # a page made before any of today's settings
        before = self.in_force()
        self.fill.fill()
        self.assertEqual(self.logged, [])
        for name in self.fill.PAGES:
            self.assertEqual(self.empty(name), [], name)
        self.assertEqual(self.in_force(), before)
        writes = len(self.writes)
        self.fill.fill()  # the next update: nothing to do, the page's "modified" stays
        self.assertEqual(len(self.writes), writes)

    def test_the_box_that_stopped_the_phone_app_page(self):
        self.singles[PHONE] = {'remind_hours': '4', 'hr_link_stamp_since': '2026-12-18 09:00:00', 'lock_misses': ''}
        self.fill.fill()
        stored = self.singles[PHONE]
        self.assertEqual((stored['drawn_max_area_m2'], stored['lock_misses']), ('200000', '5'))
        self.assertEqual((stored['remind_hours'], stored['hr_link_stamp_since']), ('4', '2026-12-18 09:00:00'))
        self.assertEqual(stored['tasks_count'], 'overdue\ntoday\nto_confirm', 'a list one a line, as the page saves it')
        for key in ('latest_app_version', 'mail_company_domains', 'hr_link_trusted_users'):
            self.assertNotIn(key, stored, 'no default: stays empty')
        # Each value is one the page itself accepts, also from someone who is not the owner.
        a = importlib.import_module(APP + '.custom_hr.app_settings')
        a.validate(stored, {'hr_link_stamp_since': stored['hr_link_stamp_since']}, owner=False)

    def test_a_persons_value_stays_even_one_out_of_range(self):
        self.singles[PHONE] = {'drawn_max_area_m2': '0', 'date_format': 'dd/MM/yyyy', 'payslips': 'no'}
        self.singles['Notification Service Settings'] = {'mail_alerts': '0', 'reminder_hours': '6'}
        self.fill.fill()
        for key, value in {'drawn_max_area_m2': '0', 'date_format': 'dd/MM/yyyy', 'payslips': 'no'}.items():
            self.assertEqual(self.singles[PHONE][key], value)
        notices = self.singles['Notification Service Settings']
        self.assertEqual((notices['mail_alerts'], notices['reminder_hours'], notices['keep_days']), ('0', '6', '90'))
        self.assertEqual(notices['day_start'], '07:00:00')

    def test_a_zero_that_applies_is_not_switched_on_by_a_default(self):
        """An empty number is 0 where the page reads it with get_single_value. Where 0 is allowed it is in force: the
        default here would switch the automatic accept of a new phone on."""
        self.singles['Phone Sign-up Settings'] = {'rekey_match_percent': '70'}
        self.fill.fill()
        stored = self.singles['Phone Sign-up Settings']
        self.assertEqual(stored['rekey_auto'], '0')
        self.assertEqual(stored['rekey_auto_match_percent'], '70', 'never below the re-key line, or the page refuses')

    def test_a_page_never_made_is_left_to_frappe(self):
        """Such a page loads every default by itself. One written row would end that, and untick its tick boxes."""
        self.fill.fill()
        self.assertEqual((self.writes, self.logged), ([], []))
        self.missing_types = set(PAGES)  # before the record types exist
        self.fill.fill()
        self.assertEqual((self.writes, self.logged), ([], []))

    def test_a_failure_is_logged_and_neither_stops_the_migrate_nor_the_other_pages(self):
        self.singles = {PHONE: {'remind_hours': '4'}, 'Mail Check Settings': {'bell_repeat_hours': '3'}}
        read = self.frappe.db.get_singles_dict

        def broken(doctype, **k):
            if doctype == PHONE:
                raise RuntimeError('lost connection')
            return read(doctype, **k)
        self.frappe.db.get_singles_dict = broken
        self.fill.fill()
        self.assertEqual(self.logged, [f'{PHONE}: empty boxes not filled with their defaults'])
        self.assertEqual(self.singles[PHONE], {'remind_hours': '4'}, 'a page that cannot be read is not written')
        self.assertEqual(self.singles['Mail Check Settings'], {'bell_repeat_hours': '3', 'stuck_after_minutes': '60'})

    def test_it_runs_at_every_migrate_and_at_install(self):
        code = (ROOT / APP / 'hooks.py').read_text(encoding='utf-8')
        for hook in ('after_install', 'after_migrate'):
            self.assertIn(f'{hook}.append("{APP}.settings_fill.fill")', code)

    # ---------- the settings versions and the held security values ----------

    def test_versions_and_held_values_are_as_before(self):
        a = importlib.import_module(APP + '.custom_hr.app_settings')
        self.singles[PHONE] = {'remind_hours': '4', 'lock_misses': '9', 'offline_lock_hours': ''}
        # The owner's numbers in the newest version: 5 misses (a script wrote 9), 6 hours (a script emptied the box).
        app = a.resolve({'remind_hours': 4, 'lock_misses': 5, 'offline_lock_hours': 6})
        self.versions = [(1, a.snapshot_text(app, a.current()["face"]))]

        def seen():
            a.forget_newest()
            report = {}
            values = a.values(report=report)
            return values, report, a.snapshot_text(a.current()['app'], a.current()['face'])
        before = seen()
        self.assertEqual(before[1]['held'], ['lock_misses', 'offline_lock_hours'])
        self.assertEqual(before[2], self.versions[0][1], 'a version written now would be the same: none is')
        self.fill.fill()
        self.assertEqual(seen(), before)
        self.assertEqual(self.singles[PHONE]['lock_misses'], '9', 'what was written around the page is not touched')
        self.assertEqual(self.singles[PHONE]['offline_lock_hours'], '12', 'its default, still held at 6 and reported')
        # A site without any version yet, and a setting the newest version does not know: no alarm either.
        for versions in ([], [(1, json.dumps({'app': {'remind_hours': 4}, 'face': {}}))]):
            self.versions, self.singles[PHONE] = versions, {'remind_hours': '4'}
            before = seen()
            self.fill.fill()
            self.assertEqual(seen(), before)
            self.assertEqual((before[1]['held'], before[1]['bad']), ([], []))


if __name__ == '__main__':
    unittest.main()
