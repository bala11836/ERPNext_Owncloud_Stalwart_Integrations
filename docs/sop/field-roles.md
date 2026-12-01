# Who does what in field attendance

**Status:** draft, applies when built (P159; on #218's line, not yet on production) · **Owner of this SOP:** HR ·
**Last reviewed:** 1 December 2026

## Purpose

One page per role, so that everyone knows what is theirs, what they approve and what they must never do. The rule
behind it is the owner's, for the whole organisation, every department and every module: **the approving authority
never does transactional work**. A project manager approves; HR and the admin do the transactions. The system
enforces every line below; this page explains them.

## Who

Every role in field attendance. Roles are given by the admin ([project setup](field-project-setup.md)).

## When

Read it when you take a role, and whenever your role changes.

## Steps

Find your role below.

### Admin (role System Manager)

| Does | Approves | Never |
|---|---|---|
| Sets up projects: sites, fences, shifts, members, site settings, the approval screen; gives roles; may ask for team setups and changes and register faces anywhere | Nothing in attendance | Approves attendance, confirms a face registration or a project manager's away check-in; removes a face by hand; registers their own face |

### HR Head (role HR Manager)

| Does | Approves | Never |
|---|---|---|
| Works across every project: asks for team setups and changes, registers faces, records a corrected day's attendance by hand while a rejection's exception is open | What the approval screen gives the HR Head: by default teams (either one), a project manager's check-in or check-out away from the site, supervisor reviews (either one) | Approves attendance (the project manager's alone); confirms a face registration; approves their own request; removes a face by hand; registers their own face |

### HR Exec (role HR User, named "HR Exec" on a project)

| Does | Approves | Never |
|---|---|---|
| Works for their project only: asks for every worker's first team and team changes, registers faces, records a corrected day's attendance by hand while a rejection's exception is open; may also be a supervisor there and mark a few support employees | Nothing | Approves anything; is the project manager of the same project; registers their own face; removes a face by hand; sees anyone else's pay records |

### Project manager (role Field Attendance Approver, Approver on the site)

| Does | Approves | Never |
|---|---|---|
| Their own check-in (no fence: away from the site it waits for the HR Head) | **All attendance** of the project (approve, reject, the face queue); every face registration and re-registration; a rejection's exception review; teams and supervisor reviews when the approval screen says so | Marks anyone's attendance; registers or removes a face; asks for a team change; is a supervisor, engineer or HR Exec, of any project; approves their own attendance or request |

### Engineer (role Field Attendance Verifier, Verifier on the site)

| Does | Approves | Never |
|---|---|---|
| Marks the teams of the supervisors assigned to them and, flagged, other teams' workers of their departments; where the site uses the engineer's check, verifies or flags the supervisors' marks | Nothing (a verification is a check, not an approval) | Verifies their own marks (they go to the project manager's bulk report); marks another department; moves workers; registers or removes a face |

### Supervisor (role Field Supervisor, Supervisor on the site)

| Does | Approves | Never |
|---|---|---|
| Marks their own team by face (by hand only after the failed face checks the settings allow) and, flagged for the project manager, other teams' workers of their department | Nothing | Marks another department; moves a worker, even for one shift; registers or removes a face; marks themselves (their own check-in is separate) |

### Worker

| Does | Approves | Never |
|---|---|---|
| Stands for the face check when the supervisor marks them | Nothing | Withdraws their face (face attendance is part of the employment; the face goes only when they leave) |

### Pay records, for every role

Owner, 1 December 2026 (decisions 13 and 26):

- **Who sees pay records:** only the person they are for, the HR Head (role HR Manager) and the admin (System
  Manager). Pay records are payslips, salary structure assignments, additional salaries, tax exemption declarations
  and proofs, benefit applications, claims and ledger entries, withholdings, incentives, retention bonuses, leave
  encashments, promotions, other income, payroll corrections and bank details change requests.
- **HR Exec (HR User) sees none of anyone else's pay**, and the HR Head runs payroll.
- **A manager never sees the pay records of the people reporting to them:** the system shows a manager only their
  own, whatever "reports to" says, also in the Employee record's dashboard and when making a payslip from a
  timesheet.
- **Nobody shares or assigns a pay record** to anyone but its person, the HR Head or the admin, and never to
  everyone: the system refuses it.
- **The salary package and bank details on the Employee record** (CTC, salary mode, bank name, account number, IBAN,
  IFSC code) are shown to the HR Head and the admin only, also on Frappe HR's Employee Profile page and in the
  Employee record's counts. A person sees their own in our app's My HR ("my pay details"), not on the Employee form
  and not in Frappe HR's own phone pages (its profile no longer shows a person their own salary package or bank).
- **What the HR Head does now, not the HR Exec:**
  - sets the salary package, salary mode and bank details of new and existing employees (an HR Exec can neither set
    nor see them);
  - reviews Bank Details Change Requests;
  - makes Employee Promotions, Payroll Corrections and Additional Salaries (also an advance's return through an
    Additional Salary), and runs payroll.
- **Saved report views:** an HR Exec's saved report or list view with a pay column, or over a pay record, stops
  working (Frappe refuses the column or the rows); the HR Head keeps such views.
- **Reports and charts:** Insights shows the ERP's own tables to each reader with that reader's permissions, so these
  rules apply there too. But a chart or dashboard shared with "Everyone", and an alert, run with the permissions of
  the person who made them. So never share a chart, dashboard or alert built on pay records with "Everyone", or with a
  role other than the HR Head and the admin. Never connect Insights to the ERP database through a separate database
  connection: that connection applies none of these rules.
- **The admin** (System Manager) reads every Employee record and pay record, as the HR Head does; the system gives the
  admin that read right at every migrate.

## Checks

- Nobody holds two roles at one project that the tables above forbid. The system refuses the site otherwise
  (`pm_also_marks`).
- Every project has a project manager and an HR Exec.

## Record

Who holds which role is kept in the users' roles and the sites' member lists, with their history. Who did what is
kept on each record (entries, team requests, registrations, exceptions).

## When it goes wrong

- **Someone needs a right their role does not give:** do not lend an account or add a role "for now". Tell the
  admin; a change of role is the owner's or the HR Head's decision.
- **An approver is away:** the approval screen names who else may approve where it allows "either". Stand-ins for
  attendance come with the delegation matrix (P110).

## Private companion

Who holds which role at which project is in the private operations repository.
