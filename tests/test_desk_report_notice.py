"""The owner's weekly report in the Desk (P398): Monday's message in the fixed place, and the tab.
Written with AI assistance.
"""
import importlib
import sys
import types
import unittest
from unittest import mock

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc

MONDAY = 'The weekly report on the administrators is ready. Open it in the Desk.'
NAME = 'erpnext_drive_integrations.portal.report_notice'


class Server(unittest.TestCase):
    def setUp(self):
        self.owner, self.rows = True, [dict(name=n, for_user=u, link=link, subject=s, read=r) for n, u, link, s, r in (
            ('new', 'o@x', '/admin-report', MONDAY, 0), ('old', 'o@x', '/admin-report', MONDAY, 0), ('read', 'o@x', '/admin-report', MONDAY, 1),
            ('other', 'o@x', '/admin-report', 'The weekly report was turned on.', 0), ('theirs', 'a@x', '/admin-report', MONDAY, 0))]
        frappe = types.ModuleType('frappe')
        frappe.whitelist = lambda **k: (lambda f: f)
        frappe.session = types.SimpleNamespace(user='o@x')
        frappe.get_all = lambda doctype, filters, pluck, order_by, limit: [r[pluck] for r in self.rows if all(r[k] == v for k, v in filters.items())]
        frappe.db = types.SimpleNamespace(set_value=lambda doctype, name, field, value, **k: next(r for r in self.rows if r['name'] == name).update({field: value}))
        access = types.ModuleType('access')
        access.is_owner = lambda: self.owner
        package = importlib.import_module('erpnext_drive_integrations.custom_hr')
        for patch in (mock.patch.dict(sys.modules, {'frappe': frappe, 'erpnext_drive_integrations.custom_hr.access': access}),
                      mock.patch.object(package, 'access', access, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        sys.modules.pop(NAME, None)
        self.notice = importlib.import_module(NAME)

    def unread(self):
        return [r['name'] for r in self.rows if not r['read']]

    def test_the_owner_hears_once_however_many_weeks_wait(self):
        self.assertEqual(self.notice.news(), {'ok': True, 'news': [{'id': 'new', 'event': 'weekly_report', 'text': MONDAY}]})
        self.notice.seen('new')
        self.assertEqual((self.unread(), self.notice.news()), (['other', 'theirs'], {'ok': True, 'news': []}))

    def test_seen_changes_only_these(self):
        for wrong in ('other', 'theirs', 'read', '', None, ['new'], {'name': 'new'}):
            self.assertEqual(self.notice.seen(wrong), {'ok': True})
        self.assertEqual(self.unread(), ['new', 'old', 'other', 'theirs'])

    def test_nobody_else_reads_or_changes_anything(self):
        self.owner = False
        self.assertEqual(self.notice.news(), {'ok': False, 'news': []})
        self.notice.seen('new')
        self.assertEqual(self.unread(), ['new', 'old', 'other', 'theirs'])


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    ADMIN = {'id': 'admin', 'name': 'Admin', 'url': '/admin-board', 'logo': 'x', 'tabs': [{'id': 'admin', 'name': 'Admin', 'url': '/admin-board'}]}
    OWNER = dict(ADMIN, tabs=ADMIN['tabs'] + [{'id': 'weekly-report', 'name': 'Weekly report', 'url': '/admin-report'}])

    def test_the_owner_reads_it_on_monday_and_opens_the_tab(self):
        self.answers('report_notice.news', {'ok': True, 'news': [{'id': 'N-1', 'event': 'weekly_report', 'text': MONDAY}]})
        self.answers('report_notice.seen', {'ok': True})
        page = self.base(client=False, apps=wc.APPS + [self.OWNER])
        self.run_on(page, 15000)
        self.assertEqual((self.notice(page), self.called('seen')), (MONDAY, []))
        page.click('a[data-app-id=admin]')
        page.click('[role=tab]:has-text("Weekly report")')
        self.run_on(page, 1000)
        self.assertEqual(page.locator('iframe:visible').get_attribute('src'), '/admin-report')
        page.click('#ph-notice-acts button')
        self.run_on(page, 301000)
        self.assertEqual((self.called('seen'), self.notice(page)), ([{'id': 'N-1'}], ''))

    def test_an_administrators_desk_never_asks(self):
        self.answers('report_notice.news', {'ok': True, 'news': [{'id': 'N-1', 'event': 'weekly_report', 'text': MONDAY}]})
        page = self.base(client=False, apps=wc.APPS + [self.ADMIN])
        self.run_on(page, 301000)
        self.assertEqual((self.called('news'), self.notice(page)), ([], ''))
        self.assertNotIn('Weekly report', page.content())


if __name__ == '__main__':
    unittest.main()
