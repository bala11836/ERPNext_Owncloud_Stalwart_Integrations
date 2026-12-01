"""custom-hr: teams by department, the HR Exec and the HR Head, team requests, the approval screen, no manual face
removal (P159; owner, 1 December 2026).

- Roles: the HR Head is HR Manager (every project); an HR Exec is HR User named "HR Exec" on a project's member list
  (that project only). A project manager is never the project's HR Exec; an HR Exec may also be a supervisor.
- Teams are per ERPNext department. A supervisor or engineer marks their own team and, flagged for the project
  manager, another team's worker of their departments; never another department. Such a mark is a normal face mark,
  not a hand mark, and is never approved without the project manager.
- Team setups and changes are requests by the HR Exec (the HR Head, the admin), decided by whom the approval screen
  names; never by the person who asked. Nothing moves directly.
- Attendance approval and face registration confirmations are the project manager's alone, fixed in the code.
- No face is removed by hand; it goes when the employee's status becomes Left.

The rules run on plain values (approval_rules.py); the services run for real (teams, service, access, face_service,
face_sync) with Frappe and the records faked (the harness of test_custom_hr_face_rules.py). Each test fails without
the code it names. The live part runs on the test site.
"""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_custom_hr_face_rules import Base, Doc, NOW, Row  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


def source(module, name):
    text = (HR / f'{module}.py').read_text(encoding='utf-8')
    node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


def doctype(name):
    return json.loads((HR / 'doctype' / name / f'{name}.json').read_text(encoding='utf-8'))


