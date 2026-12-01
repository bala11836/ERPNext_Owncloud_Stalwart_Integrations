# When someone leaves: closing every way in

**State:**
- **Live:** the admin's manual checklist, and the automatic deletion of a person's face data when their employee
  record stops being Active.
- **Decided, not built:** the exit procedure in Frappe HR removing the person's keys, devices and sessions and
  purging the app's data (P82, P95).

Last checked against the code: 1 December 2026 (main `00630bb`).

## 1. What it is for, and who uses it

A person who has left must not be able to sign in, read mail or files, or be marked present. Each application has
its own account, membership or key, so leaving must close all of them, and must not depend on someone remembering
each application.

- **HR:** records the exit in Frappe HR (status Left, relieving date) and tells the admin and the project manager.
- **The admin:** closes the sign-in account, the business-system user, and the memberships.
- **For field work:** the HR Exec changes teams (from P159; see the gaps), while the project manager decides the
  leaver's waiting entries.
- **The owner:** decides what is still open (how long a leaver's personal files are kept). Who may open them
  afterwards is decided (owner, 1 December 2026; see the rules).

## 2. Setting it up from scratch

Nothing extra to install today. The face deletion is part of the business system (`custom_hr`). For the manual
checklist, the admin needs:
- the group list of the sign-in service;
- the shared mailboxes;
- the spaces of Drive and the DMS.

These are in the private companion.

## 3. The workflow

**On the last working day,** at the agreed time. For a dismissal or suspected misuse, at once, with steps 2 and 3
first:
1. **HR** records the separation and sets the employee to **Left** with the relieving date.
2. **The sign-in service (admin):** deactivate the account; remove its passkeys and any recovery invitation; end all
   its sessions; remove it from every group (approved users, exception group, testers, archive readers).
3. **The business system (admin):** disable the user; check that no API key or token is left.
4. **Field attendance:** move the leaver's team and approvals first, then remove them from every Field Site, and
   decide their own waiting entries before the account closes. Under the 1 December rules the HR Exec makes team
   changes with approval, and nobody moves workers directly (see the gaps).
5. **Mail (admin):** remove them from every shared mailbox and send-as right. Company mail is kept under the
   retention rule.
6. **Drive, the DMS and chat (admin):** end their sessions and app tokens. **Their business files stay where they
   are.** Shared spaces they managed go to their manager. Afterwards, only the person's manager opens their work
   files, HR their HR records and the owner their mail, and each access is recorded.
7. **Phone and computers:** ask them to remove the app. Once P82 is built, removing the key in the sign-in service
   makes the app purge itself.
8. **Face data:** it is deleted **automatically** when the employee record leaves Active. Check that the worker no
   longer appears under Field Face Enrolment.
9. **Next day:** try the person's sign-in (it must be refused), and look for anything left in the device and
   session list.

**When the person returns:** a new invitation or onboarding with fresh checks. Old keys are never re-enabled.

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| The exit in Frappe HR (status Left) triggers the removal of the person's keys, devices and sessions and purges their data in the app; face templates are deleted with it. | Owner, 26 November 2026 (P82, P95): leaving must close every way in without depending on someone remembering each app. **The face part is built; the rest is decided, not built.** | "Unused-key grace days are set per group by the admin; leavers are removed from the Frappe HR exit (P82, P95)" |
| A leaver's business files stay in place and are not deleted; mailboxes are shared, so nothing is redirected. | Owner, 26 November 2026: files made for the business belong to the business. | "Recovery only after the project manager checks the phone in person; leavers' files stay…" |
| Face data is deleted when the employee is no longer Active, and the consent is ended with the reason. | Owner, P95 (26 November 2026); built. | "Face attendance, first part: templates encrypted on the server, readable by no role, deleted for good (P95)" |
| A face is never removed by hand; it is removed automatically when the employee is set to Left (resignation or termination). | Owner, 1 December 2026 (P159). Replaces ~~HR or the admin remove a face for employment ended or a wrong face~~ (P155, same day). **Being built** on the face-server line. | P159 |
| After a person leaves, their **work files** are opened only by their manager, their **HR records** only by HR, and their **mail** only by the owner; **each access is recorded** (who, when, what). | Owner, 1 December 2026 ("as recommended"). Replaces the open point ~~who may open a leaver's files afterwards~~ (26 November 2026). How long personal files are kept is still open. | "The owner's answers to the open points of the SOPs (P28, P71, P96)" |
| A returning person is onboarded again; old keys are never re-enabled. | SOP of 26 November 2026 (P96). | — |

## 5. In the code

**Where:**
- `erpnext_drive_integrations/custom_hr/face_service.py`:
  - `on_employee_update` deletes the templates and ends the consent when the status is not Active;
  - `on_employee_trash` does the same when the record is deleted;
- `custom_hr/hooks.py`: the Employee hooks;
- `custom_hr/guards.py` (`on_employee_update`): assignment changes.

**Settings:** none.

**Fixed:** the statuses that delete face data are every status other than Active (Left, Inactive, Suspended).

**Not in code yet:**
- disabling the sign-in account, its keys and sessions, or the business-system user, when HR sets Left;
- the app's self-purge.

**Tests:** the face service's tests under `tests/` (`test_custom_hr_face_*`).

## 6. SOPs and related guides

- **SOPs:** [leavers](../sop/leaver-offboarding.md) (A14, draft); [face enrolment](../sop/field-face-enrolment-and-consent.md).
- **Guides:** [sign-in](sign-in.md), [roles and access](roles-and-access.md), [invite and onboard](invite-and-onboard.md).
- **Work items:** P82, P95, P96, P155, P159.
