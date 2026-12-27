# Personal data: one record for an administrator, a window for setting up or migration

**Status:** draft, applies when released (the server's part is built; the screens wait for their texts) · **Owner of this SOP:** owner ·
**Last reviewed:** 27 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md), "Personal data".

## Purpose

No administrator sees personal data. Sometimes one has to: to repair one record, or to set a company up and bring its data in. The system
cannot see whether the reason is good, whether the right records came in, or whether a file with personal data still lies on somebody's computer.

## Who

The owner opens. The administrator asks, works and ends. The HR Head checks the result.

## When

- **One record:** something is wrong with one person's record and the HR Head cannot repair it.
- **A window:** the first setting up of a company with real data, or a migration.

## Steps

### A. Before the release that brings these rules

1. On the server, list the administrators who would lose a role that opens personal data:
   `bench --site <site> execute erpnext_drive_integrations.custom_hr.personal_roles.affected`. It changes nothing.
2. Show the owner the list. After the release those roles are off and wait for the owner, who gives back on the phone the ones that are needed.
3. Tell the person who runs Insights which reports stop (guide, "Personal data").

### B. One record

1. Ask the HR Head first. Only if that does not help, the administrator asks for the one record and writes the reason.
2. The owner speaks to the administrator, then says yes with the fingerprint, or no.
3. The administrator reads the record within the hour. It closes by itself.

### C. A window

1. Agree with the owner: which administrator, which kinds of records (employees, leave, pay), how many days (7; 14 at most).
2. The owner opens it.
3. Bring the data in with Data Import. Keep the source files in one folder on one computer.
4. When finished, the administrator or the owner ends it the same day. Do not wait for the last day.
5. **Delete the source files** from the computer, the download folder and the recycle bin. The system cannot do this.
6. The HR Head is asked to check: open ten people and compare names, pay and bank accounts with the source.
7. If more time is needed, the owner opens a new window.

## Checks

- After the end the administrator opens the list of employees and one payslip: name, department, phone and account show; the payslip is refused.
- The owner reads the week's report: the lines of the window carry its number.

### Checks on the test site

Not covered by the tests in the repository; do them before the first release and after every upgrade of Frappe, ERPNext, Frappe HR or Insights:

1. An administrator opens an employee: no date of birth, address, bank or pay, also not in the list's columns, a report, an export, the history at
   the bottom of the form and the attached files.
2. The HR Head sees all of that, saves an employee and runs a payslip. The HR Exec sees the personal part and no pay. The person sees their own.
3. The owner, while an administrator, sees what they saw before.
4. The administrator who sets up faces registers one face: only the picture just taken shows.
5. A window for pay: import two payslips, end it during a larger import, and see the import stop.
6. **An administrator with an employee record of their own:** Frappe limits such an account to that one employee (User Permissions). If the
   window shows them nobody else, the HR Head takes that User Permission off for the time of the window.
7. Sign in as the built-in Administrator with a password, a reset link and an API key: each is refused, and the owner hears.
8. An Insights query of the HR Head on payslips answers; the same query of an administrator is refused.

## If it goes wrong

- **The wrong kinds or person:** the owner ends it and opens a new one.
- **The administrator saw more than was needed, or a file is lost:** tell the owner and the HR Head the same day; note who and what.
- **Wrong data came in:** what was imported stays. The HR Head corrects it; many wrong records need a new window.

## Records

Each question and window with its reason, person, times and end stays in Personal Data Case; what was opened stands in the record of what
administrators do.