class More(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import access, approval_rules, teams
        cls.m.access, cls.m.rules, cls.m.teams = access, approval_rules, teams


# ---------- the approval screen ----------

class ApprovalScreen(More):
    def test_the_items_their_defaults_and_what_is_fixed(self):
        r = self.m.rules
        self.assertEqual(r.settings({}), {'team_setup': 'Either', 'team_change': 'Either', 'away_check_in': 'HR Head',
                                          'supervisor_review': 'Either'})
        self.assertEqual({k for k, _, who in r.FIXED}, {'attendance', 'face_registration'})
        self.assertTrue(all(who == 'Project manager' for _, _, who in r.FIXED), 'the project manager alone')
        self.assertNotIn('attendance', r.DEFAULTS, 'attendance is not on the screen')

    def test_every_item_always_has_an_approver(self):
        r = self.m.rules
        self.assertEqual(r.settings({'team_change_approver': ''})['team_change'], 'Either', 'empty: the default')
        for bad in ('Nobody', 'None', 'No approval', 'Admin'):
            with self.assertRaises(self.m.domain.RuleError) as caught:
                r.settings({'team_setup_approver': bad})
            self.assertEqual(caught.exception.code, 'approver_unknown')
        self.assertFalse(r.may_decide('Nobody', True, True), 'an unknown value lets nobody decide')

    def test_who_decides_for_each_setting(self):
        r = self.m.rules
        self.assertEqual([r.may_decide('Project manager', pm, hr) for pm, hr in ((1, 0), (0, 1), (0, 0))],
                         [True, False, False])
        self.assertEqual([r.may_decide('HR Head', pm, hr) for pm, hr in ((1, 0), (0, 1))], [False, True])
        self.assertEqual([r.may_decide('Either', pm, hr) for pm, hr in ((1, 0), (0, 1), (0, 0))], [True, True, False])

    def test_the_settings_doctype_is_the_admins_logged_and_checked_on_save(self):
        data = doctype('field_approval_settings')
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual((data['issingle'], data['track_changes']), (1, 1), 'every change is logged')
        for key, _, default in self.m.rules.ITEMS:
            field = fields[f'{key}_approver']
            self.assertEqual((field['fieldtype'], field['options'], field['default'], field['reqd']),
                             ('Select', 'Project manager\nHR Head\nEither', default, 1), key)
        self.assertEqual([p['role'] for p in data['permissions'] if p.get('write')], ['System Manager'])
        controller = (HR / 'doctype/field_approval_settings/field_approval_settings.py').read_text(encoding='utf-8')
        self.assertIn('approval_rules.settings(stored)', controller)

    def test_a_stored_value_written_around_the_form_gives_way_to_the_default(self):
        t, f = self.m.teams, self.frappe
        f.db.get_singles_dict = lambda doctype, cast=False: {'away_check_in_approver': 'Anyone'}
        self.assertEqual(t.settings()['away_check_in'], 'HR Head')
        f.db.get_singles_dict = lambda doctype, cast=False: {'away_check_in_approver': 'Project manager'}
        self.assertEqual(t.settings()['away_check_in'], 'Project manager')


# ---------- roles ----------

class Roles(More):
    def test_the_hr_head_sees_every_site_but_is_no_project_manager_there(self):
        a, f = self.m.access, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}}
        f.get_all = lambda doctype, **kw: ['S1', 'S2'] if doctype == 'Field Site' else []
        f.db.sql = lambda *a, **k: []
        self.assertTrue(a.is_hr_head('hrh@x'))
        self.assertEqual(a.site_ids('hrh@x'), ['S1', 'S2'])
        self.assertEqual(a.site_ids('hrh@x', 'HR Exec'), ['S1', 'S2'])
        for role in ('Approver', 'Supervisor', 'Verifier'):
            self.assertEqual(a.site_ids('hrh@x', role), [], role)

    def test_attendance_is_approved_by_the_project_manager_member_only(self):
        a = self.m.access
        seen = []
        self.patch(a, 'has_membership', lambda site, user, member_role, user_role: seen.append(
            (site, member_role)) or user == 'pm@x')
        entry = Row(site='S1', state='Submitted', verification_required=0)
        self.assertTrue(a.approval_access(entry, 'pm@x'))
        self.assertFalse(a.approval_access(entry, 'Administrator'), 'not the admin')
        self.assertEqual(seen[-1], ('S1', 'Approver'))
        self.assertNotIn('site_access', source('access', 'approval_access').split('"""')[2])

    def test_a_project_manager_is_never_the_projects_hr_exec_but_an_hr_exec_may_supervise(self):
        d = self.m.domain
        rows = [Row(user='p@x', team_role='Approver', enabled=1), Row(user='p@x', team_role='HR Exec', enabled=1),
                Row(user='h@x', team_role='HR Exec', enabled=1), Row(user='h@x', team_role='Supervisor', enabled=1)]
        self.assertEqual(d.project_managers_who_mark(rows), ['p@x'])

    def test_the_member_row_names_the_hr_exec_and_the_department(self):
        data = doctype('field_site_member')
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual(fields['team_role']['options'].split('\n'),
                         ['Supervisor', 'Approver', 'Staff', 'Verifier', 'HR Exec'])
        self.assertEqual((fields['department']['fieldtype'], fields['department']['options']), ('Link', 'Department'))
        self.assertIn('department', data['field_order'])
        guards = source('guards', 'validate') if False else (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertIn("member.team_role=='HR Exec'", guards)
        self.assertIn("{'HR User','HR Manager'}", guards)
        self.assertIn("pair=(member.user,member.team_role,member.get('department') if marks else None)", guards)

    def test_who_asks_for_teams_and_registers_faces(self):
        t, f = self.m.teams, self.frappe
        f.roles = {'hrx@x': {'HR User'}, 'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}, 'hru@x': {'HR User'},
                   'pmhr@x': {'HR Manager'}}
        self.patch(t, 'is_hr_exec', lambda site, user: (site, user) == ('S1', 'hrx@x'))
        self.patch(t, 'project_manager_anywhere', lambda user: user == 'pmhr@x')
        self.assertEqual([u for u in ('hrx@x', 'hrh@x', 'sm@x', 'hru@x', 'pmhr@x', 'sup@x') if t.may_request('S1', u)],
                         ['hrx@x', 'hrh@x', 'sm@x'])
        self.assertFalse(t.may_request('S2', 'hrx@x'), 'another project')
        self.assertIs(t.may_register_at, t.may_request, 'the same people register faces')

    def test_the_desk_list_of_team_requests_follows_the_projects(self):
        t, a, f = self.m.teams, self.m.access, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}, 'hrx@x': {'HR User'}}
        f.db.escape = lambda value: f"'{value}'"
        self.patch(a, 'member_site_ids', lambda user, role=None: ['S1'] if user == 'pm@x' else [])
        self.patch(t, 'hr_exec_sites', lambda user: ['S2'] if user == 'hrx@x' else [])
        self.assertEqual((t.request_query('hrh@x'), t.request_query('sm@x')), ('', ''))
        self.assertIn("IN ('S1')", t.request_query('pm@x'))
        self.assertIn("IN ('S2')", t.request_query('hrx@x'))
        self.assertEqual(t.request_query('sup@x'), "`tabField Team Request`.`requested_by`='sup@x'")
        self.assertTrue(t.request_permission(Row(site='S1', requested_by='x'), 'read', 'pm@x'))
        self.assertFalse(t.request_permission(Row(site='S2', requested_by='x'), 'read', 'pm@x'))
        self.assertFalse(t.request_permission(Row(site='S1', requested_by='x'), 'write', 'hrh@x'), 'never edited')
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('"Field Team Request": "erpnext_drive_integrations.custom_hr.teams.request_query"', hooks)


