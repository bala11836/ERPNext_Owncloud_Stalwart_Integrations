# HR and admin work on the phone (`custom-hr`)

Attendance, sites and presence have their own pages: [attendance](../attendance-and-face.md),
[sites](../sites-zones-maps.md), [sign-in](../sign-in-and-keys.md). Guides: [HR acting for someone](../../guides/hr-writes.md),
[HR's requests](../../guides/hr-requests.md), [roles and access](../../guides/roles-and-access.md). SOPs:
[phone app settings](../../sop/phone-app-settings.md), [admin on a computer](../../sop/admin-on-a-computer.md),
[work from home](../../sop/work-from-home.md).

## What it does for a person

Everyone asks for leave and sees their own pay details. HR does the same work for other people. The admin blocks a person,
gives roles and changes the app's settings, all from the phone.

## Entry files

- App: `MyHr.kt`, `HrRead.kt`, `HrWrites.kt`, `HrRequests.kt`, `AdminPhone.kt`, `AdminLists.kt`, `AdminConsole.kt` (core);
  `HrScreen.kt`, `HrRequestsScreen.kt`, `ServerHr.kt`, `AdminPhoneScreens.kt`, `AdminConsoleScreen.kt`.
- Server, `custom_hr`: `leave.py`, `hr_writes.py`, `hr_requests.py`, `approver_role.py`, `pay_privacy.py`, `admin_phone.py`,
  `admin_tools.py`, `app_settings.py`, `computer_changes.py`, `work_from_home.py`.

## Server functions

`custom_hr.api.leave_apply`, `custom_hr.api.my_leave`, `custom_hr.pay_privacy.my_pay_details`;
`custom_hr.api.hr_leave_apply`, `custom_hr.api.hr_attendance_mark`, `custom_hr.api.hr_employee_contact_save`,
`custom_hr.api.hr_request_make`, `custom_hr.api.hr_request_decide`; `custom_hr.api.admin_users`,
`custom_hr.api.admin_role_set`, `custom_hr.api.admin_setting_set`, `custom_hr.api.person_block`.

## Records

`Phone App Settings`, `Phone App Module Rule`, `Phone App Settings Version`, `Computer Change Request`; the rest are Frappe
HR's own: Employee, Leave Application, Leave Allocation, Attendance Request, Shift Assignment, Salary Slip.

## Kept on the phone

Copies of lists for reading, sealed ([work kept offline](../offline-work.md)).

## Roles

Everyone for themselves; HR Manager and HR User for others; the approver on record decides; System Manager for the admin's part.

## Rules that must not be broken

- Whoever makes a request for someone never approves it (P282, P283).
- Pay records are seen by the person, the HR Head and the few the decision names (1 December 2026, decisions 13 and 26).
- An admin's change needs the key phone, also when it is started on a computer (P364).
- Every setting has a default and limits, checked when it is saved (P141).

## Tests

`tests/test_custom_hr_leave.py`, `tests/test_custom_hr_hr_writes.py`, `tests/test_custom_hr_hr_requests.py`,
`tests/test_custom_hr_approver_role.py`, `tests/test_custom_hr_app_settings.py`, `tests/test_admin_phone_jobs.py`,
`tests/test_admin_phone_tools.py`, `tests/test_computer_changes.py`, `tests/test_work_from_home.py`.

## What breaks if you change it

- **A setting's key or limits:** the start answer carries it to every phone, and the app has its own default for it.
- **The hooks on Frappe HR's records:** they hold for the Desk and imports too, not only for the phone.
- **`pay_hooks.py`** loads always, also with field attendance switched off.
