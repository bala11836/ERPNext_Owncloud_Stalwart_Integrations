"""What the rule on personal data writes into the record of what administrators do: the calls of `personal_window.py` and
`administrators.py` against the real `admin_record/service.py`, its sealed lines and the owner's page (owner, 27 December 2026).

These fail if a read of an approved record, a refusal or a try with the built-in account is not written, is written twice, holds
what was in the record, or if a window does not mark its lines from its first moment to its last.
"""
import datetime
import importlib
import types
import unittest
from unittest import mock

from test_admin_record import Site as RecordSite
from owner_site import A, OWNER, Row, administrators, fake, gates, ownership, presence
from erpnext_drive_integrations.admin_record import hooks, rules, service
from erpnext_drive_integrations.custom_hr import computer_changes, personal_hooks
from erpnext_drive_integrations.custom_hr import personal_window as window

WHY = 'Payslip shows the wrong bank'
READ = '/api/method/erpnext_drive_integrations.custom_hr.personal_api.read'


class Both(RecordSite):
    def setUp(self):
        super().setUp()
        numbers = {'personal_case_minutes': 60, 'personal_window_days': 7, 'personal_window_most_days': 14}
        before = presence.setting

        def attribute(path):
            module, _, name = path.rpartition('.')
            return getattr(importlib.import_module(module), name)
        fields = [Row(fieldname='employee_name', label='Name', fieldtype='Data', options=None),
                  Row(fieldname='employee', label='Employee', fieldtype='Link', options='Employee')]
        for patch in (
                mock.patch.object(presence, 'setting', side_effect=lambda key: numbers[key] if key in numbers else before(key)),
                mock.patch.object(computer_changes, 'require_admin_computer', lambda **_: (fake.session.user, {})),
                mock.patch.object(fake, 'get_meta', lambda doctype: types.SimpleNamespace(
                    issingle=False, fields=fields, has_field=lambda name: name == 'employee_name'), create=True),
                mock.patch.object(fake, 'get_hooks', lambda name: getattr(personal_hooks, name, []), create=True),
                mock.patch.object(fake, 'get_attr', attribute, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.world.committed['Salary Slip'] = {'SLIP-1': {'employee': 'EMP-1', 'employee_name': 'Some One'}}
        self.world.committed['Personal Data Case'] = {}
        fake.conf[window.ANSWERED] = 1
        self.addCleanup(fake.conf.pop, window.ANSWERED, None)
        self.world.committed['Employee']['EMP-1'] = {'employee_name': 'Some One', 'status': 'Active'}

    def later(self, **time):
        super().later(**time)
        fake.cache = gates.Cache()   # the record passes over the same try again for a minute only

    def told(self):
        return [(a['user'], a['kind'], a['what'], a.get('name'), a.get('code'), a.get('case'), a.get('window')) for a in self.lines() if a['kind'] != 'case']

    def page(self):
        found = list(service.acts(rules.monday(gates.NOW[0].date()), gates.NOW[0].date() + datetime.timedelta(days=1)))
        return rules.page([a for a in found if a['user'] == A], rules.monday(gates.NOW[0].date()), None, 'Ravi')

    def test_an_approved_record_is_one_line_with_its_case_and_no_reproach(self):
        head = self.make_head('hema@x')
        self.signin_people()
        case = self.done(A, window.ask, 'Salary Slip', 'SLIP-1', WHY)['case']
        self.assertEqual(self.request(A, path=READ, form={'case': case}, call=lambda: window.read(case)), 'case_closed')
        self.assertEqual(self.told(), [(A, 'refused', 'other', None, 'case_closed', case, None)], 'before the HR Head said yes')
        self.assertNotIn(' read ', str(self.page()))
        self.done(head, window.decide, case, True)
        self.assertIsNone(self.request(A, path=READ, form={'case': case}, call=lambda: window.read(case)))
        self.assertEqual(self.told()[1:], [(A, 'open', 'salary', 'SLIP-1', None, case, None)], 'one line, not a second from the request')
        line = next(a for a in self.lines() if a['kind'] == 'open')
        self.assertEqual((line['whose'], line['by']), ('Some One', ownership.full_name(head)), "for the owner's Monday line")
        self.assertNotIn('Please ask', self.page())
        opened = [each for each in self.page()['Normal'] if ' read ' in each]
        self.assertEqual(len(opened), 1, 'the owner reads it in the Monday report')
        self.assertRegex(opened[0], rf"^Ravi read Some One's salary slip on \w+day at \d\d:\d\d\. {ownership.full_name(head)} approved it\.$")
        self.later(minutes=5)
        self.request(A, path=READ, form={'case': case}, call=lambda: window.read(case))
        self.assertEqual([each for each in self.page()['Normal'] if ' read ' in each], opened, 'one line for each case')
        self.later(minutes=61)
        self.assertEqual(self.request(A, path=READ, form={'case': case}, call=lambda: window.read(case)), 'case_closed')
        self.assertEqual(self.told()[-1][:5], (A, 'refused', 'other', None, 'case_closed'))
        self.assertEqual(service.verify(), [])

    def test_every_step_of_a_question_is_sealed_with_its_reason(self):
        head = self.make_head('hema@x')
        self.signin_people()
        first = self.done(A, window.ask, 'Salary Slip', 'SLIP-1', WHY)['case']
        self.done(head, window.decide, first, False)
        second = self.done(A, window.ask, 'Salary Slip', 'SLIP-1', WHY)['case']
        self.done(head, window.decide, second, True)
        self.done(A, window.finish, second)
        service.flush()
        self.assertEqual(self.request(A, path=READ.replace('.read', '.ask'), form={}, call=lambda: window.ask('Salary Slip', 'SLIP-9', WHY)), 'record_not_found')
        self.assertEqual(self.told()[-1][:5], (A, 'refused', 'salary', 'SLIP-9', 'record_not_found'), 'a number that does not exist, sealed too')
        steps = [a for a in self.lines() if a['kind'] == 'case']
        self.assertEqual([(a['case'], a['code'], a['by']) for a in steps],
                         [(first, 'asked', ownership.full_name(A)), (first, 'refused', ownership.full_name(head)), (second, 'asked', ownership.full_name(A)),
                          (second, 'opened', ownership.full_name(head)), (second, 'ended', ownership.full_name(A))])
        self.assertEqual({(a['user'], a['what'], a['type'], a['name'], a['reason']) for a in steps}, {(A, 'salary', 'Salary Slip', 'SLIP-1', WHY)})
        self.assertEqual(service.verify(), [])
        self.assertEqual(self.page().get('Normal', []) and [each for each in self.page()['Normal'] if 'SLIP' in each], [], 'no sentence of the weekly report')
        night = [dict(steps[1], at=datetime.datetime(2026, 1, day, 23, 0)) for day in (5, 6, 7)]
        self.assertEqual(rules._nights(night), 0, "the HR Head's evening is no night work of the administrator")

    def test_a_window_marks_every_line_until_it_is_over(self):
        path, form = '/api/method/frappe.desk.form.load.getdoc', {'doctype': 'Salary Slip', 'name': 'SLIP-1'}
        case = self.done(OWNER, window.open_window, A, 'pay', None, 'We move the old data in')['case']
        self.request(A, 'GET', path, form)
        self.request(A, form={'doctype': 'Item', 'name': 'I1'})
        self.assertEqual([a[1:] for a in self.told() if a[0] == A][-2:],
                         [('open', 'salary', 'SLIP-1', '200', None, case), ('change', 'other', 'I1', '200', None, case)])
        self.assertIn('Set-up and data moving', str(self.page().get('Normal')))
        acts = [dict(a, at=gates.NOW[0]) for a in self.lines() if a.get('window')]
        (begin, end), = service._windows(acts, rules.monday(gates.NOW[0].date())).values()
        self.assertEqual(begin, gates.NOW[0].date(), "the window's own days")
        self.assertGreater(end, begin)
        self.assertNotIn('Please ask', self.page())
        self.later(days=8)
        self.request(A, 'GET', path, form, call=window.before_work)
        self.assertEqual(self.told()[-1][6], None, 'over, though no job has run yet')
        self.assertNotIn(window.ROLES['pay'], self.world.committed['User'][A]['roles'])

    def test_the_built_in_account_is_one_line_with_the_way_it_came(self):
        jobs = []
        with mock.patch.object(fake, 'enqueue', lambda method, **values: jobs.append(method), create=True):
            self.request('Administrator', 'GET', '/app/user', call=lambda: ownership.refuse('server_only')
                         if administrators.built_in_closed() and administrators.refuse_built_in('an open session') else None)
            self.request('Guest', path='/api/method/login', call=lambda: administrators.refuse_built_in('a sign-in'))
        self.assertEqual([(a['user'], a['kind'], a['call'], a['code']) for a in self.lines()],
                         [('Administrator', 'refused', 'an open session', 'server_only'), ('Administrator', 'refused', 'a sign-in', 'server_only')])

    def test_the_app_loads_the_hooks_of_both(self):
        from erpnext_drive_integrations import hooks as root
        for name, fragment in (('after_job', hooks), ('after_request', hooks), ('before_job', personal_hooks),
                               ('admin_record_window', personal_hooks), ('after_migrate', hooks), ('after_migrate', personal_hooks)):
            self.assertLessEqual(set(getattr(fragment, name)), set(getattr(root, name)), name)


if __name__ == '__main__':
    unittest.main()