# ---------- marking by department ----------

class Departments(More):
    def test_the_scope_of_a_mark(self):
        r = self.m.rules
        self.assertEqual(r.mark_scope(True, 'Civil', {'Mechanical'}), 'own', 'their own team, as before')
        self.assertEqual(r.mark_scope(False, 'Civil', {'Civil', 'Survey'}), 'other_team')
        with self.assertRaises(self.m.domain.RuleError) as caught:
            r.mark_scope(False, 'Crusher', {'Civil'})
        self.assertEqual(caught.exception.code, 'other_department')
        for worker, marker in ((None, {'Civil'}), ('Civil', set()), (None, set())):
            with self.assertRaises(self.m.domain.RuleError) as caught:
                r.mark_scope(False, worker, marker)
            self.assertEqual(caught.exception.code, 'not_your_team', (worker, marker))

    def test_the_departments_a_person_marks_for(self):
        t, f = self.m.teams, self.frappe
        asked = []
        f.get_all = lambda doctype, filters=None, pluck=None, **kw: asked.append(filters) or ['Civil', None, 'Survey']
        self.assertEqual(t.marking_departments('S1', 'sup@x'), {'Civil', 'Survey'})
        self.assertEqual(asked[0]['team_role'], ['in', ['Supervisor', 'Verifier']])
        self.assertEqual(asked[0]['enabled'], 1)

    def test_capture_flags_another_teams_worker_and_never_counts_it_as_a_hand_mark(self):
        capture = source('service', 'capture')
        self.assertIn('approval_rules.mark_scope,False,worker.get(\'department\')', capture)
        self.assertIn('other_team_mark=cint(other_team)', capture)
        self.assertIn('verification_required=0 if other_team else', capture)
        self.assertIn("stop('Another supervisor has already recorded this worker for the shift.','already_marked')",
                      capture)
        # The hand-marking count follows how the worker was chosen (chosen_by), never other_team.
        self.assertNotIn('other_team', source('service', 'hand_marked'))
        self.assertNotIn('other_team', source('service', 'team_mark_rules'))

    def test_such_a_mark_goes_straight_to_the_project_manager_and_is_never_approved_without_them(self):
        s, f = self.m.service, self.frappe
        f.db.get_value = lambda *a, **k: 0  # a site that needs no approval
        self.patch(s, 'hr_attendance', lambda doc: self.fail('approved without the project manager'))
        self.assertFalse(s.approve_without_review(Doc(site='S1', other_team_mark=1, captured_offline=0)))
        submit = source('service', 'submit_entry')
        self.assertIn('engineer_capture = not other_team and doc.captured_by != doc.responsible_supervisor', submit)
        self.assertIn('doc.verification_required = 0 if other_team else', submit)

    def test_the_team_screen_lists_the_departments_workers_flagged(self):
        team = source('api', 'team')
        self.assertIn('OR e.department IN %(departments)s', team)
        self.assertIn('row.other_team = bool(not row.can_capture and marks_here and row.department', team)
        self.assertIn('row.team_request_pending = row.employee in waiting', team)
        approvals = source('api', 'approvals')
        self.assertIn("'other_team_mark', 'responsible_supervisor'", approvals)
        entry = doctype('field_attendance_entry')
        field = next(x for x in entry['fields'] if x['fieldname'] == 'other_team_mark')
        self.assertEqual((field['fieldtype'], field['read_only']), ('Check', 1))
        self.assertIn('other_team_mark', entry['field_order'])


# ---------- team requests ----------

class Requests(More):
    def setUp(self):
        super().setUp()
        t, s, f = self.m.teams, self.m.service, self.frappe
        f.session.user = 'hrx@x'
        f.roles = {'hrx@x': {'HR User'}, 'hrh@x': {'HR Manager'}, 'pm@x': {'Field Attendance Approver'}}
        self.patch(t, 'require_user', lambda: f.session.user)
        self.patch(t, 'may_request', lambda site, user: user in ('hrx@x', 'hrh@x'))
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm@x')
        self.patch(t, 'eligible_supervisor', lambda site, user: user in ('sup@x', 'sup2@x', 'mech@x'))
        self.departments = {'sup@x': {'Civil'}, 'sup2@x': {'Civil'}, 'mech@x': {'Mechanical'}}
        self.patch(t, 'marking_departments', lambda site, user: self.departments.get(user, set()))
        self.patch(t, 'approvers_for', lambda item, site: ['pm@x', 'hrh@x'])
        self.patch(t, 'pending_for', lambda employee: self.pending)
        self.pending, self.base = None, None
        self.worker = Row(name='EMP-1', company='C', employee_name='Asha', department='Civil')
        self.patch(s, 'lock_employee', lambda employee: self.worker)
        self.site = Row(name='S1', company='C', enabled=1)
        self.patch(s, 'lock_doc', lambda doctype, name: self.site if doctype == 'Field Site' else self.docs[name])
        self.docs, self.saved, self.told, self.events, self.enrolled = {}, [], [], [], []
        self.patch(s, 'save', lambda doc: self.saved.append(doc) or doc)
        self.patch(s, 'notify', lambda user, title, doc=None: self.told.append((user, title)))
        self.patch(s, 'event', lambda *a: self.events.append(a))
        self.patch(s, 'enroll_employee', lambda *a, **k: self.enrolled.append((a, k)))
        f.db.exists = lambda doctype, name=None, **k: doctype == 'Field Site'
        f.db.sql = lambda *a, **k: []

        def get_value(doctype, filters=None, fields=None, **k):
            if doctype == 'Field Worker Assignment':
                if isinstance(fields, list):
                    return self.base
                return self.base.name if self.base else None
            if doctype == 'Field Team Request':
                return 'EMP-1'
            if doctype == 'Employee':
                return 'Civil'
            return None
        f.db.get_value = get_value

        class Request(Doc):
            def as_dict(self):
                return dict(self)
        self.Request = Request
        f.get_doc = lambda values, name=None: Request(values) if isinstance(values, dict) else self.docs[name]

    def ask(self, supervisor='sup@x', user=None):
        if user:
            self.frappe.session.user = user
        return self.m.teams.request(['EMP-1'], 'S1', supervisor, 'joins the civil gang')[0]

    def test_a_first_team_and_a_change_are_asked_for_and_nothing_moves(self):
        first = self.ask()
        self.assertEqual((first['kind'], first['state'], first['new_supervisor'], first['department']),
                         ('Setup', 'Pending', 'sup@x', 'Civil'))
        self.assertEqual(self.told, [('pm@x', 'A new worker’s team needs your approval'),
                                     ('hrh@x', 'A new worker’s team needs your approval')])
        self.base = Row(name='FWA-1', site='S1', supervisor='sup@x')
        change = self.ask('sup2@x')
        self.assertEqual((change['kind'], change['current_supervisor']), ('Change', 'sup@x'))
        self.assertEqual((self.enrolled, self.events), ([], []), 'nothing is assigned or moved by asking')

    def test_only_the_hr_exec_the_hr_head_or_the_admin_ask(self):
        for user in ('pm@x', 'sup@x'):
            self.assertEqual(self.code(lambda: self.ask(user=user)), 'not_allowed', user)

    def test_teams_never_cross_departments(self):
        self.assertEqual(self.code(lambda: self.ask('mech@x')), 'other_department')
        self.worker['department'] = None
        self.assertEqual(self.code(lambda: self.ask()), 'no_department')
        self.worker['department'] = 'Civil'
        self.base = Row(name='FWA-1', site='S1', supervisor='sup@x')
        self.assertEqual(self.code(lambda: self.ask('sup@x')), 'same_team')
        self.assertEqual(self.code(lambda: self.ask('stranger@x')), 'supervisor_needed')

    def test_one_request_waits_at_a_time(self):
        self.pending = Row(name='TR-0', site='S1', new_supervisor='sup2@x', kind='Change')
        self.assertEqual(self.code(lambda: self.ask()), 'request_pending')

    def request(self, kind='Change', requested_by='hrx@x', **more):
        values = dict(name='TR-1', site='S1', employee='EMP-1', kind=kind, current_supervisor='sup@x',
                      new_supervisor='sup2@x', state='Pending', requested_by=requested_by, revision=1,
                      machine_required=0)
        values.update(more)
        doc = self.Request(values)
        self.docs['TR-1'] = doc
        return doc

    def decide(self, user, decision='Approve', version=None):
        self.frappe.session.user = user
        return self.m.teams.decide('TR-1', decision, '', version)

    def test_the_approver_the_screen_names_decides_never_the_one_who_asked(self):
        self.request(requested_by='hrh@x')
        self.assertEqual(self.code(lambda: self.decide('hrh@x')), 'own_request', 'even the HR Head')
        self.assertEqual(self.code(lambda: self.decide('sup@x')), 'not_allowed')
        self.assertEqual(self.code(lambda: self.decide('pm@x', version=7)), 'changed')
        self.base = Row(name='FWA-1', site='S1', supervisor='sup@x', machine_required=0)
        self.docs['FWA-1'] = self.base
        self.patch(self.m.service, 'lock_doc', lambda doctype, name: self.docs[name])
        self.frappe.get_all = lambda *a, **k: []
        answer = self.decide('pm@x', version=1)
        self.assertEqual((answer['state'], answer['decided_by'], answer['version']), ('Approved', 'pm@x', 2))
        self.assertEqual(self.base.supervisor, 'sup2@x', 'approved: the team changes at once')
        self.assertEqual(self.events[0][2:4], ('sup@x', 'sup2@x'), 'the history keeps the move')
        self.assertEqual(self.code(lambda: self.decide('pm@x')), 'already_decided')

    def test_a_first_team_is_made_when_approved_and_a_rejection_changes_nothing(self):
        self.request(kind='Setup', current_supervisor=None)
        self.frappe.roles['hrh@x'] = {'HR Manager'}
        answer = self.decide('hrh@x')
        self.assertEqual(answer['state'], 'Approved')
        self.assertEqual(self.enrolled[0][0][:3], ('EMP-1', 'S1', 'sup2@x'))
        self.assertEqual(self.enrolled[0][1], {'initial': True})
        self.request()
        self.assertEqual(self.decide('pm@x', 'Reject')['state'], 'Rejected')
        self.assertEqual(len(self.enrolled), 1)

    def test_the_calls_and_the_record(self):
        api = (HR / 'api.py').read_text(encoding='utf-8')
        for line in ("@frappe.whitelist(methods=['POST'])\ndef team_request(payload):",
                     "@frappe.whitelist(methods=['GET'])\ndef team_requests(site=None,state=None):",
                     "@frappe.whitelist(methods=['POST'])\ndef team_request_decide(name,decision,remarks='',version=None,request_id=None):",
                     "@frappe.whitelist(methods=['GET'])\ndef approval_settings():",
                     "request_log.once('team_request_decide',request_id,"):
            self.assertIn(line, api)
        data = doctype('field_team_request')
        self.assertEqual(data['track_changes'], 1)
        for p in data['permissions']:
            self.assertFalse(p.get('write') or p.get('create') or p.get('delete'), 'only through Field Attendance')
        controller = (HR / 'doctype/field_team_request/field_team_request.py').read_text(encoding='utf-8')
        self.assertIn('class FieldTeamRequest(ControlledDocument):', controller)

    def test_no_direct_moves_and_the_employee_record_only_asks(self):
        transfer = source('service', 'transfer')
        self.assertIn("'shift_moves_off'", transfer)
        self.assertIn('teams.request(employees,site,destination,remarks)', transfer)
        self.assertNotIn('save(base)', transfer)
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertNotIn('enroll_employee(', guards, 'the employee record never assigns a team directly')
        self.assertEqual(guards.count('teams.request_initial('), 2)
        self.assertIn('teams.request(sorted(set(data(employees))),site,supervisor', source('api', 'enroll'))
        self.assertIn("'no_team'", source('service', 'assignment'))

    def test_hr_attendance_by_hand_is_blocked_for_a_managed_worker_without_a_team_too(self):
        validate = source('guards', 'validate_attendance')
        self.assertIn("frappe.db.get_value('Employee',doc.employee,'custom_field_attendance_required')", validate)


# ---------- the away check-in, faces ----------

class AwayCheckInAndFaces(More):
    def test_the_screen_names_who_confirms_a_project_managers_away_check_in(self):
        s, t, f = self.m.service, self.m.teams, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'pm2@x': {'Field Attendance Approver'}, 'sm@x': {'System Manager'}}
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm2@x')
        self.assertEqual([u for u in ('hrh@x', 'pm2@x', 'sm@x') if s.may_confirm_away('S1', u)], ['hrh@x'])
        f.db.get_singles_dict = lambda doctype, cast=False: {'away_check_in_approver': 'Either'}
        self.assertEqual([u for u in ('hrh@x', 'pm2@x', 'sm@x') if s.may_confirm_away('S1', u)], ['hrh@x', 'pm2@x'])

    def test_a_face_is_removed_only_when_the_employee_leaves(self):
        fs, f = self.m.fs, self.frappe
        removed = []
        f.db.exists = lambda *a, **k: True
        self.patch(fs, 'delete_templates', lambda employee: removed.append(employee))
        self.patch(fs, 'end_consent', lambda *a, **k: removed.append(a[3] if len(a) > 3 else None))
        for status in ('Inactive', 'Suspended', 'Active'):
            fs.on_employee_update(Row(name='EMP-1', status=status))
        self.assertEqual(removed, [], 'kept while the employee has not left')
        fs.on_employee_update(Row(name='EMP-1', status='Left'))
        self.assertEqual(removed, ['EMP-1', 'employment_ended'])

    def test_face_withdraw_is_refused_for_everyone(self):
        fs, f = self.m.fs, self.frappe
        f.roles = {'hrh@x': {'HR Manager'}, 'sm@x': {'System Manager'}}
        for user in ('hrh@x', 'sm@x', 'Administrator'):
            self.patch(fs, 'require_user', lambda u=user: u)
            self.assertEqual(self.code(lambda: fs.withdraw('EMP-1', 'employment_ended')), 'no_manual_removal', user)
        self.assertIn('no_manual_removal', self.m.offline.CODES)

    def test_a_registration_is_confirmed_by_the_project_manager_member_only(self):
        fs, t = self.m.fs, self.m.teams
        self.patch(fs, 'worker_site', lambda employee: 'S1')
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm@x')
        self.assertTrue(fs.may_confirm('EMP-1', 'pm@x', 'hrx@x'))
        self.assertFalse(fs.may_confirm('EMP-1', 'Administrator', 'hrx@x'), 'not the admin')

    def test_a_new_workers_face_is_registered_at_the_site_of_the_team_that_waits(self):
        fs, t, f = self.m.fs, self.m.teams, self.frappe
        f.db.get_value = lambda *a, **k: None
        self.patch(t, 'setup_site', lambda employee: 'S1')
        self.assertEqual(fs.worker_site('EMP-NEW'), 'S1')


# ---------- G4: a deleted member row ----------

class DeletedRow(More):
    def test_the_time_a_supervisors_row_was_deleted_comes_from_the_sites_history(self):
        sync, f = self.m.sync, self.frappe
        versions = [Row(creation='2026-12-01 08:00:00', data=json.dumps({'removed': [
                        ['members', {'user': 'sup@x', 'team_role': 'Supervisor'}]]})),
                    Row(creation='2026-11-30 08:00:00', data=json.dumps({'removed': [
                        ['members', {'user': 'sup@x', 'team_role': 'Approver'}]]})),
                    Row(creation='2026-11-29 08:00:00', data='not json')]
        f.get_all = lambda doctype, **kw: versions if doctype == 'Version' else []
        self.assertEqual(str(sync.row_deleted_at('S1', 'sup@x')), '2026-12-01 08:00:00')
        self.assertIsNone(sync.row_deleted_at('S1', 'other@x'))
        self.assertIn('row_deleted_at(site.name, user)', source('face_sync', 'removal_bound'))
        self.assertIn('not row_deleted_at(site_name, user)', source('face_sync', 'removed_from'))


if __name__ == '__main__':
    unittest.main()
